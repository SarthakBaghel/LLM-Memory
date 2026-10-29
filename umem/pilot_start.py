"""Gate-checked initiation of the four-policy development pilot."""
from dataclasses import asdict, replace
import json

from .benchmark import Family, generate_stream, load_generator_config
from .config import DecodingConfig, Stage, canonical_json
from .policies import make_policy
from .recovery import MODELS, sha
from .runner import ExperimentRunner
from .runtime import Quotas, RuntimeConfig
from .storage import writer_lock
from .stream_io import bundle_paths, export_bundle, load_evaluator_bundle

POLICIES = ("similarity", "history_delete", "utility_ucb", "reversible")
STREAMS = (2, 3)


def selected_settings(base, protocol, result):
    model = result.get("selected_model")
    if (result.get("decision") != "proceed_to_pilot" or model not in MODELS
            or not result["candidates"][model]["passed"] or not all(result["candidates"][model]["gates"].values())):
        raise ValueError("Pilot is blocked by the recovery feasibility gates")
    candidate = next(c for c in protocol["candidates"] if c["model"] == model)
    config = replace(base, stage=Stage.PILOT, decoding=DecodingConfig(**candidate["decoding"]))
    runtime = replace(RuntimeConfig(**protocol["runtime"]), thinking_level=candidate["thinking_level"])
    verified = Quotas(**candidate["quotas"])
    verified.require_live(model)
    controls = replace(verified, requests_per_minute=min(3,verified.requests_per_minute),
                       input_tokens_per_minute=min(12000,verified.input_tokens_per_minute),
                       requests_per_day=min(450,verified.requests_per_day))
    return config,runtime,controls


def prepare_pilot(root, ledger, base, recovery_protocol, result, provenance):
    config,runtime,quotas = selected_settings(base,recovery_protocol,result)
    with writer_lock(ledger.path.parent):
        seals = []
        generator = load_generator_config(root / "configs/benchmark.json")
        for index in STREAMS:
            paths = bundle_paths(root,Family.DEVELOPMENT,index)
            if not any(p.exists() for p in paths.values()):
                stream = generate_stream(config.benchmark,generator,config.seeds,Family.DEVELOPMENT,index,50)
                export_bundle(root,stream,index)
            stream = load_evaluator_bundle(root,Family.DEVELOPMENT,index)
            if len(stream.public.queries)!=50 or json.loads(stream.recipe_json)["benchmark"]!=asdict(config.benchmark):
                raise ValueError("Pilot stream differs from selected benchmark")
            seals.append(json.loads(paths["seal"].read_text()))
        plan = {"version":"pilot-start-v1", "recovery_protocol_sha256":sha(recovery_protocol),
                "selected_model":config.decoding.model_id,"config":config.to_dict(),"runtime":asdict(runtime),
                "configured_controls":asdict(quotas),"verified_account_quotas":next(c["quotas"] for c in recovery_protocol["candidates"] if c["model"]==config.decoding.model_id),
                "policies":POLICIES,"stream_indices":STREAMS,"stream_seals":seals,
                "planned_predictions":400,"cumulative_request_ceiling":500,
                "feedback":"stored prespecified 20% flip masks; exact targets only in evaluator",
                "initiation_target_steps_per_run":1,"provenance":provenance}
        path=root / "runs/pilot-plan.json"
        if path.exists():
            if canonical_json(json.loads(path.read_text()))!=canonical_json(plan):
                raise ValueError("Frozen pilot initiation protocol changed")
        else:
            from .stream_io import _write_new
            _write_new(path,plan,True)
        for relative,payload in (("configs/pilot.json",config.to_dict()),("configs/pilot-runtime.json",asdict(runtime))):
            path=root / relative
            if path.exists() and canonical_json(json.loads(path.read_text()))!=canonical_json(payload):
                raise ValueError("Selected pilot configuration already differs")
            path.write_text(json.dumps(payload,indent=2)+"\n")
    return plan,config,runtime,quotas


def pilot_run(ledger,root,config,runtime,quotas,provider,provenance,index,kind,*,steps=1,**kwargs):
    stream=load_evaluator_bundle(root,Family.DEVELOPMENT,index)
    policy=make_policy(kind,config.policy,config.benchmark.retrieval_count,config.seeds.policy)
    run_id=f"pilot-v1-development-{index:03d}-{kind}"
    runner=ExperimentRunner(ledger,run_id,config,runtime,quotas,policy,stream,provider,provenance,**kwargs)
    return runner.run(max_steps=steps)

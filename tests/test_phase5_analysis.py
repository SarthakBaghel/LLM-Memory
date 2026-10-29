from dataclasses import asdict,replace
import copy
import json
from pathlib import Path
import shutil
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from analyze_phase5 import analyze,evaluate_gates,freeze_main,write_report,write_figures
from phase5_support import Controls,control_probes,freeze_execution,run_prefix
from umem.benchmark import Family,generate_stream,load_generator_config
from umem.budget import AttemptStatus,BudgetLedger
from umem.config import Stage,load_config
from umem.provider import ProviderResponse
from umem.runtime import RuntimeConfig,mock_quotas
from umem.stream_io import export_bundle


@pytest.fixture(scope="module")
def study(tmp_path_factory):
    root=tmp_path_factory.mktemp("phase5-offline-study")
    (root/"configs").mkdir();(root/"scripts").mkdir()
    for name in ("benchmark.json",):
        shutil.copyfile(ROOT/"configs"/name,root/"configs"/name)
    for name in ("run_phase5.py","phase5_support.py","analyze_phase5.py"):
        shutil.copyfile(ROOT/"scripts"/name,root/"scripts"/name)
    config=load_config(ROOT/"configs/pilot.json")
    config=replace(config,decoding=replace(config.decoding,model_id="gemini-mock"))
    runtime=RuntimeConfig(thinking_level="medium")
    quotas=mock_quotas("gemini-mock")
    generator=load_generator_config(root/"configs/benchmark.json")
    for i in (2,3):
        export_bundle(root,generate_stream(config.benchmark,generator,config.seeds,Family.DEVELOPMENT,i,50),i)
    probes=control_probes(root,config)
    answers={p["prompt"]:str(p["target"]) for p in probes if p["condition"]=="clean"}
    class Scripted:
        namespace="mock-phase5-analysis-v1"
        is_mock=True
        def generate(self,request,ticket):
            ticket.consume(request,self.namespace)
            return ProviderResponse(answers.get(request.prompt,"0"),4,1,0,5,1,"STOP")
    provider=Scripted()
    pilot={"config":config.to_dict(),"runtime":asdict(runtime),"configured_controls":asdict(quotas),
           "policies":["similarity","history_delete","utility_ucb","reversible"],"provenance":{"source_sha256":{}}}
    with BudgetLedger(root/"runs/experiment-ledger.sqlite3",config.budget) as ledger:
        ledger.register_run("feasibility",Stage.FEASIBILITY,"a"*64,"gemini-mock")
        for i in range(32):
            a=ledger.reserve("feasibility",f"{i:064x}");ledger.transition(a.attempt_id,AttemptStatus.DISPATCHED);ledger.transition(a.attempt_id,AttemptStatus.SUCCEEDED)
        for i in (2,3):
            for kind in pilot["policies"]:
                run_prefix(ledger,root,pilot,config,runtime,quotas,provider,i,kind,1)
        # A clean-prompt collision could reduce mock dispatches. The execution
        # fixture requires the same 34-unit starting point as production.
        assert ledger.summary().reserved_units==34
        (root/"runs/pilot-plan.json").write_text(json.dumps(pilot))
        execution=freeze_execution(root,ledger,pilot,config)
        for prefix in range(2,51):
            for i in (2,3):
                for kind in pilot["policies"]:
                    assert run_prefix(ledger,root,pilot,config,runtime,quotas,provider,i,kind,prefix)["committed_steps"]==prefix
        for i in (2,3):
            for kind in ("utility_ucb","reversible"):
                assert run_prefix(ledger,root,pilot,config,runtime,quotas,provider,i,kind,4,exact=True)["committed_steps"]==4
        controls=Controls(ledger,execution,config,runtime,quotas,provider)
        for p in probes:
            assert controls.call(p)["status"]=="completed"
    return root


def test_offline_full_pilot_replays_every_selection_score_feedback_event_and_final_state(study):
    result,pilot,execution,config=analyze(study)
    assert len(result["normal_runs"])==8 and sum(r["committed"] for r in result["normal_runs"])==400
    assert len(result["exact_runs"])==4 and sum(r["committed"] for r in result["exact_runs"])==16
    assert all(not r["integrity_errors"] for r in result["normal_runs"]+result["exact_runs"])
    assert all(r["feedback_disagreements"]==10 for r in result["normal_runs"])
    assert all(r["feedback_disagreements"]==0 for r in result["exact_runs"])
    assert result["memory_controls_complete"] and result["token_usage"]["total_tokens"]["unknown_attempts"]==0
    assert result["budget"]["reserved_units"]<=500


def test_partial_or_noncompetitive_pilot_cannot_freeze(study):
    result,pilot,execution,config=analyze(study)
    tampered=copy.deepcopy(result)
    tampered["normal_runs"][0]["committed"]=49
    gate=evaluate_gates(tampered,execution["freeze_gates"])
    assert not gate["passed"] and not gate["checks"]["normal_complete"]
    tampered=copy.deepcopy(result);tampered["noisy_stream_contrasts"]=[-.2,-.2]
    assert not evaluate_gates(tampered,execution["freeze_gates"])["checks"]["noisy_competitiveness"]
    boundary=copy.deepcopy(result);boundary["noisy_stream_contrasts"]=[-.10000000000000003,0.]
    assert evaluate_gates(boundary,execution["freeze_gates"])["checks"]["noisy_competitiveness"]
    tampered["freeze_decision"]={"passed":False,"blocked_reasons":["noisy_competitiveness"]}
    payload=freeze_main(study,tampered,pilot,execution,config)
    assert payload["status"]=="blocked" and not (study/"manifests/evaluation").exists()


def test_recorded_result_tampering_is_detected_by_replay(study):
    import sqlite3
    with sqlite3.connect(study/"runs/experiment-ledger.sqlite3") as db:
        row=db.execute("SELECT run_id,step_id,result_json FROM runner_episodes WHERE run_id LIKE 'pilot-v1-%' LIMIT 1").fetchone()
        bad=json.loads(row[2]);bad["true_success"]=not bad["true_success"]
        db.execute("UPDATE runner_episodes SET result_json=? WHERE run_id=? AND step_id=?",(json.dumps(bad),row[0],row[1]))
    try:
        result,_,_,_=analyze(study)
        assert not result["freeze_decision"]["checks"]["offline_replay_integrity"]
    finally:
        with sqlite3.connect(study/"runs/experiment-ledger.sqlite3") as db:
            db.execute("UPDATE runner_episodes SET result_json=? WHERE run_id=? AND step_id=?",(row[2],row[0],row[1]))


def test_freeze_generates_only_sealed_fresh_evaluation_manifests_and_cannot_be_rewritten(study):
    result,pilot,execution,config=analyze(study)
    # Exercise artifact creation after a synthetic gate decision, not a claim
    # that scripted model outputs provide scientific feasibility evidence.
    result["freeze_decision"]={"passed":True}
    payload=freeze_main(study,result,pilot,execution,config)
    assert payload["status"]=="frozen" and payload["config"]["stage"]=="main"
    assert len(payload["evaluation_seals"])==3 and not payload["main_inference_executed"]
    assert freeze_main(study,result,pilot,execution,config)==payload
    changed=replace(config,decoding=replace(config.decoding,temperature=1.))
    with pytest.raises(ValueError,match="cannot be overwritten"):
        freeze_main(study,result,pilot,execution,changed)


def test_report_and_standalone_figures_render_from_replayed_mock_data(study):
    from PIL import Image
    result,_,_,_=analyze(study)
    write_report(study,result);write_figures(study,result)
    for name in ("phase5_success.png","phase5_eligibility.png"):
        with Image.open(study/"reports"/name) as img:
            assert img.width>=1400 and img.height>=500
    assert "corrupted" in (study/"reports/pilot.md").read_text().lower()

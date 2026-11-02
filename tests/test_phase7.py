"""Independent metric examples and end-to-end sanitized main-study replay."""
from dataclasses import asdict
import copy
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from phase7_support import export_input, ledger_fingerprint, write_artifacts
from verify_phase6 import audit
from tests.test_phase6 import completed_study
from umem.analysis import MemoryAccounting, analyze_public, digest, paired_bootstrap, resource_summary, response_for, summarize_runs
from umem.benchmark import Family, GeneratorConfig, generate_stream
from umem.config import from_dict
from umem.contracts import Eligibility, Evidence, EventKind, PolicyEvent, PolicyState
from umem.evaluation_contracts import QueryTruth
from umem.evaluator import ParseError, evaluate_response


def test_csv_uses_portable_lf_without_carriage_return_whitespace(tmp_path):
    from phase7_support import write_csv
    write_csv(tmp_path/'table.csv',[{'a':1,'b':None}])
    assert (tmp_path/'table.csv').read_bytes()==b'a,b\n1,\n'


def test_bootstrap_pairs_streams_and_retains_all_three_effects():
    result = paired_bootstrap([-.1, .1, .2])
    assert result["mean"] == pytest.approx(1/15)
    assert result["stream_effects"] == [-.1, .1, .2]
    assert result["exploratory_95_percentile_interval"] == pytest.approx([-.1, .2])
    assert result == paired_bootstrap([-.1, .1, .2])
    with pytest.raises(ValueError): paired_bootstrap([.1]*100)


@pytest.mark.parametrize("prediction,error", [("1.10000000000000000001", None), (None, "missing_output"),
    (None,"output_too_long"),(None,"invalid_numeric_format"),(None,"nonfinite_output"),(None,"outside_float64_range")])
def test_normalized_public_responses_preserve_decimal_boundaries_and_parser_categories(prediction, error):
    truth = QueryTruth("test", 0, 0.1, False)
    score = evaluate_response(response_for({"prediction":prediction,"parse_error":error}), truth, 1.)
    assert score.prediction == prediction and score.parse_error == error
    if prediction: assert not score.true_success


def test_opportunity_censoring_and_unique_correct_entry_denominators():
    active = Evidence("a")
    suppressed = Evidence("a", eligibility=Eligibility.SUPPRESSED)
    memory = MemoryAccounting({"a","b"})
    memory.before(PolicyState(evidence=(active,Evidence("b"))), ["a"], False)
    memory.after([PolicyEvent("a",EventKind.SUPPRESSED,0,active,suppressed)],0)
    state = PolicyState(evidence=(suppressed,Evidence("b")))
    memory.before(state,["a"],False)
    memory.before(state,["b"],False)  # a is not relevant; no phantom opportunity
    memory.before(state,["a"],True)
    restored=Evidence("a",epoch=1)
    restored_before=Evidence("a",eligibility=Eligibility.SUPPRESSED,relevant_opportunities=2)
    memory.after([PolicyEvent("a",EventKind.RESTORED,3,restored_before,restored)],3)
    again=Evidence("a",eligibility=Eligibility.SUPPRESSED,epoch=1)
    memory.after([PolicyEvent("a",EventKind.SUPPRESSED,4,restored,again)],4)
    intervals=memory.finish(5)
    assert intervals[0]["relevant_opportunities"]==2 and intervals[0]["task_delay"]==3 and not intervals[0]["censored"]
    assert intervals[1]["censored"] and intervals[1]["relevant_opportunities"]==0 and intervals[1]["task_delay"] is None
    assert memory.correct_opportunities==4 and memory.correct_suppressed_opportunities==2
    assert memory.correct_suppressed=={"a"} and memory.suppression_counts["a"]==2
    assert memory.probation_eligible_tasks==1


def test_unknown_costs_not_zero_and_duplicate_attempts_rejected():
    common={"stage":"main","status":"ambiguous", **{k:None for k in ("input_tokens","output_tokens","thinking_tokens","total_tokens","latency_ms","wall_seconds")}}
    rows=[{**common,"alias":"one"},{**common,"alias":"two","status":"succeeded","total_tokens":10,"latency_ms":4}]
    result=resource_summary(rows)[0]
    assert result["physical_attempts"]==2 and result["total_tokens"]["known_sum"]==10 and result["total_tokens"]["unknown_attempts"]==1
    with pytest.raises(ValueError):resource_summary([rows[0],rows[0]])


def test_primary_exact_and_interaction_pair_within_stream():
    runs=[]
    from umem.analysis import POLICIES, FEEDBACK
    for s in range(3):
        for feedback in FEEDBACK:
            for policy in POLICIES:
                value=([.4,.6,.7] if feedback=='noisy' else [.6,.5,.4])[s] if policy=='reversible' else .5
                summary={'run_id':f'{s}-{feedback}-{policy}','stream_index':s,'feedback':feedback,'policy':policy,
                    'true_success_rate':value,'true_successes':round(value*100),
                    **{k:0. for k in ('corrupted_exposure_fraction','correct_suppression_fraction','correct_deletion_fraction','correct_suppressed_opportunity_fraction')}}
                runs.append({'summary':summary,'scores':[{'absolute_error':1.}]*100})
    _,_,effects=summarize_runs(runs)
    assert effects['primary_noisy']['stream_effects']==pytest.approx([-.1,.1,.2])
    assert effects['secondary_exact']['stream_effects']==pytest.approx([.1,0,-.1])
    assert effects['secondary_noise_interaction']['stream_effects']==pytest.approx([-.2,.1,.3])


@pytest.fixture(scope="module")
def replay_fixture(completed_study):
    before=ledger_fingerprint(completed_study)
    payload=export_input(completed_study,audit_function=audit,simulation=True)
    result=analyze_public(payload)
    assert ledger_fingerprint(completed_study)==before
    return payload,result


def test_full_2400_public_replay_needs_no_ledger_or_evaluator_sidecars(replay_fixture):
    payload,result=replay_fixture
    assert len(result["runs"])==24 and result["committed_predictions"]==2400
    assert all(r["summary"]["valid_outputs"]==100 for r in result["runs"])
    assert result["contrasts"]["primary_noisy"]["stream_effects"]==[0,0,0]
    assert '"response_json":' not in json.dumps(payload) and '"response_text":' not in json.dumps(payload)
    assert all(a["alias"].startswith("attempt-") for a in payload["attempts"])
    overview=result['resource_overview']
    assert overview['all_stage_physical_attempts']==len(payload['attempts'])
    assert overview['recorded_cache_hit_flags']==overview['same_run_response_replay_flags']+overview['other_run_response_reuse_flags']
    for index in range(3):
        denominators={r['summary']['correct_relevant_opportunities'] for r in result['runs'] if r['summary']['stream_index']==index}
        assert len(denominators)==1  # relevance denominator cannot depend on suppression or feedback


def test_partial_and_tampered_public_replay_are_refused(replay_fixture):
    payload,_=replay_fixture
    bad=copy.deepcopy(payload);bad["runs"][0]["episodes"].pop()
    with pytest.raises(ValueError,match="Incomplete"):analyze_public(bad)
    bad=copy.deepcopy(payload);bad["runs"][0]["episodes"][0]["selection_sha256"]="a"*64
    with pytest.raises(ValueError,match="Selection"):analyze_public(bad)


def test_public_response_origin_cannot_be_reassigned_to_another_request(replay_fixture):
    payload,_=replay_fixture;bad=copy.deepcopy(payload)
    bad['runs'][0]['episodes'][0]['response_alias']=bad['attempts'][0]['alias']
    with pytest.raises(ValueError,match='Response origin'):analyze_public(bad)


def test_private_or_traversal_archive_members_are_refused(completed_study,tmp_path):
    import tarfile,io,shutil
    from verify_phase7 import verify
    root=tmp_path/'study';(root/'runs').mkdir(parents=True);(root/'reports').mkdir()
    shutil.copyfile(completed_study/'runs/experiment-ledger.sqlite3',root/'runs/experiment-ledger.sqlite3')
    for path in ('../secret','runs/ledger.sqlite3','.cache/key','configs/quotas.local.json'):
        with tarfile.open(root/'reports/phase7_reproducibility.tar.gz','w:gz') as tar:
            info=tarfile.TarInfo(path);info.size=1;tar.addfile(info,io.BytesIO(b'x'))
        with pytest.raises(ValueError,match='Unsafe/private'):verify(root,Path(sys.executable))


def test_invalid_outputs_remain_failures_in_100_task_denominator(replay_fixture):
    payload,_=replay_fixture;bad=copy.deepcopy(payload);run=bad["runs"][0]
    cfg=from_dict(payload["protocol"]["config"]);g=payload["protocol"]["task_generator"]
    stream=generate_stream(cfg.benchmark,GeneratorConfig(**{**g,"mixture_centers":tuple(g["mixture_centers"])}),cfg.seeds,Family.EVALUATION,0,100)
    for e,truth in zip(run["episodes"],stream.evaluator.queries):
        old=evaluate_response(e["prediction"],truth,cfg.benchmark.success_tolerance)
        if not old.true_success:
            score=evaluate_response("INVALID",truth,cfg.benchmark.success_tolerance)
            e.update(prediction=None,parse_error="invalid_numeric_format",score_sha256=digest(asdict(score)))
            break
    result=analyze_public(bad);row=result["run_table"][0]
    assert row["planned"]==100 and row["valid_outputs"]==99 and row["invalid_outputs"]==1
    assert row["true_success_rate"]==row["true_successes"]/100


def test_tables_and_all_standalone_figures_render_deterministically(replay_fixture,tmp_path):
    from PIL import Image
    payload,result=replay_fixture
    write_artifacts(tmp_path,payload,result)
    assert "n=3" in (tmp_path/"final_report.md").read_text()
    for p in (tmp_path/"figures").glob('*.png'):
        with Image.open(p) as img:assert img.width>=1400 and img.height>=500
    assert len(list((tmp_path/"figures").glob('*.png')))==5
    assert (tmp_path/"restoration.csv").read_text().splitlines()[0].endswith('censor_query,censored')

"""Mock-only durable caps, tickets, restart, and quota regression tests."""
from dataclasses import replace
from datetime import datetime
import fcntl
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest

from umem.budget import ErrorCategory
from umem.config import DecodingConfig
from umem.contracts import Query
from umem.evaluation_contracts import QueryTruth
from umem.evaluator import evaluate_response
from umem.provider import InferenceRequest, MockProvider, ProviderFailure, ProviderResponse
from umem.consistency.accounting import (
    AccountingError, BIRTH, JOURNAL, ExtensionJournal, PermanentStop, QuotaPause,
    WorkerBusy, load_authority, next_midnight, pacific_day,
)
from umem.consistency.accounting_audit import audit_journal
from umem.consistency.accounting_mock import (
    MockClock, create_mock_workspace, execute_mock_step, finish_mock_step, mock_request,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def config():
    return json.loads((ROOT / "configs/consistency/extension.json").read_text())


def setup(tmp_path, config, provider=None, **kwargs):
    provider = provider or MockProvider()
    root = create_mock_workspace(tmp_path / "workspace", config, provider.namespace, **kwargs)
    authority = load_authority(root,provider.namespace,mock=True)
    return root,authority,provider,MockClock(datetime.fromisoformat("2026-11-03T20:00:00+00:00").timestamp())


def run_id(config, stage="development", stream_index=0, arm_index=0):
    stream = config["stages"][stage]["streams"][stream_index]
    return config["run_id_format"].format(experiment_id=config["experiment_id"],stage=stage,
                                         stream_id=stream,arm=config["arms"][arm_index])


def task(config, step=0, prompt=None):
    return mock_request(config,prompt or f"synthetic-accounting-query-{step}"), QueryTruth("fixture",step,0.0,False)


def assert_audit(authority, **expected):
    result = audit_journal(authority)
    assert result["integrity_passed"],result
    for k,v in expected.items():
        assert result[k] == v,result
    return result


def test_no_live_authority_or_mock_in_real_workspace_can_create_state(config):
    before = (ROOT / JOURNAL).exists()
    with pytest.raises(AccountingError,match="missing"):
        load_authority(ROOT,"gemini-developer-v1beta:fixture")
    with pytest.raises(AccountingError,match="real study"):
        load_authority(ROOT,"mock:fixture",mock=True)
    assert (ROOT / JOURNAL).exists() == before is False


def test_one_use_committed_ticket_and_closed_worker_fence(tmp_path,config):
    root,auth,provider,clock = setup(tmp_path,config)
    request,truth = task(config)
    run = run_id(config)
    with ExtensionJournal(auth,now=clock) as journal:
        journal.prepare_episode(run,0,request,context={"fallback":False})
        aid = journal.reserve(run,0)
        assert journal.counts()["aggregate_charged"] == 1945
        ticket = journal.dispatch(aid)
        assert journal.db.execute("SELECT claimed FROM dispatches").fetchone()[0] == 0
        response = provider.generate(request,ticket)
        with pytest.raises(AccountingError,match="consumed"):
            ticket.consume(request,provider.namespace)
        journal.save_response(aid,response)
        journal.commit(run,0,evaluate_response(response.text,truth,1))
    with pytest.raises(AccountingError,match="closed"):
        ticket.consume(request,provider.namespace)
    assert_audit(auth,extension_charged_attempts=1,committed_predictions=1)
    assert (root / JOURNAL).stat().st_mode & 0o777 == 0o600


def test_ticket_cannot_be_used_for_other_request_or_inside_transaction(tmp_path,config):
    _,auth,provider,clock = setup(tmp_path,config)
    request,_ = task(config)
    with ExtensionJournal(auth,now=clock) as j:
        j.prepare_episode(run_id(config),0,request,context={"fallback":False})
        ticket = j.dispatch(j.reserve(run_id(config),0))
        with pytest.raises(Exception,match="does not match"):
            ticket.consume(mock_request(config,"different"),provider.namespace)
        with j.transaction():
            with pytest.raises(AccountingError,match="unfinished"):
                ticket.consume(request,provider.namespace)
    assert_audit(auth,extension_charged_attempts=1)


def test_delayed_ticket_rechecks_limits_and_uses_actual_pacific_dispatch_day(tmp_path,config):
    _,auth,provider,clock = setup(tmp_path,config)
    request,truth = task(config)
    clock.value=datetime.fromisoformat("2026-11-03T23:59:59-08:00").timestamp()
    with ExtensionJournal(auth,now=clock) as j:
        j.prepare_episode(run_id(config),0,request,context={"fallback":False})
        ticket = j.dispatch(j.reserve(run_id(config),0))
        prepared_day=pacific_day(clock())
        clock.advance(2)
        response=provider.generate(request,ticket)
        dispatch=j.db.execute("SELECT * FROM dispatches").fetchone()
        assert dispatch["day_key"]==pacific_day(clock())!=prepared_day
        j.save_response(j.db.execute("SELECT attempt_id FROM attempts").fetchone()[0],response)
        j.commit(run_id(config),0,evaluate_response(response.text,truth,1))
    assert_audit(auth,extension_charged_attempts=1,committed_predictions=1)
    assert provider.calls == 1


@pytest.mark.parametrize("point,attempts,calls", [
    ("after_reservation",1,1),("after_dispatch_commit",2,1),("after_provider_return",2,2),
    ("after_response_persist",1,1),("during_commit",1,1),("after_commit",1,1),
])
def test_crash_boundaries_retain_charges_and_commit_once(tmp_path,config,point,attempts,calls):
    _,auth,provider,clock = setup(tmp_path,config)
    request,truth = task(config)
    fired=[]
    def fault(where):
        if where == point and not fired:
            fired.append(where)
            raise RuntimeError("synthetic crash")
    with pytest.raises(RuntimeError,match="synthetic crash"):
        with ExtensionJournal(auth,now=clock,fault=fault) as j:
            execute_mock_step(j,provider,run_id(config),0,request,truth)
    with ExtensionJournal(auth,now=clock) as j:
        finish_mock_step(j,provider,run_id(config),0,request,truth)
        again = execute_mock_step(j,provider,run_id(config),0,request,truth)
        assert again["replayed_commit"]
    assert provider.calls == calls
    assert_audit(auth,extension_charged_attempts=attempts,committed_predictions=1)


def test_exact_cache_reuse_counts_no_new_attempt_but_changed_prompt_does(tmp_path,config):
    _,auth,provider,clock = setup(tmp_path,config)
    request,truth = task(config)
    with ExtensionJournal(auth,now=clock) as j:
        finish_mock_step(j,provider,run_id(config),0,request,truth)
        reused=finish_mock_step(j,provider,run_id(config,arm_index=1),0,request,truth)
        assert reused["cache_hit"] is True
        changed,newtruth=task(config,1,"distinct-byte-request")
        finish_mock_step(j,provider,run_id(config),1,changed,newtruth)
        assert j.counts()["charged"] == 2
        with pytest.raises(AccountingError,match="inputs changed"):
            execute_mock_step(j,provider,run_id(config),0,changed,truth)
    assert provider.calls == 2
    assert_audit(auth,extension_charged_attempts=2,committed_predictions=3,cache_reuses=1)


def test_invalid_complete_output_is_failure_and_never_regenerated(tmp_path,config):
    provider=MockProvider((ProviderResponse("invalid answer"),))
    _,auth,provider,clock=setup(tmp_path,config,provider)
    request,truth=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        result=finish_mock_step(j,provider,run_id(config),0,request,truth)
        assert result["result"]["true_success"] is False and result["result"]["parse_error"] is not None
        with pytest.raises(AccountingError,match="committed"):
            j.reserve(run_id(config),0)
        execute_mock_step(j,provider,run_id(config),0,request,truth)
    assert provider.calls == 1
    assert_audit(auth,extension_charged_attempts=1,committed_predictions=1)


@pytest.mark.parametrize("category", [ErrorCategory.PERMISSION,ErrorCategory.INVALID_REQUEST,ErrorCategory.QUOTA_UNKNOWN])
def test_permanent_provider_failure_cannot_be_resumed(tmp_path,config,category):
    provider=MockProvider((ProviderFailure(category),ProviderResponse("0")))
    _,auth,provider,clock=setup(tmp_path,config,provider)
    request,truth=task(config)
    with pytest.raises(PermanentStop):
        with ExtensionJournal(auth,now=clock) as j:
            execute_mock_step(j,provider,run_id(config),0,request,truth)
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(PermanentStop):
            execute_mock_step(j,provider,run_id(config),0,request,truth)
    assert provider.calls == 1
    assert_audit(auth,extension_charged_attempts=1,status="stopped")


def test_three_attempt_limit_persists_across_restarts_no_fourth_exception(tmp_path,config):
    provider=MockProvider((ProviderFailure(ErrorCategory.TIMEOUT),))
    _,auth,provider,clock=setup(tmp_path,config,provider)
    request,truth=task(config)
    for attempt in range(3):
        with ExtensionJournal(auth,now=clock) as j:
            if attempt < 2:
                execute_mock_step(j,provider,run_id(config),0,request,truth)
            else:
                with pytest.raises(PermanentStop,match="episode_attempt_limit"):
                    execute_mock_step(j,provider,run_id(config),0,request,truth)
        clock.advance(61)
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(PermanentStop):
            j.reserve(run_id(config),0)
        with pytest.raises(PermanentStop):
            j.prepare_episode("main-v1-evaluation-001-exact-utility_ucb",17,request,context={"fallback":False})
    assert provider.calls == 3
    assert_audit(auth,extension_charged_attempts=3,status="stopped")


def test_cancelled_reservation_is_charged_and_permanent(tmp_path,config):
    _,auth,provider,clock=setup(tmp_path,config)
    request,_=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        j.prepare_episode(run_id(config),0,request,context={"fallback":False})
        with pytest.raises(PermanentStop,match="cancelled"):
            j.cancel_reserved(j.reserve(run_id(config),0))
    assert provider.calls == 0
    r=assert_audit(auth,extension_charged_attempts=1,status="stopped")
    assert r["status_counts"] == {"cancelled":1}


@pytest.mark.parametrize("category", ["daily","rpm","tpm"])
def test_original_history_is_included_before_charging_new_attempt(tmp_path,config,category):
    clock=MockClock(datetime.fromisoformat("2026-11-03T20:00:00+00:00").timestamp())
    if category=="daily":
        times=[clock()-1000-i for i in range(450)];bounds=[1]*450
    elif category=="rpm":
        times=[clock()-59,clock()-40,clock()-21];bounds=[1]*3
    else:
        times=[clock()-25];bounds=[11999]
    history=[(f"history-{i}",config["decoding"]["model_id"],"synthetic-history","key",t,pacific_day(t),b,1)
             for i,(t,b) in enumerate(zip(times,bounds,strict=True))]
    _,auth,provider,_=setup(tmp_path,config,historical_dispatches=history)
    request,truth=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(QuotaPause) as paused:
            execute_mock_step(j,provider,run_id(config),0,request,truth)
        assert paused.value.wake > clock()
        assert j.counts()["charged"] == 0 and provider.calls == 0
    assert_audit(auth,extension_charged_attempts=0,status="paused")


def test_provider_daily_quota_pause_survives_reopen_without_probe(tmp_path,config):
    provider=MockProvider((ProviderFailure(ErrorCategory.DAILY_QUOTA),ProviderResponse("0")))
    _,auth,provider,clock=setup(tmp_path,config,provider)
    request,truth=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(QuotaPause) as pause:
            execute_mock_step(j,provider,run_id(config),0,request,truth)
        wake=pause.value.wake
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(QuotaPause):
            execute_mock_step(j,provider,run_id(config),0,request,truth)
        assert provider.calls == 1 and j.counts()["charged"] == 1
        clock.value=wake
        finish_mock_step(j,provider,run_id(config),0,request,truth)
    assert provider.calls == 2
    assert_audit(auth,extension_charged_attempts=2,committed_predictions=1)


@pytest.mark.parametrize("stamp,hours", [("2026-11-01T00:00:00-07:00",25),("2026-03-08T00:00:00-08:00",23)])
def test_pacific_day_reset_respects_dst(stamp,hours):
    now=datetime.fromisoformat(stamp).timestamp()
    assert next_midnight(now)-now == hours*3600
    assert pacific_day(next_midnight(now)) != pacific_day(now)


def test_aggregate_global_ceiling_is_not_reset_by_new_run_id(tmp_path,config):
    _,auth,provider,clock=setup(tmp_path,config,original_count=2999)
    request,truth=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        finish_mock_step(j,provider,run_id(config),0,request,truth)
        clock.advance(61)
        other=mock_request(config,"different logical fixture")
        with pytest.raises(PermanentStop,match="allocation_exhausted"):
            execute_mock_step(j,provider,run_id(config,arm_index=1),0,other,truth)
    assert provider.calls == 1
    assert_audit(auth,extension_charged_attempts=1,aggregate_charged_attempts=3000,status="stopped")


@pytest.mark.parametrize("missing", [JOURNAL,BIRTH,"both"])
def test_missing_journal_or_marker_never_reinitializes_budget(tmp_path,config,missing):
    root,auth,provider,clock=setup(tmp_path,config)
    request,truth=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        finish_mock_step(j,provider,run_id(config),0,request,truth)
    for name in (JOURNAL,BIRTH) if missing=="both" else (missing,):
        (root/name).unlink()
    with pytest.raises(AccountingError,match="budget reset"):
        with ExtensionJournal(auth,now=clock):
            pytest.fail("Reinitialized missing state")
    for name in (JOURNAL,BIRTH) if missing=="both" else (missing,):
        assert not (root/name).exists()


def test_worker_exclusion_blocks_other_session_and_original_sql_writer(tmp_path,config):
    root,auth,_,clock=setup(tmp_path,config)
    with ExtensionJournal(auth,now=clock):
        with pytest.raises(WorkerBusy):
            with ExtensionJournal(auth,now=clock):
                pytest.fail("Concurrent worker acquired locks")
        other=sqlite3.connect(root/"runs/experiment-ledger.sqlite3",timeout=0)
        try:
            other.execute("UPDATE attempts SET status='failed' WHERE attempt_id='synthetic-0'")
            with pytest.raises(sqlite3.OperationalError,match="locked"):
                other.commit()
        finally:
            other.rollback();other.close()


def test_same_count_prefix_or_source_change_stops_active_journal(tmp_path,config):
    root,auth,_,clock=setup(tmp_path,config)
    request,_=task(config)
    original=root/"runs/experiment-ledger.sqlite3"
    before=original.read_bytes()
    replacement=root/"replacement.sqlite3"
    shutil.copyfile(original,replacement)
    c=sqlite3.connect(replacement)
    c.execute("UPDATE attempts SET status='failed' WHERE attempt_id='synthetic-0'")
    c.commit();c.close()
    with ExtensionJournal(auth,now=clock) as j:
        j.prepare_episode(run_id(config),0,request,context={"fallback":False})
        aid=j.reserve(run_id(config),0)
        replacement.replace(original)
        with pytest.raises(AccountingError,match="prefix changed"):
            j.dispatch(aid)
    original.write_bytes(before)
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(PermanentStop,match="integrity_failure"):
            j.dispatch(aid)
    assert_audit(auth,extension_charged_attempts=1,status="stopped")


def test_configuration_cannot_enlarge_pools_or_enable_fourth_attempts(tmp_path,config):
    root,auth,_,clock=setup(tmp_path,config)
    request,_=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        j.prepare_episode(run_id(config),0,request,context={"fallback":False})
        j.config["stages"]["development"]["extra_attempts"]=1000
        with pytest.raises(AccountingError,match="config changed"):
            j.reserve(run_id(config),0)
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(PermanentStop):
            j.reserve(run_id(config),0)
    assert_audit(auth,extension_charged_attempts=0,status="stopped")


def test_reserved_grid_request_context_and_confirmation_are_fixed(tmp_path,config):
    _,auth,_,clock=setup(tmp_path,config)
    request,_=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(AccountingError,match="outside"):
            j.prepare_episode("invented-run",0,request,context={"fallback":False})
        with pytest.raises(AccountingError,match="outside"):
            j.prepare_episode(run_id(config),50,request,context={"fallback":False})
        with pytest.raises(AccountingError,match="Confirmation"):
            j.prepare_episode(run_id(config,"confirmation"),0,request,context={"fallback":False})
        with pytest.raises(AccountingError,match="settings"):
            j.prepare_episode(run_id(config),0,replace(request,thinking_level="low"),context={"fallback":False})
        j.prepare_episode(run_id(config),0,request,context={"fallback":False})
        with pytest.raises(AccountingError,match="context changed"):
            j.prepare_episode(run_id(config),0,request,context={"fallback":True})
        with pytest.raises(AccountingError,match="Development"):
            j.authorize_confirmation()


def test_independent_audit_detects_private_event_or_response_tampering(tmp_path,config):
    root,auth,provider,clock=setup(tmp_path,config)
    request,truth=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        finish_mock_step(j,provider,run_id(config),0,request,truth)
    c=sqlite3.connect(root/JOURNAL)
    c.execute("UPDATE events SET sha256=? WHERE seq=1",("0"*64,))
    c.commit();c.close()
    result=audit_journal(auth)
    assert not result["integrity_passed"] and "event_chain" in result["errors"]
    with pytest.raises(AccountingError,match="integrity audit"):
        with ExtensionJournal(auth,now=clock):
            pytest.fail("Resumed a corrupted journal")
    assert provider.calls==1


def test_known_actual_input_usage_updates_persistent_tpm_bound(tmp_path,config):
    provider=MockProvider((ProviderResponse("0",11999),ProviderResponse("0")))
    _,auth,provider,clock=setup(tmp_path,config,provider)
    request,truth=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        finish_mock_step(j,provider,run_id(config),0,request,truth)
        assert j.db.execute("SELECT input_bound FROM dispatches").fetchone()[0]==11999
        assert j.saved_response(run_id(config),0).response.total_tokens is None
        clock.advance(20)
        nextrequest,nexttruth=task(config,1)
        with pytest.raises(QuotaPause,match="rate_window"):
            execute_mock_step(j,provider,run_id(config),1,nextrequest,nexttruth)
        assert provider.calls==1 and j.counts()["charged"]==1
    assert_audit(auth,extension_charged_attempts=1,status="paused")


def test_request_exceeding_bounded_token_window_stops_without_probe(tmp_path,config):
    _,auth,provider,clock=setup(tmp_path,config)
    request,truth=task(config,prompt="x"*12000)
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(PermanentStop,match="request_exceeds_token_window"):
            execute_mock_step(j,provider,run_id(config),0,request,truth)
        assert provider.calls==0 and j.counts()["charged"]==0
    assert_audit(auth,extension_charged_attempts=0,status="stopped")


def test_inconsistent_score_or_duplicate_commit_cannot_change_saved_answer(tmp_path,config):
    _,auth,provider,clock=setup(tmp_path,config)
    request,truth=task(config)
    run=run_id(config)
    with ExtensionJournal(auth,now=clock) as j:
        j.prepare_episode(run,0,request,context={"fallback":False})
        aid=j.reserve(run,0)
        response=provider.generate(request,j.dispatch(aid))
        j.save_response(aid,response)
        correct=evaluate_response(response.text,truth,1)
        with pytest.raises(AccountingError,match="inconsistent"):
            j.commit(run,0,replace(correct,true_success=False))
        j.commit(run,0,correct)
        with pytest.raises(AccountingError,match="committed"):
            j.commit(run,0,correct)
    assert provider.calls==1
    assert_audit(auth,extension_charged_attempts=1,committed_predictions=1)


def test_mock_executor_rejects_nonmock_provider_before_any_reservation(tmp_path,config):
    _,auth,provider,clock=setup(tmp_path,config)
    request,truth=task(config)
    class NotMock:
        is_mock=False
        namespace=provider.namespace
        def generate(self,*_):
            pytest.fail("Non-mock provider invoked")
    with ExtensionJournal(auth,now=clock) as j:
        with pytest.raises(AccountingError,match="mock providers only"):
            execute_mock_step(j,NotMock(),run_id(config),0,request,truth)
        assert j.counts()["charged"]==0


def test_manual_stop_checkpoint_reset_cannot_resume_or_refund(tmp_path,config):
    root,auth,provider,clock=setup(tmp_path,config)
    request,_=task(config)
    with ExtensionJournal(auth,now=clock) as j:
        j.prepare_episode(run_id(config),0,request,context={"fallback":False})
        j.reserve(run_id(config),0)
        j.stop("synthetic_permanent_blocker")
    c=sqlite3.connect(root/JOURNAL)
    c.execute("UPDATE control SET status='ready',reason=NULL,wake=NULL")
    c.commit();c.close()
    assert not audit_journal(auth)["integrity_passed"]
    with pytest.raises(AccountingError,match="integrity audit"):
        with ExtensionJournal(auth,now=clock):
            pytest.fail("Overrode recorded stop")
    assert provider.calls==0


def test_phase82_cli_exposes_no_live_mode():
    result=subprocess.run([sys.executable,str(ROOT/"scripts/consistency/phase82.py"),"--live"],
                          capture_output=True,text=True,check=False)
    assert result.returncode==2 and "unrecognized arguments: --live" in result.stderr

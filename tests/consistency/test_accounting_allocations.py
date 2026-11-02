"""Full synthetic cap allocation and frozen confirmation-gate checks."""
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3

import pytest

from umem.budget import ErrorCategory
from umem.evaluation_contracts import QueryTruth
from umem.evaluator import evaluate_response
from umem.provider import ProviderFailure
from umem.consistency.accounting import AccountingError, ExtensionJournal, PermanentStop, development_decision, load_authority
from umem.consistency.accounting_audit import audit_journal
from umem.consistency.accounting_mock import (AccountingMockProvider, MockClock, create_mock_workspace,
    fill_mock_stage, finish_mock_step, synthetic_task)

ROOT=Path(__file__).resolve().parents[2]


@pytest.fixture
def config():
    return json.loads((ROOT/"configs/consistency/extension.json").read_text())


def workspace(tmp_path,config):
    provider=AccountingMockProvider()
    root=create_mock_workspace(tmp_path/"fixture",config,provider.namespace)
    return root,load_authority(root,provider.namespace,mock=True),provider,MockClock()


def test_full_800_prediction_850_attempt_mock_obeys_separate_pools_and_daily_cap(tmp_path,config):
    _,auth,provider,clock=workspace(tmp_path,config)
    with ExtensionJournal(auth,now=clock) as j:
        fill_mock_stage(j,provider,"development",extra_episodes=10,retry_failures=2)
        assert j.counts()["development"]=={"charged":220,"firsts":200,"extras":20}
        assert j.authorize_confirmation()["passed"]
        fill_mock_stage(j,provider,"confirmation",extra_episodes=15,retry_failures=2)
        assert j.counts()["charged"]==850 and j.counts()["aggregate_charged"]==2794
        assert j.counts()["confirmation"]=={"charged":630,"firsts":600,"extras":30}
        per_day=[r[0] for r in j.db.execute("SELECT COUNT(*) FROM dispatches GROUP BY day_key")]
        assert max(per_day)==450 and sum(per_day)==850
    assert provider.calls==850
    audit=audit_journal(auth)
    assert audit["integrity_passed"],audit
    assert audit["coverage_complete"] and audit["committed_predictions"]==800
    assert audit["aggregate_charged_attempts"]==2794 and audit["unresolved_attempts"]==0


def test_development_shared_extra_pool_stops_before_stage_total_can_be_reassigned(tmp_path,config):
    _,auth,provider,clock=workspace(tmp_path,config)
    with ExtensionJournal(auth,now=clock) as j:
        for step in range(20):
            run,request,truth=synthetic_task(config,"development",0,0,step,retry_failures=1)
            finish_mock_step(j,provider,run,step,request,truth)
        run,request,truth=synthetic_task(config,"development",0,0,20,retry_failures=1)
        with pytest.raises(PermanentStop,match="shared_extras_exhausted"):
            finish_mock_step(j,provider,run,20,request,truth)
        assert j.counts()["development"]=={"charged":41,"firsts":21,"extras":20}
    audit=audit_journal(auth)
    assert audit["integrity_passed"] and audit["status"]=="stopped"


def test_unused_development_extras_cannot_fund_confirmation_retries(tmp_path,config):
    _,auth,provider,clock=workspace(tmp_path,config)
    with ExtensionJournal(auth,now=clock) as j:
        fill_mock_stage(j,provider,"development")
        assert j.counts()["development"]["extras"]==0
        j.authorize_confirmation()
        for step in range(30):
            run,request,truth=synthetic_task(config,"confirmation",0,0,step,retry_failures=1)
            finish_mock_step(j,provider,run,step,request,truth)
        run,request,truth=synthetic_task(config,"confirmation",0,0,30,retry_failures=1)
        with pytest.raises(PermanentStop,match="shared_extras_exhausted"):
            finish_mock_step(j,provider,run,30,request,truth)
        assert j.counts()["charged"]==261
        assert j.counts()["confirmation"]["extras"]==30
    assert audit_journal(auth)["integrity_passed"]


@pytest.mark.parametrize("differences,invalids,fallback,expected", [
    ((2,3),0,False,True),((1,3),0,False,False),((0,6),0,False,False),
    ((2,3),6,False,False),((2,3),0,True,False),
])
def test_confirmation_gate_uses_exact_five_point_threshold_and_all_requirements(config,differences,invalids,fallback,expected):
    # A pure gate test with synthetic scored records, not model or stream generation.
    c=sqlite3.connect(":memory:")
    c.row_factory=sqlite3.Row
    c.execute("CREATE TABLE episodes(run_id TEXT,step INTEGER,stage TEXT,result_json TEXT,context_json TEXT)")
    descriptors={}
    for stream_index,stream in enumerate(config["stages"]["development"]["streams"]):
        for arm_index,arm in enumerate(config["arms"]):
            run=f"fixture-{stream_index}-{arm_index}"
            descriptors[run]=("development",50,stream,arm)
            for step in range(50):
                correct=arm_index==1 or step>=differences[stream_index]
                text="0" if correct else "2"
                if arm_index==1 and stream_index==0 and step>=50-invalids:
                    text="invalid"
                result=evaluate_response(text,QueryTruth("fixture",step,0.0,False),1)
                c.execute("INSERT INTO episodes VALUES(?,?,'development',?,?)",(run,step,json.dumps(asdict(result)),
                    json.dumps({"fallback":fallback and stream_index==0 and arm_index==0 and step==0})))
    decision=development_decision(c,config,descriptors)
    assert decision["passed"] is expected,decision
    c.close()


def test_more_successes_do_not_override_worse_paired_mae(config):
    c=sqlite3.connect(":memory:")
    c.row_factory=sqlite3.Row
    c.execute("CREATE TABLE episodes(run_id TEXT,step INTEGER,stage TEXT,result_json TEXT,context_json TEXT)")
    descriptors={}
    for stream in config["stages"]["development"]["streams"]:
        for arm_index,arm in enumerate(config["arms"]):
            run=stream+"-"+arm
            descriptors[run]=("development",50,stream,arm)
            for step in range(50):
                text=("2" if step<8 else "0") if arm_index==0 else ("100" if step<5 else "0")
                result=evaluate_response(text,QueryTruth("fixture",step,0.0,False),1)
                c.execute("INSERT INTO episodes VALUES(?,?,'development',?,?)",(run,step,json.dumps(asdict(result)),
                                                                                json.dumps({"fallback":False})))
    decision=development_decision(c,config,descriptors)
    assert not decision["passed"] and not decision["checks"]["paired_mae_no_worse"]
    assert all(value for key,value in decision["checks"].items() if key!="paired_mae_no_worse")
    c.close()

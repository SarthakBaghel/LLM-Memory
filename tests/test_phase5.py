from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import time

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from phase5_support import Controls,control_probes,freeze_execution,install_allocation_guard,run_prefix
from umem.benchmark import Family,generate_stream,load_generator_config
from umem.budget import BudgetExceeded,BudgetLedger,ErrorCategory,LedgerError
from umem.config import Stage,load_config
from umem.provider import MockProvider,ProviderFailure,ProviderResponse
from umem.runtime import RuntimeConfig,mock_quotas
from umem.storage import RunStore
from umem.stream_io import export_bundle


@pytest.fixture
def fixture(tmp_path):
    base=load_config(ROOT/"configs/pilot.json")
    config=replace(base,decoding=replace(base.decoding,model_id="gemini-mock"))
    generator=load_generator_config(ROOT/"configs/benchmark.json")
    for index in (2,3):
        export_bundle(tmp_path,generate_stream(config.benchmark,generator,config.seeds,Family.DEVELOPMENT,index,50),index)
    ledger=BudgetLedger(tmp_path/"runs/experiment-ledger.sqlite3",base.budget)
    RunStore(ledger)
    yield tmp_path,config,ledger
    ledger.close()


def test_retries_share_one_persistent_40_attempt_allowance(fixture):
    root,config,ledger=fixture
    ledger.register_run("pilot-v1-development-test",Stage.PILOT,"a"*64,"gemini-mock")
    install_allocation_guard(ledger)
    for _ in range(41):
        ledger.reserve("pilot-v1-development-test","b"*64)
    with pytest.raises(BudgetExceeded,match="extra-attempt"):
        ledger.reserve("pilot-v1-development-test","b"*64)
    assert ledger.summary().reserved_units==41
    # A fresh first attempt is allowed; changing run ID does not reset retry use.
    ledger.register_run("phase5-exact-second",Stage.PILOT,"c"*64,"gemini-mock")
    ledger.reserve("phase5-exact-second","d"*64)
    with pytest.raises(BudgetExceeded):
        ledger.reserve("phase5-exact-second","d"*64)


def test_additional_controls_cannot_consume_normal_or_extra_attempt_allocations(fixture):
    root,config,ledger=fixture
    install_allocation_guard(ledger)
    for index in range(29):
        run=f"phase5-control-test-{index}"
        ledger.register_run(run,Stage.PILOT,"a"*64,"gemini-mock")
        if index==28:
            with pytest.raises(BudgetExceeded,match="first-attempt"):
                ledger.reserve(run,f"{index:064x}")
        else:
            ledger.reserve(run,f"{index:064x}")
    assert ledger.summary().reserved_units==28


def test_main_normal_allocation_is_at_most_400_first_requests(fixture):
    root,config,ledger=fixture
    install_allocation_guard(ledger)
    run="pilot-v1-development-test"
    ledger.register_run(run,Stage.PILOT,"a"*64,"gemini-mock")
    for index in range(400):
        ledger.reserve(run,f"{index:064x}")
    with pytest.raises(BudgetExceeded,match="first-attempt"):
        ledger.reserve(run,"f"*64)
    assert ledger.summary().reserved_units==400


def test_controls_are_fixed_matched_six_queries_and_never_expose_targets(fixture):
    root,config,ledger=fixture
    p=control_probes(root,config)
    assert len(p)==18 and p==control_probes(root,config)
    for stream in ("development-002","development-003"):
        for step in range(3):
            group=[x for x in p if x["stream_id"]==stream and x["step_id"]==step]
            assert len(group)==3 and len({x["target"] for x in group})==1
            assert all("target" not in x["prompt"] and "weights" not in x["prompt"] for x in group)


def test_control_replay_uses_original_response_and_requires_no_new_request(fixture):
    root,config,ledger=fixture
    protocol={"control_probes":control_probes(root,config)}
    provider=MockProvider()
    controls=Controls(ledger,protocol,config,RuntimeConfig(thinking_level="medium"),mock_quotas(),provider)
    p=protocol["control_probes"][0]
    assert controls.call(p)["status"]=="completed"
    ledger.db.execute("UPDATE phase5_controls SET completed=0")
    assert controls.call(p)["cached"] and provider.calls==1
    assert ledger.summary().reserved_units==1
    changed={**p,"prompt":"modified"}
    with pytest.raises(LedgerError):
        controls.call(changed)


def test_control_failures_remain_charged_and_retries_are_bounded(fixture):
    root,config,ledger=fixture
    provider=MockProvider((ProviderFailure(ErrorCategory.TRANSIENT,status_code=503),))
    protocol={"control_probes":control_probes(root,config)}
    now=[time.time()]
    controls=Controls(ledger,protocol,config,RuntimeConfig(),mock_quotas(),provider,now=lambda:now[0])
    for _ in range(3):
        assert controls.call(protocol["control_probes"][0])["status"]=="paused"
        now[0]+=61
    assert controls.call(protocol["control_probes"][0])["status"]=="stopped"
    assert provider.calls==ledger.summary().reserved_units==3


def test_execution_freeze_reallocation_is_explicit_and_cannot_be_changed(fixture):
    root,config,ledger=fixture
    (root/"scripts").mkdir()
    for name in ("run_phase5.py","phase5_support.py"):
        shutil.copyfile(ROOT/"scripts"/name,root/"scripts"/name)
    ledger.register_run("prior",Stage.PILOT,"a"*64,"gemini-mock")
    for i in range(34):
        ledger.reserve("prior",f"{i:064x}")
    p=freeze_execution(root,ledger,{"test":"pilot"},config)
    assert 32+sum(p["allocation"][k] for k in ("normal_predictions","additional_control_requests","extra_attempts"))==500
    assert freeze_execution(root,ledger,{"test":"pilot"},config)==p
    (root/"scripts/run_phase5.py").write_text("changed source")
    with pytest.raises(LedgerError):
        freeze_execution(root,ledger,{"test":"pilot"},config)

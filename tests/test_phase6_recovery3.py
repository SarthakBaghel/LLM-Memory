"""A third individually authorized query; all earlier grants remain protected."""
import json
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import phase6_recovery2 as first
import phase6_recovery3 as second
from phase6_support import install_main_guard, load_frozen_main, make_runners, run_batch
from verify_phase6_recovery2 import audit_recovery as audit_first
from verify_phase6_recovery3 import audit_recovery, write_amended_report
from tests.test_phase6 import Clock, MeteredMock
from tests.test_phase6_recovery import interrupted
from tests.test_phase6_recovery2 import second_interruption as prior_second_interruption
from umem.budget import BudgetLedger, ErrorCategory, LedgerError
from umem.prompts import render_prompt
from umem.provider import InferenceRequest, ProviderFailure, ProviderResponse


@pytest.fixture(scope="module")
def third_interruption(prior_second_interruption, tmp_path_factory):
    root = tmp_path_factory.mktemp("phase6-third-interruption") / "study"
    shutil.copytree(prior_second_interruption, root)
    for source in second.SOURCES:
        shutil.copyfile(ROOT / source, root / source)
    frozen, config, runtime, quotas, streams = load_frozen_main(root, simulation=True)
    with BudgetLedger(root / "runs/experiment-ledger.sqlite3", config.budget) as ledger:
        execution = json.loads((root / "runs/phase6-execution.json").read_text())
        plan = first.prepare_amendment(root, ledger, simulation=True)
        provider = MeteredMock()
        runners = make_runners(ledger, frozen, execution, config, runtime, quotas, streams, provider)
        install_main_guard(ledger, execution)
        clock = Clock()
        latest = ledger.db.execute("SELECT MAX(dispatched_unix) FROM request_dispatches").fetchone()[0]
        clock.now = max(plan["not_before_unix"] + 1, latest + 61)
        applied = first.recover_once(root, ledger, runners[first.TARGET], clock=clock)
        assert applied["committed_predictions"] == first.ORDINAL + 1
        def inject(progress):
            if progress["ordinal"] == second.ORDINAL - 1:
                runner = runners[second.TARGET]
                state = runner.store.state(second.TARGET)
                q = runner.stream.public.queries[second.STEP]
                rendered = render_prompt(q, runner.stream.public.bank, runner.policy.select(q, runner.stream.public.bank, state),
                                         input_decimals=3, retrieval_count=6)
                key = InferenceRequest(rendered.text, runner.config.decoding, runner.runtime.thinking_budget,
                                       runner.runtime.thinking_level).fingerprint(provider.namespace)
                ledger.db.execute("DELETE FROM response_cache WHERE request_key=?", (key,))
                provider.outcomes = [ProviderFailure(ErrorCategory.TIMEOUT)] * 3
        for _ in range(6):
            result = run_batch(root, ledger, runners, prefix=52, clock=clock, sleeper=clock.sleep, emit=inject)
            if result["status"] != "paused":break
            clock.now = result["wake_at_unix"] + 1
        assert result["status"] == "stopped" and result["committed_predictions"] == 1244
        assert result["active_run"] == second.TARGET and audit_first(root, simulation=True)["integrity_passed"]
    return root


@pytest.fixture
def recovery2(third_interruption, tmp_path):
    root = tmp_path / "study"; shutil.copytree(third_interruption, root)
    frozen, config, runtime, quotas, streams = load_frozen_main(root, simulation=True)
    ledger = BudgetLedger(root / "runs/experiment-ledger.sqlite3", config.budget)
    execution = json.loads((root / "runs/phase6-execution.json").read_text())
    plan = second.prepare_amendment(root, ledger, simulation=True)
    provider = MeteredMock()
    runners = make_runners(ledger, frozen, execution, config, runtime, quotas, streams, provider)
    install_main_guard(ledger, execution)
    clock = Clock()
    latest_dispatch = ledger.db.execute("SELECT MAX(dispatched_unix) FROM request_dispatches").fetchone()[0]
    clock.now = max(plan["not_before_unix"] + 1, latest_dispatch + 61)
    yield root, ledger, plan, provider, runners, clock
    ledger.close()


def test_third_preflight_preserves_first_authority_and_adds_no_requests(recovery2):
    root, ledger, plan, provider, runners, clock = recovery2
    assert second.prepare_amendment(root, ledger, simulation=True) == plan
    assert provider.calls == 0 and ledger.summary().reserved_units == plan["starting_global_requests"]
    clock.now = plan["not_before_unix"] - 1
    assert second.recover_once(root, ledger, runners[second.TARGET], clock=clock)["reason"] == "recovery_cooldown"
    assert provider.calls == 0 and first.validate_amendment(root, ledger.db)


def test_third_success_adds_one_attempt_and_one_update_only(recovery2):
    root, ledger, plan, provider, runners, clock = recovery2
    result = second.recover_once(root, ledger, runners[second.TARGET], clock=clock)
    assert result["committed_predictions"] == 1245 and provider.calls == 1
    assert ledger.summary().reserved_units == plan["starting_global_requests"] + 1
    checked = audit_recovery(root, simulation=True)
    assert checked["integrity_passed"] and len(checked["recovery_amendments"]) == 3
    assert all(a["outcome"] == "completed" and a["authorized_extra_attempt_present"] for a in checked["recovery_amendments"])
    assert not audit_first(root, simulation=True)["integrity_passed"]
    before = ledger.db.execute("SELECT summary_json FROM phase6_checkpoint").fetchone()[0]
    second.recover_once(root, ledger, runners[second.TARGET], clock=clock)
    assert provider.calls == 1 and ledger.db.execute("SELECT summary_json FROM phase6_checkpoint").fetchone()[0] == before
    write_amended_report(root, checked)
    assert "Three recorded single-query" in (root / "reports/phase6_verification.md").read_text()


def test_third_failure_never_grants_a_fifth_attempt(recovery2):
    root, ledger, plan, provider, runners, clock = recovery2
    provider.outcomes = [ProviderFailure(ErrorCategory.TIMEOUT)]
    for _ in range(2):
        result = second.recover_once(root, ledger, runners[second.TARGET], clock=clock)
        assert result["status"] == "stopped" and result["committed_predictions"] == 1244
    assert provider.calls == 1 and ledger.summary().reserved_units == plan["starting_global_requests"] + 1
    assert audit_recovery(root, simulation=True)["integrity_passed"]


@pytest.mark.parametrize("point", ["after_recovery_reserve", "after_recovery_response_persist", "after_recovery_state_commit"])
def test_third_recovery_crashes_preserve_the_single_reservation_and_update(recovery2, point):
    root, ledger, plan, provider, runners, clock = recovery2
    def crash(where):
        if where == point:raise RuntimeError("synthetic crash")
    with pytest.raises(RuntimeError):
        second.recover_once(root, ledger, runners[second.TARGET], clock=clock, fault=crash)
    result = second.recover_once(root, ledger, runners[second.TARGET], clock=clock)
    assert result["committed_predictions"] == 1245 and provider.calls == 1
    assert ledger.summary().reserved_units == plan["starting_global_requests"] + 1
    assert audit_recovery(root, simulation=True)["integrity_passed"]


def test_third_invalid_completed_answer_is_not_repaired(recovery2):
    root, ledger, plan, provider, runners, clock = recovery2
    provider.outcomes = [ProviderResponse("invalid")]
    second.recover_once(root, ledger, runners[second.TARGET], clock=clock)
    checked = audit_recovery(root, simulation=True)
    assert checked["integrity_passed"] and sum(r["parse_failures"] for r in checked["runs"]) == 1
    assert provider.calls == 1


def test_both_historical_prefixes_and_first_grant_remain_immutable(recovery2):
    root, ledger, plan, provider, runners, clock = recovery2
    ledger.db.execute("UPDATE runner_episodes SET prompt=prompt||' changed' WHERE run_id=? AND step_id=?", (first.TARGET, first.STEP))
    with pytest.raises(LedgerError):
        second.recover_once(root, ledger, runners[second.TARGET], clock=clock)
    assert provider.calls == 0


def test_fourth_unapproved_episode_attempt_is_rejected(recovery2):
    root, ledger, plan, provider, runners, clock = recovery2
    second.recover_once(root, ledger, runners[second.TARGET], clock=clock)
    name = "main-v1-evaluation-000-exact-similarity"
    key = ledger.db.execute("SELECT request_key FROM runner_episodes WHERE run_id=? AND step_id=0", (name,)).fetchone()[0]
    n = ledger.db.execute("SELECT COUNT(*) FROM episode_attempts WHERE run_id=? AND step_id=0", (name,)).fetchone()[0]
    for _ in range(4 - n):
        a = BudgetLedger.reserve(ledger, name, key)
        ledger.db.execute("INSERT INTO episode_attempts VALUES(?,0,?)", (name, a.attempt_id))
    assert not audit_recovery(root, simulation=True)["integrity_passed"]


def test_balanced_schedule_resumes_after_second_recovery(recovery2):
    root, ledger, plan, provider, runners, clock = recovery2
    second.recover_once(root, ledger, runners[second.TARGET], clock=clock)
    result = run_batch(root, ledger, runners, prefix=52, clock=clock, sleeper=clock.sleep)
    assert result["committed_predictions"] == 1248 and result["balanced_prefix"] == 52
    assert audit_recovery(root, simulation=True)["integrity_passed"]

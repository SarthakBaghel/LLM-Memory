"""Bounded one-query recovery; original source/manifests and charges survive."""
import json
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from phase6_recovery import (ORDINAL, SOURCES, STEP, TARGET, prepare_amendment, recover_once, validate_amendment)
from phase6_support import install_main_guard, load_frozen_main, make_runners, run_batch
from verify_phase6 import audit
from verify_phase6_recovery import audit_recovery, write_amended_report
from tests.test_phase6 import Clock, MeteredMock, setup
from umem.budget import BudgetLedger, ErrorCategory, LedgerError
from umem.policies.state_io import selection_to_json
from umem.prompts import render_prompt
from umem.provider import InferenceRequest, ProviderFailure, ProviderResponse


@pytest.fixture(scope="module")
def interrupted(tmp_path_factory):
    root = tmp_path_factory.mktemp("phase6-three-timeout-fixture")
    ledger, provider, execution, runners = setup(root, prior=341)
    for source in SOURCES:
        shutil.copyfile(ROOT / source, root / source)
    clock = Clock()
    def inject_after_preceding_slot(progress):
        if progress["ordinal"] == ORDINAL - 1:
            runner = runners[TARGET]
            state = runner.store.state(TARGET)
            rendered = render_prompt(runner.stream.public.queries[STEP], runner.stream.public.bank,
                runner.policy.select(runner.stream.public.queries[STEP], runner.stream.public.bank, state),
                input_decimals=3, retrieval_count=6)
            key = InferenceRequest(rendered.text, runner.config.decoding, runner.runtime.thinking_budget,
                                   runner.runtime.thinking_level).fingerprint(provider.namespace)
            # Isolated fixture: force the transport path even if another
            # policy happened to generate this request already.
            ledger.db.execute("DELETE FROM response_cache WHERE request_key=?", (key,))
            provider.outcomes = [ProviderFailure(ErrorCategory.TIMEOUT)] * 3
    try:
        result = run_batch(root, ledger, runners, prefix=18, clock=clock, sleeper=clock.sleep, emit=inject_after_preceding_slot)
        assert result["status"] == "stopped" and result["committed_predictions"] == ORDINAL
        assert result["active_run"] == TARGET and result["reason"] == "attempt_limit"
        assert audit(root, simulation=True)["integrity_passed"]
    finally:
        ledger.close()
    return root


@pytest.fixture
def recovery(interrupted, tmp_path):
    root = tmp_path / "study"
    shutil.copytree(interrupted, root)
    frozen, config, runtime, quotas, streams = load_frozen_main(root, simulation=True)
    ledger = BudgetLedger(root / "runs/experiment-ledger.sqlite3", config.budget)
    execution = json.loads((root / "runs/phase6-execution.json").read_text())
    amendment = prepare_amendment(root, ledger, simulation=True)
    provider = MeteredMock()
    runners = make_runners(ledger, frozen, execution, config, runtime, quotas, streams, provider)
    install_main_guard(ledger, execution)
    clock = Clock(); clock.now = amendment["not_before_unix"] + 1
    yield root, ledger, amendment, provider, runners, clock
    ledger.close()


def test_preparation_and_cooldown_add_no_requests_and_keep_original_sources(recovery):
    root, ledger, p, provider, runners, clock = recovery
    before = ledger.summary().reserved_units
    assert prepare_amendment(root, ledger, simulation=True) == p
    assert before == p["starting_global_requests"] and provider.calls == 0
    clock.now = p["not_before_unix"] - 1
    result = recover_once(root, ledger, runners[TARGET], clock=clock)
    assert result["status"] == "paused" and result["reason"] == "recovery_cooldown"
    assert ledger.summary().reserved_units == before and provider.calls == 0
    assert audit(root, simulation=True)["integrity_passed"]


def test_single_successful_extra_attempt_commits_once_and_preserves_old_records(recovery):
    root, ledger, p, provider, runners, clock = recovery
    result = recover_once(root, ledger, runners[TARGET], clock=clock)
    assert result["committed_predictions"] == 430 and provider.calls == 1
    assert ledger.summary().reserved_units == p["starting_global_requests"] + 1
    assert result["main_attempts"]["extra_attempts"] == p["starting_main_attempts"]["extra_attempts"] + 1
    validate_amendment(root, ledger.db)
    assert not audit(root, simulation=True)["integrity_passed"]  # Original rule remains unchanged.
    amended = audit_recovery(root, simulation=True)
    assert amended["integrity_passed"] and amended["original_protocol_errors"] == ["episode_attempt_limit"]
    assert amended["recovery_amendment"]["authorized_extra_attempt_present"]
    before_state = runners[TARGET].store.run(TARGET)["state_json"]
    before_checkpoint = ledger.db.execute("SELECT summary_json FROM phase6_checkpoint").fetchone()[0]
    recover_once(root, ledger, runners[TARGET], clock=clock)
    assert provider.calls == 1 and runners[TARGET].store.run(TARGET)["state_json"] == before_state
    assert ledger.db.execute("SELECT summary_json FROM phase6_checkpoint").fetchone()[0] == before_checkpoint
    write_amended_report(root, amended)
    assert "Recorded single-query retry amendment" in (root / "reports/phase6_verification.md").read_text()


def test_a_new_timeout_exhausts_the_exception_without_a_fifth_attempt(recovery):
    root, ledger, p, provider, runners, clock = recovery
    provider.outcomes = [ProviderFailure(ErrorCategory.TIMEOUT)]
    result = recover_once(root, ledger, runners[TARGET], clock=clock)
    assert result["status"] == "stopped" and result["reason"] == "one_shot_recovery_exhausted"
    assert result["committed_predictions"] == 429
    for _ in range(2):
        assert recover_once(root, ledger, runners[TARGET], clock=clock)["status"] == "stopped"
    assert provider.calls == 1 and ledger.summary().reserved_units == p["starting_global_requests"] + 1
    assert audit_recovery(root, simulation=True)["integrity_passed"]


@pytest.mark.parametrize("point", ["after_recovery_reserve", "after_recovery_response_persist", "after_recovery_state_commit"])
def test_recovery_crashes_reuse_the_authorized_attempt_and_never_double_update(recovery, point):
    root, ledger, p, provider, runners, clock = recovery
    def crash(where):
        if where == point:
            raise RuntimeError("synthetic recovery crash")
    with pytest.raises(RuntimeError, match="synthetic recovery crash"):
        recover_once(root, ledger, runners[TARGET], clock=clock, fault=crash)
    result = recover_once(root, ledger, runners[TARGET], clock=clock)
    assert result["committed_predictions"] == 430
    assert provider.calls == 1 and ledger.summary().reserved_units == p["starting_global_requests"] + 1
    assert runners[TARGET].store.state(TARGET).step == 18
    assert audit_recovery(root, simulation=True)["integrity_passed"]


def test_lost_additional_response_is_charged_ambiguous_and_never_retried(recovery):
    root, ledger, p, provider, runners, clock = recovery
    def crash(where):
        if where == "after_recovery_provider_return":
            raise RuntimeError("synthetic lost response")
    with pytest.raises(RuntimeError):
        recover_once(root, ledger, runners[TARGET], clock=clock, fault=crash)
    result = recover_once(root, ledger, runners[TARGET], clock=clock)
    assert result["status"] == "stopped" and provider.calls == 1
    assert ledger.summary().reserved_units == p["starting_global_requests"] + 1
    assert audit_recovery(root, simulation=True)["integrity_passed"]


def test_invalid_completed_answer_is_a_failure_and_gets_no_repair_attempt(recovery):
    root, ledger, p, provider, runners, clock = recovery
    provider.outcomes = [ProviderResponse("invalid numeric answer")]
    recover_once(root, ledger, runners[TARGET], clock=clock)
    result = audit_recovery(root, simulation=True)
    assert result["integrity_passed"] and sum(r["parse_failures"] for r in result["runs"]) == 1
    assert result["committed_predictions"] == 430 and provider.calls == 1


def test_frozen_original_prompt_and_recovery_sources_cannot_change(recovery):
    root, ledger, p, provider, runners, clock = recovery
    ledger.db.execute("UPDATE runner_episodes SET prompt=prompt||' changed' WHERE run_id=? AND step_id=?", (TARGET, STEP))
    with pytest.raises(LedgerError, match="request bytes"):
        recover_once(root, ledger, runners[TARGET], clock=clock)
    assert provider.calls == 0


def test_exception_does_not_authorize_a_fifth_attempt_or_hide_other_violations(recovery):
    root, ledger, p, provider, runners, clock = recovery
    recover_once(root, ledger, runners[TARGET], clock=clock)
    key = ledger.db.execute("SELECT request_key FROM runner_episodes WHERE run_id=? AND step_id=?", (TARGET, STEP)).fetchone()[0]
    extra = BudgetLedger.reserve(ledger, TARGET, key)  # Deliberately bypass instance guard to simulate tampering.
    ledger.db.execute("INSERT INTO episode_attempts VALUES(?,?,?)", (TARGET, STEP, extra.attempt_id))
    with pytest.raises(LedgerError, match="unauthorized extra"):
        audit_recovery(root, simulation=True)


def test_remaining_balanced_prefix_can_resume_with_ordinary_limits(recovery):
    root, ledger, p, provider, runners, clock = recovery
    recover_once(root, ledger, runners[TARGET], clock=clock)
    result = run_batch(root, ledger, runners, prefix=18, clock=clock, sleeper=clock.sleep)
    assert result["committed_predictions"] == 432 and result["balanced_prefix"] == 18
    assert audit_recovery(root, simulation=True)["integrity_passed"]


def test_a_fourth_attempt_for_any_other_episode_still_fails_the_audit(recovery):
    root, ledger, p, provider, runners, clock = recovery
    recover_once(root, ledger, runners[TARGET], clock=clock)
    name = "main-v1-evaluation-000-exact-similarity"
    key = ledger.db.execute("SELECT request_key FROM runner_episodes WHERE run_id=? AND step_id=0", (name,)).fetchone()[0]
    n = ledger.db.execute("SELECT COUNT(*) FROM episode_attempts WHERE run_id=? AND step_id=0", (name,)).fetchone()[0]
    for _ in range(4 - n):
        extra = BudgetLedger.reserve(ledger, name, key)
        ledger.db.execute("INSERT INTO episode_attempts VALUES(?,0,?)", (name, extra.attempt_id))
    result = audit_recovery(root, simulation=True)
    assert not result["integrity_passed"] and "amended_episode_attempt_limit" in result["errors"]


def test_the_new_amendment_sources_are_frozen_before_dispatch(recovery):
    root, ledger, p, provider, runners, clock = recovery
    path = root / SOURCES[0]
    path.write_text(path.read_text() + "\n# altered")
    with pytest.raises(LedgerError, match="Recovery source"):
        recover_once(root, ledger, runners[TARGET], clock=clock)
    assert provider.calls == 0

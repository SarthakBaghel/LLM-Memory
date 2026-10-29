"""Isolated offline main-grid execution, budget, quota and recovery tests."""
from dataclasses import replace
import json
from pathlib import Path
import shutil
import sqlite3
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from phase6_support import (descriptors, install_main_guard, load_frozen_main, main_attempt_counts,
                            main_worker_lock, make_runners, prepare_execution, run_batch, schedule)
from verify_phase6 import audit, write_report
from umem.budget import AttemptStatus, BudgetExceeded, BudgetLedger, ErrorCategory, LedgerError
from umem.config import Stage
from umem.provider import ProviderFailure, ProviderResponse
from umem.storage import RunStore, WriterBusy


class Clock:
    def __init__(self):
        self.now = 1793264400.  # Fixed UTC epoch; calendar calculations use Pacific tzdata.
    def __call__(self):
        return self.now
    def sleep(self, seconds):
        self.now += seconds + .00001


class MeteredMock:
    namespace = "mock:phase6-offline-tests-v1"
    is_mock = True
    def __init__(self, outcomes=()):
        self.calls = 0
        self.outcomes = list(outcomes)
    def generate(self, request, ticket):
        ticket.consume(request, self.namespace)
        self.calls += 1
        outcome = self.outcomes.pop(0) if self.outcomes else ProviderResponse("0", 4, 1, 0, 5, 1, "STOP")
        if isinstance(outcome, ProviderFailure):
            raise outcome
        return outcome


def clone_frozen(root):
    """Synthetic prior gate decision; this fixture is never scientific evidence."""
    frozen = json.loads((ROOT / "reports/protocol_freeze.json").read_text())
    sources = {**frozen["policy_provenance"]["source_sha256"], **frozen["execution_provenance"],
               "scripts/analyze_phase5.py": frozen["analysis_source_sha256"]}
    paths = set(sources) | {"configs/benchmark.json", "runs/phase5-execution.json", "reports/phase5_verification.json",
                            "scripts/phase6_support.py", "scripts/run_phase6.py", "scripts/verify_phase6.py"}
    for seal in frozen["evaluation_seals"]:
        paths.update((seal["public_path"], seal["evaluator_path"], f"manifests/evaluation/{seal['stream_id']}.seal.json"))
    for relative in paths:
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    frozen["selected_model"] = frozen["config"]["decoding"]["model_id"] = "gemini-mock"
    q = frozen["configured_controls"]
    q.update(source="mock", free_tier_confirmed=False, verified_model_id="gemini-mock", verified_at_utc=None)
    (root / "reports/protocol_freeze.json").write_text(json.dumps(frozen))
    return load_frozen_main(root, simulation=True)


def baseline(ledger, count, *, dispatched_at=None):
    ledger.register_run("synthetic-prior-pilot", Stage.PILOT, "a" * 64, "gemini-mock")
    store = RunStore(ledger)
    for i in range(count):
        a = ledger.reserve("synthetic-prior-pilot", f"{i:064x}")
        if dispatched_at is None:
            ledger.transition(a.attempt_id, AttemptStatus.CANCELLED, error=ErrorCategory.CANCELLED)
        else:
            store.dispatch(a, "mock:prior-stage", a.request_sha256, dispatched_at, 1)
            ledger.transition(a.attempt_id, AttemptStatus.FAILED, error=ErrorCategory.TRANSIENT)


def setup(root, *, outcomes=(), prior=0, prior_dispatch=None):
    frozen, config, runtime, quotas, streams = clone_frozen(root)
    ledger = BudgetLedger(root / "runs/experiment-ledger.sqlite3", config.budget)
    if prior:
        baseline(ledger, prior, dispatched_at=prior_dispatch)
    provider = MeteredMock(outcomes)
    execution = prepare_execution(root, ledger, frozen, provider_namespace=provider.namespace)
    runners = make_runners(ledger, frozen, execution, config, runtime, quotas, streams, provider)
    install_main_guard(ledger, execution)
    return ledger, provider, execution, runners


@pytest.fixture
def project(tmp_path):
    data = setup(tmp_path)
    yield tmp_path, *data
    data[0].close()


def test_schedule_covers_all_24_independent_runs_at_every_rotating_prefix():
    slots = schedule()
    assert len(slots) == len(set(slots)) == 2400
    ids = {d["run_id"] for d in descriptors()}
    assert len(ids) == 24
    for step in range(100):
        block = slots[24 * step:24 * (step + 1)]
        assert {r[1] for r in block} == ids and {r[2] for r in block} == {step}
    assert slots[:24] != tuple((n, r, 0) for n, (_, r, _) in enumerate(slots[24:48]))


@pytest.mark.parametrize("target", ["umem/policies/core.py", "scripts/analyze_phase5.py", "manifests/evaluation/evaluation-000.json"])
def test_modified_frozen_sources_or_evaluation_data_refuse_preflight(tmp_path, target):
    clone_frozen(tmp_path)
    path = tmp_path / target
    path.write_text(path.read_text() + "\nmodified")
    with pytest.raises((LedgerError, ValueError, json.JSONDecodeError)):
        load_frozen_main(tmp_path, simulation=True)


def test_prepare_earmarks_capacity_without_requests_and_cannot_silently_change(project):
    root, ledger, provider, execution, runners = project
    frozen = json.loads((root / "reports/protocol_freeze.json").read_text())
    assert ledger.summary().reserved_units == provider.calls == 0
    assert len(runners) == 24 and all(r.store.state(name).step == 0 for name, r in runners.items())
    assert prepare_execution(root, ledger, frozen, provider_namespace=provider.namespace) == execution
    (root / "scripts/run_phase6.py").write_text("changed")
    with pytest.raises(LedgerError, match="execution changed"):
        prepare_execution(root, ledger, frozen, provider_namespace=provider.namespace)


def test_resuming_at_the_same_prefix_uses_no_new_calls_or_policy_updates(project):
    root, ledger, provider, execution, runners = project
    clock = Clock()
    one = run_batch(root, ledger, runners, prefix=2, clock=clock, sleeper=clock.sleep)
    before = ledger.summary().reserved_units
    states = {name: r.store.run(name)["state_json"] for name, r in runners.items()}
    two = run_batch(root, ledger, runners, prefix=2, clock=clock, sleeper=clock.sleep)
    assert one["committed_predictions"] == two["committed_predictions"] == 48
    assert ledger.summary().reserved_units == before
    assert states == {name: r.store.run(name)["state_json"] for name, r in runners.items()}
    checked = audit(root, simulation=True)
    assert checked["integrity_passed"] and checked["status"] == "incomplete"
    assert not any("mae" in k or "true_success" in k for r in checked["runs"] for k in r)


def test_daily_gate_includes_prior_stage_usage_and_resumes_after_pacific_reset(tmp_path):
    clock = Clock()
    ledger, provider, execution, runners = setup(tmp_path, prior=450, prior_dispatch=clock())
    try:
        paused = run_batch(tmp_path, ledger, runners, prefix=1, clock=clock, sleeper=clock.sleep)
        assert paused["status"] == "paused" and paused["reason"] == "daily_quota"
        assert paused["committed_predictions"] == provider.calls == 0
        assert ledger.summary().reserved_units == 450
        again = run_batch(tmp_path, ledger, runners, prefix=1, clock=clock, sleeper=clock.sleep)
        assert again["wake_at_unix"] == paused["wake_at_unix"] and provider.calls == 0
        clock.now = paused["wake_at_unix"] + 1
        result = run_batch(tmp_path, ledger, runners, prefix=1, clock=clock, sleeper=clock.sleep)
        assert result["committed_predictions"] == 24 and 0 < provider.calls <= 24
        assert audit(tmp_path, simulation=True)["integrity_passed"]
    finally:
        ledger.close()


def test_physical_batch_cap_counts_retries_without_overshoot_or_false_permanent_stop(tmp_path):
    ledger, provider, execution, runners = setup(tmp_path, outcomes=[ProviderFailure(ErrorCategory.TRANSIENT)])
    clock = Clock()
    try:
        one = run_batch(tmp_path, ledger, runners, prefix=1, max_new_attempts=1, clock=clock, sleeper=clock.sleep)
        assert one["status"] == "batch_complete" and one["reason"] == "invocation_request_cap"
        assert provider.calls == ledger.summary().reserved_units == 1 and one["committed_predictions"] == 0
        assert all(r.store.state(name).step == 0 for name, r in runners.items())
        two = run_batch(tmp_path, ledger, runners, prefix=1, clock=clock, sleeper=clock.sleep)
        assert two["committed_predictions"] == 24 and two["main_attempts"]["extra_attempts"] == 1
        assert audit(tmp_path, simulation=True)["integrity_passed"]
    finally:
        ledger.close()


@pytest.mark.parametrize("point,expected_extras", [("after_response_persist", 0), ("after_provider_return", 1), ("after_state_commit", 0)])
def test_crash_recovery_preserves_responses_charges_ambiguity_and_updates_once(project, point, expected_extras):
    root, ledger, provider, execution, runners = project
    runner = runners[schedule()[0][1]]
    def crash(where):
        if where == point:
            raise RuntimeError("simulated crash")
    runner.fault = crash
    clock = Clock()
    with pytest.raises(RuntimeError, match="simulated crash"):
        run_batch(root, ledger, runners, prefix=1, clock=clock, sleeper=clock.sleep)
    runner.fault = lambda _: None
    result = run_batch(root, ledger, runners, prefix=1, clock=clock, sleeper=clock.sleep)
    assert result["committed_predictions"] == 24
    assert result["main_attempts"]["extra_attempts"] == expected_extras
    assert runner.store.state(runner.run_id).step == 1
    assert audit(root, simulation=True)["integrity_passed"]


def test_invalid_completed_numeric_output_is_retained_without_repair_requests(tmp_path):
    ledger, provider, execution, runners = setup(tmp_path, outcomes=[ProviderResponse("not numeric")] * 30)
    clock = Clock()
    try:
        run_batch(tmp_path, ledger, runners, prefix=1, clock=clock, sleeper=clock.sleep)
        result = audit(tmp_path, simulation=True)
        assert result["integrity_passed"] and sum(r["parse_failures"] for r in result["runs"]) == 24
        assert result["main_attempts"]["extra_attempts"] == 0
        assert provider.calls < 24
    finally:
        ledger.close()


def test_one_worker_lock_prevents_overlapping_daily_invocations(project):
    root, ledger, provider, execution, runners = project
    with main_worker_lock(root / "runs"):
        with pytest.raises(WriterBusy):
            with main_worker_lock(root / "runs"):
                pytest.fail("overlapping worker entered")
    assert provider.calls == 0


def test_provider_daily_quota_pauses_without_probing_other_runs(tmp_path):
    ledger, provider, execution, runners = setup(tmp_path, outcomes=[ProviderFailure(ErrorCategory.DAILY_QUOTA)])
    clock = Clock()
    try:
        result = run_batch(tmp_path, ledger, runners, prefix=1, clock=clock, sleeper=clock.sleep)
        assert result["status"] == "paused" and provider.calls == 1
        assert result["committed_predictions"] == 0
        clock.now = result["wake_at_unix"] + 1
        result = run_batch(tmp_path, ledger, runners, prefix=1, clock=clock, sleeper=clock.sleep)
        assert result["committed_predictions"] == 24 and result["main_attempts"]["extra_attempts"] == 1
        assert audit(tmp_path, simulation=True)["integrity_passed"]
    finally:
        ledger.close()


def test_main_guard_rejects_run_id_bypass(project):
    root, ledger, provider, execution, runners = project
    ledger.register_run("outside-main-grid", Stage.MAIN, "b" * 64, "gemini-mock")
    with pytest.raises(LedgerError, match="outside the frozen grid"):
        ledger.reserve("outside-main-grid", "c" * 64)
    assert ledger.summary().reserved_units == 0


def test_full_main_earmark_requires_headroom_before_registering_runs(tmp_path):
    frozen, config, runtime, quotas, streams = clone_frozen(tmp_path)
    with BudgetLedger(tmp_path / "runs/experiment-ledger.sqlite3", replace(config.budget, global_limit=2499)) as ledger:
        with pytest.raises(BudgetExceeded, match="headroom"):
            prepare_execution(tmp_path, ledger, frozen, provider_namespace=MeteredMock.namespace)
        assert ledger.summary().reserved_units == 0
        assert ledger.db.execute("SELECT COUNT(*) FROM experiment_runs WHERE stage='main'").fetchone()[0] == 0


def test_main_allocations_persist_across_run_ids_and_restarts(project):
    root, ledger, provider, execution, runners = project
    store = RunStore(ledger)
    # Populate synthetic prepared episodes to exercise allocation boundaries;
    # this unit fixture is not passed off as a valid task replay.
    for ordinal, name, step in schedule():
        key = f"{ordinal:064x}"
        store.prepare(name, step, "[]", "allocation fixture", key, store.state(name))
        store.reserve(name, step, key)
    for ordinal, name, step in schedule()[:50]:
        for _ in range(2):
            store.reserve(name, step, f"{ordinal:064x}")
    assert main_attempt_counts(ledger.db) == {"first_attempts": 2400, "extra_attempts": 100,
                                              "physical_attempts": 2500, "unlinked_attempts": 0}
    name, step = schedule()[51][1:]
    with pytest.raises(BudgetExceeded):
        store.reserve(name, step, f"{51:064x}")
    with BudgetLedger(ledger.path, ledger.limits) as reopened:
        install_main_guard(reopened, execution)
        with pytest.raises(BudgetExceeded):
            RunStore(reopened).reserve(name, step, f"{51:064x}")
        assert reopened.summary().reserved_units == 2500


@pytest.fixture(scope="module")
def completed_study(tmp_path_factory):
    root = tmp_path_factory.mktemp("phase6-complete-offline")
    ledger, provider, execution, runners = setup(root, prior=341, outcomes=[ProviderFailure(ErrorCategory.TRANSIENT)])
    clock = Clock()
    pauses = 0
    try:
        while True:
            result = run_batch(root, ledger, runners, clock=clock, sleeper=clock.sleep)
            if result["status"] == "completed":
                break
            assert result["status"] == "paused" and result["reason"] == "daily_quota"
            pauses += 1
            assert pauses <= 6
            clock.now = result["wake_at_unix"] + 1
        assert result["committed_predictions"] == 2400 and provider.calls > 450 and pauses >= 1
        assert result["main_attempts"]["extra_attempts"] == 1
    finally:
        ledger.close()
    return root


def test_complete_2400_step_mock_grid_replays_all_24_runs_and_both_feedback_conditions(completed_study):
    result = audit(completed_study, simulation=True)
    assert result["status"] == "completed" and result["integrity_passed"]
    assert result["committed_predictions"] == 2400 and result["missing_predictions"] == 0
    assert all(r["committed"] == r["replayed"] == 100 for r in result["runs"])
    assert all(r["feedback_disagreements"] == (0 if r["feedback"] == "exact" else 20) for r in result["runs"])
    assert result["cumulative_requests"] == 341 + result["main_attempts"]["physical_attempts"] <= 2841
    assert result["unresolved_main_attempts"] == 0
    assert all(n <= 450 for n in result["recorded_project_model_dispatches_by_pacific_day"].values())
    write_report(completed_study, result)
    assert "Phase 7" in (completed_study / "reports/phase6_verification.md").read_text()


def test_auditor_detects_saved_result_or_schedule_tampering(completed_study):
    path = completed_study / "runs/experiment-ledger.sqlite3"
    with sqlite3.connect(path) as db:
        row = db.execute("SELECT run_id,step_id,result_json FROM runner_episodes WHERE committed=1 LIMIT 1").fetchone()
        changed = json.loads(row[2]); changed["true_success"] = not changed["true_success"]
        db.execute("UPDATE runner_episodes SET result_json=? WHERE run_id=? AND step_id=?", (json.dumps(changed), row[0], row[1]))
    try:
        assert not audit(completed_study, simulation=True)["integrity_passed"]
    finally:
        with sqlite3.connect(path) as db:
            db.execute("UPDATE runner_episodes SET result_json=? WHERE run_id=? AND step_id=?", (row[2], row[0], row[1]))


def test_crash_after_final_commit_can_finish_without_new_requests(completed_study):
    frozen, config, runtime, quotas, streams = load_frozen_main(completed_study, simulation=True)
    provider = MeteredMock()
    execution = json.loads((completed_study / "runs/phase6-execution.json").read_text())
    with BudgetLedger(completed_study / "runs/experiment-ledger.sqlite3", config.budget) as ledger:
        ledger.db.execute("UPDATE runner_runs SET status='running' WHERE run_id=?", (schedule()[-1][1],))
        runners = make_runners(ledger, frozen, execution, config, runtime, quotas, streams, provider)
        install_main_guard(ledger, execution)
        before = ledger.summary().reserved_units
        result = run_batch(completed_study, ledger, runners)
        assert result["status"] == "completed" and provider.calls == 0
        assert before == ledger.summary().reserved_units
    assert audit(completed_study, simulation=True)["status"] == "completed"

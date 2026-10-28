from dataclasses import asdict, replace
import json
from pathlib import Path
import subprocess
import sys

import pytest

from umem.config import load_config
from umem.contracts import (Eligibility, EventKind, Memory, MemoryBank, ObservedFeedback,
                            PolicyState, Query, Role, Selection)
from umem.evaluation_contracts import QueryTruth
from umem.policies import POLICIES, PolicyKind, make_policy
from umem.policies.core import exposures
from umem.policies.posterior import posterior_mean, probability_below
from umem.policies.state_io import (selection_from_json, selection_to_json,
                                    state_from_json, state_to_json)
from umem.policy_smoke import fixture, fixture_bank, replay
from umem.prompts import render_prompt
from umem.retrieval import nearest_selection

ROOT = Path(__file__).resolve().parents[1]
CONFIG = load_config(ROOT / "configs/phase0.json")


def policy(kind=PolicyKind.REVERSIBLE, *, size=7, seed=606, **kwargs):
    settings = replace(CONFIG.policy, **{"candidate_pool_size": size, "reconsider_nearest": min(12, size), **kwargs})
    return make_policy(kind, settings, 6, seed)


def run(kind=PolicyKind.REVERSIBLE, outcomes=(), *, checkpoint=False, opposite_after=None, **kwargs):
    p = policy(kind, utility_weight=0, **kwargs)
    return replay(p, fixture_bank(), *fixture("unit-fixture", outcomes, opposite_after=opposite_after), checkpoint=checkpoint)


@pytest.mark.parametrize("kind", list(POLICIES))
def test_cold_start_is_pure_and_has_neutral_utility(kind):
    bank = fixture_bank()
    p = policy(kind)
    state = p.initialize(bank, "s")
    before = state_to_json(state)
    query = Query("s", 0, (1.0, 0.0))
    selected = p.select(query, bank, state)
    assert state_to_json(state) == before
    assert p.select(query, bank, state) == selected
    expected = () if kind is PolicyKind.NO_MEMORY else nearest_selection(query, bank, 6).entries
    assert selected.entries == expected
    assert all(e.successes == e.failures == 0 for e in state.evidence)
    if selected.entries:
        assert all(e.ranking_score == e.similarity for e in selected.entries)


def test_beta_probabilities_have_independently_known_values():
    assert posterior_mean(0, 0) == 0.5
    assert probability_below(0, 0, 0.5) == 0.5
    assert probability_below(0, 4, 0.5) == 31/32
    assert 1-probability_below(2, 0, 0.5) == 7/8
    for t in (0.1, 0.3, 0.8):
        assert probability_below(0, 4, t) == pytest.approx(1-(1-t)**5)
        assert probability_below(2, 0, t) == pytest.approx(t**3)
        assert probability_below(1, 1, t) == pytest.approx(3*t*t-2*t**3)
    assert probability_below(100, 0, 0) == 0
    assert probability_below(0, 100, 1) == 1


def test_a_single_failure_is_insufficient_to_suppress():
    state, events, report = run(outcomes=[False])
    assert all(e.eligibility is Eligibility.ACTIVE for e in state.evidence)
    assert not events
    assert sum(exposures(e) for e in state.evidence) == 6


def test_recovery_preserves_old_evidence_and_starts_a_fresh_epoch():
    state, events, report = run(outcomes=[False]*4+[True]*6, checkpoint=True)
    suppress = [e for e in events if e.kind is EventKind.SUPPRESSED]
    restore = [e for e in events if e.kind is EventKind.RESTORED]
    assert len(suppress) == len(restore) == 1
    assert suppress[0].step_id == 3 and restore[0].step_id == 9
    assert [row["step_id"] for row in report["trace"] if row["probation_ids"]] == [4, 9]
    archived, = state.archived_epochs
    assert (archived.successes, archived.failures, archived.probation_successes, archived.probation_failures) == (2, 4, 2, 0)
    current = next(e for e in state.evidence if e.memory_id == archived.memory_id)
    assert current.epoch == 1 and current.successes == current.failures == 0
    assert current.eligibility is Eligibility.ACTIVE
    assert sum(exposures(e) for e in (*state.evidence, *state.archived_epochs)) == 60
    assert restore[0].before == archived and restore[0].after == current


def test_persistent_bad_feedback_cannot_restore_and_restored_entries_can_fail_again():
    state, events, _ = run(outcomes=[False]*20)
    assert any(e.eligibility is Eligibility.SUPPRESSED for e in state.evidence)
    assert not any(e.kind is EventKind.RESTORED for e in events)
    state, events, _ = run(outcomes=[False]*4+[True]*6+[False]*4)
    suppressions = [e for e in events if e.kind is EventKind.SUPPRESSED]
    assert [e.after.epoch for e in suppressions] == [0, 1]
    assert len(state.archived_epochs) == 1


def test_absent_relevant_opportunities_are_not_counted_as_failures():
    state, events, report = run(outcomes=[False]*4+[True]*6, opposite_after=4, reconsider_nearest=1)
    item = next(e for e in state.evidence if e.memory_id == "m-00")
    assert item.eligibility is Eligibility.SUPPRESSED
    assert item.relevant_opportunities == item.probation_successes == item.probation_failures == 0
    assert sum(e.kind is EventKind.NO_ELIGIBLE_RECONSIDERATION for e in events) == 2
    assert not any(row["probation_ids"] for row in report["trace"])


@pytest.mark.parametrize("kind", [PolicyKind.HISTORY_DELETE, PolicyKind.REVERSIBLE])
def test_deletion_and_suppression_never_break_six_entry_floor(kind):
    bank = MemoryBank(fixture_bank().entries[:6])
    p = policy(kind, size=6, utility_weight=0)
    state, events, report = replay(p, bank, *fixture("floor", [False]*8))
    assert len(state.evidence) == 6
    assert all(e.eligibility is Eligibility.ACTIVE for e in state.evidence)
    assert any(e.kind is EventKind.FLOOR_GUARD for e in events)
    assert all(len(row["selected_ids"]) == row["active_count"] == 6 for row in report["trace"])


def test_history_deletion_is_permanent_and_strict_threshold_retains_ties():
    state, events, report = run(PolicyKind.HISTORY_DELETE, [False]*4+[True]*16)
    deleted = {e.memory_id for e in state.evidence if e.eligibility is Eligibility.DELETED}
    assert len(deleted) == 1
    assert not any(e.kind is EventKind.RESTORED for e in events)
    assert all(not deleted.intersection(row["selected_ids"]) for row in report["trace"][3:])
    state, events, _ = run(PolicyKind.HISTORY_DELETE, [False, True, False, True], history_min_exposures=4)
    assert all(e.eligibility is Eligibility.ACTIVE for e in state.evidence)


def test_utility_demotes_failed_examples_while_similarity_ignores_outcome():
    bank = MemoryBank(tuple(Memory(f"m-{i:02}", (1.0, 0.0), 0.0) for i in range(24)))
    sets = {}
    for kind in (PolicyKind.SIMILARITY, PolicyKind.UTILITY):
        p = policy(kind, size=24)
        state = p.initialize(bank, "s")
        first = p.select(Query("s", 0, (1.0, 0.0)), bank, state)
        state = p.observe(first, ObservedFeedback(False), state).state
        second = p.select(Query("s", 1, (1.0, 0.0)), bank, state)
        sets[kind] = ({e.memory_id for e in first.entries}, {e.memory_id for e in second.entries})
    assert sets[PolicyKind.SIMILARITY][0] == sets[PolicyKind.SIMILARITY][1]
    assert sets[PolicyKind.UTILITY][0].isdisjoint(sets[PolicyKind.UTILITY][1])


def test_ucb_explores_after_repeated_success_where_plain_utility_sticks():
    bank = MemoryBank(tuple(Memory(f"m-{i:02}", (1.0, 0.0), 0.0) for i in range(24)))
    histories = {}
    for kind in (PolicyKind.UTILITY, PolicyKind.UTILITY_UCB):
        p = policy(kind, size=24)
        state, _, report = replay(p, bank, *fixture("explore", [True]*10))
        histories[kind] = {tuple(row["selected_ids"]) for row in report["trace"]}
    assert len(histories[PolicyKind.UTILITY]) == 1
    assert len(histories[PolicyKind.UTILITY_UCB]) > 1


def test_probation_schedule_is_fair_seeded_and_consumes_only_one_normal_slot():
    bank = MemoryBank(tuple(Memory(f"m-{i:02}", (1.0, 0.0), 0.0) for i in range(24)))
    reports = []
    for seed in (606, 606, 607):
        p = policy(size=24, seed=seed, utility_weight=0)
        state, _, report = replay(p, bank, *fixture("fairness", [False]*4+[True]*26), checkpoint=True)
        reports.append(report)
        probation_rows = [row for row in report["trace"] if row["probation_ids"]]
        assert [row["step_id"] for row in probation_rows] == [4, 9, 14, 19, 24, 29]
        assert len({row["probation_ids"][0] for row in probation_rows}) == 6
        assert all(len(row["selected_ids"]) == 6 and len(row["probation_ids"]) == 1 for row in probation_rows)
    assert reports[0] == reports[1]
    assert [r["probation_ids"] for r in reports[0]["trace"]] != [r["probation_ids"] for r in reports[2]["trace"]]


@pytest.mark.parametrize("kind", list(POLICIES))
def test_serialized_restarts_produce_identical_selections_events_and_state(kind):
    outcomes = [False]*4+[True]*8+[False]*5
    without = run(kind, outcomes)
    with_checkpoint = run(kind, outcomes, checkpoint=True)
    assert without == with_checkpoint


def test_stale_changed_or_wrong_policy_feedback_is_rejected_without_mutation():
    p = policy()
    bank = fixture_bank()
    state = p.initialize(bank, "s")
    query = Query("s", 0, (1.0, 0.0))
    selection = p.select(query, bank, state)
    next_state = p.observe(selection, ObservedFeedback(False), state).state
    saved = state_to_json(next_state)
    with pytest.raises(ValueError, match="stale"):
        p.observe(selection, ObservedFeedback(True), next_state)
    modified = replace(selection, entries=(replace(selection.entries[0], ranking_score=99), *selection.entries[1:]))
    with pytest.raises(ValueError, match="changed"):
        p.observe(modified, ObservedFeedback(True), state)
    with pytest.raises(ValueError):
        p.observe(selection, QueryTruth("s", 0, 1.0, False), state)
    assert state_to_json(next_state) == saved
    with pytest.raises(ValueError):
        policy(PolicyKind.SIMILARITY).select(query, bank, state)
    with pytest.raises(ValueError):
        policy(seed=607).select(query, bank, state)


def test_future_queries_changed_banks_and_invalid_evidence_are_rejected():
    p = policy()
    bank = fixture_bank()
    state = p.initialize(bank, "s")
    with pytest.raises(ValueError, match="out of order"):
        p.select(Query("s", 1, (1.0, 0.0)), bank, state)
    changed = MemoryBank((replace(bank.entries[0], stored_output=9), *bank.entries[1:]))
    with pytest.raises(ValueError, match="bank changed"):
        p.select(Query("s", 0, (1.0, 0.0)), changed, state)
    invalid = replace(state, step=1)
    with pytest.raises(ValueError, match="totals"):
        p.select(Query("s", 1, (1.0, 0.0)), bank, invalid)
    with pytest.raises(ValueError, match="does not belong"):
        p.select(Query("s", 0, (1.0, 0.0)), bank, PolicyState())


def test_prompt_canonicalization_keeps_policy_context_for_observation():
    p = policy()
    bank = fixture_bank()
    state = p.initialize(bank, "s")
    q = Query("s", 0, (1.0, 0.0))
    selection = p.select(q, bank, state)
    rendered = render_prompt(q, bank, selection, input_decimals=3)
    assert rendered.selection == selection
    assert p.observe(rendered.selection, ObservedFeedback(True), state).state.step == 1


def test_checkpoint_schema_rejects_extra_truth_fields_and_duplicate_keys():
    state = policy().initialize(fixture_bank(), "s")
    data = json.loads(state_to_json(state))
    data["record"]["true_target"] = 123
    with pytest.raises(ValueError, match="unknown"):
        state_from_json(json.dumps(data))
    with pytest.raises(ValueError, match="Duplicate"):
        state_from_json('{"schema_version":1,"schema_version":1,"record":{}}')


def test_policy_imports_have_no_evaluator_or_provider_dependency():
    code = 'import sys; import umem.policies; assert "umem.evaluator" not in sys.modules; assert "umem.evaluation_contracts" not in sys.modules; assert "google.genai" not in sys.modules'
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_no_reconsideration_ablation_has_no_restore_or_extra_calls():
    baseline = policy(utility_weight=0)
    ablation = make_policy(PolicyKind.REVERSIBLE, baseline.config, 6, 606, reconsideration_enabled=False)
    queries, truth, responses = fixture("ablation", [False]*4+[True]*16)
    normal_state, normal_events, normal_report = replay(baseline, fixture_bank(), queries, truth, responses)
    ablated_state, events, report = replay(ablation, fixture_bank(), queries, truth, responses)
    assert any(e.kind is EventKind.RESTORED for e in normal_events)
    assert not any(e.kind in {EventKind.RECONSIDERED, EventKind.RESTORED} for e in events)
    assert any(e.eligibility is Eligibility.SUPPRESSED for e in ablated_state.evidence)
    assert report["mock_responses"] == normal_report["mock_responses"] == 20
    assert baseline.signature != ablation.signature


def test_candidate_pool_filters_eligibility_before_taking_nearest_available_entries():
    bank = MemoryBank(tuple(Memory(f"m-{i:02}", (1.0, 0.0), 0.0) for i in range(24)))
    settings = replace(CONFIG.policy, candidate_pool_size=6, reconsider_nearest=6, utility_weight=0)
    p = make_policy(PolicyKind.REVERSIBLE, settings, 6, 606)
    state = p.initialize(bank, "candidate-floor")
    for i in range(4):
        selected = p.select(Query("candidate-floor", i, (1.0, 0.0)), bank, state)
        state = p.observe(selected, ObservedFeedback(False), state).state
    selected = p.select(Query("candidate-floor", 4, (1.0, 0.0)), bank, state)
    assert len(selected.entries) == 6
    assert sum(e.role is Role.PROBATION for e in selected.entries) == 1
    active_ids = {e.memory_id for e in state.evidence if e.eligibility is Eligibility.ACTIVE}
    assert all(e.memory_id in active_ids for e in selected.entries if e.role is Role.NORMAL)


def test_observation_credits_only_exposed_ids_and_counts_opportunities_after_outcome():
    p = policy(size=24, utility_weight=0)
    bank = MemoryBank(tuple(Memory(f"m-{i:02}", (1.0, 0.0), 0.0) for i in range(24)))
    state = p.initialize(bank, "credit")
    first = p.select(Query("credit", 0, (1.0, 0.0)), bank, state)
    update = p.observe(first, ObservedFeedback(False), state)
    selected_ids = {e.memory_id for e in first.entries}
    assert all(e.failures == int(e.memory_id in selected_ids) for e in update.state.evidence)
    assert all(e.failures == 0 for e in state.evidence)
    for i in range(1, 4):
        state = update.state
        update = p.observe(p.select(Query("credit", i, (1.0, 0.0)), bank, state), ObservedFeedback(False), state)
    state = update.state
    pending = p.select(Query("credit", 4, (1.0, 0.0)), bank, state)
    assert all(e.relevant_opportunities == 0 for e in state.evidence)
    next_state = p.observe(pending, ObservedFeedback(True), state).state
    assert sum(e.relevant_opportunities for e in next_state.evidence) == 6


def test_bank_order_does_not_change_bound_state_or_selection():
    p = policy()
    bank = fixture_bank()
    reversed_bank = MemoryBank(tuple(reversed(bank.entries)))
    state = p.initialize(bank, "s")
    assert p.initialize(reversed_bank, "s") == state
    query = Query("s", 0, (1.0, 0.0))
    assert p.select(query, bank, state) == p.select(query, reversed_bank, state)

"""Selection behavior, numerical failure paths, and prompt isolation."""
from dataclasses import FrozenInstanceError, asdict
import inspect
from pathlib import Path

import numpy as np
import pytest

from umem.consistency import selector as module
from umem.consistency.selector import ConsistencySelector, fit_public_bank, selection_geometry
from umem.contracts import Memory, MemoryBank, ObservedFeedback, Query
from umem.evaluation_contracts import HiddenMapping, MemoryTruth, QueryTruth
from umem.prompts import render_prompt
from umem.retrieval import nearest_selection


def fixture_bank(corrupted=5):
    rng = np.random.default_rng(2027)
    x = np.round(rng.normal(size=(24, 6)), 3)
    weights = np.asarray([0.25, -0.75, 1.25, 0.5, -1.0, 0.125])
    y = x @ weights
    return MemoryBank(tuple(Memory(f"m-{i:03d}", tuple(float(v) for v in row),
                                   float(value + (3 if i < corrupted else 0)))
                            for i, (row, value) in enumerate(zip(x, y, strict=True))))


def query_for(bank, index=0):
    return Query("fixture-stream", index, bank.entries[index % 24].features)


def assert_baseline_fallback(bank, reason):
    selector = ConsistencySelector(bank)
    query = query_for(bank)
    assert selector.audit.fallback and selector.audit.reason == reason
    assert len(selector.audit.eligible_ids) == 24
    assert selector.select(query) == nearest_selection(query, bank, 6)
    assert selector.render(query) == render_prompt(query, bank, nearest_selection(query, bank, 6), input_decimals=3)


@pytest.mark.parametrize("corrupted", [0, 1, 3, 5])
def test_detection_is_not_forced_to_a_known_corruption_count(corrupted):
    bank = fixture_bank(corrupted)
    result = fit_public_bank(bank)
    assert result.reason == "consensus_eligible"
    assert result.eligible_ids == tuple(f"m-{i:03d}" for i in range(corrupted, 24))


def test_bank_order_is_irrelevant_and_repeated_runs_are_deterministic():
    bank = fixture_bank()
    before = asdict(bank)
    reversed_bank = MemoryBank(bank.entries[::-1])
    first = ConsistencySelector(bank)
    second = ConsistencySelector(reversed_bank)
    assert first.audit == second.audit == fit_public_bank(bank)
    assert first.select(query_for(bank)) == second.select(query_for(bank))
    assert asdict(bank) == before
    with pytest.raises(FrozenInstanceError):
        first.audit = second.audit


def test_fit_runs_once_per_selector_and_does_not_use_global_rng(monkeypatch):
    bank = fixture_bank()
    calls = []
    actual = module.fit_public_bank
    def counted(public_bank):
        calls.append(public_bank)
        return actual(public_bank)
    state = np.random.get_state()
    monkeypatch.setattr(module, "fit_public_bank", counted)
    selector = ConsistencySelector(bank)
    for step in range(100):
        selector.select(query_for(bank, step))
        selector.render(query_for(bank, step))
    after = np.random.get_state()
    assert len(calls) == 1
    assert state[0] == after[0] and np.array_equal(state[1], after[1]) and state[2:] == after[2:]


def test_all_128_draws_are_kept_and_equal_scores_keep_first_draw(monkeypatch):
    x = np.tile(np.eye(6), (4, 1))
    bank = MemoryBank(tuple(Memory(f"m-{i:03d}", tuple(float(v) for v in row), 0.0)
                            for i, row in enumerate(x)))
    calls, seeds = [], []
    class FixedDraws:
        def choice(self, count, *, size, replace):
            calls.append((count, size, replace))
            return np.arange(6)
    def fixed_rng(seed):
        seeds.append(seed)
        return FixedDraws()
    monkeypatch.setattr(module.np.random, "default_rng", fixed_rng)
    result = fit_public_bank(bank)
    assert seeds == [1729]
    assert calls == [(24, 6, False)] * 128
    assert result.chosen_draw == 0 and result.usable_draws == 128


def test_singular_bank_falls_back_without_changing_count_or_values():
    bank = MemoryBank(tuple(Memory(f"m-{i:03d}", (float(i + 1),) * 6, float(i + 2)) for i in range(24)))
    before = asdict(bank)
    assert_baseline_fallback(bank, "no_usable_subset")
    assert asdict(bank) == before


def test_condition_cutoff_is_inclusive(monkeypatch):
    bank = fixture_bank()
    monkeypatch.setattr(module.np.linalg, "cond", lambda _: 1e8)
    assert not fit_public_bank(bank).fallback
    monkeypatch.setattr(module.np.linalg, "cond", lambda _: np.nextafter(1e8, np.inf))
    assert_baseline_fallback(bank, "no_usable_subset")


@pytest.mark.parametrize("failure", ["solve_error", "nonfinite_weights", "nonfinite_score"])
def test_bad_subset_computations_do_not_escape_or_enter_prompts(monkeypatch, failure):
    bank = fixture_bank()
    def broken(*_):
        if failure == "solve_error":
            raise np.linalg.LinAlgError("injected singular subset")
        return np.full(6, np.nan if failure == "nonfinite_weights" else np.finfo(float).max)
    monkeypatch.setattr(module.np.linalg, "solve", broken)
    assert_baseline_fallback(bank, "no_usable_subset")


def test_insufficient_consensus_uses_all_original_entries(monkeypatch):
    bank = fixture_bank()
    monkeypatch.setattr(module.np.linalg, "solve", lambda *_: np.zeros(6))
    assert_baseline_fallback(bank, "insufficient_consensus")


def test_rank_deficient_consensus_falls_back(monkeypatch):
    bank = fixture_bank()
    monkeypatch.setattr(module.np.linalg, "matrix_rank", lambda _: 5)
    assert_baseline_fallback(bank, "rank_deficient_consensus")


@pytest.mark.parametrize("failure,reason", [("error", "refit_failed"), ("nonfinite", "nonfinite_refit")])
def test_bad_refit_falls_back(monkeypatch, failure, reason):
    bank = fixture_bank()
    def broken(*_, **__):
        if failure == "error":
            raise np.linalg.LinAlgError("injected refit failure")
        return np.full(6, np.nan), None, None, None
    monkeypatch.setattr(module.np.linalg, "lstsq", broken)
    assert_baseline_fallback(bank, reason)


def test_residual_cutoff_is_inclusive_and_refit_cannot_expand_mask(monkeypatch):
    original = fixture_bank(0)
    values = [0.0] * 22 + [1e-7, float(np.nextafter(1e-7, np.inf))]
    bank = MemoryBank(tuple(Memory(m.memory_id, m.features, value)
                            for m, value in zip(original.entries, values, strict=True)))
    monkeypatch.setattr(module.np.linalg, "solve", lambda *_: np.zeros(6))
    # A deliberately different finite refit must not replace the original mask.
    monkeypatch.setattr(module.np.linalg, "lstsq", lambda *_, **__: (np.ones(6), None, None, None))
    result = fit_public_bank(bank)
    assert not result.fallback and "m-022" in result.eligible_ids and "m-023" not in result.eligible_ids
    assert len(result.eligible_ids) == 23


def test_selection_uses_cosine_and_id_order_without_diversity_optimization():
    x = np.tile(np.eye(6), (4, 1))
    bank = MemoryBank(tuple(Memory(f"m-{i:03d}", tuple(float(v) for v in row), 0.0)
                            for i, row in enumerate(x)))
    selector = ConsistencySelector(bank)
    query = Query("fixture-stream", 0, (1.0, 0.0, 0.0, 0.0, 0.0, 0.0))
    selection = selector.select(query)
    assert not selector.audit.fallback
    assert selection == nearest_selection(query, bank, 6)
    assert [m.memory_id for m in selection.entries[:4]] == ["m-000", "m-006", "m-012", "m-018"]
    geometry = selection_geometry(bank, selection)
    assert geometry.rank < 6
    assert selection == selector.select(query)


def test_original_stored_outputs_are_rendered_even_on_fallback(monkeypatch):
    bank = fixture_bank()
    monkeypatch.setattr(module.np.linalg, "solve", lambda *_: np.zeros(6))
    selector = ConsistencySelector(bank)
    query = query_for(bank)
    selection = selector.select(query)
    prompt = selector.render(query)
    by_id = {m.memory_id: m for m in bank.entries}
    expected_outputs = [f"output={by_id[m.memory_id].stored_output:.17g}" for m in selection.entries]
    lines = [line.rsplit(" ", 1)[-1] for line in prompt.text.splitlines() if line.startswith("input=")]
    assert lines == expected_outputs
    assert "m-000" in {m.memory_id for m in selection.entries}
    assert len(selection.entries) == len({m.memory_id for m in selection.entries}) == 6
    assert prompt == render_prompt(query, bank, selection, input_decimals=3)


def test_prompt_and_audit_cannot_contain_regression_or_evaluator_outputs():
    bank = fixture_bank()
    selector = ConsistencySelector(bank)
    audit = asdict(selector.audit)
    assert set(audit) == {"bank_sha256", "eligible_ids", "reason", "usable_draws", "chosen_draw"}
    prompt = selector.render(query_for(bank)).text
    for forbidden in ("weights", "residual", "consensus_eligible", "eligible_ids", "true_output", "flip_feedback"):
        assert forbidden not in prompt
    assert list(inspect.signature(fit_public_bank).parameters) == ["bank"]
    assert list(inspect.signature(ConsistencySelector.select).parameters) == ["self", "query"]
    with pytest.raises(TypeError):
        selector.select(query_for(bank), feedback=ObservedFeedback(True))


@pytest.mark.parametrize("private", [HiddenMapping((1.0,) * 6), MemoryTruth("m-000", 0.0, True),
                                     QueryTruth("fixture-stream", 0, 0.0, False)])
def test_evaluator_records_cannot_be_used_as_bank_or_query(private):
    with pytest.raises(ValueError, match="public MemoryBank"):
        ConsistencySelector(private)
    selector = ConsistencySelector(fixture_bank())
    with pytest.raises(ValueError, match="public records"):
        selector.select(private)


def test_malformed_bank_shape_is_a_contract_error_not_silent_fallback():
    bank = fixture_bank()
    with pytest.raises(ValueError, match="24 six-dimensional"):
        ConsistencySelector(MemoryBank(bank.entries[:6]))
    with pytest.raises(ValueError, match="dimension"):
        ConsistencySelector(bank).select(Query("fixture-stream", 0, (1.0, 2.0)))


def test_selector_has_no_evaluator_generator_or_provider_imports():
    import ast
    tree = ast.parse(Path(module.__file__).read_text())
    imports = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert not any(any(word in name for word in ("evaluation", "benchmark", "provider", "diagnostic"))
                   for name in imports if name)

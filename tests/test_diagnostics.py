from dataclasses import replace
from pathlib import Path

import pytest

from umem.benchmark import (EvaluatorStream, Family, GeneratedStream, PublicStream,
                            generate_stream, load_generator_config)
from umem.config import load_config
from umem.contracts import Memory, MemoryBank, Query, Selection, SelectedMemory
from umem.diagnostics import diagnose_development_stream, least_squares_fit
from umem.evaluation_contracts import HiddenMapping, MemoryTruth, QueryTruth


def test_known_linear_system_is_recovered_and_stored_corruption_changes_fit():
    bank = MemoryBank(tuple(Memory(f"m-{i}", tuple(float(j == i) for j in range(6)), float(i+1)+(3 if i == 0 else 0)) for i in range(6)))
    truth = tuple(MemoryTruth(f"m-{i}", float(i+1), i == 0) for i in range(6))
    query = Query("s", 0, (1.0,)*6)
    selected = Selection(tuple(SelectedMemory(m.memory_id, 0.5, 0.5) for m in bank.entries))
    clean = least_squares_fit(query, bank, selected, truth)
    stored = least_squares_fit(query, bank, selected)
    assert clean.prediction == pytest.approx(21)
    assert stored.prediction == pytest.approx(24)
    assert clean.rank == 6 and clean.full_rank and clean.condition_number == 1


def test_rank_deficient_cases_are_reported_and_retained():
    bank = MemoryBank(tuple(Memory(f"m-{i}", (float(i+1), 0.0), float(i+1)) for i in range(6)))
    query = Query("development-fixture", 0, (1.0, 1.0))
    public = PublicStream("development-fixture", Family.DEVELOPMENT, 3, 6, bank, (query,))
    truth = EvaluatorStream(HiddenMapping((1.0, 1.0)), tuple(MemoryTruth(m.memory_id, m.stored_output, False) for m in bank.entries),
                            (QueryTruth(query.stream_id, 0, 2.0, False),))
    diagnostics = diagnose_development_stream(GeneratedStream(public, truth, "{}"))
    assert diagnostics["query_count"] == 1
    assert diagnostics["rank_deficient_queries"] == 1
    assert diagnostics["selected_matrix_rank_min"] == 1
    assert diagnostics["undefined_or_nonfinite_conditions"] == 1


def test_evaluation_streams_are_not_inspected_by_development_diagnostics():
    root = Path(__file__).resolve().parents[1]
    config = load_config(root / "configs/phase0.json")
    stream = generate_stream(config.benchmark, load_generator_config(root / "configs/benchmark.json"), config.seeds, Family.EVALUATION, 931, 5)
    with pytest.raises(ValueError, match="must not inspect"):
        diagnose_development_stream(stream)

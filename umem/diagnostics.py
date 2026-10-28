"""Privileged numerical feasibility diagnostics, never LLM performance results."""

from dataclasses import asdict, dataclass
import math
import numpy as np

from .benchmark import Family, GeneratedStream, validate_truth
from .contracts import MemoryBank, Query, Selection
from .evaluation_contracts import MemoryTruth
from .retrieval import canonical_selection, nearest_selection


@dataclass(frozen=True, slots=True)
class FitDiagnostic:
    prediction: float
    rank: int
    dimension: int
    condition_number: float | None
    full_rank: bool


def least_squares_fit(query: Query, bank: MemoryBank, selection: Selection,
                      clean_truth: tuple[MemoryTruth, ...] | None = None) -> FitDiagnostic:
    ordered = canonical_selection(query, bank, selection)
    if not ordered.entries:
        raise ValueError("A numerical fit requires demonstrations")
    memories = {m.memory_id: m for m in bank.entries}
    targets = None
    if clean_truth is not None:
        if not isinstance(clean_truth, tuple) or any(type(t) is not MemoryTruth for t in clean_truth):
            raise ValueError("Clean diagnostic requires evaluator-only memory truth")
        if len({t.memory_id for t in clean_truth}) != len(clean_truth):
            raise ValueError("Duplicate diagnostic truth IDs")
        targets = {t.memory_id: t.true_output for t in clean_truth}
        if not {entry.memory_id for entry in ordered.entries} <= set(targets):
            raise ValueError("Missing clean diagnostic targets")
    x = np.asarray([memories[item.memory_id].features for item in ordered.entries], dtype=np.float64)
    y = np.asarray([targets[item.memory_id] if targets is not None else memories[item.memory_id].stored_output
                    for item in ordered.entries], dtype=np.float64)
    weights, _, rank, singular = np.linalg.lstsq(x, y, rcond=None)
    prediction = float(np.dot(weights, query.features))
    if not math.isfinite(prediction):
        raise ValueError("Nonfinite numerical diagnostic prediction")
    condition = float(singular[0]/singular[-1]) if len(singular) and singular[-1] > 0 else None
    if condition is not None and not math.isfinite(condition):
        condition = None
    return FitDiagnostic(prediction, int(rank), len(query.features), condition, int(rank) == len(query.features))


def diagnose_development_stream(stream: GeneratedStream) -> dict:
    if stream.public.family is not Family.DEVELOPMENT:
        raise ValueError("Development diagnostics must not inspect evaluation streams")
    validate_truth(stream.public, stream.evaluator)
    clean_errors, stored_errors, ranks, conditions = [], [], [], []
    exposed_corrupted = 0
    corrupted = {t.memory_id for t in stream.evaluator.memories if t.corrupted}
    for query, truth in zip(stream.public.queries, stream.evaluator.queries):
        selected = nearest_selection(query, stream.public.bank, stream.public.retrieval_count)
        clean = least_squares_fit(query, stream.public.bank, selected, stream.evaluator.memories)
        stored = least_squares_fit(query, stream.public.bank, selected)
        clean_errors.append(abs(clean.prediction-truth.target))
        stored_errors.append(abs(stored.prediction-truth.target))
        ranks.append(clean.rank)
        conditions.append(clean.condition_number)
        exposed_corrupted += sum(e.memory_id in corrupted for e in selected.entries)
    return {
        "stream_id": stream.public.stream_id, "query_count": len(stream.public.queries),
        "bank_size": len(stream.public.bank.entries), "corrupted_memories": len(corrupted),
        "corrupted_fraction": len(corrupted)/len(stream.public.bank.entries),
        "feedback_flip_count": sum(q.flip_feedback for q in stream.evaluator.queries),
        "selected_matrix_rank_min": min(ranks), "selected_matrix_rank_max": max(ranks),
        "rank_deficient_queries": sum(r < len(stream.public.queries[0].features) for r in ranks),
        "condition_number_max_finite": max((c for c in conditions if c is not None), default=None),
        "undefined_or_nonfinite_conditions": sum(c is None for c in conditions),
        "clean_output_oracle_mae": float(np.mean(clean_errors)), "clean_output_oracle_max_error": max(clean_errors),
        "stored_output_fit_mae": float(np.mean(stored_errors)),
        "nearest_selection_corrupted_exposure": exposed_corrupted/(len(ranks)*stream.public.retrieval_count),
        "interpretation": "Privileged numerical solvability diagnostic; no LLM calls, outcomes, or policy improvement claims",
        "query_filtering": "none; rank-deficient and ill-conditioned cases retained",
    }

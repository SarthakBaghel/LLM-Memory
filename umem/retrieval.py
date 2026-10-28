"""CPU-only similarity and canonical ordering; adaptive policies are Phase 2."""

import numpy as np

from .contracts import MemoryBank, Query, Selection, SelectedMemory, integer


def _unit(values):
    array = np.asarray(values, dtype=np.float64)
    scale = float(np.max(np.abs(array)))
    if scale == 0:
        return np.zeros_like(array)
    scaled = array / scale
    return scaled / np.linalg.norm(scaled)


def ranked_candidates(query: Query, bank: MemoryBank) -> tuple[SelectedMemory, ...]:
    if type(query) is not Query or type(bank) is not MemoryBank:
        raise ValueError("Similarity accepts public records only")
    if len(query.features) != len(bank.entries[0].features):
        raise ValueError("Similarity dimension mismatch")
    direction = _unit(query.features)
    entries = []
    for memory in bank.entries:
        cosine = float(np.clip(np.dot(direction, _unit(memory.features)), -1.0, 1.0))
        # Any comparison involving a zero vector has cosine 0, normalized to 0.5.
        score = (cosine + 1.0) / 2.0
        entries.append(SelectedMemory(memory.memory_id, score, score))
    return tuple(sorted(entries, key=lambda item: (-item.similarity, item.memory_id)))


def nearest_selection(query: Query, bank: MemoryBank, count: int) -> Selection:
    integer(count, 1)
    if count > len(bank.entries):
        raise ValueError("Requested more demonstrations than available")
    return Selection(ranked_candidates(query, bank)[:count])


def canonical_selection(query: Query, bank: MemoryBank, selection: Selection) -> Selection:
    if type(selection) is not Selection:
        raise ValueError("Expected a public selection")
    selected = {entry.memory_id: entry for entry in selection.entries}
    ranked = ranked_candidates(query, bank)
    if not set(selected) <= {entry.memory_id for entry in ranked}:
        raise ValueError("Selected memory is absent from public bank")
    # Recompute similarity; never trust policy-supplied scores for prompt ordering.
    return Selection(tuple(SelectedMemory(entry.memory_id, entry.similarity,
                                          selected[entry.memory_id].ranking_score,
                                          selected[entry.memory_id].role)
                           for entry in ranked if entry.memory_id in selected), context=selection.context)

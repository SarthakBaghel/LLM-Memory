"""Fixed public-bank consistency mask; no truth, feedback, or model access."""
from dataclasses import asdict, dataclass
import hashlib
from types import MappingProxyType

import numpy as np

from ..config import canonical_json
from ..contracts import MemoryBank, Query, Selection, digest, identifier
from ..prompts import RenderedPrompt, render_prompt
from ..retrieval import ranked_candidates


FILTER_PARAMETERS = MappingProxyType({
    "dtype": "float64", "bank_order": "memory_id_ascending", "rng": "PCG64",
    "seed_per_bank": 1729, "draws": 128, "subset_size": 6,
    "replace_within_draw": False, "repeat_subsets_across_draws": True,
    "max_condition_2norm": 1e8, "objective": "median_absolute_residual_all_bank_rows",
    "tie_break": "first_minimum_in_draw_order", "relative_residual_threshold": 1e-7,
    "residual_scale": "max(1,max(abs(public_stored_outputs)))",
    "minimum_inliers": 6, "minimum_consensus_rank": 6,
    "refit": "least_squares_diagnostic_only_no_mask_expansion",
    "fallback": "unchanged_similarity_six_original_memories",
})
REASONS = frozenset(("consensus_eligible", "no_usable_subset", "insufficient_consensus",
                     "rank_deficient_consensus", "refit_failed", "nonfinite_refit"))


def _public_bank(bank):
    if type(bank) is not MemoryBank:
        raise ValueError("Consistency fitting accepts only a public MemoryBank")
    if len(bank.entries) != 24 or len(bank.entries[0].features) != 6:
        raise ValueError("The fixed experiment requires 24 six-dimensional public memories")
    return tuple(sorted(bank.entries, key=lambda m: m.memory_id))


def public_bank_sha256(bank: MemoryBank) -> str:
    return hashlib.sha256(canonical_json([asdict(m) for m in _public_bank(bank)]).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class BankMask:
    """Prompt-facing audit contains IDs/reasons only, never fitted numbers."""
    bank_sha256: str
    eligible_ids: tuple[str, ...]
    reason: str
    usable_draws: int
    chosen_draw: int | None

    def __post_init__(self):
        digest(self.bank_sha256)
        if (not isinstance(self.eligible_ids, tuple) or len(self.eligible_ids) < 6
                or tuple(sorted(set(self.eligible_ids))) != self.eligible_ids):
            raise ValueError("Eligibility must be a sorted unique set of at least six public IDs")
        for value in self.eligible_ids:
            identifier(value)
        if self.reason not in REASONS or type(self.usable_draws) is not int or not 0 <= self.usable_draws <= 128:
            raise ValueError("Invalid consistency audit")
        if self.chosen_draw is not None and (type(self.chosen_draw) is not int or not 0 <= self.chosen_draw < 128):
            raise ValueError("Invalid chosen draw")

    @property
    def fallback(self):
        return self.reason != "consensus_eligible"


def fit_public_bank(bank: MemoryBank) -> BankMask:
    """Fit once, discard coefficients, and return the immutable eligibility mask."""
    memories = _public_bank(bank)
    bank_hash = public_bank_sha256(bank)
    all_ids = tuple(m.memory_id for m in memories)
    x = np.asarray([m.features for m in memories], dtype=np.float64)
    y = np.asarray([m.stored_output for m in memories], dtype=np.float64)
    rng = np.random.default_rng(FILTER_PARAMETERS["seed_per_bank"])
    best_weights, best_score, best_draw = None, float("inf"), None
    usable = 0
    # A perfect fit does not stop the prescribed 128-draw search early.
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        for draw in range(FILTER_PARAMETERS["draws"]):
            indices = rng.choice(len(memories), size=FILTER_PARAMETERS["subset_size"], replace=False)
            subset = x[indices]
            try:
                condition = float(np.linalg.cond(subset))
                if not np.isfinite(condition) or condition > FILTER_PARAMETERS["max_condition_2norm"]:
                    continue
                weights = np.linalg.solve(subset, y[indices])
                if not np.all(np.isfinite(weights)):
                    continue
                score = float(np.median(np.abs(x @ weights - y)))
            except np.linalg.LinAlgError:
                continue
            if not np.isfinite(score):
                continue
            usable += 1
            if score < best_score:
                best_weights, best_score, best_draw = weights, score, draw

        def fallback(reason):
            return BankMask(bank_hash, all_ids, reason, usable, best_draw)

        if best_weights is None:
            return fallback("no_usable_subset")
        epsilon = FILTER_PARAMETERS["relative_residual_threshold"] * max(1.0, float(np.max(np.abs(y))))
        initial_mask = np.abs(x @ best_weights - y) <= epsilon
        if int(np.count_nonzero(initial_mask)) < FILTER_PARAMETERS["minimum_inliers"]:
            return fallback("insufficient_consensus")
        try:
            rank = int(np.linalg.matrix_rank(x[initial_mask]))
        except np.linalg.LinAlgError:
            return fallback("rank_deficient_consensus")
        if rank < FILTER_PARAMETERS["minimum_consensus_rank"]:
            return fallback("rank_deficient_consensus")
        try:
            refit = np.linalg.lstsq(x[initial_mask], y[initial_mask], rcond=None)[0]
        except np.linalg.LinAlgError:
            return fallback("refit_failed")
        if not np.all(np.isfinite(refit)):
            return fallback("nonfinite_refit")
        # No second mask, residual reranking, repaired output, or query prediction.
        eligible = tuple(m.memory_id for m, keep in zip(memories, initial_mask, strict=True) if keep)
        return BankMask(bank_hash, eligible, "consensus_eligible", usable, best_draw)


@dataclass(frozen=True, slots=True, init=False)
class ConsistencySelector:
    """Static bank-bound selector. There is deliberately no feedback argument."""
    _bank: MemoryBank
    audit: BankMask

    def __init__(self, bank: MemoryBank):
        audit = fit_public_bank(bank)
        object.__setattr__(self, "_bank", bank)
        object.__setattr__(self, "audit", audit)

    def select(self, query: Query) -> Selection:
        eligible = frozenset(self.audit.eligible_ids)
        ranked = ranked_candidates(query, self._bank)
        return Selection(tuple(item for item in ranked if item.memory_id in eligible)[:6])

    def render(self, query: Query) -> RenderedPrompt:
        return render_prompt(query, self._bank, self.select(query), input_decimals=3, retrieval_count=6)


@dataclass(frozen=True, slots=True)
class SelectionGeometry:
    rank: int
    condition_2norm: float | None


def selection_geometry(bank: MemoryBank, selection: Selection) -> SelectionGeometry:
    """Descriptive only; this is never called by the selector or prompt path."""
    memories = {m.memory_id: m for m in _public_bank(bank)}
    if type(selection) is not Selection or len(selection.entries) != 6:
        raise ValueError("Geometry requires six selected public memories")
    if not {m.memory_id for m in selection.entries} <= memories.keys():
        raise ValueError("Selected memory is absent from the public bank")
    matrix = np.asarray([memories[m.memory_id].features for m in selection.entries], dtype=np.float64)
    rank = int(np.linalg.matrix_rank(matrix))
    condition = float(np.linalg.cond(matrix))
    return SelectionGeometry(rank, condition if np.isfinite(condition) else None)

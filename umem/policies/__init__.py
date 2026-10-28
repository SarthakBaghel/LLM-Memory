"""Offline retrieval policies; none imports a provider or evaluator."""

from .core import PolicyKind
from .history_delete import HistoryDeletionPolicy
from .reversible import ReversiblePolicy
from .similarity import NoMemoryPolicy, SimilarityPolicy
from .utility import UtilityPolicy
from .utility_ucb import UtilityUCBPolicy

POLICIES = {
    PolicyKind.NO_MEMORY: NoMemoryPolicy,
    PolicyKind.SIMILARITY: SimilarityPolicy,
    PolicyKind.HISTORY_DELETE: HistoryDeletionPolicy,
    PolicyKind.UTILITY: UtilityPolicy,
    PolicyKind.UTILITY_UCB: UtilityUCBPolicy,
    PolicyKind.REVERSIBLE: ReversiblePolicy,
}


def make_policy(kind, config, retrieval_count=6, seed=606, *, reconsideration_enabled=True):
    kind = PolicyKind(kind)
    if kind is PolicyKind.REVERSIBLE:
        return POLICIES[kind](config, retrieval_count, seed, reconsideration_enabled=reconsideration_enabled)
    if not reconsideration_enabled:
        raise ValueError("Only the reversible controller has a reconsideration ablation")
    return POLICIES[kind](config, retrieval_count, seed)

from .core import PolicyEngine, PolicyKind


class HistoryDeletionPolicy(PolicyEngine):
    __slots__ = ()

    def __init__(self, config, retrieval_count=6, seed=606):
        super().__init__(PolicyKind.HISTORY_DELETE, config, retrieval_count, seed)

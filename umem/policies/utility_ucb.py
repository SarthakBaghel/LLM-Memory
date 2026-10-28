from .core import PolicyEngine, PolicyKind


class UtilityUCBPolicy(PolicyEngine):
    __slots__ = ()

    def __init__(self, config, retrieval_count=6, seed=606):
        super().__init__(PolicyKind.UTILITY_UCB, config, retrieval_count, seed)

from .core import PolicyEngine, PolicyKind


class UtilityPolicy(PolicyEngine):
    __slots__ = ()

    def __init__(self, config, retrieval_count=6, seed=606):
        super().__init__(PolicyKind.UTILITY, config, retrieval_count, seed)

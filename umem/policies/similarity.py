from .core import PolicyEngine, PolicyKind


class SimilarityPolicy(PolicyEngine):
    __slots__ = ()

    def __init__(self, config, retrieval_count=6, seed=606):
        super().__init__(PolicyKind.SIMILARITY, config, retrieval_count, seed)


class NoMemoryPolicy(PolicyEngine):
    __slots__ = ()

    def __init__(self, config, retrieval_count=6, seed=606):
        super().__init__(PolicyKind.NO_MEMORY, config, retrieval_count, seed)

from .core import PolicyEngine, PolicyKind


class ReversiblePolicy(PolicyEngine):
    __slots__ = ()

    def __init__(self, config, retrieval_count=6, seed=606, *, reconsideration_enabled=True):
        super().__init__(PolicyKind.REVERSIBLE, config, retrieval_count, seed, reconsideration_enabled)

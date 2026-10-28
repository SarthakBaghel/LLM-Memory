"""Evaluator-only records. Never pass these to Policy.select or Policy.observe."""

from dataclasses import dataclass

from .contracts import finite, identifier, vector


@dataclass(frozen=True, slots=True)
class MemoryTruth:
    memory_id: str
    true_output: float
    corrupted: bool

    def __post_init__(self):
        identifier(self.memory_id)
        finite(self.true_output)
        if type(self.corrupted) is not bool:
            raise ValueError("Corruption label must be Boolean")


@dataclass(frozen=True, slots=True)
class QueryTruth:
    stream_id: str
    step_id: int
    target: float
    flip_feedback: bool

    def __post_init__(self):
        from .contracts import integer
        identifier(self.stream_id)
        integer(self.step_id)
        finite(self.target)
        if type(self.flip_feedback) is not bool:
            raise ValueError("Feedback mask must be Boolean")


@dataclass(frozen=True, slots=True)
class HiddenMapping:
    weights: tuple[float, ...]

    def __post_init__(self):
        vector(self.weights)

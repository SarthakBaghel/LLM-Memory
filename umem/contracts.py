"""Immutable public policy records; evaluator truth is deliberately separate."""

from dataclasses import dataclass
from enum import StrEnum
import math
import re
from typing import Protocol


def identifier(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value):
        raise ValueError("Invalid identifier")


def integer(value: int, minimum: int = 0) -> None:
    if type(value) is not int or value < minimum:
        raise ValueError("Expected an integer within bounds")


def finite(value: float) -> None:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Expected a finite number")


def vector(values: tuple[float, ...]) -> None:
    if not isinstance(values, tuple) or not values:
        raise ValueError("Features must be a nonempty immutable tuple")
    for value in values:
        finite(value)


@dataclass(frozen=True, slots=True)
class Memory:
    memory_id: str
    features: tuple[float, ...]
    stored_output: float

    def __post_init__(self):
        identifier(self.memory_id)
        vector(self.features)
        finite(self.stored_output)


@dataclass(frozen=True, slots=True)
class MemoryBank:
    entries: tuple[Memory, ...]

    def __post_init__(self):
        if not isinstance(self.entries, tuple) or not self.entries:
            raise ValueError("Bank must be a nonempty immutable tuple")
        if any(type(entry) is not Memory for entry in self.entries):
            raise ValueError("Only public Memory records may enter a policy bank")
        if len({m.memory_id for m in self.entries}) != len(self.entries):
            raise ValueError("Duplicate memory IDs")
        if len({len(m.features) for m in self.entries}) != 1:
            raise ValueError("Memory dimensions disagree")


@dataclass(frozen=True, slots=True)
class Query:
    stream_id: str
    step_id: int
    features: tuple[float, ...]

    def __post_init__(self):
        identifier(self.stream_id)
        integer(self.step_id)
        vector(self.features)


class Role(StrEnum):
    NORMAL = "normal"
    PROBATION = "probation"


class Eligibility(StrEnum):
    ACTIVE = "active"
    SUPPRESSED = "suppressed"
    DELETED = "deleted"


@dataclass(frozen=True, slots=True)
class SelectedMemory:
    memory_id: str
    similarity: float
    ranking_score: float
    role: Role = Role.NORMAL

    def __post_init__(self):
        identifier(self.memory_id)
        finite(self.similarity)
        finite(self.ranking_score)
        if not 0 <= self.similarity <= 1 or type(self.role) is not Role:
            raise ValueError("Invalid selection metadata")


def digest(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("Expected a SHA-256 digest")


@dataclass(frozen=True, slots=True)
class SelectionContext:
    policy_id: str
    policy_sha256: str
    bank_sha256: str
    stream_id: str
    step_id: int
    state_sha256: str
    entries_sha256: str
    relevant_suppressed_ids: tuple[str, ...] = ()
    probation_due: bool = False

    def __post_init__(self):
        identifier(self.policy_id)
        identifier(self.stream_id)
        integer(self.step_id)
        for value in (self.policy_sha256, self.bank_sha256, self.state_sha256, self.entries_sha256):
            digest(value)
        if type(self.probation_due) is not bool or not isinstance(self.relevant_suppressed_ids, tuple):
            raise ValueError("Invalid selection opportunity context")
        for value in self.relevant_suppressed_ids:
            identifier(value)
        if len(set(self.relevant_suppressed_ids)) != len(self.relevant_suppressed_ids):
            raise ValueError("Duplicate reconsideration opportunities")


@dataclass(frozen=True, slots=True)
class Selection:
    # The prompt renderer returns a canonical Selection in presentation order;
    # the runner must persist/use that returned selection for feedback updates.
    entries: tuple[SelectedMemory, ...]
    context: SelectionContext | None = None

    def __post_init__(self):
        if not isinstance(self.entries, tuple) or any(type(e) is not SelectedMemory for e in self.entries):
            raise ValueError("Selection entries must be immutable public records")
        if len({e.memory_id for e in self.entries}) != len(self.entries):
            raise ValueError("Duplicate selected memory IDs")
        if self.context is not None and type(self.context) is not SelectionContext:
            raise ValueError("Invalid selection context")


@dataclass(frozen=True, slots=True)
class ObservedFeedback:
    success: bool

    def __post_init__(self):
        if type(self.success) is not bool:
            raise ValueError("Observed feedback must be Boolean")


@dataclass(frozen=True, slots=True)
class Evidence:
    memory_id: str
    successes: int = 0
    failures: int = 0
    eligibility: Eligibility = Eligibility.ACTIVE
    epoch: int = 0
    probation_successes: int = 0
    probation_failures: int = 0
    relevant_opportunities: int = 0

    def __post_init__(self):
        identifier(self.memory_id)
        if type(self.eligibility) is not Eligibility:
            raise ValueError("Invalid eligibility state")
        for value in (self.successes, self.failures, self.epoch, self.probation_successes,
                      self.probation_failures, self.relevant_opportunities):
            integer(value)


@dataclass(frozen=True, slots=True)
class PolicyState:
    step: int = 0
    evidence: tuple[Evidence, ...] = ()
    policy_id: str | None = None
    policy_sha256: str | None = None
    bank_sha256: str | None = None
    stream_id: str | None = None
    archived_epochs: tuple[Evidence, ...] = ()

    def __post_init__(self):
        integer(self.step)
        if not isinstance(self.evidence, tuple) or any(type(e) is not Evidence for e in self.evidence):
            raise ValueError("Evidence must be immutable public records")
        if len({e.memory_id for e in self.evidence}) != len(self.evidence):
            raise ValueError("Duplicate evidence IDs")
        metadata = (self.policy_id, self.policy_sha256, self.bank_sha256, self.stream_id)
        if any(value is not None for value in metadata):
            if any(value is None for value in metadata):
                raise ValueError("Incomplete policy-state identity")
            identifier(self.policy_id)
            identifier(self.stream_id)
            digest(self.policy_sha256)
            digest(self.bank_sha256)
        if not isinstance(self.archived_epochs, tuple) or any(type(e) is not Evidence for e in self.archived_epochs):
            raise ValueError("Archived evidence must be immutable records")
        if len({(e.memory_id, e.epoch) for e in self.archived_epochs}) != len(self.archived_epochs):
            raise ValueError("Duplicate archived evidence epochs")


class EventKind(StrEnum):
    SUPPRESSED = "suppressed"
    RESTORED = "restored"
    DELETED = "deleted"
    FLOOR_GUARD = "floor_guard"
    RECONSIDERED = "reconsidered"
    NO_ELIGIBLE_RECONSIDERATION = "no_eligible_reconsideration"


@dataclass(frozen=True, slots=True)
class PolicyEvent:
    memory_id: str | None
    kind: EventKind
    step_id: int = 0
    before: Evidence | None = None
    after: Evidence | None = None

    def __post_init__(self):
        if type(self.kind) is not EventKind:
            raise ValueError("Invalid policy event")
        integer(self.step_id)
        if self.memory_id is None:
            if self.kind is not EventKind.NO_ELIGIBLE_RECONSIDERATION or self.before is not None or self.after is not None:
                raise ValueError("Only an empty reconsideration opportunity can omit a memory ID")
        else:
            identifier(self.memory_id)
        for value in (self.before, self.after):
            if value is not None and (type(value) is not Evidence or value.memory_id != self.memory_id):
                raise ValueError("Event evidence identity mismatch")


@dataclass(frozen=True, slots=True)
class StateUpdate:
    state: PolicyState
    events: tuple[PolicyEvent, ...] = ()

    def __post_init__(self):
        if type(self.state) is not PolicyState or not isinstance(self.events, tuple):
            raise ValueError("Invalid state update")
        if any(type(e) is not PolicyEvent for e in self.events):
            raise ValueError("Invalid state update event")


class Policy(Protocol):
    def initialize(self, public_memory_bank: MemoryBank, stream_id: str) -> PolicyState: ...

    def select(self, query: Query, public_memory_bank: MemoryBank, state: PolicyState) -> Selection: ...

    def observe(self, selection: Selection, feedback: ObservedFeedback, state: PolicyState) -> StateUpdate: ...

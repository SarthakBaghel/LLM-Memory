"""Strict, secret-free configuration. Unknown fields are rejected without echoing values."""

from dataclasses import asdict, dataclass, fields
from enum import StrEnum
import hashlib
import json
from pathlib import Path
import re

from .contracts import finite, integer

HARD_REQUEST_LIMIT = 3000


class Stage(StrEnum):
    OFFLINE = "offline"
    FEASIBILITY = "feasibility"
    PILOT = "pilot"
    MAIN = "main"


STAGE_LIMITS = {Stage.OFFLINE: 0, Stage.FEASIBILITY: 40, Stage.PILOT: 500, Stage.MAIN: 3000}
SEED_NAMES = ("mapping", "bank", "queries", "perturbations", "feedback", "policy")


def probability(value: float) -> None:
    finite(value)
    if not 0 <= value <= 1:
        raise ValueError("Probability outside [0, 1]")


def validate_model(value: str | None) -> None:
    if value is not None and (not isinstance(value, str) or "AIza" in value or not re.fullmatch(
            r"(?:models/)?(?:gemini-[A-Za-z0-9._-]+|gemma-4-(?:31b|26b-a4b)-it)", value)):
        raise ValueError("Expected a supported Gemini/Gemma model identifier or null")


@dataclass(frozen=True, slots=True)
class BenchmarkConfig:
    dimension: int
    bank_size: int
    retrieval_count: int
    corrupted_count: int
    feedback_flip_rate: float
    success_tolerance: float
    input_decimals: int

    def __post_init__(self):
        integer(self.dimension, 1)
        integer(self.bank_size, 6)
        integer(self.retrieval_count, 1)
        integer(self.corrupted_count)
        integer(self.input_decimals)
        if not self.retrieval_count <= self.bank_size or self.corrupted_count > self.bank_size:
            raise ValueError("Memory counts are inconsistent")
        if self.input_decimals > 12:
            raise ValueError("Input precision exceeds supported bounds")
        probability(self.feedback_flip_rate)
        finite(self.success_tolerance)
        if self.success_tolerance <= 0:
            raise ValueError("Tolerance must be positive")


@dataclass(frozen=True, slots=True)
class DecodingConfig:
    model_id: str | None
    temperature: float
    max_output_tokens: int

    def __post_init__(self):
        validate_model(self.model_id)
        finite(self.temperature)
        integer(self.max_output_tokens, 1)
        if not 0 <= self.temperature <= 2:
            raise ValueError("Temperature outside configured bounds")


@dataclass(frozen=True, slots=True)
class PolicyConfig:
    candidate_pool_size: int
    utility_weight: float
    ucb_weight: float
    history_min_exposures: int
    history_threshold: float
    suppression_min_exposures: int
    suppression_probability: float
    success_probability_threshold: float
    reconsider_every: int
    reconsider_nearest: int
    restoration_min_exposures: int
    restoration_probability: float

    def __post_init__(self):
        for value in (self.candidate_pool_size, self.history_min_exposures, self.suppression_min_exposures,
                      self.reconsider_every, self.reconsider_nearest, self.restoration_min_exposures):
            integer(value, 1)
        for value in (self.utility_weight, self.ucb_weight):
            finite(value)
            if value < 0:
                raise ValueError("Policy weights must be nonnegative")
        for value in (self.history_threshold, self.suppression_probability,
                      self.success_probability_threshold, self.restoration_probability):
            probability(value)
        if self.suppression_probability <= 0.5 or self.restoration_probability <= 0.5:
            raise ValueError("Evidence probability must exceed one half")


@dataclass(frozen=True, slots=True)
class Seeds:
    mapping: int
    bank: int
    queries: int
    perturbations: int
    feedback: int
    policy: int

    def __post_init__(self):
        for name in SEED_NAMES:
            value = getattr(self, name)
            integer(value)
            if value >= 2**64:
                raise ValueError("Seed outside unsigned 64-bit bounds")


@dataclass(frozen=True, slots=True)
class BudgetConfig:
    global_limit: int
    feasibility_limit: int
    pilot_limit: int

    def __post_init__(self):
        for value in (self.global_limit, self.feasibility_limit, self.pilot_limit):
            integer(value, 1)
        if not self.feasibility_limit <= 40 or not self.pilot_limit <= 500:
            raise ValueError("Stage budget exceeds agreed scope")
        if not self.feasibility_limit <= self.pilot_limit <= self.global_limit <= HARD_REQUEST_LIMIT:
            raise ValueError("Cumulative budgets are inconsistent")


@dataclass(frozen=True, slots=True)
class ExperimentConfig:
    schema_version: int
    stage: Stage
    benchmark: BenchmarkConfig
    decoding: DecodingConfig
    policy: PolicyConfig
    seeds: Seeds
    budget: BudgetConfig

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported configuration schema")
        if type(self.stage) is not Stage:
            raise ValueError("Invalid stage")
        b, p = self.benchmark, self.policy
        if not b.retrieval_count <= p.candidate_pool_size <= b.bank_size:
            raise ValueError("Candidate pool conflicts with bank/retrieval counts")
        if p.reconsider_nearest > p.candidate_pool_size:
            raise ValueError("Reconsideration range exceeds candidate pool")

    def require_live(self):
        if self.stage is Stage.OFFLINE or self.decoding.model_id is None:
            raise ValueError("Live inference requires a live stage and an explicitly verified model")

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(canonical_json(self.to_dict()).encode()).hexdigest()


def canonical_json(data) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _record(cls, data):
    if type(data) is not dict or set(data) != {f.name for f in fields(cls)}:
        raise ValueError("Configuration section has missing or unknown fields")
    return cls(**data)


def from_dict(data: dict) -> ExperimentConfig:
    expected = {f.name for f in fields(ExperimentConfig)}
    if type(data) is not dict or set(data) != expected:
        raise ValueError("Configuration has missing or unknown sections")
    try:
        stage = Stage(data["stage"])
    except (ValueError, TypeError):
        raise ValueError("Unknown experiment stage") from None
    return ExperimentConfig(
        schema_version=data["schema_version"], stage=stage,
        benchmark=_record(BenchmarkConfig, data["benchmark"]),
        decoding=_record(DecodingConfig, data["decoding"]),
        policy=_record(PolicyConfig, data["policy"]),
        seeds=_record(Seeds, data["seeds"]),
        budget=_record(BudgetConfig, data["budget"]),
    )


def load_config(path: Path) -> ExperimentConfig:
    def no_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON configuration field")
            result[key] = value
        return result
    try:
        data = json.loads(Path(path).read_text(), object_pairs_hook=no_duplicate_keys)
    except json.JSONDecodeError:
        raise ValueError("Invalid JSON configuration") from None
    return from_dict(data)

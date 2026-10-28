"""RegAgent-inspired numerical streams. No model access or adaptive policies."""

from dataclasses import asdict, dataclass, fields
from enum import StrEnum
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from .config import BenchmarkConfig, Seeds, SEED_NAMES, canonical_json
from .contracts import Memory, MemoryBank, Query, finite, identifier, integer
from .evaluation_contracts import HiddenMapping, MemoryTruth, QueryTruth
from .seeds import make_rngs


class Family(StrEnum):
    DEVELOPMENT = "development"
    EVALUATION = "evaluation"


@dataclass(frozen=True, slots=True)
class GeneratorConfig:
    schema_version: int
    generator_version: str
    mixture_centers: tuple[float, ...]
    input_std: float
    weight_low: float
    weight_high: float
    corruption_offset_multiplier: float

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1 or self.generator_version != "regagent-v1":
            raise ValueError("Unsupported generator schema/version")
        if not isinstance(self.mixture_centers, tuple) or not self.mixture_centers:
            raise ValueError("Mixture centers must be an immutable nonempty tuple")
        for value in (*self.mixture_centers, self.input_std, self.weight_low, self.weight_high,
                      self.corruption_offset_multiplier):
            finite(value)
        if self.input_std <= 0 or self.weight_low >= self.weight_high or self.corruption_offset_multiplier <= 1:
            raise ValueError("Invalid distribution or corruption scale")


def load_generator_config(path: Path) -> GeneratorConfig:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate generator field")
            result[key] = value
        return result
    data = json.loads(Path(path).read_text(), object_pairs_hook=unique)
    if type(data) is not dict or set(data) != {f.name for f in fields(GeneratorConfig)}:
        raise ValueError("Generator configuration has missing or unknown fields")
    if type(data["mixture_centers"]) is not list:
        raise ValueError("Invalid mixture centers")
    data["mixture_centers"] = tuple(data["mixture_centers"])
    return GeneratorConfig(**data)


def stream_name(family: Family, index: int) -> str:
    if type(family) is not Family:
        raise ValueError("Unknown stream family")
    integer(index)
    if index > 999999:
        raise ValueError("Stream index exceeds supported bounds")
    return f"{family.value}-{index:03d}"


@dataclass(frozen=True, slots=True)
class PublicStream:
    stream_id: str
    family: Family
    input_decimals: int
    retrieval_count: int
    bank: MemoryBank
    queries: tuple[Query, ...]

    def __post_init__(self):
        identifier(self.stream_id)
        if type(self.family) is not Family or type(self.bank) is not MemoryBank:
            raise ValueError("Invalid public stream")
        integer(self.input_decimals)
        integer(self.retrieval_count, 1)
        if self.input_decimals > 12 or len(self.bank.entries) < self.retrieval_count:
            raise ValueError("Invalid stream precision or retrieval count")
        if not isinstance(self.queries, tuple) or not self.queries:
            raise ValueError("Queries must be a nonempty immutable tuple")
        dimension = len(self.bank.entries[0].features)
        for step, query in enumerate(self.queries):
            if type(query) is not Query or query.stream_id != self.stream_id or query.step_id != step:
                raise ValueError("Query identities must be contiguous and match their stream")
            if len(query.features) != dimension:
                raise ValueError("Query dimensions disagree with bank")
        bank_features = {m.features for m in self.bank.entries}
        query_features = {q.features for q in self.queries}
        if len(bank_features) != len(self.bank.entries) or len(query_features) != len(self.queries):
            raise ValueError("Duplicate numerical inputs")
        if bank_features & query_features:
            raise ValueError("Query inputs overlap initial memories")
        for values in [m.features for m in self.bank.entries] + [q.features for q in self.queries]:
            if any(float(f"{v:.{self.input_decimals}f}") != v for v in values):
                raise ValueError("Inputs differ from their displayed precision")


@dataclass(frozen=True, slots=True)
class EvaluatorStream:
    mapping: HiddenMapping
    memories: tuple[MemoryTruth, ...]
    queries: tuple[QueryTruth, ...]


@dataclass(frozen=True, slots=True)
class GeneratedStream:
    public: PublicStream
    evaluator: EvaluatorStream
    # Immutable canonical JSON; contains exogenous provenance, never policy state.
    recipe_json: str


def generation_recipe(config: BenchmarkConfig, generator: GeneratorConfig, seeds: Seeds,
                      family: Family, index: int, query_count: int) -> dict:
    integer(query_count, 1)
    if query_count > 100000:
        raise ValueError("Query count exceeds supported offline stream size")
    return {
        "schema_version": 1, "stream_id": stream_name(family, index), "family": family.value,
        "query_count": query_count, "benchmark": asdict(config), "generator": asdict(generator),
        "exogenous_seeds": {name: getattr(seeds, name) for name in SEED_NAMES if name != "policy"},
        "numpy_version": np.__version__, "rng": "PCG64", "target": "math.fsum(w_i * displayed_x_i)",
        "feedback_count_rounding": "nearest integer, ties upward", "output_format": ".17g",
    }


def clean_target(weights: tuple[float, ...], features: tuple[float, ...]) -> float:
    if len(weights) != len(features):
        raise ValueError("Target dimension mismatch")
    value = math.fsum(w*x for w, x in zip(weights, features))
    finite(value)
    return value


def generate_stream(config: BenchmarkConfig, generator: GeneratorConfig, seeds: Seeds,
                    family: Family, index: int, query_count: int) -> GeneratedStream:
    recipe = generation_recipe(config, generator, seeds, family, index, query_count)
    name = recipe["stream_id"]
    rngs = make_rngs(seeds, name, "generation-only")
    weights = tuple(float(v) for v in rngs["mapping"].uniform(generator.weight_low, generator.weight_high, config.dimension))
    used = set()

    def point(rng) -> tuple[float, ...]:
        for _ in range(10000):
            center = float(rng.choice(generator.mixture_centers))
            values = tuple(float(v) for v in np.round(rng.normal(center, generator.input_std, config.dimension), config.input_decimals))
            if values not in used:
                used.add(values)
                return values
        raise ValueError("Unable to generate distinct displayed inputs")

    bank_inputs = tuple(point(rngs["bank"]) for _ in range(config.bank_size))
    queries = tuple(Query(name, i, point(rngs["queries"])) for i in range(query_count))
    corrupted = set(int(i) for i in rngs["perturbations"].choice(config.bank_size, size=config.corrupted_count, replace=False))
    offsets = {}
    for i in sorted(corrupted):
        offsets[i] = float(rngs["perturbations"].choice((-1, 1))) * generator.corruption_offset_multiplier * config.success_tolerance
    memories, truths = [], []
    for i, values in enumerate(bank_inputs):
        target = clean_target(weights, values)
        stored = target + offsets.get(i, 0.0)
        finite(stored)
        memories.append(Memory(f"m-{i:03d}", values, stored))
        truths.append(MemoryTruth(f"m-{i:03d}", target, i in corrupted))
    flip_count = math.floor(query_count * config.feedback_flip_rate + 0.5)
    flips = set(int(i) for i in rngs["feedback"].choice(query_count, size=flip_count, replace=False))
    query_truth = tuple(QueryTruth(name, q.step_id, clean_target(weights, q.features), q.step_id in flips) for q in queries)
    public = PublicStream(name, family, config.input_decimals, config.retrieval_count, MemoryBank(tuple(memories)), queries)
    evaluator = EvaluatorStream(HiddenMapping(weights), tuple(truths), query_truth)
    validate_truth(public, evaluator)
    return GeneratedStream(public, evaluator, canonical_json(recipe))


def validate_truth(public: PublicStream, truth: EvaluatorStream) -> None:
    if type(truth.mapping) is not HiddenMapping or len(truth.mapping.weights) != len(public.bank.entries[0].features):
        raise ValueError("Hidden mapping dimension mismatch")
    if len(truth.memories) != len(public.bank.entries) or len(truth.queries) != len(public.queries):
        raise ValueError("Evaluator records do not match public stream")
    for memory, item in zip(public.bank.entries, truth.memories):
        if type(item) is not MemoryTruth or item.memory_id != memory.memory_id:
            raise ValueError("Evaluator memory identity mismatch")
        if item.true_output != clean_target(truth.mapping.weights, memory.features):
            raise ValueError("Evaluator memory target mismatch")
        if item.corrupted != (memory.stored_output != item.true_output):
            raise ValueError("Corruption labels disagree with stored outputs")
    for query, item in zip(public.queries, truth.queries):
        if type(item) is not QueryTruth or (item.stream_id, item.step_id) != (query.stream_id, query.step_id):
            raise ValueError("Evaluator query identity mismatch")
        if item.target != clean_target(truth.mapping.weights, query.features):
            raise ValueError("Evaluator query target mismatch")


def content_sha256(value: dict) -> str:
    return hashlib.sha256((canonical_json(value) + "\n").encode()).hexdigest()

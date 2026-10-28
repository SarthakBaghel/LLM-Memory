from dataclasses import asdict, replace
import json
import math
from pathlib import Path

import pytest

from umem.benchmark import (Family, generate_stream, load_generator_config, clean_target, validate_truth)
from umem.config import canonical_json, load_config
from umem.contracts import MemoryBank
from umem.stream_io import public_payload, evaluator_payload

ROOT = Path(__file__).resolve().parents[1]
CONFIG = load_config(ROOT / "configs/phase0.json")
GENERATOR = load_generator_config(ROOT / "configs/benchmark.json")


@pytest.fixture
def stream():
    return generate_stream(CONFIG.benchmark, GENERATOR, CONFIG.seeds, Family.DEVELOPMENT, 901, 50)


def test_generation_is_deterministic_and_policy_randomness_is_irrelevant(stream):
    again = generate_stream(CONFIG.benchmark, GENERATOR, replace(CONFIG.seeds, policy=42), Family.DEVELOPMENT, 901, 50)
    assert public_payload(stream.public) == public_payload(again.public)
    assert canonical_json(evaluator_payload(stream)) == canonical_json(evaluator_payload(again))
    assert stream.recipe_json == again.recipe_json


def test_independent_families_and_streams(stream):
    other = generate_stream(CONFIG.benchmark, GENERATOR, CONFIG.seeds, Family.EVALUATION, 901, 50)
    next_stream = generate_stream(CONFIG.benchmark, GENERATOR, CONFIG.seeds, Family.DEVELOPMENT, 902, 50)
    for candidate in (other, next_stream):
        assert stream.evaluator.mapping != candidate.evaluator.mapping
        assert stream.public.bank != candidate.public.bank
        assert {q.features for q in stream.public.queries}.isdisjoint(q.features for q in candidate.public.queries)


def test_targets_use_displayed_inputs_and_corruption_is_only_in_stored_outputs(stream):
    assert len(stream.public.bank.entries) == 24
    corrupted_count = 0
    for memory, truth in zip(stream.public.bank.entries, stream.evaluator.memories):
        displayed = tuple(float(f"{x:.3f}") for x in memory.features)
        assert displayed == memory.features
        assert truth.true_output == math.fsum(w*x for w, x in zip(stream.evaluator.mapping.weights, displayed))
        delta = memory.stored_output - truth.true_output
        if truth.corrupted:
            corrupted_count += 1
            assert abs(delta) == pytest.approx(3.0)
        else:
            assert delta == 0
    assert corrupted_count == 5
    assert sum(t.flip_feedback for t in stream.evaluator.queries) == 10
    assert len({q.features for q in stream.public.queries}) == 50
    assert {m.features for m in stream.public.bank.entries}.isdisjoint(q.features for q in stream.public.queries)
    for query, truth in zip(stream.public.queries, stream.evaluator.queries):
        assert truth.target == clean_target(stream.evaluator.mapping.weights, query.features)


def test_feedback_rate_changes_no_mapping_bank_inputs_or_targets(stream):
    exact = generate_stream(replace(CONFIG.benchmark, feedback_flip_rate=0), GENERATOR, CONFIG.seeds, Family.DEVELOPMENT, 901, 50)
    assert exact.public == stream.public
    assert exact.evaluator.mapping == stream.evaluator.mapping
    assert exact.evaluator.memories == stream.evaluator.memories
    assert [t.target for t in exact.evaluator.queries] == [t.target for t in stream.evaluator.queries]
    assert sum(t.flip_feedback for t in exact.evaluator.queries) == 0


def test_memory_corruption_changes_no_mapping_queries_or_feedback(stream):
    clean = generate_stream(replace(CONFIG.benchmark, corrupted_count=0), GENERATOR, CONFIG.seeds, Family.DEVELOPMENT, 901, 50)
    assert clean.evaluator.mapping == stream.evaluator.mapping
    assert clean.public.queries == stream.public.queries
    assert clean.evaluator.queries == stream.evaluator.queries
    assert [m.features for m in clean.public.bank.entries] == [m.features for m in stream.public.bank.entries]
    assert all(not t.corrupted for t in clean.evaluator.memories)


@pytest.mark.parametrize("rate,queries,expected", [(0, 100, 0), (0.2, 100, 20), (1, 7, 7), (0.1, 5, 1)])
def test_feedback_mask_has_exact_declared_rounding(rate, queries, expected):
    value = generate_stream(replace(CONFIG.benchmark, feedback_flip_rate=rate), GENERATOR, CONFIG.seeds, Family.DEVELOPMENT, 940, queries)
    assert sum(t.flip_feedback for t in value.evaluator.queries) == expected


def test_public_payload_excludes_evaluator_metadata_and_seed_provenance(stream):
    data = public_payload(stream.public)
    def all_keys(value):
        if isinstance(value, dict):
            for key, item in value.items():
                yield key
                yield from all_keys(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                yield from all_keys(item)
    assert not set(all_keys(data)) & {"weights", "target", "true_output", "corrupted", "flip_feedback", "recipe", "exogenous_seeds"}


def test_truth_correspondence_and_public_precision_are_enforced(stream):
    wrong = replace(stream.evaluator.queries[0], target=stream.evaluator.queries[0].target+1)
    with pytest.raises(ValueError, match="target mismatch"):
        validate_truth(stream.public, replace(stream.evaluator, queries=(wrong, *stream.evaluator.queries[1:])))
    with pytest.raises(ValueError, match="precision"):
        replace(stream.public, input_decimals=1)
    with pytest.raises(ValueError, match="overlap"):
        replace(stream.public, queries=(replace(stream.public.queries[0], features=stream.public.bank.entries[0].features),))


@pytest.mark.parametrize("updates", [{"input_std": 0}, {"weight_high": -3}, {"corruption_offset_multiplier": 1}, {"schema_version": 2}])
def test_invalid_generator_settings_rejected(updates):
    with pytest.raises(ValueError):
        replace(GENERATOR, **updates)


def test_nonpositive_query_count_rejected():
    with pytest.raises(ValueError):
        generate_stream(CONFIG.benchmark, GENERATOR, CONFIG.seeds, Family.DEVELOPMENT, 0, 0)

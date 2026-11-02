"""Reproduction on already seen data and counterfactual truth isolation."""
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys

import pytest

from umem.benchmark import Family
from umem.consistency import diagnostic as module
from umem.consistency.selector import FILTER_PARAMETERS
from umem.evaluation_contracts import HiddenMapping

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def config():
    return json.loads((ROOT / "configs/consistency/extension.json").read_text())


@pytest.fixture(scope="module")
def reproduced(config):
    return module.run_seen_diagnostic(config)


def test_reproduces_all_seen_banks_without_testing_a_model(reproduced, config):
    assert dict(FILTER_PARAMETERS) == config["filter"]
    assert reproduced["banks"] == reproduced["perfect_detection_banks"] == 20
    assert reproduced["fallback_banks"] == 0
    assert reproduced["local_numerical_queries"] == reproduced["local_numerical_successes"] == 2000
    assert reproduced["local_numerical_max_absolute_error"] < 1e-10
    assert reproduced["model_requests_added"] == 0 and reproduced["llm_improvement_tested"] is False
    assert reproduced["new_stream_ids_generated"] == []
    assert reproduced["stream_manifests_or_evaluator_sidecars_written"] is False
    for row in reproduced["streams"]:
        assert row["eligible_count"] == 19 and row["rejected_count"] == 5
        assert row["false_positive_rejections"] == row["false_negative_rejections"] == 0
        assert row["candidate_corrupted_selected_slots"] == 0
        assert row["baseline_geometry"]["selections"] == row["candidate_geometry"]["selections"] == 100


def test_hidden_mapping_labels_targets_and_feedback_do_not_change_prompts(monkeypatch, config, reproduced):
    actual_generate = module.generate_stream
    calls = []
    def altered(benchmark, generator, seeds, family, index, query_count):
        assert family is Family.DEVELOPMENT and 100 <= index <= 119 and query_count == 100
        calls.append(index)
        generated = actual_generate(benchmark, generator, seeds, family, index, query_count)
        altered_truth = replace(generated.evaluator,
            mapping=HiddenMapping(tuple(-w for w in generated.evaluator.mapping.weights)),
            memories=tuple(replace(m, true_output=m.true_output + 999.0, corrupted=not m.corrupted)
                           for m in generated.evaluator.memories),
            queries=tuple(replace(q, target=q.target + 999.0, flip_feedback=not q.flip_feedback)
                          for q in generated.evaluator.queries))
        return replace(generated, evaluator=altered_truth)
    monkeypatch.setattr(module, "generate_stream", altered)
    changed = module.run_seen_diagnostic(config)
    assert calls == list(range(100, 120))
    assert changed["local_numerical_successes"] == 0
    for first, second in zip(reproduced["streams"], changed["streams"], strict=True):
        assert first["mask_sha256"] == second["mask_sha256"]
        assert first["prompt_pairs_sha256"] == second["prompt_pairs_sha256"]
        assert first["perfect_corruption_detection"] is True and second["perfect_corruption_detection"] is False


def test_public_diagnostic_contains_no_targets_predictions_or_regression_weights(reproduced):
    def inspect(value):
        if isinstance(value, dict):
            assert not set(value) & {"weights", "target", "true_output", "prediction", "memories", "queries_raw"}
            for item in value.values():
                inspect(item)
        elif isinstance(value, list):
            for item in value:
                inspect(item)
    inspect(reproduced)


def test_phase81_cli_rejects_live_mode():
    result = subprocess.run([sys.executable, str(ROOT / "scripts/consistency/phase81.py"), "--live"],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 2 and "unrecognized arguments: --live" in result.stderr

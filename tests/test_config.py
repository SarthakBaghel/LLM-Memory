from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict
import json
from pathlib import Path

import pytest

from umem.config import from_dict, load_config

CONFIG = Path(__file__).resolve().parents[1] / "configs/phase0.json"


@pytest.fixture
def data():
    return json.loads(CONFIG.read_text())


def test_default_is_offline_and_has_no_model_or_credentials():
    config = load_config(CONFIG)
    assert config.benchmark.corrupted_count == 5
    assert config.budget.global_limit == 3000
    assert config.decoding.model_id is None
    with pytest.raises(ValueError):
        config.require_live()
    assert "api_key" not in json.dumps(asdict(config))
    with pytest.raises(FrozenInstanceError):
        config.budget.global_limit = 5000


@pytest.mark.parametrize("section,key,value", [
    ("benchmark", "bank_size", 5), ("benchmark", "bank_size", True),
    ("benchmark", "dimension", 0), ("benchmark", "retrieval_count", 25),
    ("benchmark", "corrupted_count", 25), ("benchmark", "corrupted_count", -1),
    ("benchmark", "feedback_flip_rate", 1.1), ("benchmark", "feedback_flip_rate", float("nan")),
    ("benchmark", "success_tolerance", 0), ("benchmark", "input_decimals", 20),
    ("decoding", "temperature", -0.1), ("decoding", "max_output_tokens", 0),
    ("decoding", "model_id", "unverified arbitrary prose"),
    ("policy", "candidate_pool_size", 5), ("policy", "reconsider_every", 0),
    ("policy", "reconsider_nearest", 25), ("policy", "suppression_probability", 0.5),
    ("policy", "restoration_probability", 1.1), ("policy", "utility_weight", -1),
    ("seeds", "mapping", -1), ("seeds", "policy", 2**64),
    ("budget", "global_limit", 3001), ("budget", "pilot_limit", 501),
    ("budget", "feasibility_limit", 41), ("budget", "global_limit", 100),
])
def test_invalid_configs_rejected(data, section, key, value):
    data[section][key] = value
    with pytest.raises(ValueError):
        from_dict(data)


def test_missing_seeds_and_unknown_fields_rejected_without_echo(data):
    del data["seeds"]["feedback"]
    with pytest.raises(ValueError):
        from_dict(data)
    secret = "AIza" + "x" * 35
    clean = json.loads(CONFIG.read_text())
    for payload in [dict(clean, api_key=secret), dict(clean, stage=secret)]:
        with pytest.raises(ValueError) as exc:
            from_dict(payload)
        assert secret not in str(exc.value)
    clean["decoding"]["model_id"] = "gemini-" + secret
    with pytest.raises(ValueError) as exc:
        from_dict(clean)
    assert secret not in str(exc.value)


def test_no_duplicate_json_keys(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"stage":"offline","stage":"main"}')
    with pytest.raises(ValueError, match="Duplicate"):
        load_config(path)


def test_hash_is_order_independent_and_changes_with_configuration(data):
    expected = from_dict(data).sha256
    assert from_dict(dict(reversed(list(data.items())))).sha256 == expected
    changed = deepcopy(data)
    changed["seeds"]["queries"] += 1
    assert from_dict(changed).sha256 != expected

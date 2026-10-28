from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from umem.benchmark import Family, generate_stream, load_generator_config
from umem.config import canonical_json, load_config
from umem.prepare import prepare
from umem.stream_io import (bundle_paths, export_bundle, load_evaluator_bundle,
                            load_public_stream, public_payload)

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "configs/phase0.json"
GENERATOR_PATH = ROOT / "configs/benchmark.json"
CONFIG = load_config(CONFIG_PATH)


@pytest.fixture
def stream():
    return generate_stream(CONFIG.benchmark, load_generator_config(GENERATOR_PATH), CONFIG.seeds, Family.DEVELOPMENT, 921, 10)


def test_export_is_byte_reproducible_across_roots_and_roundtrips(tmp_path, stream):
    first, second = tmp_path / "a", tmp_path / "b"
    seal_a = export_bundle(first, stream, 921)
    seal_b = export_bundle(second, stream, 921)
    assert seal_a == seal_b
    for key, path in bundle_paths(first, Family.DEVELOPMENT, 921).items():
        other = bundle_paths(second, Family.DEVELOPMENT, 921)[key]
        assert path.read_bytes() == other.read_bytes()
        if key != "seal":
            assert hashlib.sha256(path.read_bytes()).hexdigest() == seal_a[key+"_sha256"]
    assert load_public_stream(first, Family.DEVELOPMENT, 921) == stream.public
    assert load_evaluator_bundle(first, Family.DEVELOPMENT, 921) == stream
    private = bundle_paths(first, Family.DEVELOPMENT, 921)["evaluator"]
    assert private.stat().st_mode & 0o777 == 0o600
    assert private.parent.stat().st_mode & 0o777 == 0o700


def test_public_loader_never_opens_evaluator_sidecar(tmp_path, stream, monkeypatch):
    export_bundle(tmp_path, stream, 921)
    original = Path.read_text
    def public_only(self, *args, **kwargs):
        assert self.name != "evaluator.json", "Public loader accessed hidden truth"
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", public_only)
    assert load_public_stream(tmp_path, Family.DEVELOPMENT, 921) == stream.public


def test_existing_sealed_streams_cannot_be_overwritten(tmp_path, stream):
    export_bundle(tmp_path, stream, 921)
    before = {key: path.read_bytes() for key, path in bundle_paths(tmp_path, Family.DEVELOPMENT, 921).items()}
    with pytest.raises(FileExistsError):
        export_bundle(tmp_path, stream, 921)
    assert before == {key: path.read_bytes() for key, path in bundle_paths(tmp_path, Family.DEVELOPMENT, 921).items()}


@pytest.mark.parametrize("which", ["public", "evaluator"])
def test_tampered_content_is_detected(tmp_path, stream, which):
    export_bundle(tmp_path, stream, 921)
    path = bundle_paths(tmp_path, Family.DEVELOPMENT, 921)[which]
    value = json.loads(path.read_text())
    if which == "public":
        value["memories"][0]["stored_output"] += 1
    else:
        value["mapping"]["weights"][0] += 1
    path.write_text(canonical_json(value))
    with pytest.raises(ValueError, match="hash mismatch"):
        load_evaluator_bundle(tmp_path, Family.DEVELOPMENT, 921)


def test_seal_cannot_redirect_loader_to_an_arbitrary_file(tmp_path, stream):
    export_bundle(tmp_path, stream, 921)
    seal_path = bundle_paths(tmp_path, Family.DEVELOPMENT, 921)["seal"]
    seal = json.loads(seal_path.read_text())
    seal["evaluator_path"] = "../../some-other-file"
    seal_path.write_text(canonical_json(seal))
    with pytest.raises(ValueError, match="canonical"):
        load_public_stream(tmp_path, Family.DEVELOPMENT, 921)


def test_failed_publication_cleans_its_new_files_and_does_not_publish_seal(tmp_path, stream, monkeypatch):
    original = os.link
    def fail_seal(source, destination, *args, **kwargs):
        if str(destination).endswith(".seal.json"):
            raise OSError("synthetic publication failure")
        return original(source, destination, *args, **kwargs)
    monkeypatch.setattr(os, "link", fail_seal)
    with pytest.raises(OSError):
        export_bundle(tmp_path, stream, 921)
    assert not any(p.exists() for p in bundle_paths(tmp_path, Family.DEVELOPMENT, 921).values())


def test_symlink_destination_is_rejected(tmp_path, stream):
    outside = tmp_path / "outside"
    outside.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    (project / "manifests").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="symbolic"):
        export_bundle(project, stream, 921)
    assert not list(outside.iterdir())


def test_deterministic_content_across_fresh_processes_with_different_python_hash_seeds(tmp_path):
    code = '''
import sys
from pathlib import Path
from umem.benchmark import Family, generate_stream, load_generator_config
from umem.config import load_config, canonical_json
from umem.stream_io import export_bundle
config=load_config(Path(sys.argv[1]))
stream=generate_stream(config.benchmark,load_generator_config(Path(sys.argv[2])),config.seeds,Family.DEVELOPMENT,921,10)
print(canonical_json(export_bundle(Path(sys.argv[3]),stream,921)))
'''
    outputs = []
    for seed in ("1", "999"):
        result = subprocess.run([sys.executable, "-c", code, str(CONFIG_PATH), str(GENERATOR_PATH), str(tmp_path/seed)],
                                env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        outputs.append(result.stdout)
    assert outputs[0] == outputs[1]


def test_prepare_and_verify_are_offline_and_evaluation_has_no_diagnostics(tmp_path):
    # Use a separate test-only mapping seed; do not preview future evaluation-000.
    data = CONFIG.to_dict()
    data["seeds"]["mapping"] += 10000
    path = tmp_path / "test-config.json"
    path.write_text(json.dumps(data))
    result = prepare(tmp_path, path, GENERATOR_PATH, Family.DEVELOPMENT, 2, 5)
    assert result["gemini_attempts_added"] == result["gemini_dispatches_added"] == 0
    assert result["budget"]["reserved_units"] == 0
    verified = prepare(tmp_path, path, GENERATOR_PATH, Family.DEVELOPMENT, 2, 5, verify_only=True)
    assert verified == result
    with pytest.raises(FileExistsError):
        prepare(tmp_path, path, GENERATOR_PATH, Family.DEVELOPMENT, 2, 5)
    with pytest.raises(ValueError, match="seal-evaluation"):
        prepare(tmp_path, path, GENERATOR_PATH, Family.EVALUATION, 1, 5)
    evaluation = prepare(tmp_path, path, GENERATOR_PATH, Family.EVALUATION, 1, 5, seal_evaluation=True)
    assert evaluation["diagnostics"] == []
    assert evaluation["evaluation_diagnostics"] == "not generated"
    assert not (tmp_path / "reports/evaluation_diagnostics.json").exists()

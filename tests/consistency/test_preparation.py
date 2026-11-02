"""Preparation guardrails with isolated fixtures and no model access."""
import copy
import fcntl
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from umem.consistency.preparation import (
    BASELINE, CONFIG, PreparationError, deny_network, expected_config, inside,
    ledger_snapshot, load_config, original_worker_exclusion, prepare,
    private_inventory, read_json, stream_inventory, write_new,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def config_root(tmp_path):
    original = json.loads((ROOT / "reports/protocol_freeze.json").read_text())
    p = tmp_path / "reports/protocol_freeze.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(original))
    config = expected_config(original)
    p = tmp_path / CONFIG
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps(config))
    return tmp_path, config


@pytest.mark.parametrize("field,value", [
    (("decoding", "model_id"), "another-model"),
    (("runtime", "thinking_level"), "low"),
    (("accounting", "extension_attempt_cap"), 851),
    (("accounting", "maximum_attempts_per_episode"), 4),
    (("phase80", "allocation_activated"), True),
    (("filter", "seed_per_bank"), 1730),
    (("advancement", "minimum_mean_success_gain_percentage_points"), 0),
    (("scoring", "inclusive_absolute_error_tolerance"), True),
])
def test_rejects_scientific_budget_or_activation_drift(config_root, field, value):
    root, config = config_root
    altered = copy.deepcopy(config)
    altered[field[0]][field[1]] = value
    (root / CONFIG).write_text(json.dumps(altered))
    with pytest.raises(PreparationError, match="scientific configuration"):
        load_config(root)


def test_config_accepts_frozen_settings_and_rejects_unrecognized_live_switch(config_root):
    root, config = config_root
    assert load_config(root) == config
    config["live"] = True
    (root / CONFIG).write_text(json.dumps(config))
    with pytest.raises(PreparationError):
        load_config(root)


@pytest.mark.parametrize("text", ['{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}'])
def test_rejects_ambiguous_json(tmp_path, text):
    p = tmp_path / "bad.json"
    p.write_text(text)
    with pytest.raises(PreparationError):
        read_json(p)


def test_paths_cannot_escape_by_parent_absolute_or_symlink(tmp_path):
    for relative in ("../escape", str(tmp_path / "absolute")):
        with pytest.raises(PreparationError):
            inside(tmp_path, relative)
    (tmp_path / "link").symlink_to(tmp_path.parent, target_is_directory=True)
    with pytest.raises(PreparationError):
        inside(tmp_path, "link/escape")


def test_stream_inventory_excludes_all_previously_seen_streams(config_root):
    root, config = config_root
    p = root / "manifests/development/development-000.json"
    p.parent.mkdir(parents=True)
    p.write_text("{}")
    initial = stream_inventory(root, config)
    assert "development-000" in initial["seen_streams"]
    assert {f"development-{i:03d}" for i in range(100, 120)} <= set(initial["seen_streams"])
    assert not set(initial["reserved_streams"]) & set(initial["seen_streams"])
    p = root / "manifests/development/development-120.json"
    p.write_text("{}")
    with pytest.raises(PreparationError, match="already seen"):
        stream_inventory(root, config)


@pytest.mark.parametrize("relative", ["manifests/consistency/private/evaluation-003.sidecar.json",
                                     "runs/streams/evaluation/evaluation-003/evaluator.json"])
def test_stream_collision_in_private_or_extension_manifests_is_not_ignored(config_root, relative):
    root, config = config_root
    p = root / relative
    p.parent.mkdir(parents=True)
    p.write_text("{}")
    with pytest.raises(PreparationError, match="artifact already exists"):
        stream_inventory(root, config)


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "ledger.sqlite3"
    c = sqlite3.connect(path)
    c.executescript('''
      CREATE TABLE attempts(attempt_id TEXT PRIMARY KEY,status TEXT,request_sha256 TEXT);
      INSERT INTO attempts VALUES('fixture-1','succeeded','first-request');
      CREATE TABLE budget_metadata(singleton INTEGER PRIMARY KEY,global_limit INTEGER);
      INSERT INTO budget_metadata VALUES(1,3000);
      CREATE TABLE experiment_runs(run_id TEXT PRIMARY KEY,stage TEXT);
      INSERT INTO experiment_runs VALUES('fixture-run','main');
      CREATE TABLE runner_runs(run_id TEXT PRIMARY KEY,status TEXT);
      INSERT INTO runner_runs VALUES('fixture-run','completed');
      CREATE TABLE runner_episodes(run_id TEXT,step_id INTEGER,committed INTEGER);
      INSERT INTO runner_episodes VALUES('fixture-run',0,1);
      CREATE TABLE phase6_checkpoint(singleton INTEGER PRIMARY KEY,summary_json TEXT);
      INSERT INTO phase6_checkpoint VALUES(1,'{"status":"completed"}');
    ''')
    c.commit()
    c.close()
    return path


def test_readonly_snapshot_detects_same_count_attempt_tampering(ledger):
    raw = ledger.read_bytes()
    before = ledger_snapshot(ledger)
    assert ledger.read_bytes() == raw
    assert ledger_snapshot(ledger) == before
    c = sqlite3.connect(ledger)
    c.execute("UPDATE attempts SET request_sha256='different-request'")
    c.commit()
    c.close()
    after = ledger_snapshot(ledger)
    assert after["charged_attempts"] == before["charged_attempts"]
    assert after["logical_sha256"] != before["logical_sha256"]


def test_readonly_missing_ledger_is_never_created(tmp_path):
    path = tmp_path / "missing.sqlite3"
    with pytest.raises(sqlite3.OperationalError):
        ledger_snapshot(path)
    assert not path.exists()


def test_existing_original_worker_blocks_preparation(tmp_path):
    (tmp_path / "runs").mkdir()
    for name in ("phase6-worker.lock", "runner.lock"):
        (tmp_path / "runs" / name).touch()
    with (tmp_path / "runs/phase6-worker.lock").open("rb") as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(PreparationError, match="worker owns"):
            with original_worker_exclusion(tmp_path):
                pytest.fail("Entered while another worker owned the lock")
    with original_worker_exclusion(tmp_path):
        pass


def test_private_access_is_inventoried_without_reading_contents(tmp_path, monkeypatch):
    for name in (".cache/umem-secrets/gemini_api_key", ".cache/colab-state/ssh/id_ed25519"):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("private-fixture-value")
    real_open = Path.open
    def guarded_open(path, *args, **kwargs):
        assert ".cache" not in path.parts, "Credential contents were opened"
        return real_open(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", guarded_open)
    inventory = private_inventory(tmp_path)
    assert len(inventory["access_metadata_only"]) == 2
    assert inventory["credential_contents_read"] is False
    assert "private-fixture-value" not in json.dumps(inventory)


def test_preparation_never_overwrites_partial_baseline(tmp_path):
    p = tmp_path / BASELINE
    p.parent.mkdir(parents=True)
    p.write_text('{"keep":"original"}')
    with pytest.raises(PreparationError, match="Partial preparation"):
        prepare(tmp_path)
    assert p.read_text() == '{"keep":"original"}'


def test_write_once_inventory_is_private_and_refuses_replacement(tmp_path):
    write_new(tmp_path, "runs/consistency/fixture.json", {"initial": 1}, private=True)
    path = tmp_path / "runs/consistency/fixture.json"
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        write_new(tmp_path, "runs/consistency/fixture.json", {"replacement": 2}, private=True)
    assert json.loads(path.read_text()) == {"initial": 1}


def test_network_audit_hook_refuses_socket_events():
    for event in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.__new__"):
        with pytest.raises(PreparationError, match="Network is disabled"):
            deny_network(event, ())


def test_cli_cannot_accept_live_execution():
    result = subprocess.run([sys.executable, str(ROOT / "scripts/consistency/phase80.py"), "--live"],
                            text=True, capture_output=True, check=False)
    assert result.returncode == 2
    assert "unrecognized arguments: --live" in result.stderr

#!/usr/bin/env python3
"""Prepare and verify the extension offline, or explicitly run a frozen live stage."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from umem.consistency.accounting import ACTIVATION, BIRTH, JOURNAL, ExtensionJournal, load_authority
from umem.consistency.execution_freeze import (
    EXECUTION, SOURCE_SEAL, execution_record, paths, seal_streams, sealed_inputs, source_record,
    stream_ids, verify_freeze,
)
from umem.consistency.execution_mock import full_mock
from umem.consistency.preparation import (
    CONFIG, deny_network, file_hash, load_config, original_worker_exclusion, read_json, require, verify, write_new,
)
from umem.consistency.runner import ScientificInputs, replay, run_stage
from umem.provider import GeminiProvider
from umem.runtime import RuntimeConfig

MOCK_REPORT = "reports/consistency/phase83_mock.json"
REPORT = "reports/consistency/phase83_verification.json"


def prepare():
    if (ROOT / REPORT).exists():
        return offline()
    require(not any((ROOT / p).exists() for p in (SOURCE_SEAL, EXECUTION, MOCK_REPORT, ACTIVATION, JOURNAL, BIRTH)),
            "Partial preparation exists. Preserve it for review.")
    before = verify(ROOT)
    config = load_config(ROOT)
    with original_worker_exclusion(ROOT):
        sources = source_record(ROOT)
        mocked = full_mock(config)
        require(sources == source_record(ROOT), "Source changed during mock verification")
        require(not any(p.exists() for stream in stream_ids(config) for p in paths(ROOT, stream)),
                "Reserved stream files already exist")
        write_new(ROOT, MOCK_REPORT, mocked)
        write_new(ROOT, SOURCE_SEAL, sources)
        seal_streams(ROOT, config)
        write_new(ROOT, EXECUTION, execution_record(ROOT, config))
        verify_freeze(ROOT)
        _, baseline, execution = verify_freeze(ROOT)
        bindings = {**sources["sha256"], **execution["stream_files_sha256"]}
        for path in (SOURCE_SEAL, EXECUTION, MOCK_REPORT):
            bindings[path] = file_hash(ROOT / path)
        write_new(ROOT, ACTIVATION, {
            "version": "consistency-accounting-authority-v1", "mode": "live", "phase": "8.3",
            "activated": True, "namespace": execution["namespace"],
            "workspace": [ROOT.stat().st_dev, ROOT.stat().st_ino], "original_count": 1944,
            "original_files": baseline["ledger"]["file_sha256"], "config_sha256": file_hash(ROOT / CONFIG),
            "source_sha256": bindings,
        }, True)
    authority = load_authority(ROOT, execution["namespace"])
    public, truth = sealed_inputs(ROOT)
    with ExtensionJournal(authority, now=time.time, initialize=True):
        empty = replay(authority, ScientificInputs(config, public), truth)
        require(empty["extension_charged_attempts"] == empty["committed_predictions"] == 0,
                "Prepared journal is not empty")
        report = {"phase": "8.3", "status": "passed", "mock_report_sha256": file_hash(ROOT / MOCK_REPORT),
                  "execution_sha256": file_hash(ROOT / EXECUTION), "sealed_streams": 5,
                  "mock_predictions": mocked["committed_predictions"], "mock_attempts": mocked["mock_calls"],
                  "canonical_charged_attempts": before["canonical_charged_attempts"],
                  "original_frozen_sources_checked": before["original_frozen_sources_checked"],
                  "model_requests_added": 0, "production_journal_attempts": 0, "live_stage_started": False}
        write_new(ROOT, REPORT, report)
    return report


def offline():
    config, baseline, execution = verify_freeze(ROOT)
    report = read_json(ROOT / REPORT)
    require(report["status"] == "passed" and report["execution_sha256"] == file_hash(ROOT / EXECUTION)
            and report["mock_report_sha256"] == file_hash(ROOT / MOCK_REPORT), "Preparation evidence differs")
    authority = load_authority(ROOT, execution["namespace"])
    public, truth = sealed_inputs(ROOT)
    with original_worker_exclusion(ROOT):
        return replay(authority, ScientificInputs(config, public), truth)


def power_ready():
    battery = subprocess.check_output(["pmset", "-g", "batt"], text=True)
    lid = subprocess.check_output(["ioreg", "-r", "-k", "AppleClamshellState", "-d", "1"], text=True)
    require("AC Power" in battery and '"AppleClamshellState" = No' in lid,
            "Connect AC power and open the Mac lid before running a live batch")


def live(stage):
    config, baseline, execution = verify_freeze(ROOT)
    report = read_json(ROOT / REPORT)
    require(report["status"] == "passed" and report["execution_sha256"] == file_hash(ROOT / EXECUTION)
            and report["mock_report_sha256"] == file_hash(ROOT / MOCK_REPORT), "Preparation evidence differs")
    power_ready()
    authority = load_authority(ROOT, execution["namespace"])
    public, truth = sealed_inputs(ROOT)
    inputs = ScientificInputs(config, public)
    runtime = RuntimeConfig(**config["runtime"])
    with ExtensionJournal(authority, now=time.time) as journal:
        replay(authority, ScientificInputs(config, public), truth)
        while True:
            outcome = run_stage(journal, stage, inputs, truth,
                                lambda: GeminiProvider(ROOT / ".cache/umem-secrets/gemini_api_key", runtime))
            delay = outcome.get("wake", 0) - time.time()
            if outcome["status"] in {"paused", "retry_pending"} and outcome.get("reason") != "clock_reversed" and 0 < delay <= 60:
                time.sleep(delay)
            elif outcome["status"] in {"paused", "retry_pending"} and outcome.get("reason") != "clock_reversed" and delay <= 0:
                continue
            else:
                break
        audited = replay(authority, ScientificInputs(config, public), truth)
        if stage == "development" and outcome["status"] == "completed":
            from umem.consistency.accounting import development_decision
            decision = development_decision(journal.db, config, journal.descriptors())
            if decision["passed"]:
                journal.authorize_confirmation()
            outcome["development_decision"] = decision
        return {**outcome, "audit": audited}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--live", choices=("development", "confirmation"))
    args = parser.parse_args()
    if args.live:
        result = live(args.live)
    else:
        sys.addaudithook(deny_network)
        result = prepare() if args.prepare else offline()
    print(json.dumps(result, indent=2))
    return 2 if result.get("status") == "stopped" else 0


if __name__ == "__main__":
    raise SystemExit(main())

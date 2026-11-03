#!/usr/bin/env python3
"""Apply and execute the documented Phase 8.4 timestamp recovery."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from phase83 import power_ready
from umem.consistency.accounting import BIRTH, JOURNAL, PermanentStop, load_authority, need
from umem.consistency.execution_freeze import sealed_inputs, verify_freeze
from umem.consistency.preparation import canonical, deny_network, digest, file_hash, original_worker_exclusion, read_json, write_new
from umem.consistency.recovery84 import RecoveryJournal, amend
from umem.consistency.recovery84_replay import replay
from umem.consistency.runner import ScientificInputs, run_stage, schedule
from umem.evaluator import evaluate_response
from umem.provider import GeminiProvider, ProviderResponse
from umem.runtime import RuntimeConfig

PRIVATE = "runs/consistency/phase84-timestamp-recovery.json"
PUBLIC = "reports/consistency/phase84_recovery.json"
BACKUP = "runs/consistency/phase84-before-timestamp-recovery.sqlite3"
SOURCES = ("scripts/consistency/recover_phase84.py", "umem/consistency/recovery84.py",
           "umem/consistency/recovery84_audit.py", "umem/consistency/recovery84_replay.py")


def identify(authority):
    path = ROOT / JOURNAL
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        aid, stamp = db.execute("SELECT attempt_id,dispatched_unix FROM dispatches").fetchone()
        claim = json.loads(db.execute("SELECT payload_json FROM events WHERE kind='claim'").fetchone()[0])
        seq, head = db.execute("SELECT seq,sha256 FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        need(claim["attempt_id"] == aid and 0 < claim["at"] - stamp < .001, "Historical claim differs")
    return {"stop_seq": seq, "stop_sha256": head, "attempt_id": aid,
            "dispatch_time": stamp, "claim_time": claim["at"],
            "reason": "Phase 8.4 retry authorization after duplicate wall-clock reads"}


def test_copy(authority, amendment, config, public, truth, snapshot):
    with TemporaryDirectory(prefix="phase84-recovery-") as directory:
        root = Path(directory)
        for path in (JOURNAL, BIRTH, "runs/experiment-ledger.sqlite3", "runs/phase6-worker.lock",
                     "runs/runner.lock", "runs/consistency/worker.lock"):
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(snapshot if path == JOURNAL else ROOT / path, target)
        copy = replace(authority, root=root, mode="mock", bindings_json="{}")
        amend(copy, amendment, time.time)
        slot = schedule(config, "development")[0]
        with RecoveryJournal(copy, now=time.time, amendment=amendment) as journal:
            request, context = ScientificInputs(config, public).request(slot)
            journal.prepare_episode(slot.run_id, slot.step, request, context=context)
            attempt = journal.reserve(slot.run_id, slot.step)
            ticket = journal.dispatch(attempt)
            ticket.consume(request, copy.namespace)
            journal.save_response(attempt, ProviderResponse("0"))
            journal.commit(slot.run_id, slot.step, evaluate_response("0", truth(slot.stream, slot.step), 1))
            result = replay(copy, ScientificInputs(config, public), truth, amendment)
            need(result["extension_charged_attempts"] == 2 and result["development_committed"] == 1
                 and result["stages"]["development"]["extras"] == 1, "Recovery lost a charge")
            journal.stop("fixture_stop")
        with RecoveryJournal(copy, now=time.time, amendment=amendment) as journal:
            try:
                journal.reserve(slot.run_id, slot.step)
            except PermanentStop:
                pass
            else:
                raise RuntimeError("New stop was bypassed")


def prepare(authority, config, public, truth):
    need(not any((ROOT / p).exists() for p in (PRIVATE, PUBLIC)), "Recovery already prepared")
    with original_worker_exclusion(ROOT):
        amendment = identify(authority)
        # The original journal is idle and uses rollback journaling.
        need(not (ROOT / (JOURNAL + "-wal")).exists(), "Unexpected journal WAL")
        if (ROOT / BACKUP).exists():
            need(file_hash(ROOT / BACKUP) == file_hash(ROOT / JOURNAL), "Existing backup differs")
        else:
            with (ROOT / BACKUP).open("xb") as fd:
                (ROOT / BACKUP).chmod(0o600)
                fd.write((ROOT / JOURNAL).read_bytes())
    test_copy(authority, amendment, config, public, truth, ROOT / BACKUP)
    write_new(ROOT, PRIVATE, amendment, True)
    write_new(ROOT, PUBLIC, {
        "phase": "8.4", "recovery": "single recorded timestamp discrepancy",
        "authorization": "User requested retry after the documented integrity interruption",
        "stopped_snapshot_sha256": file_hash(ROOT / BACKUP), "amendment_sha256": digest(amendment),
        "source_sha256": {p: file_hash(ROOT / p) for p in SOURCES},
        "advancing_wall_clock_copy_test_passed": True, "later_permanent_stop_test_passed": True,
        "retained_ambiguous_attempts": 1, "global_charged_before_resume": 1945,
        "limits": {"development": 220, "development_extras": 20, "per_episode": 3, "global": 3000},
        "model_requests_added_by_preparation": 0,
    })


def bound(authority):
    public = read_json(ROOT / PUBLIC)
    amendment = read_json(ROOT / PRIVATE)
    need(digest(amendment) == public["amendment_sha256"]
         and file_hash(ROOT / BACKUP) == public["stopped_snapshot_sha256"], "Recovery evidence changed")
    bindings = json.loads(authority.bindings_json)
    bindings.update(public["source_sha256"])
    bindings.update({p: file_hash(ROOT / p) for p in (PRIVATE, PUBLIC)})
    authority = replace(authority, bindings_json=canonical(bindings))
    authority.check()
    return authority, amendment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--prepare", action="store_true")
    modes.add_argument("--apply", action="store_true")
    modes.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        sys.addaudithook(deny_network)
    config, _, execution = verify_freeze(ROOT)
    authority = load_authority(ROOT, execution["namespace"])
    public, truth = sealed_inputs(ROOT)
    if args.prepare:
        prepare(authority, config, public, truth)
        print(json.dumps(read_json(ROOT / PUBLIC), indent=2))
        return
    authority, amendment = bound(authority)
    if args.apply:
        need(file_hash(ROOT / JOURNAL) == file_hash(ROOT / BACKUP), "Stopped snapshot changed")
        amend(authority, amendment, time.time)
    if not args.live:
        with original_worker_exclusion(ROOT):
            result = replay(authority, ScientificInputs(config, public), truth, amendment)
    else:
        power_ready()
        with RecoveryJournal(authority, now=time.time, amendment=amendment) as journal:
            replay(authority, ScientificInputs(config, public), truth, amendment)
            inputs = ScientificInputs(config, public)
            while True:
                outcome = run_stage(journal, "development", inputs, truth, lambda: GeminiProvider(
                    ROOT / ".cache/umem-secrets/gemini_api_key", RuntimeConfig(**config["runtime"])))
                delay = outcome.get("wake", 0) - time.time()
                if outcome["status"] not in {"paused", "retry_pending"} or delay > 60 or outcome.get("reason") == "clock_reversed":
                    break
                time.sleep(max(0, delay))
            result = {**outcome, "audit": replay(authority, ScientificInputs(config, public), truth, amendment)}
            if outcome["status"] == "completed":
                from umem.consistency.accounting import development_decision
                decision = development_decision(journal.db, config, journal.descriptors())
                if decision["passed"]:
                    journal.authorize_confirmation()
                result["development_decision"] = decision
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

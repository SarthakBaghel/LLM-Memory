#!/usr/bin/env python3
"""Freeze, run, and summarize matched-replacement calibration."""
import argparse
from contextlib import closing
from dataclasses import asdict
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts/consistency"))

from recover_phase84 import bound
from umem.consistency.accounting import JOURNAL, load_authority, next_midnight, pacific_day
from umem.consistency.execution_freeze import sealed_inputs, verify_freeze
from umem.consistency.preparation import canonical, deny_network, digest, file_hash, original_worker_exclusion, read_json, require, write_new
from umem.consistency.recovery84_replay import replay
from umem.consistency.runner import ScientificInputs
from umem.config import DecodingConfig
from umem.provider import DispatchTicket, GeminiProvider, InferenceRequest, ProviderFailure
from umem.repair_pilot.benchmark import fixtures, prompt
from umem.repair_pilot.calibration import baseline, fit, matched, replace_one
from umem.repair_pilot.scorer import score
from umem.runtime import RuntimeConfig

CONFIG = "configs/repair_pilot/phase_b.json"
PHASE_B = "reports/repair_pilot/phase_b_verification.json"
PLAN = "reports/repair_pilot/phase_c_protocol.json"
DB = "runs/repair_pilot/ledger.sqlite3"
BIRTH = "runs/repair_pilot/ledger-birth.json"
RESULT = "reports/repair_pilot/phase_c_results.json"


def inputs():
    cfg = read_json(ROOT / CONFIG)
    prior = read_json(ROOT / PHASE_B)
    require(all(file_hash(ROOT / p) == h for p, h in prior["source_sha256"].items()), "Phase B source drift")
    tasks = fixtures()
    memory = [t for t in tasks if t.split == "memory"]
    calibration = [t for t in tasks if t.split == "calibration"]
    require(len(calibration) == 20, "Calibration size differs")
    decoding = DecodingConfig(cfg["model"], cfg["temperature"], cfg["max_output_tokens"])
    pairs, calls = [], []
    for index, task in enumerate(calibration):
        selected = baseline(task, memory)
        swap = matched(task, memory, selected)
        replacements = replace_one(selected, swap)
        options = (selected, replacements)
        requests = [InferenceRequest(prompt(task, ds, cfg), decoding, thinking_level=cfg["thinking_level"])
                    for ds in options]
        pairs.append({"task": task.task_id, "family": task.family, "slot": swap.position,
                      "baseline_ids": [d.task_id for d in selected],
                      "replacement_ids": [d.task_id for d in replacements], "features": swap.features,
                      "prompt_bytes": [len(r.prompt.encode()) for r in requests]})
        for arm in (range(2) if index % 2 == 0 else (1, 0)):
            calls.append((task, arm, requests[arm]))
    return cfg, pairs, calls


def context():
    cfg, pairs, calls = inputs()
    config, _, execution = verify_freeze(ROOT)
    authority, amendment = bound(load_authority(ROOT, execution["namespace"]))
    public, truth = sealed_inputs(ROOT)
    report = replay(authority, ScientificInputs(config, public), truth, amendment)
    require(report["aggregate_charged_attempts"] == 2122 and report["development_committed"] == 200
            and report["confirmation_committed"] == 0, "Prior usage differs")
    plan = {"phase": "C", "first_attempts": 40, "shared_pilot_extras": 20, "calibration_cap": 60,
            "pilot_cap": 150, "global_cap": 3000, "prior_charges": 2122,
            "prior_journal_sha256": file_hash(ROOT / JOURNAL), "namespace": execution["namespace"],
            "source_sha256": {p: file_hash(ROOT / p) for p in (
                CONFIG, PHASE_B, "scripts/repair_pilot/phase_c.py", "umem/repair_pilot/calibration.py")},
            "pairs": pairs, "request_keys": [r.fingerprint(execution["namespace"]) for _, _, r in calls]}
    return cfg, calls, authority, json.loads(canonical(plan))


def open_ledger(plan, *, initialize=False):
    if initialize:
        require(not (ROOT / DB).exists() and not (ROOT / BIRTH).exists(), "Ledger already initialized")
        write_new(ROOT, BIRTH, {"plan_sha256": digest(plan)}, True)
        fd = os.open(ROOT / DB, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    require((ROOT / DB).is_file() and read_json(ROOT / BIRTH)["plan_sha256"] == digest(plan),
            "Ledger or its birth record is missing or differs")
    db = sqlite3.connect((ROOT / DB).as_uri() + "?mode=rw", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA synchronous=FULL")
    if initialize:
        db.executescript("""
        CREATE TABLE identity(plan TEXT PRIMARY KEY);
        CREATE TABLE attempts(id INTEGER PRIMARY KEY, slot INTEGER NOT NULL, key TEXT NOT NULL,
            status TEXT NOT NULL, at REAL NOT NULL, bound INTEGER NOT NULL, error TEXT, response TEXT);
        CREATE TABLE control(id INTEGER PRIMARY KEY, wake REAL, stop TEXT);
        INSERT INTO control VALUES(1,NULL,NULL);
        """)
        with db:
            db.execute("INSERT INTO identity VALUES (?)", (digest(plan),))
    require(db.execute("SELECT plan FROM identity").fetchone()[0] == digest(plan), "Ledger identity differs")
    return db


def audit(db, plan):
    rows = db.execute("SELECT * FROM attempts ORDER BY id").fetchall()
    expected_slot = 0
    retries = 0
    used = 0
    previous_at = 0
    for row in rows:
        require(row["slot"] == expected_slot < 40 and row["key"] == plan["request_keys"][expected_slot]
                and row["at"] >= previous_at, "Attempt schedule differs")
        require(row["status"] in {"dispatched", "ambiguous", "failed", "saved"}, "Unknown attempt status")
        previous_at = row["at"]
        retries += used > 0
        used += 1
        require(used <= 3, "Episode attempt limit exceeded")
        if row["status"] == "saved":
            require(row["response"] is not None, "Saved response missing")
            expected_slot += 1
            used = 0
    require(len(rows) <= 60 and retries <= 20 and 2122 + len(rows) <= 3000, "Budget exceeded")
    return expected_slot, len(rows), retries


def pace(db, history, bound):
    while True:
        now = time.time()
        previous = [(r["dispatched_unix"], r["input_bound"]) for r in history]
        previous += [tuple(r) for r in db.execute("SELECT at,bound FROM attempts")]
        if sum(pacific_day(at) == pacific_day(now) for at, _ in previous) >= 450:
            with db:
                db.execute("UPDATE control SET wake=?", (next_midnight(now),))
            return False
        recent = [(at, b) for at, b in previous if at > now - 60]
        wake = max((at + 20 for at, _ in previous), default=now)
        if len(recent) >= 3 or sum(b for _, b in recent) + bound > 12000:
            wake = max(wake, min(at for at, _ in recent) + 60)
        if wake <= now:
            return True
        time.sleep(min(wake - now, 20))


def run(db, plan, cfg, calls, authority, provider):
    slot, _, _ = audit(db, plan)
    control = db.execute("SELECT * FROM control").fetchone()
    require(control["stop"] is None, "Calibration permanently stopped")
    if control["wake"] and time.time() < control["wake"]:
        return "quota_pause"
    with db:
        db.execute("UPDATE attempts SET status='ambiguous',error='interrupted' WHERE status='dispatched'")
        db.execute("UPDATE control SET wake=NULL")
    require(provider.namespace == plan["namespace"], "Provider namespace differs")
    history = authority.history()
    with closing(sqlite3.connect((ROOT / JOURNAL).as_uri() + "?mode=ro", uri=True)) as old:
        history.extend({"dispatched_unix": t, "input_bound": b}
                       for t, b in old.execute("SELECT dispatched_unix,input_bound FROM dispatches"))
    while slot < 40:
        slot, charged, extras = audit(db, plan)
        if slot == 40:
            break
        used = db.execute("SELECT COUNT(*) FROM attempts WHERE slot=?", (slot,)).fetchone()[0]
        if used >= 3 or charged >= 60 or (used and extras >= 20):
            with db:
                db.execute("UPDATE control SET stop='attempt_limit'")
            return "stopped"
        request = calls[slot][2]
        bound = len(request.prompt.encode()) + 128
        require(bound <= 12000, "Prompt exceeds input quota window")
        if not pace(db, history, bound):
            return "quota_pause"
        consumed = False
        attempt = None

        def claim():
            nonlocal consumed, attempt
            require(not consumed, "Ticket already consumed")
            authority.check()
            require(file_hash(ROOT / JOURNAL) == plan["prior_journal_sha256"], "Prior journal changed")
            with db:
                attempt = db.execute("INSERT INTO attempts(slot,key,status,at,bound) VALUES(?,?,'dispatched',?,?)",
                                     (slot, plan["request_keys"][slot], time.time(), bound)).lastrowid
            consumed = True

        try:
            response = provider.generate(request, DispatchTicket(provider.namespace, plan["request_keys"][slot], claim))
        except ProviderFailure as error:
            require(consumed, "Provider failure before ticket claim")
            category = error.category.value
            ambiguous = category in {"network", "timeout", "interrupted"}
            with db:
                db.execute("UPDATE attempts SET status=?,error=? WHERE id=?",
                           ("ambiguous" if ambiguous else "failed", category, attempt))
                if category == "daily_quota":
                    db.execute("UPDATE control SET wake=?", (max(next_midnight(time.time()),
                               time.time() + (error.retry_after or 0)),))
                elif category not in {"network", "timeout", "transient", "throttled", "interrupted"}:
                    db.execute("UPDATE control SET stop=?", (category,))
            if category == "daily_quota":
                return "quota_pause"
            if db.execute("SELECT stop FROM control").fetchone()[0]:
                return "stopped"
            time.sleep(max(1, error.retry_after or 0))
            continue
        require(consumed, "Provider returned without claiming a ticket")
        with db:
            db.execute("UPDATE attempts SET status='saved',response=?,bound=max(bound,?) WHERE id=?",
                       (canonical(asdict(response)), response.input_tokens or 0, attempt))
    return "completed"


def results(db, plan, cfg, calls):
    complete, charged, extras = audit(db, plan)
    require(complete == 40, "Calibration is incomplete")
    scores = {}
    for index, (task, arm, _) in enumerate(calls):
        row = db.execute("SELECT response FROM attempts WHERE slot=? AND status='saved'", (index,)).fetchone()
        scores[task.task_id, arm] = score(json.loads(row[0])["text"], task.cases, cfg["max_patch_bytes"])
    pairs = []
    for pair in plan["pairs"]:
        name = pair["task"]
        baseline_score, swap_score = scores[name, 0], scores[name, 1]
        pairs.append({"task": name, "baseline": baseline_score, "swap": swap_score,
                      "delta": swap_score["passed"]/swap_score["total"] - baseline_score["passed"]/baseline_score["total"]})
    return {"phase": "C", "status": "completed", "calibration_pairs": pairs,
            "charged_attempts": charged, "shared_extras_used": extras, "aggregate_charges": 2122 + charged,
            "selector": fit([p["features"] for p in plan["pairs"]], [p["delta"] for p in pairs])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--prepare", action="store_true")
    modes.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        sys.addaudithook(deny_network)
    with original_worker_exclusion(ROOT):
        cfg, calls, authority, plan = context()
        if args.prepare:
            require(not (ROOT / PLAN).exists(), "Protocol already frozen")
            write_new(ROOT, PLAN, plan)
            with closing(open_ledger(plan, initialize=True)):
                pass
            print("Frozen 20 calibration pairs and initialized an empty journal.")
            return
        require(read_json(ROOT / PLAN) == plan, "Frozen calibration plan differs")
        with closing(open_ledger(plan)) as db:
            if args.live:
                battery = subprocess.check_output(["pmset", "-g", "batt"], text=True)
                lid = subprocess.check_output(["ioreg", "-r", "-k", "AppleClamshellState", "-d", "1"], text=True)
                require("AC Power" in battery and '"AppleClamshellState" = No' in lid,
                        "Connect AC power and open the lid")
                provider = GeminiProvider(ROOT / ".cache/umem-secrets/gemini_api_key",
                                          RuntimeConfig(timeout_seconds=cfg["timeout_seconds"]))
                try:
                    outcome = run(db, plan, cfg, calls, authority, provider)
                finally:
                    provider.close()
                print(json.dumps({"outcome": outcome, "coverage_charges_extras": audit(db, plan)}))
            if audit(db, plan)[0] == 40:
                report = results(db, plan, cfg, calls)
                if (ROOT / RESULT).exists():
                    require(read_json(ROOT / RESULT) == report, "Calibration results differ")
                elif args.live:
                    write_new(ROOT, RESULT, report)
                print(json.dumps(report, indent=2))
            elif not args.live:
                print(json.dumps({"coverage_charges_extras": audit(db, plan)}))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Run the frozen matched-replacement difficulty screen."""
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
from umem.repair_pilot.calibration import baseline, matched, replace_one
from umem.repair_pilot.scorer import score
from umem.runtime import RuntimeConfig

from umem.repair_pilot.difficulty_fixtures import fixtures as harder_fixtures
from phase_c import pace

CONFIG = "configs/repair_pilot/phase_b.json"
PRIOR = "runs/repair_pilot/ledger.sqlite3"
PLAN = "reports/repair_pilot/difficulty_protocol.json"
DB = "runs/repair_pilot/difficulty.sqlite3"
BIRTH = "runs/repair_pilot/difficulty-birth.json"
RESULT = "reports/repair_pilot/difficulty_results.json"


def context():
    cfg = read_json(ROOT / CONFIG)
    phase_c = read_json(ROOT / "reports/repair_pilot/phase_c_results.json")
    require(phase_c["aggregate_charges"] == 2162 and phase_c["charged_attempts"] == 40, "Prior charges differ")
    phase_b = read_json(ROOT / "reports/repair_pilot/phase_b_verification.json")
    require(all(file_hash(ROOT / p) == h for p, h in phase_b["source_sha256"].items()), "Phase B source drift")
    config, _, execution = verify_freeze(ROOT)
    authority, amendment = bound(load_authority(ROOT, execution["namespace"]))
    public, truth = sealed_inputs(ROOT)
    prior = replay(authority, ScientificInputs(config, public), truth, amendment)
    require(prior["aggregate_charged_attempts"] == 2122 and prior["confirmation_committed"] == 0, "Prior usage differs")
    with closing(sqlite3.connect((ROOT / PRIOR).as_uri() + "?mode=ro", uri=True)) as old:
        require(old.execute("SELECT COUNT(*), SUM(status='saved') FROM attempts").fetchone() == (40, 40),
                "Calibration coverage differs")
    tasks = harder_fixtures()
    memory = [t for t in fixtures() if t.split == "memory"]
    families = {task.family for task, _ in tasks}
    require(len(tasks) == 12 and len(families) == 3
            and all(sum(t.family == f for t, _ in tasks) == 4 for f in families)
            and not families.intersection(t.family for t in fixtures()), "Development families differ")
    decoding = DecodingConfig(cfg["model"], cfg["temperature"], cfg["max_output_tokens"])
    calls, pairs = [], []
    for i, (task, partial) in enumerate(tasks):
        base = baseline(task, memory)
        swap = matched(task, memory, base)
        swapped = replace_one(base, swap)
        requests = [InferenceRequest(prompt(task, choices, cfg), decoding, thinking_level=cfg["thinking_level"])
                    for choices in (base, swapped)]
        pairs.append({"task": task.task_id, "family": task.family, "slot": swap.position,
                      "baseline_ids": [m.task_id for m in base], "swap_ids": [m.task_id for m in swapped],
                      "prompt_bytes": [len(r.prompt.encode()) for r in requests],
                      "relevance_delta": swap.features[0], "fixture_sha256": digest([asdict(task), partial])})
        calls.extend((task, arm, requests[arm]) for arm in ((0, 1) if i % 2 == 0 else (1, 0)))
    keys = [r.fingerprint(execution["namespace"]) for _, _, r in calls]
    require(len(set(keys)) == 24, "Expected 24 distinct requests")
    plan = {"scope": "Development difficulty screen", "first_attempts": 24, "extras": 4, "cap": 28,
            "per_episode_cap": 3, "prior_charges": 2162, "global_cap": 3000,
            "gate": {"baseline_solved_min": 3, "baseline_solved_max": 10,
                     "changed_test_scores_min": 3, "changed_families_min": 2, "valid_patches_per_arm_min": 11},
            "prior_journal_sha256": file_hash(ROOT / JOURNAL),
            "calibration_journal_sha256": file_hash(ROOT / PRIOR), "namespace": execution["namespace"],
            "source_sha256": {p: file_hash(ROOT / p) for p in (CONFIG,
                "scripts/repair_pilot/difficulty_screen.py", "scripts/repair_pilot/phase_c.py",
                "umem/repair_pilot/difficulty_fixtures.py", "umem/repair_pilot/calibration.py")},
            "pairs": pairs, "request_keys": keys}
    return cfg, calls, authority, json.loads(canonical(plan)), tasks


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
        require(row["slot"] == expected_slot < 24 and row["key"] == plan["request_keys"][expected_slot]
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
    require(len(rows) <= 28 and retries <= 4 and 2162 + len(rows) <= 3000, "Budget exceeded")
    return expected_slot, len(rows), retries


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
    with closing(sqlite3.connect((ROOT / PRIOR).as_uri() + "?mode=ro", uri=True)) as old:
        history.extend({"dispatched_unix": t, "input_bound": b}
                       for t, b in old.execute("SELECT at,bound FROM attempts"))
    while slot < 24:
        slot, charged, extras = audit(db, plan)
        if slot == 24:
            break
        used = db.execute("SELECT COUNT(*) FROM attempts WHERE slot=?", (slot,)).fetchone()[0]
        if used >= 3 or charged >= 28 or (used and extras >= 4):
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
            require(file_hash(ROOT / PRIOR) == plan["calibration_journal_sha256"], "Calibration journal changed")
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
    require(complete == 24, "Screen is incomplete")
    scores = {}
    for index, (task, arm, _) in enumerate(calls):
        row = db.execute("SELECT response FROM attempts WHERE slot=? AND status='saved'", (index,)).fetchone()
        scores[task.task_id, arm] = score(json.loads(row[0])["text"], task.cases, cfg["max_patch_bytes"])
    pairs = []
    for pair in plan["pairs"]:
        name = pair["task"]
        base, swap = scores[name, 0], scores[name, 1]
        pairs.append({"task": name, "family": pair["family"], "baseline": base, "swap": swap,
                      "test_delta": swap["passed"] - base["passed"]})
    changed = [p for p in pairs if p["test_delta"] and p["baseline"]["valid_patch"] and p["swap"]["valid_patch"]]
    valid = {arm: sum(p[arm]["valid_patch"] for p in pairs) for arm in ("baseline", "swap")}
    baseline_solved = sum(p["baseline"]["passed"] == p["baseline"]["total"] for p in pairs)
    swap_solved = sum(p["swap"]["passed"] == p["swap"]["total"] for p in pairs)
    changed_families = sorted({p["family"] for p in changed})
    gate = plan["gate"]
    return {"status": "completed", "development_gate_passed": (
                gate["baseline_solved_min"] <= baseline_solved <= gate["baseline_solved_max"]
                and len(changed) >= gate["changed_test_scores_min"]
                and len(changed_families) >= gate["changed_families_min"]
                and min(valid.values()) >= gate["valid_patches_per_arm_min"]),
            "valid_patches": valid,
            "baseline_solved": baseline_solved, "swap_solved": swap_solved,
            "changed_pairs": len(changed), "changed_families": changed_families,
            "pairs": pairs, "charged_attempts": charged, "extras_used": extras,
            "aggregate_charges": 2162 + charged}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--prepare", action="store_true")
    modes.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        sys.addaudithook(deny_network)
    with original_worker_exclusion(ROOT):
        cfg, calls, authority, plan, tasks = context()
        if args.prepare:
            require(not any((ROOT / p).exists() for p in (PLAN, DB, BIRTH)), "Preparation already exists")
            checks = []
            for task, partial in tasks:
                row = {"task": task.task_id}
                for name, source in (("buggy", task.buggy), ("partial", partial), ("reference", task.reference)):
                    row[name] = score(source, task.cases)
                    require(row[name]["valid_patch"], "Invalid fixture patch")
                require(row["reference"]["passed"] == len(task.cases)
                        and all(0 < row[k]["passed"] < len(task.cases) for k in ("buggy", "partial")),
                        "Fixture does not discriminate")
                require(row["buggy"]["passed"] < row["partial"]["passed"], "Partial fix does not improve test coverage")
                checks.append(row)
            plan["fixture_checks"] = checks
            write_new(ROOT, PLAN, plan)
            with closing(open_ledger(plan, initialize=True)):
                pass
            print("Frozen 12 pairs and verified buggy, partial, and reference repairs.")
            return
        frozen = read_json(ROOT / PLAN)
        plan["fixture_checks"] = frozen["fixture_checks"]
        require(frozen == plan, "Frozen screen differs")
        with closing(open_ledger(plan)) as db:
            if args.live:
                battery = subprocess.check_output(["pmset", "-g", "batt"], text=True)
                lid = subprocess.check_output(["ioreg", "-r", "-k", "AppleClamshellState", "-d", "1"], text=True)
                require("AC Power" in battery and '"AppleClamshellState" = No' in lid, "Connect AC power and open the lid")
                provider = GeminiProvider(ROOT / ".cache/umem-secrets/gemini_api_key",
                                          RuntimeConfig(timeout_seconds=cfg["timeout_seconds"]))
                try:
                    outcome = run(db, plan, cfg, calls, authority, provider)
                finally:
                    provider.close()
                print(json.dumps({"outcome": outcome, "coverage_charges_extras": audit(db, plan)}))
            if audit(db, plan)[0] == 24:
                report = results(db, plan, cfg, calls)
                if (ROOT / RESULT).exists():
                    require(read_json(ROOT / RESULT) == report, "Saved scores differ from replay")
                elif args.live:
                    write_new(ROOT, RESULT, report)
                print(json.dumps(report, indent=2))
            elif not args.live:
                print(json.dumps({"coverage_charges_extras": audit(db, plan)}))


if __name__ == "__main__":
    main()

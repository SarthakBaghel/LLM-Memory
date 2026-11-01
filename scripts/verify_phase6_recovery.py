#!/usr/bin/env python3
"""Original main audit plus the explicitly recorded one-query retry exception."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from phase6_recovery import STEP, TARGET, validate_amendment
from phase6_support import atomic_json
from verify_phase6 import audit, write_report
from umem.phase0 import deny_network
from umem.recovery import sha


def audit_recovery(root, *, simulation=False):
    # Both snapshots must cover the same completed frontier. A concurrent worker
    # is avoided by the CLI/automation worker lock; read-only snapshots remain
    # individually consistent for operational checks during a live request.
    base = audit(root, simulation=simulation)
    db = sqlite3.connect(f"file:{root / 'runs/experiment-ledger.sqlite3'}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN")
        p = validate_amendment(root, db)
        control = db.execute("SELECT * FROM phase6_recovery_dispatch WHERE identity=?", (sha(p),)).fetchone()
        groups = db.execute("""SELECT e.run_id,e.step_id,COUNT(*) n FROM episode_attempts e
            JOIN experiment_runs r ON r.run_id=e.run_id WHERE r.stage='main' GROUP BY e.run_id,e.step_id""").fetchall()
        violations = [dict(r) for r in groups if r["n"] > (4 if (r["run_id"], r["step_id"]) == (TARGET, STEP) else 3)]
        authorized_fourth = any(r["n"] == 4 and (r["run_id"], r["step_id"]) == (TARGET, STEP) for r in groups)
        original_errors = list(base["errors"])
        errors = [e for e in original_errors if not (e == "episode_attempt_limit" and authorized_fourth and not violations)]
        if violations:
            errors.append("amended_episode_attempt_limit")
        # Independent linkage validation above rejects a fifth attempt or a
        # fourth anywhere else; no other original audit check is waived.
        passed = not errors and all(not r["errors"] for r in base["runs"])
        base.update(version="phase6-amended-integrity-v1", errors=errors, integrity_passed=passed,
            status="completed" if passed and base["committed_predictions"] == 2400 else "incomplete" if passed else "integrity_failed",
            original_protocol_errors=original_errors,
            recovery_amendment={"identity": sha(p), "target": p["target"], "ordinary_attempt_limit": 3,
                                "target_attempt_limit": 4, "authorized_extra_attempt_present": authorized_fourth,
                                "outcome": control["outcome"], "all_other_original_checks_retained": True})
        return base
    finally:
        db.close()


def write_amended_report(root, result):
    # The current coverage report is clearly labeled with its amendment. The
    # original scientific/execution protocol and pre-recovery evidence stay intact.
    write_report(root, result)
    atomic_json(root / "reports/phase6_recovery_verification.json", result)
    path = root / "reports/phase6_verification.md"
    note = ("\n## Recorded single-query retry amendment\n\n"
            "The user authorized one additional attempt for evaluation-001 / exact / utility-UCB, query 18 only. "
            "That episode has a maximum of four linked attempts; every other episode retains three. "
            "The original three charges, 429 saved records, run manifests, model/prompt/settings, quotas, and shared/global caps are preserved. "
            "The original-rule deviation is retained as `original_protocol_errors` in the amended JSON; it is not silently discarded.\n\n"
            f"Recovery control: `{result['recovery_amendment']}`.\n\n"
            "Resume with `scripts/continue_phase6.py --live`; audit with `scripts/verify_phase6_recovery.py`. "
            "The original verifier remains unchanged and will flag the explicitly amended fourth attempt.\n")
    text = path.read_text().replace("scripts/run_phase6.py --live", "scripts/continue_phase6.py --live")
    text = text.replace("scripts/verify_phase6.py", "scripts/verify_phase6_recovery.py")
    path.write_text(text + note)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    result = audit_recovery(ROOT)
    write_amended_report(ROOT, result)
    print(json.dumps({k: result[k] for k in ("status", "integrity_passed", "committed_predictions", "cumulative_requests", "errors", "recovery_amendment")}))
    return 0 if result["integrity_passed"] and (not args.require_complete or result["status"] == "completed") else 2


if __name__ == "__main__":
    raise SystemExit(main())

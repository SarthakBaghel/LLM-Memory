#!/usr/bin/env python3
"""Original replay with exactly the four individually authorized retry exceptions."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import phase6_recovery as first
import phase6_recovery2 as second
import phase6_recovery3 as third
import phase6_recovery4 as fourth
from phase6_support import atomic_json
from verify_phase6 import audit, write_report
from umem.phase0 import deny_network
from umem.recovery import sha


def audit_recovery(root, *, simulation=False):
    base = audit(root, simulation=simulation)
    db = sqlite3.connect(f"file:{root / 'runs/experiment-ledger.sqlite3'}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN")
        plans = [first.validate_amendment(root, db), second.validate_amendment(root, db), third.validate_amendment(root, db), fourth.validate_amendment(root, db)]
        allowed = {(first.TARGET, first.STEP), (second.TARGET, second.STEP), (third.TARGET, third.STEP), (fourth.TARGET, fourth.STEP)}
        groups = db.execute("""SELECT e.run_id,e.step_id,COUNT(*) n FROM episode_attempts e
            JOIN experiment_runs r ON r.run_id=e.run_id WHERE r.stage='main' GROUP BY e.run_id,e.step_id""").fetchall()
        violations = [dict(r) for r in groups if r["n"] > (4 if (r["run_id"], r["step_id"]) in allowed else 3)]
        present = {(r["run_id"], r["step_id"]) for r in groups if r["n"] == 4 and (r["run_id"], r["step_id"]) in allowed}
        original = list(base["errors"])
        errors = [e for e in original if not (e == "episode_attempt_limit" and present and not violations)]
        if violations:
            errors.append("amended_episode_attempt_limit")
        amendments = []
        for module, plan, table in ((first, plans[0], "phase6_recovery_dispatch"),
                                    (second, plans[1], "phase6_recovery2_dispatch"),
                                    (third, plans[2], "phase6_recovery3_dispatch"),
                                    (fourth, plans[3], "phase6_recovery4_dispatch")):
            control = db.execute(f"SELECT * FROM {table} WHERE identity=?", (sha(plan),)).fetchone()
            amendments.append({"identity": sha(plan), "target": plan["target"], "ordinary_attempt_limit": 3,
                "target_attempt_limit": 4, "authorized_extra_attempt_present": (module.TARGET, module.STEP) in present,
                "outcome": control["outcome"], "all_other_original_checks_retained": True})
        passed = not errors and all(not r["errors"] for r in base["runs"])
        base.update(version="phase6-amended-integrity-v4", errors=errors, integrity_passed=passed,
            status="completed" if passed and base["committed_predictions"] == 2400 else "incomplete" if passed else "integrity_failed",
            original_protocol_errors=original, recovery_amendment=amendments[3], recovery_amendments=amendments)
        return base
    finally:
        db.close()


def write_amended_report(root, result):
    write_report(root, result)
    atomic_json(root / "reports/phase6_recovery4_verification.json", result)
    path = root / "reports/phase6_verification.md"
    text = path.read_text().replace("scripts/run_phase6.py --live", "scripts/continue_phase6_v4.py --live")
    text = text.replace("scripts/verify_phase6.py", "scripts/verify_phase6_recovery4.py")
    note = ("\n## Four recorded single-query retry amendments\n\n"
            "The user separately authorized one fourth attempt for evaluation-001 / exact / utility-UCB, query 18, "
            "evaluation-000 / exact / reversible, query 43, evaluation-002 / exact / reversible, query 52, "
            "and evaluation-000 / noisy / reversible, query 92. Only those four episodes have a maximum of four linked attempts; "
            "every other episode retains three. No fifth attempt is authorized. Original charges, earlier saved records, "
            "manifests, model/prompt/settings, quotas and shared/global caps are preserved.\n\n"
            "The original three-attempt-rule deviation is explicitly retained under `original_protocol_errors`. "
            "No other original audit check is waived. Main performance analysis remains deferred to Phase 7.\n\n"
            f"Recorded controls: `{result['recovery_amendments']}`.\n\n"
            "Resume with `scripts/continue_phase6_v4.py --live`; audit with `scripts/verify_phase6_recovery4.py`.\n")
    path.write_text(text + note)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    result = audit_recovery(ROOT)
    write_amended_report(ROOT, result)
    print(json.dumps({k: result[k] for k in ("status", "integrity_passed", "committed_predictions", "cumulative_requests", "errors", "recovery_amendments")}))
    return 0 if result["integrity_passed"] and (not args.require_complete or result["status"] == "completed") else 2


if __name__ == "__main__":
    raise SystemExit(main())

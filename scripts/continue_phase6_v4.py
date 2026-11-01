#!/usr/bin/env python3
"""Apply the fourth single-query recovery once, then resume the unchanged main grid."""
import argparse
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from phase6_recovery4 import STEP, TARGET, prepare_amendment, recover_once
from phase6_support import (checkpoint, install_main_guard, load_frozen_main, main_worker_lock, make_runners,
                            prepare_execution, run_batch)
from verify_phase6_recovery4 import audit_recovery, write_amended_report
from umem.budget import open_project_ledger
from umem.provider import GeminiProvider
from umem.recovery import sha
from umem.storage import WriterBusy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--recovery-only", action="store_true")
    parser.add_argument("--max-new-attempts", type=int, help="Hard cap on new reservations in this invocation, including recovery/retries")
    args = parser.parse_args()
    if args.max_new_attempts is not None and args.max_new_attempts < 1:
        parser.error("New-attempt cap must be positive")
    frozen, config, runtime, quotas, streams = load_frozen_main(ROOT)
    with open_project_ledger(ROOT, config.budget) as ledger:
        try:
            with main_worker_lock(ledger.path.parent):
                execution = prepare_execution(ROOT, ledger, frozen)
                amendment = prepare_amendment(ROOT, ledger)
                checked = audit_recovery(ROOT)
                if not checked["integrity_passed"]:
                    write_amended_report(ROOT, checked)
                    print(json.dumps({"status": "stopped", "reason": "amended_integrity_failed", "errors": checked["errors"]})); return 2
                if not args.live:
                    print(json.dumps({"status": "prepared", "additional_attempt_limit": 1,
                                      "requests_added": 0, "not_before_unix": amendment["not_before_unix"]})); return 0
                episode = ledger.db.execute("SELECT committed FROM runner_episodes WHERE run_id=? AND step_id=?", (TARGET, STEP)).fetchone()
                prior = checked["checkpoint"]
                target_row = ledger.db.execute("SELECT state_json,status FROM runner_runs WHERE run_id=?", (TARGET,)).fetchone()
                if episode[0] and checked["recovery_amendment"]["outcome"] != "completed":
                    ledger.db.execute("UPDATE phase6_recovery4_dispatch SET outcome='completed' WHERE identity=?", (sha(amendment),))
                    checked["recovery_amendment"]["outcome"] = "completed"
                if (episode[0] and prior and prior["status"] == "stopped" and prior["reason"] == "attempt_limit"
                        and prior["active_run"] == TARGET and target_row["status"] != "stopped"
                        and json.loads(target_row["state_json"])["step"] == STEP + 1):
                    prior = checkpoint(ROOT, ledger, status="batch_complete", reason="recovered_checkpoint_after_interruption")
                if checked["recovery_amendment"]["outcome"] == "exhausted":
                    print(json.dumps({"status": "stopped", "reason": "one_shot_recovery_exhausted"})); return 2
                if episode[0] and (args.recovery_only or prior and prior["status"] in {"paused", "stopped", "completed"}):
                    if args.recovery_only or prior["status"] in {"stopped", "completed"} or (prior["wake_at_unix"] or 0) > time.time():
                        print(json.dumps({"status": "recovery_already_applied", "checkpoint": prior})); return 0 if args.recovery_only or prior["status"] == "completed" else 2
                if not episode[0] and time.time() < amendment["not_before_unix"]:
                    print(json.dumps({"status": "paused", "reason": "recovery_cooldown", "wake_at_unix": amendment["not_before_unix"]})); return 2
                stub = SimpleNamespace(namespace=execution["provider_namespace"], is_mock=False)
                runners = make_runners(ledger, frozen, execution, config, runtime, quotas, streams, stub)
                install_main_guard(ledger, execution)
                invocation_start = ledger.summary().reserved_units
                provider = GeminiProvider(ROOT / ".cache/umem-secrets/gemini_api_key", runtime)
                try:
                    for runner in runners.values():
                        runner.provider = provider
                    if not episode[0]:
                        result = recover_once(ROOT, ledger, runners[TARGET])
                        print(json.dumps({k: result.get(k) for k in ("status", "reason", "wake_at_unix", "committed_predictions")}), flush=True)
                        checked = audit_recovery(ROOT); write_amended_report(ROOT, checked)
                        if result["status"] != "batch_complete" or not checked["integrity_passed"]:
                            return 2
                    if args.recovery_only:
                        return 0
                    remaining = None if args.max_new_attempts is None else args.max_new_attempts - (ledger.summary().reserved_units - invocation_start)
                    if remaining is not None and remaining <= 0:
                        result = checkpoint(ROOT, ledger, status="batch_complete", reason="invocation_request_cap")
                    else:
                        result = run_batch(ROOT, ledger, runners, max_new_attempts=remaining,
                                           emit=lambda r: print(json.dumps(r), flush=True))
                    checked = audit_recovery(ROOT); write_amended_report(ROOT, checked)
                    print(json.dumps({k: result.get(k) for k in ("status", "reason", "wake_at_unix", "committed_predictions")}), flush=True)
                    return 0 if result["status"] in {"completed", "batch_complete"} and checked["integrity_passed"] else 2
                finally:
                    provider.close()
        except WriterBusy:
            print(json.dumps({"status": "busy", "reason": "another_worker_owns_ledger"})); return 3


if __name__ == "__main__":
    raise SystemExit(main())

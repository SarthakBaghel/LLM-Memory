#!/usr/bin/env python3
"""Prepare or resume the frozen main grid; daily pauses never reset state."""
import argparse
from importlib.metadata import version
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from phase6_support import (checkpoint, install_main_guard, load_frozen_main, main_worker_lock,
                            make_runners, prepare_execution, run_batch)
from umem.budget import open_project_ledger
from umem.provider import GeminiProvider
from umem.storage import WriterBusy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--prefix", type=int, default=100, help="Target query prefix in every run, 1..100")
    parser.add_argument("--max-new-attempts", type=int, help="Optional per-invocation physical request cap")
    args = parser.parse_args()
    if not 1 <= args.prefix <= 100 or (args.max_new_attempts is not None and args.max_new_attempts < 1):
        parser.error("Invalid prefix or physical request cap")
    frozen, config, runtime, quotas, streams = load_frozen_main(ROOT)
    with open_project_ledger(ROOT, config.budget) as ledger:
        try:
            with main_worker_lock(ledger.path.parent):
                execution = prepare_execution(ROOT, ledger, frozen)
                stub = SimpleNamespace(namespace=f"gemini-developer-v1beta:google-genai-{version('google-genai')}:adapter-v1", is_mock=False)
                runners = make_runners(ledger, frozen, execution, config, runtime, quotas, streams, stub)
                install_main_guard(ledger, execution)
                prior = ledger.db.execute("SELECT summary_json FROM phase6_checkpoint WHERE singleton=1").fetchone()
                prior = json.loads(prior[0]) if prior else None
                if not args.live:
                    print(json.dumps({"status": "prepared", "runs": 24, "planned_predictions": 2400,
                                      "requests_added": 0, "budget": vars_summary(ledger)})); return 0
                if prior and prior["status"] == "paused" and (prior["wake_at_unix"] or 0) > time.time():
                    print(json.dumps(prior)); return 2
                if prior and prior["status"] == "stopped":
                    print(json.dumps(prior)); return 2
                if prior and prior["status"] == "completed":
                    print(json.dumps(prior)); return 0
                provider = GeminiProvider(ROOT / ".cache/umem-secrets/gemini_api_key", runtime)
                try:
                    for runner in runners.values():
                        runner.provider = provider
                    result = run_batch(ROOT, ledger, runners, prefix=args.prefix, max_new_attempts=args.max_new_attempts,
                                       emit=lambda r: print(json.dumps(r), flush=True))
                    print(json.dumps(result), flush=True)
                    return 0 if result["status"] in {"completed", "batch_complete"} else 2
                finally:
                    provider.close()
        except WriterBusy:
            print(json.dumps({"status": "busy", "reason": "another_worker_owns_ledger"})); return 3


def vars_summary(ledger):
    from dataclasses import asdict
    return asdict(ledger.summary())


if __name__ == "__main__":
    raise SystemExit(main())

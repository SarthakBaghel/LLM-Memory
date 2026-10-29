#!/usr/bin/env python3
"""Explicit --live runs the frozen recovery; defaults to offline tests."""
import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from umem.budget import BudgetExceeded, open_project_ledger
from umem.config import canonical_json, load_config
from umem.provider import GeminiProvider
from umem.recovery import MODELS, RecoverySession, file_hash, recovery_design, write_recovery_report
from umem.runtime import Quotas, RuntimeConfig
from umem.storage import writer_lock


def freeze_plan(root, proposed):
    path = root / "runs/phase4-recovery-plan.json"
    if path.exists():
        saved = json.loads(path.read_text())
        if canonical_json(saved) != canonical_json(proposed):
            raise ValueError("Frozen recovery protocol changed")
        return saved
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(canonical_json(proposed)+"\n")
        handle.flush(); os.fsync(handle.fileno())
    return proposed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--prepare", action="store_true", help="Freeze protocol without credentials or dispatch")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    if not any((args.live, args.prepare, args.report_only)):
        import subprocess
        return subprocess.call([sys.executable, "-m", "pytest", "-q", "tests/test_recovery.py"], cwd=ROOT)
    config = load_config(ROOT / "configs/phase0.json")
    quotas = {model: Quotas(**data) for model, data in json.loads((ROOT / "configs/quotas-recovery.local.json").read_text()).items()}
    if set(quotas) != set(MODELS):
        raise ValueError("Both model-specific quota records are required")
    with open_project_ledger(ROOT, config.budget) as ledger, writer_lock(ledger.path.parent):
        proposed = recovery_design(ROOT, quotas)
        plan = freeze_plan(ROOT, proposed)
        namespace = f"gemini-developer-v1beta:google-genai-{version('google-genai')}:adapter-v1"
        provider = SimpleNamespace(namespace=namespace, is_mock=False)
        session = RecoverySession(ledger, provider, plan)
        if args.prepare or args.report_only or session.next_probe() is None:
            result = write_recovery_report(ROOT, session)
            print(json.dumps({k: result[k] for k in ("decision", "selected_model", "budget")}))
            return 0
        provider = GeminiProvider(ROOT / ".cache/umem-secrets/gemini_api_key", RuntimeConfig(**plan["runtime"]))
        session.provider = provider
        try:
            last_pause = None
            while (probe := session.next_probe()) is not None:
                try:
                    result = session.call(probe)
                except BudgetExceeded:
                    print(json.dumps({"status": "stopped", "reason": "cumulative_request_ceiling"}), flush=True)
                    break
                pause = (probe["probe_id"], result.get("wake_at")) if result["status"] == "paused" else None
                if pause is None or pause != last_pause:
                    print(json.dumps({"model": probe["model"], **result}), flush=True)
                    write_recovery_report(ROOT, session)
                last_pause = pause
                if result["status"] == "paused":
                    delay = result["wake_at"] - time.time() if result["wake_at"] is not None else None
                    if delay is None or delay > 60:
                        break
                    time.sleep(max(0., min(delay, 10.)))
            result = write_recovery_report(ROOT, session)
            print(json.dumps({k: result[k] for k in ("decision", "selected_model", "budget")}), flush=True)
        finally:
            provider.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Default offline verification; --live explicitly enables capped real probes."""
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
from umem.feasibility import ProbeSession, design, probes, write_report
from umem.provider import GeminiProvider
from umem.runtime import Quotas, RuntimeConfig, load_record
from umem.storage import writer_lock


def next_probe(session):
    """First accessible model wins; accuracy never selects a model."""
    records = session.records()
    successful = next((r["model"] for r in records if r["label"] == "access" and r["status"] == "succeeded"), None)
    if successful is None:
        for model in session.plan["candidates"]:
            old = next((r for r in records if r["model"] == model and r["label"] == "access"), None)
            if old is None or old["status"] in {"reserved", "dispatched"}:
                return model, probes(session.plan, "basics")[0]
            failure = old["failure"] or {}
            # A missing model or explicit zero entitlement can justify trying
            # the next prespecified free model. Never bypass a daily/RPM cap.
            unavailable = failure.get("status_code") == 404 or any(q[1] == 0 for q in failure.get("quota_evidence", []))
            if not unavailable:
                return None
        return None
    for probe in probes(session.plan, "basics")[1:] + probes(session.plan, "comparisons"):
        old = next((r for r in records if r["model"] == successful and r["label"] == probe.label), None)
        if old is None or old["status"] in {"reserved", "dispatched"}:
            return successful, probe
        if old["status"] != "succeeded":
            return None
        from umem.evaluator import parse_prediction
        if parse_prediction(old["response"]["text"]).error is not None:
            return None
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--run", action="store_true", help="Run until complete or stopped, respecting persistent pacing")
    parser.add_argument("--report-only", action="store_true", help="Read stored responses without constructing a Gemini client")
    args = parser.parse_args()
    if not args.live:
        import subprocess
        return subprocess.call([sys.executable, "-m", "pytest", "-q", "tests/test_feasibility.py"], cwd=ROOT)
    config = load_config(ROOT / "configs/phase0.json")
    with open_project_ledger(ROOT, config.budget) as ledger, writer_lock(ledger.path.parent):
        plan_path = ROOT / "runs/feasibility-plan.json"
        proposed = design(ROOT)
        if plan_path.exists():
            plan = json.loads(plan_path.read_text())
            if canonical_json(plan) != canonical_json(proposed):
                raise ValueError("Prespecified feasibility design changed; no new live calls")
        else:
            fd = os.open(plan_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "w") as handle:
                handle.write(canonical_json(proposed) + "\n")
                handle.flush(); os.fsync(handle.fileno())
            plan = proposed
        namespace = f"gemini-developer-v1beta:google-genai-{version('google-genai')}:adapter-v1"
        # Report-only and already-completed runs never open the credential.
        placeholder = SimpleNamespace(namespace=namespace, is_mock=False)
        quota_path = ROOT / "configs/quotas.local.json"
        verified_quotas = load_record(quota_path, Quotas) if quota_path.exists() else None
        session = ProbeSession(ledger, placeholder, plan, verified_quotas=verified_quotas)
        if args.report_only or next_probe(session) is None:
            result = write_report(ROOT, session)
            print(json.dumps({k: result[k] for k in ("decision", "model_id", "budget")}))
            return 0
        provider = GeminiProvider(ROOT / ".cache/umem-secrets/gemini_api_key", RuntimeConfig())
        session.provider = provider
        try:
            last_pause = None
            while (item := next_probe(session)) is not None:
                try:
                    result = session.call(*item)
                except BudgetExceeded:
                    print(json.dumps({"status": "stopped", "reason": "cumulative_request_ceiling"}), flush=True)
                    break
                pause_key = (item[0], item[1].label, result.get("wake_at")) if result["status"] == "paused" else None
                if pause_key is None or pause_key != last_pause:
                    print(json.dumps({"model": item[0], "probe": item[1].label, **result}), flush=True)
                    write_report(ROOT, session)
                last_pause = pause_key
                if not args.run:
                    break
                if result["status"] == "paused":
                    if result["wake_at"] is None or result["wake_at"] - time.time() > 60:
                        break
                    # Short sleeps keep progress observable and are interruptible.
                    time.sleep(max(0., min(10., result["wake_at"] - time.time())))
            summary = write_report(ROOT, session)
            print(json.dumps({k: summary[k] for k in ("decision", "model_id", "budget")}), flush=True)
        finally:
            provider.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

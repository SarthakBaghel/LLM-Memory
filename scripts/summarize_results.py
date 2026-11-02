#!/usr/bin/env python3
"""Audit the completed private study, export sanitized data, and analyze offline."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from umem.analysis import analyze_public, require
from umem.phase0 import deny_network
from phase6_support import main_worker_lock
from phase7_support import build_bundle, export_input, ledger_fingerprint, write_artifacts, write_json


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    sys.addaudithook(deny_network)
    with main_worker_lock(ROOT/"runs"):
        before = ledger_fingerprint(ROOT)
        payload = export_input(ROOT)
        result = analyze_public(payload)
        out = ROOT/"reports"
        write_json(out/"phase7_input.json", payload)
        write_artifacts(out, payload, result)
        build_bundle(ROOT, out)
        require(before == ledger_fingerprint(ROOT), "Read-only analysis changed the production ledger")
        write_json(out/"phase7_analysis_audit.json", {"integrity_passed":True,"phase6_completion_gate_passed":True,
            "all_2400_selections_scores_events_states_replayed":True,"production_ledger_unchanged":True,
            "production_ledger_fingerprints":before,"model_requests_added":0,"raw_response_text_exported":False})
    print(json.dumps({"phase7":"analyzed","primary":result["contrasts"]["primary_noisy"],"model_requests_added":0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

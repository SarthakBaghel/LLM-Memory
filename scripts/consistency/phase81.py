#!/usr/bin/env python3
"""Offline Phase 8.1 verification and seen-development diagnostic; no live mode."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from umem.consistency.preparation import (
    CONFIG, FREEZE, deny_network, file_hash, load_config, original_worker_exclusion,
    read_json, require, verify, write_new,
)
from umem.consistency.diagnostic import run_seen_diagnostic
from umem.consistency.selector import FILTER_PARAMETERS

DIAGNOSTIC = "reports/consistency/phase81_diagnostic.json"
MANIFEST = "reports/consistency/phase81_manifest.json"
REPORT = "reports/consistency/phase81_verification.json"
SOURCES = ("umem/consistency/selector.py", "umem/consistency/diagnostic.py",
           "scripts/consistency/phase81.py", "tests/consistency/test_selector.py",
           "tests/consistency/test_diagnostic.py", "docs/consistency_selector.md")


def checked_artifact(relative, payload, *, write):
    path = ROOT / relative
    if path.exists():
        require(read_json(path) == payload, "Saved Phase 8.1 artifact differs from offline replay")
    elif write:
        write_new(ROOT, relative, payload)
    else:
        raise RuntimeError("Phase 8.1 report is missing; use --write-report for the first verified capture")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-report", action="store_true", help="Save new Phase 8.1 artifacts; existing records must match")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    before = verify(ROOT)
    config = load_config(ROOT)
    require(dict(FILTER_PARAMETERS) == config["filter"], "Selector parameters differ from the scientific freeze")
    with original_worker_exclusion(ROOT):
        diagnostic = run_seen_diagnostic(config)
    after = verify(ROOT)
    require(before == after, "Original state changed during the diagnostic")
    require(diagnostic["banks"] == diagnostic["perfect_detection_banks"] == 20
            and diagnostic["fallback_banks"] == 0
            and diagnostic["local_numerical_queries"] == diagnostic["local_numerical_successes"] == 2000,
            "The previously reported seen-data diagnostic did not reproduce; do not retune")
    checked_artifact(DIAGNOSTIC, diagnostic, write=args.write_report)
    manifest = {"phase": "8.1", "version": "consistency-phase81-milestone-v1",
                "scope": "Implementation milestone identities; final experiment execution freeze remains Phase 8.3",
                "config_sha256": file_hash(ROOT / CONFIG), "phase80_freeze_sha256": file_hash(ROOT / FREEZE),
                "sha256": {p: file_hash(ROOT / p) for p in SOURCES},
                "diagnostic_sha256": file_hash(ROOT / DIAGNOSTIC), "model_requests_added": 0}
    checked_artifact(MANIFEST, manifest, write=args.write_report)
    report = {"phase": "8.1", "status": "passed", "phase80_gate_passed_before_and_after": True,
              "manifest_sha256": file_hash(ROOT / MANIFEST), "diagnostic_sha256": file_hash(ROOT / DIAGNOSTIC),
              "frozen_filter_parameters_match": True, "previous_seen_diagnostic_reproduced": True,
              "original_frozen_sources_checked": before["original_frozen_sources_checked"],
              "original_records_preserved": before["original_preserved_records_checked"],
              "original_committed_predictions": before["original_committed_predictions"],
              "canonical_charged_attempts": before["canonical_charged_attempts"],
              "fresh_reserved_streams_generated": 0, "seen_banks_regenerated_in_memory": diagnostic["banks"],
              "perfect_detection_banks": diagnostic["perfect_detection_banks"],
              "local_numerical_queries": diagnostic["local_numerical_queries"],
              "local_numerical_successes": diagnostic["local_numerical_successes"],
              "model_requests_added": 0, "network_disabled": True, "allocation_activated": False,
              "llm_improvement_tested": False, "next_phase": "8.2"}
    checked_artifact(REPORT, report, write=args.write_report)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Prepare or verify Phase 8.0 offline. No model, stream generation, or live mode."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from umem.consistency.preparation import REPORT, deny_network, prepare, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="Create immutable preparation records once")
    parser.add_argument("--write-report", action="store_true", help="Save the new extension verification report")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    try:
        result = prepare(ROOT) if args.prepare else verify(ROOT)
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        # Do not export exception payloads that may contain machine paths or input data.
        print(json.dumps({"phase": "8.0", "status": "failed", "error_type": type(error).__name__,
                          "action": "Inspect the local traceback; do not reset or replace the frozen baseline"}))
        raise
    if args.write_report:
        path = ROOT / REPORT
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

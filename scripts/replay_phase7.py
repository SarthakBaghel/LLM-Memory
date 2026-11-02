#!/usr/bin/env python3
"""Regenerate Phase 7 artifacts or an isolated restart smoke test, without network."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from umem.analysis import analyze_public, require
from umem.benchmark import Family, generate_stream, load_generator_config
from umem.budget import BudgetLedger
from umem.config import Stage, load_config
from umem.phase0 import deny_network
from umem.policies import make_policy
from umem.provider import MockProvider
from umem.runner import ExperimentRunner
from umem.runtime import RuntimeConfig, mock_quotas
from phase7_support import write_artifacts, write_json


def smoke(out):
    import umem
    require(Path(umem.__file__).resolve().is_relative_to(ROOT), "Imported workspace code instead of extracted bundle")
    out.mkdir(parents=True, exist_ok=True)
    config = load_config(ROOT/"configs/phase0.json")
    config = replace(config, stage=Stage.PILOT, decoding=replace(config.decoding, model_id="gemini-mock"))
    stream = generate_stream(config.benchmark, load_generator_config(ROOT/"configs/benchmark.json"), config.seeds, Family.DEVELOPMENT, 998, 3)
    provider = MockProvider()
    def runner(ledger):
        return ExperimentRunner(ledger, "bundle-smoke", config, RuntimeConfig(), mock_quotas(),
            make_policy("reversible", config.policy, 6, config.seeds.policy), stream, provider, {"fixture":"phase7-bundle-smoke"})
    with BudgetLedger(out/"mock-ledger.sqlite3", config.budget) as ledger:
        first = runner(ledger).run()
        reservations = ledger.summary().reserved_units
    with BudgetLedger(out/"mock-ledger.sqlite3", config.budget) as ledger:
        second = runner(ledger).run()
        require(first["committed_steps"] == second["committed_steps"] == 3 and provider.calls == reservations == ledger.summary().reserved_units == 3, "Mock restart changed charges or commits")
    result = {"passed":True,"committed":3,"mock_requests":3,"new_requests_after_restart":0,"real_model_requests":0,"imports_from_bundle":True}
    write_json(out/"smoke.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    if args.smoke:
        print(json.dumps(smoke(args.out))); return 0
    if args.input is None:
        parser.error("--input is required for analysis replay")
    payload = json.loads(args.input.read_text())
    result = analyze_public(payload)
    write_artifacts(args.out, payload, result)
    print(json.dumps({"replayed_predictions":result["committed_predictions"],"model_requests_added":0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

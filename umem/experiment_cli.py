"""Live-capable runner CLI; default execution is an isolated offline mock."""

import argparse
from dataclasses import replace
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sys

from .benchmark import Family
from .budget import open_project_ledger
from .config import Stage, load_config
from .phase0 import ROOT, deny_network, file_sha256
from .policies import make_policy, PolicyKind
from .provider import GeminiProvider, MockProvider
from .runner import ExperimentRunner
from .runtime import Quotas, RuntimeConfig, load_record, mock_quotas
from .stream_io import load_evaluator_bundle


def provenance(root):
    sources = sorted((root/"umem").rglob("*.py")) + [root/"requirements.lock.txt", root/"scripts/run_experiment.py"]
    return {"python": platform.python_version(), "dependencies": {p: version(p) for p in ("numpy", "google-genai")},
            "source_sha256": {p.relative_to(root).as_posix(): file_sha256(p) for p in sources}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT/"configs/phase0.json")
    parser.add_argument("--runtime", type=Path, default=ROOT/"configs/runtime.json")
    parser.add_argument("--quotas", type=Path, default=ROOT/"configs/quotas.local.json")
    parser.add_argument("--run-id", default="phase3-mock-reversible")
    parser.add_argument("--policy", choices=[k.value for k in PolicyKind], default="reversible")
    parser.add_argument("--family", choices=[f.value for f in Family], default="development")
    parser.add_argument("--stream-index", type=int, default=0)
    parser.add_argument("--steps", type=int)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--retry-stopped", action="store_true")
    parser.add_argument("--no-reconsideration", action="store_true")
    args = parser.parse_args()
    provider = None
    if not args.live:
        sys.addaudithook(deny_network)
    try:
        if Path(sys.prefix).resolve() != (ROOT/".venv").resolve():
            raise ValueError("Use the project environment")
        config = load_config(args.config)
        runtime = load_record(args.runtime, RuntimeConfig)
        stream = load_evaluator_bundle(ROOT, Family(args.family), args.stream_index)
        if args.live:
            config.require_live()
            quotas = load_record(args.quotas, Quotas)
            quotas.require_live(config.decoding.model_id)
            # Access and endpoint confirmation happen before this boundary;
            # this is the only production path reading the actual key.
            provider = GeminiProvider(ROOT/".cache/umem-secrets/gemini_api_key", runtime)
            workspace = ROOT
        else:
            config = replace(config, stage=Stage.PILOT, decoding=replace(config.decoding, model_id="gemini-mock"))
            quotas, provider = mock_quotas(), MockProvider()
            workspace = ROOT/"runs/mock-experiments"
        policy = make_policy(args.policy, config.policy, config.benchmark.retrieval_count, config.seeds.policy,
                             reconsideration_enabled=not args.no_reconsideration)
        with open_project_ledger(workspace, config.budget) as ledger:
            runner = ExperimentRunner(ledger, args.run_id, config, runtime, quotas, policy, stream, provider, provenance(ROOT))
            result = runner.run(max_steps=args.steps, retry_stopped=args.retry_stopped)
        result["mode"] = "live" if args.live else "offline-mock"
        result["budget_scope"] = "production" if args.live else "isolated simulation ledger"
        print(json.dumps(result, sort_keys=True))
        return 0
    except (ValueError, RuntimeError, OSError, KeyError, TypeError):
        print("Runner refused or stopped: check frozen configuration, model/free-tier quota verification, workspace ownership, and run identity. Credential values and SDK bodies are not printed.", file=sys.stderr)
        return 1
    finally:
        if isinstance(provider, GeminiProvider):
            provider.close()

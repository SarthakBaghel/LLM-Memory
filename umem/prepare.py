"""Offline stream preparation. Evaluation generation requires explicit sealing."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from .benchmark import Family, content_sha256, generate_stream, generation_recipe, load_generator_config
from .budget import open_project_ledger
from .config import Stage, load_config
from .contracts import integer
from .diagnostics import diagnose_development_stream
from .phase0 import ROOT, atomic_json, deny_network
from .stream_io import bundle_paths, export_bundle, load_evaluator_bundle


def prepare(root: Path, config_path: Path, generator_path: Path, family: Family, stream_count: int,
            query_count: int, *, verify_only: bool = False, seal_evaluation: bool = False) -> dict:
    integer(stream_count, 1)
    if stream_count > 100:
        raise ValueError("Too many streams for the initial offline command")
    if family is Family.EVALUATION and not seal_evaluation:
        raise ValueError("Evaluation generation/verification requires explicit --seal-evaluation")
    config, generator = load_config(config_path), load_generator_config(generator_path)
    if config.stage is not Stage.OFFLINE:
        raise ValueError("Stream preparation requires an offline configuration")
    # Preflight every destination before publishing any stream in this invocation.
    if not verify_only:
        for index in range(stream_count):
            if any(path.exists() for path in bundle_paths(root, family, index).values()):
                raise FileExistsError("Stream artifacts exist; use --verify-only instead of overwriting")
    summaries, diagnostics = [], []
    with open_project_ledger(root, config.budget) as ledger:
        before = ledger.summary()
        for index in range(stream_count):
            expected_recipe = generation_recipe(config.benchmark, generator, config.seeds, family, index, query_count)
            if not verify_only:
                generated = generate_stream(config.benchmark, generator, config.seeds, family, index, query_count)
                export_bundle(root, generated, index)
            stream = load_evaluator_bundle(root, family, index)
            if content_sha256(json.loads(stream.recipe_json)) != content_sha256(expected_recipe):
                raise ValueError("Existing stream does not match current preparation configuration")
            summaries.append({"stream_id": stream.public.stream_id, "verified": True,
                              "public_manifest": bundle_paths(root, family, index)["public"].relative_to(root).as_posix()})
            if family is Family.DEVELOPMENT:
                diagnostics.append(diagnose_development_stream(stream))
        after = ledger.summary()
    if before != after:
        raise RuntimeError("Offline preparation unexpectedly changed the request budget")
    result = {
        "phase": 1, "family": family.value, "generator_version": generator.generator_version,
        "streams": summaries, "queries_per_stream": query_count,
        "gemini_attempts_added": after.reserved_units-before.reserved_units,
        "gemini_dispatches_added": after.dispatched_attempts-before.dispatched_attempts,
        "budget": asdict(after), "diagnostics": diagnostics,
        "evaluation_diagnostics": "not generated", "inference_executed": False,
    }
    if family is Family.DEVELOPMENT:
        atomic_json(root / "reports/phase1_diagnostics.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/phase0.json")
    parser.add_argument("--generator", type=Path, default=ROOT / "configs/benchmark.json")
    parser.add_argument("--family", choices=[f.value for f in Family], default="development")
    parser.add_argument("--streams", type=int, default=2)
    parser.add_argument("--queries", type=int, default=50)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--seal-evaluation", action="store_true")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    try:
        if Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
            raise ValueError("Use the isolated project environment")
        result = prepare(ROOT, args.config, args.generator, Family(args.family), args.streams, args.queries,
                         verify_only=args.verify_only, seal_evaluation=args.seal_evaluation)
    except (ValueError, TypeError, KeyError, OSError, RuntimeError):
        print("Offline preparation failed; check configuration, existing artifacts, seal integrity, and phase1 documentation.", file=sys.stderr)
        return 1
    print(json.dumps({k: v for k, v in result.items() if k != "diagnostics"}, sort_keys=True))
    return 0

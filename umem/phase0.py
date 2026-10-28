"""Offline environment validation and a reproducibility manifest; no credential reads."""

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import stat
import sys
import tempfile

from .budget import open_project_ledger
from .config import Stage, load_config
from .seeds import make_rngs

ROOT = Path(__file__).resolve().parents[1]
DEPENDENCIES = ("numpy", "google-genai", "matplotlib", "pytest")


def deny_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("Network access is disabled in the Phase 0 command")


def file_sha256(path: Path) -> str:
    # Call only on public code/configuration/dependency files, never credentials.
    return hashlib.sha256(path.read_bytes()).hexdigest()


def credential_metadata(root: Path) -> dict:
    result = {}
    for name, relative in {
        "gemini_key": ".cache/umem-secrets/gemini_api_key",
        "ssh_private_key": ".cache/colab-state/ssh/id_ed25519",
        "colab_token": ".cache/colab-state/token.json",
    }.items():
        path = root / relative
        try:
            info = path.lstat()
            result[name] = {"present": stat.S_ISREG(info.st_mode) and info.st_size > 0,
                            "owner_only": stat.S_IMODE(info.st_mode) == 0o600}
        except FileNotFoundError:
            result[name] = {"present": False, "owner_only": False}
    return result


def atomic_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".phase0-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            json.dump(data, handle, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def verify_offline(root: Path, config_path: Path) -> dict:
    config = load_config(config_path)
    if config.stage is not Stage.OFFLINE:
        raise ValueError("Phase 0 requires an offline-stage configuration")
    versions = {name: importlib.metadata.version(name) for name in DEPENDENCIES}
    # Import dependency entrypoints without constructing an SDK client.
    import numpy as np
    from google import genai
    assert callable(genai.Client)
    assert float(np.dot([1, 2], [3, 4])) == 11.0
    # These settings affect this process only, not the user's global environment.
    os.environ["MPLCONFIGDIR"] = str(root / "runs" / "matplotlib")
    os.environ["XDG_CACHE_HOME"] = str(root / "runs" / "cache")
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    figure = Figure(figsize=(2, 1))
    FigureCanvasAgg(figure)
    figure.add_subplot().plot([0, 1], [0, 1])
    figure.canvas.draw()

    a = make_rngs(config.seeds, "phase0-check", "policy-a")
    b = make_rngs(config.seeds, "phase0-check", "policy-b")
    seed_signatures = {}
    for name in a:
        draws_a, draws_b = a[name].integers(0, 2**32, 8), b[name].integers(0, 2**32, 8)
        if name == "policy":
            assert not np.array_equal(draws_a, draws_b)
        else:
            assert np.array_equal(draws_a, draws_b)
        seed_signatures[name] = hashlib.sha256(draws_a.tobytes()).hexdigest()

    with open_project_ledger(root, config.budget) as ledger:
        before = ledger.summary()
        run_id = "phase0-offline-" + config.sha256[:16]
        ledger.register_run(run_id, Stage.OFFLINE, config.sha256, None)
        after = ledger.summary()
    assert before == after
    sources = sorted((root / "umem").rglob("*.py")) + sorted((root / "tests").rglob("*.py"))
    sources += [root / "pyproject.toml", root / "requirements.lock.txt", root / "configs/phase0.json",
                root / "scripts/check_environment.py", root / ".gitignore"]
    hashes = {str(p.relative_to(root)): file_sha256(p) for p in sources}
    metadata = credential_metadata(root)
    if not all(item["present"] and item["owner_only"] for item in metadata.values()):
        raise ValueError("Expected retained access files are absent or lack owner-only permissions")
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "phase": 0, "mode": "offline", "run_id": run_id, "model_access_verified": False,
        "network_guard_enabled_by_cli": True,
        "gemini_attempts_added": after.reserved_units-before.reserved_units,
        "gemini_dispatches_added": after.dispatched_attempts-before.dispatched_attempts,
        "budget": asdict(after),
        "environment": {"python": platform.python_version(), "implementation": platform.python_implementation(),
                        "platform": platform.system(), "architecture": platform.machine(),
                        "cpu_count": os.cpu_count(), "sqlite": sqlite3.sqlite_version,
                        "free_disk_bytes": shutil.disk_usage(root).free,
                        "project_venv": Path(sys.prefix).resolve() == (root / ".venv").resolve(),
                        "dependencies": versions, "cpu_dependency_smoke": "passed"},
        "configuration": config.to_dict(), "config_sha256": config.sha256,
        "seed_smoke_sha256": seed_signatures, "source_sha256": hashes,
        "retained_access_metadata": metadata, "credential_contents_read": False,
        "quota_status": "unverified; live access belongs to Phase 4",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/phase0.json")
    args = parser.parse_args()
    sys.addaudithook(deny_network)
    try:
        if Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
            raise ValueError("Use the isolated project environment")
        report = verify_offline(ROOT, args.config)
        atomic_json(ROOT / "reports/phase0_environment.json", report)
        manifest = {k: report[k] for k in ("schema_version", "phase", "mode", "run_id", "config_sha256", "source_sha256",
                                          "seed_smoke_sha256", "configuration")}
        manifest["status"] = "offline_foundations_only; no tasks or inference executed"
        atomic_json(ROOT / "manifests/phase0_offline.json", manifest)
    except (ValueError, RuntimeError, OSError, importlib.metadata.PackageNotFoundError):
        # Validation errors deliberately do not echo configuration contents or credentials.
        print("Phase 0 verification failed; check configuration, dependencies, ledger limits, and access-file metadata.", file=sys.stderr)
        return 1
    print(json.dumps({"phase0": "passed", "gemini_attempts_added": report["gemini_attempts_added"],
                      "gemini_dispatches_added": report["gemini_dispatches_added"],
                      "environment_report": "reports/phase0_environment.json",
                      "offline_manifest": "manifests/phase0_offline.json"}))
    return 0

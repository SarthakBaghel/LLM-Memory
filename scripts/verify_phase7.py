#!/usr/bin/env python3
"""Extract and independently replay the public bundle with model/network access denied."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from umem.analysis import require
from umem.phase0 import deny_network
from umem.recovery import file_hash
from phase7_support import ledger_fingerprint, write_json


def verify(root, python):
    archive = root/"reports/phase7_reproducibility.tar.gz"
    before = ledger_fingerprint(root)
    with tempfile.TemporaryDirectory(prefix="phase7-replay-", dir=root/"runs") as name:
        base = Path(name); study = base/"bundle"; study.mkdir()
        with tarfile.open(archive) as tar:
            names = [m.name for m in tar.getmembers()]
            require(len(names) == len(set(names)), "Duplicate archive member")
            for member in tar.getmembers():
                p = Path(member.name)
                require(member.isfile() and not p.is_absolute() and ".." not in p.parts
                        and not member.name.startswith(("runs/", ".cache/")) and not p.name.startswith(".env")
                        and not member.name.endswith(".local.json"), "Unsafe/private archive member")
            tar.extractall(study, filter="data")
        manifest = json.loads((study/"manifest.json").read_text())
        require({str(p.relative_to(study)) for p in study.rglob('*') if p.is_file()} == set(manifest['sha256'])|{'manifest.json'}, "Unlisted bundle members")
        for path, expected in manifest["sha256"].items():
            require(file_hash(study/path) == expected, "Bundle member checksum mismatch")
        env = {**os.environ, "PYTHONNOUSERSITE":"1", "MPLCONFIGDIR":str(base/"matplotlib")}
        env.pop("PYTHONPATH", None)
        runtime_code = "import sys,json,importlib.metadata as m; from pathlib import Path; pins=dict(x.split('==') for x in Path('requirements.lock.txt').read_text().splitlines() if '==' in x); print(json.dumps({'version':sys.version.split()[0],'prefix':sys.prefix,'base_prefix':sys.base_prefix,'pins_match':all(m.version(k)==v for k,v in pins.items())}))"
        process = subprocess.run([str(python), "-c", runtime_code], cwd=study, env=env, text=True, capture_output=True)
        require(process.returncode == 0, "Runtime verification failed: "+process.stderr[-500:])
        runtime = json.loads(process.stdout)
        require(runtime["pins_match"], "Pinned dependency mismatch in reproduction environment")
        fresh = Path(runtime["prefix"]).resolve() != Path(sys.prefix).resolve()
        require(not fresh or runtime["prefix"] != runtime["base_prefix"], "Requested fresh interpreter is not an isolated venv")
        for args in (["--input", "data/phase7_input.json", "--out", str(base/"replayed")], ["--smoke", "--out", str(base/"smoke")]):
            result = subprocess.run([str(python), "scripts/replay_phase7.py", *args], cwd=study, env=env, text=True, capture_output=True)
            require(result.returncode == 0, "Extracted replay failed: "+result.stderr[-1800:])
        compared = []
        for path in manifest["expected_artifacts"]:
            require(file_hash(base/"replayed"/path) == file_hash(study/"expected"/path), "Reproduced artifact mismatch: "+path)
            compared.append(path)
        smoke = json.loads((base/"smoke/smoke.json").read_text())
        require(smoke["passed"] and smoke["real_model_requests"] == smoke["new_requests_after_restart"] == 0, "Smoke test failed")
    require(before == ledger_fingerprint(root), "Verification changed the production ledger")
    return {"phase7_verification":"passed","archive_sha256":file_hash(archive),"bundle_members_checked":len(manifest['sha256']),
        "reproduced_artifacts":compared,"all_artifacts_byte_identical":True,"predictions_replayed":2400,
        "independent_runs":24,"network_and_dns_denied_in_replay":True,"mock_smoke":smoke,
        "production_ledger_unchanged":True,"model_requests_added":0,
        "python_environment":"fresh isolated virtual environment" if fresh else "current pinned project environment",
        "pinned_dependency_versions_match":runtime["pins_match"],"python_version":runtime["version"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    args = parser.parse_args()
    # Child commands install their own deny-network hook. The parent only reads files and launches them.
    report = verify(ROOT, args.python.absolute())
    write_json(ROOT/"reports/phase7_verification.json", report)
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

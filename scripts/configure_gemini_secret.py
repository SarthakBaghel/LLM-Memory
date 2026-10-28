#!/usr/bin/env python3
"""Store the user-entered Gemini key in an ignored, owner-only local boundary."""
import argparse
import getpass
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / ".cache/umem-secrets/gemini_api_key"


def save_secret(path, key, replace=False):
    key = key.strip()
    if len(key) < 16 or any(c.isspace() for c in key):
        raise ValueError("Expected a nonempty API key without whitespace; value not recorded")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if replace else os.O_EXCL)
    fd = os.open(path, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(key + "\n")
    except BaseException:
        # fdopen owns the descriptor after construction.
        raise
    return {"configured": True, "owner_only": stat.S_IMODE(path.stat().st_mode) == 0o600,
            "value_recorded_in_output": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace", action="store_true")
    args, unknown = parser.parse_known_args()
    if unknown:
        raise SystemExit("Do not pass a key as an argument. Run the script alone and use its hidden prompt.")
    if not sys.stdin.isatty():
        raise SystemExit("Run this in your local terminal for hidden entry; do not pass the key as an argument.")
    if DEFAULT_PATH.is_file() and not args.replace:
        print("A private Gemini key file already exists; use --replace only to update it.")
        return
    key = getpass.getpass("Gemini API key (hidden; not sent to chat): ")
    result = save_secret(DEFAULT_PATH, key, args.replace)
    del key
    print(json.dumps(result))
    print("Saved in ignored .cache/umem-secrets. Authentication has not been tested.")


if __name__ == "__main__":
    main()

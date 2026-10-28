#!/usr/bin/env python3
"""Run deterministic policy behavior fixtures; network/DNS are blocked."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from umem.policy_smoke import main

if __name__ == "__main__":
    raise SystemExit(main())

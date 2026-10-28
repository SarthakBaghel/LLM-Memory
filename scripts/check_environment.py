#!/usr/bin/env python3
"""Run Phase 0 verification from the project environment, always offline."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from umem.phase0 import main

if __name__ == "__main__":
    raise SystemExit(main())

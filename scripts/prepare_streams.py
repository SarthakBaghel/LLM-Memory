#!/usr/bin/env python3
"""Prepare or verify immutable synthetic streams; always offline."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from umem.prepare import main

if __name__ == "__main__":
    raise SystemExit(main())

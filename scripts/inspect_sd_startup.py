#!/usr/bin/env python3
"""Inspect a locally copied 2.52 startup snapshot; no camera access."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.sd_lut.startup_diagnostics import main

if __name__ == '__main__':
    raise SystemExit(main())

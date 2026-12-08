"""Offline A7CR6.BIN v6/v7 inspection, asset export/render and packing.

The historical FILE --release command and inspect() API remain supported.
Run --help for the inspect, validate, export, render and build commands.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.sd_lut.cli import inspect, main, RELEASE_SHA256, RELEASE_SHA256_V7


if __name__ == '__main__':
    raise SystemExit(main())

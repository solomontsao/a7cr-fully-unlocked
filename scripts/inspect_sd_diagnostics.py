"""Offline reader for 256-byte A7CR 2.51/2.52 SD diagnostic snapshots."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.sd_lut.diagnostics import inspect, main, parse


if __name__ == "__main__":
    raise SystemExit(main())

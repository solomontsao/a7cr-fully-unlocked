"""Offline reader for the 256-byte A7CR 2.51 SD diagnostic snapshot."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.sd_lut.diagnostics import inspect, main, parse


if __name__ == "__main__":
    raise SystemExit(main())

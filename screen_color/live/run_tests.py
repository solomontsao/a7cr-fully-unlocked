#!/usr/bin/env python3
"""Run the whole round7/v2b/live test-suite (plain unittest; no pytest needed).

Needs unicorn + capstone (the anchors test uses capstone only indirectly via
anchors.json; the Unicorn tests need unicorn).  Use an interpreter that has
them, e.g. /usr/local/bin/python3.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'tests'))

if __name__ == '__main__':
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print('WARNING: unicorn is not importable with', sys.executable, '- Unicorn tests will fail', file=sys.stderr)
    suite = unittest.defaultTestLoader.discover(str(HERE / 'tests'), pattern='test_*.py')
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)

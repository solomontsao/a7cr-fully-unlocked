#!/usr/bin/env python3
"""Run all round7 V2-B CP-only tests.

    python3 run_tests.py            # from anywhere
    python3 run_tests.py -v

Modules (unittest): tests/test_cponly_driver_offline.py (42 tests: CLI check /
windows / selftest, candidate policy, derive guards, request/result, non-root
guards, constants).
plus the script-style tests/test_cponly_driver_mock_session.py (41 checks; fake
JIRITSU session + host-shimmed g1write.c against a temp cpapp copy; NOT device
evidence).

No camera, no USB, no root.  Exit code 0 only if every test passed.
"""
from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE / "tests"


def main(argv=None) -> int:
    verbosity = 2 if "-v" in (argv or sys.argv[1:]) else 1
    sys.path.insert(0, str(HERE))
    suite = unittest.defaultTestLoader.discover(str(TESTS), pattern="test_cponly_driver_offline.py")
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    unit_total = result.testsRun
    unit_ok = result.wasSuccessful()

    proc = subprocess.run([sys.executable, str(TESTS / "test_cponly_driver_mock_session.py")],
                          capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    mock_ok = proc.returncode == 0
    m = re.search(r"test_cponly_driver_mock_session: (\d+)/(\d+) PASS", proc.stdout)
    mock_passed = int(m.group(1)) if m else 0
    mock_total = int(m.group(2)) if m else 0

    print("\n==== SUMMARY ====")
    print(f"unittest: ran={unit_total} failures={len(result.failures)} "
          f"errors={len(result.errors)} skipped={len(result.skipped)}")
    print(f"mock_session: {mock_passed}/{mock_total} PASS  (exit {proc.returncode})")
    print(f"RESULT: {'PASS' if (unit_ok and mock_ok) else 'FAIL'}")
    return 0 if (unit_ok and mock_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())

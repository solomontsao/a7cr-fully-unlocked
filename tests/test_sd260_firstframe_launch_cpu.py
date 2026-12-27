"""Opt-in read-only CPU replays for locally supplied application fixtures."""
import json
import os
import unittest
from pathlib import Path

RECORD = Path(__file__).resolve().parents[1] / "docs/validation/sd260-firstframe"


class ApplicationReplay(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("A7CR_NATIVE_N15_SOURCE"), "local 2.53 N15 required")
    def test_callback_only_once(self):
        from sd260_firstframe_launch import run_launch
        log = []
        result = object()

        def receive(event):
            log.append(event["request"])
            event["physical"] = True  # The continuation has a copy.
            return result

        observed, report = run_launch(receive)
        self.assertIs(observed, result)
        self.assertEqual(log, [131])
        self.assertIs(report["application"]["physical"], False)
        self.assertIs(report["application"]["media_ready"], False)
        self.assertIs(report["application"]["natural_worker"], False)

    @unittest.skipUnless(os.environ.get("A7CR_NATIVE_N15_SOURCE"), "local 2.53 N15 required")
    def test_unreadable_source_does_not_dispatch(self):
        from sd260_firstframe_launch import run_launch
        callbacks = []
        with self.assertRaises(ValueError):
            run_launch(callbacks.append, n15=RECORD / "launch.json")
        self.assertFalse(callbacks)

    @unittest.skipUnless(os.environ.get("A7CR_LAUNCH_COMPARE") == "1", "requires three local images")
    def test_reproduce_launch(self):
        from sd260_firstframe_launch_audit import reproduce
        expected = json.loads((RECORD / "launch.json").read_text(encoding="utf-8"))
        self.assertEqual(reproduce(), expected)

    @unittest.skipUnless(os.environ.get("A7CR_LAUNCH_COMPARE") == "1", "requires three local images")
    def test_reproduce_ee(self):
        from sd260_firstframe_mode_controls import compare_modes
        expected = json.loads((RECORD / "launch-ee.json").read_text(encoding="utf-8"))
        self.assertEqual(compare_modes(), expected)

    @unittest.skipUnless(os.environ.get("A7CR_LAUNCH_COMPARE") == "1", "requires three local images")
    def test_reproduce_start_and_configuration(self):
        from sd260_firstframe_mode_audit import compare_start_and_bulk
        expected = json.loads((RECORD / "launch-start.json").read_text(encoding="utf-8"))
        self.assertEqual(compare_start_and_bulk(), expected)


if __name__ == "__main__":
    unittest.main()

"""Offline desktop tests of the C11 queue and its independent batch observer."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


TESTS = Path(__file__).resolve().parent
SRC = TESTS.parent / "tools" / "native_recipe"
CC = shutil.which("clang" if os.name == "nt" else "cc") or shutil.which("clang")


class DeferredColour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if CC is None:
            raise unittest.SkipTest("These tests require a C11 compiler (cc or clang)")
        tmp = tempfile.TemporaryDirectory(prefix="sd260-defer-")
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cls.program = root / ("defer.exe" if os.name == "nt" else "defer")
        opt = os.environ.get("A7CR_DEFER_OPT", "-O2")
        if opt not in ("-O0", "-O2", "-Os"):
            raise ValueError("Expected -O0, -O2 or -Os for A7CR_DEFER_OPT")
        flags = [CC, "-std=c11", "-pedantic", "-Wall", "-Wextra", "-Werror", opt]
        subprocess.run([*flags, "-I", str(SRC), str(SRC/"firstframe_batch.c"),
                        str(SRC/"firstframe_defer.c"), str(TESTS/"sd260_firstframe_defer.c"),
                        "-o", str(cls.program)], cwd=root, check=True, timeout=60)

    def check_case(self, case, expected):
        p = subprocess.run([str(self.program), case], cwd=self.program.parent, timeout=60,
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")
        self.assertEqual(p.stdout.strip(), expected)

    def test_revision_and_first_target(self):
        self.check_case("formats", "strict revision and first target")

    def test_each_stage_order_for_custom_and_clear(self):
        self.check_case("orders", "168 stage orders across six slots and clear")

    def test_invalid_size_duplicate_and_mismatched_evidence(self):
        self.check_case("malformed", "27 malformed stages and independent inputs")

    def test_same_target_requires_every_independent_byte(self):
        self.check_case("repeated", "9524 repeat byte mismatches and stale metadata")

    def test_queue_full_wrap_and_repeat_after_clear(self):
        self.check_case("fifo", "4 pairs plus wrap custom repeat clear repeat custom")

    def test_failed_preparation_is_final(self):
        self.check_case("rejected", "8 preparation failures closed")

    def test_abort_timeout_rollback_and_late_return(self):
        self.check_case("interrupted", "20 interrupted passes held to exact return")

    def test_exclusive_deadline_and_counter_end(self):
        self.check_case("expiry", "exclusive deadline monotone time no wrap")

    def test_every_identity_word_and_previous_generation(self):
        self.check_case("identity", "23 token mutations and previous colour")

    def test_each_missing_copy_retires_without_credit(self):
        self.check_case("missing", "4 absent copies never credited")

    def test_rejected_and_full_offers_preserve_the_live_clock(self):
        self.check_case("rejected-clock", "36 invalid offers and two full refusals preserve time")

    def test_invalid_and_repeated_copies_preserve_the_live_clock(self):
        self.check_case("copy-clock", "64 rejected copies preserve time and output")


if __name__ == "__main__":
    unittest.main()

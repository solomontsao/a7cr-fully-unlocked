"""Build and check only the synthetic C11 video-pair observer."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
NATIVE = TESTS.parent / "tools/native_recipe"
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")


@unittest.skipUnless(CC, "A C11 compiler (cc, clang or gcc) is required")
class Batch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="video-batch-")
        cls.addClassCleanup(tmp.cleanup)
        cls.program = Path(tmp.name) / ("batch.exe" if os.name == "nt" else "batch")
        opt = os.environ.get("A7CR_BATCH_OPT", "-O2")
        if opt not in ("-O0", "-O2", "-Os"):
            raise ValueError("A7CR_BATCH_OPT must be -O0, -O2 or -Os")
        subprocess.run([CC, "-std=c11", "-pedantic", opt, "-Wall", "-Wextra", "-Werror",
                        "-I", NATIVE, NATIVE / "firstframe_batch.c",
                        TESTS / "sd260_firstframe_batch.c", "-o", cls.program],
                       cwd=tmp.name, check=True, timeout=35)

    def invoke(self, case):
        p = subprocess.run([self.program, case], cwd=self.program.parent, timeout=10,
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")
        return p.stdout.strip()

    def test_synthetic_primary_auxiliary_and_clear(self):
        self.assertEqual(self.invoke("positive"), "custom auxiliary clear")

    def test_preparation_failure_excludes_credit(self):
        self.assertEqual(self.invoke("failed"), "failed prepare cleanup only")

    def test_interrupted_reader_and_cancelled_pair(self):
        self.assertEqual(self.invoke("interruption"), "14 cancellations 4 interrupted 2 withdrawals")

    def test_each_missing_or_repeated_observation(self):
        self.assertEqual(self.invoke("omissions"), "14 missing 13 duplicates")

    def test_session_node_and_snapshot_ownership(self):
        self.assertEqual(self.invoke("identities"), "12 foreign keys 11 read fields 7 publication fields")

    def test_fifo_retains_the_pinned_generation(self):
        self.assertEqual(self.invoke("fifo"), "4 pairs no overwrite no global fallback")

    def test_lifecycle_reuse_and_old_receipts(self):
        self.assertEqual(self.invoke("reuse"), "reused labels require new lifetimes")

    def test_subsets_swaps_banks_and_modes(self):
        self.assertEqual(self.invoke("permutations"), "16383 incomplete 91 transpositions 28 modes")

    def test_incomplete_input_clock_and_counter_limits(self):
        self.assertRegex(self.invoke("limits"), r"^capacity=4 queue=\d+ batch=\d+ event=\d+$")


if __name__ == "__main__":
    unittest.main()

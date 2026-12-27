"""Host-only C11 output tests with a synthetic queue and no receiver."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


TESTS = Path(__file__).resolve().parent
SRC = TESTS.parent / "tools" / "native_recipe"
CC = shutil.which("clang" if os.name == "nt" else "cc") or shutil.which("clang")
UNITS = ("firstframe_output", "firstframe_batch", "firstframe_defer",
         "firstframe_budget", "firstframe_colour", "continuity_isp")


class Output(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CC:
            raise unittest.SkipTest("A C11 compiler (cc or clang) is required")
        temp = tempfile.TemporaryDirectory(prefix="sd260-output-")
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        cls.exe = root / ("output.exe" if os.name == "nt" else "output")
        opt = os.environ.get("A7CR_OUTPUT_OPT", "-O2")
        if opt not in ("-O0", "-Os", "-O2"):
            raise ValueError("A7CR_OUTPUT_OPT must be -O0, -Os or -O2")
        subprocess.run([CC, "-std=c11", "-pedantic", "-Wall", "-Wextra", "-Werror",
                        opt, "-I", str(SRC), *(str(SRC / (u + ".c")) for u in UNITS),
                        str(TESTS / "sd260_firstframe_output.c"), "-o", str(cls.exe)],
                       cwd=root, check=True, timeout=90)

    def run_case(self, case, result):
        p = subprocess.run([str(self.exe), case], cwd=self.exe.parent, timeout=60,
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")
        self.assertEqual(p.stdout.strip(), result)

    def test_each_custom_read_pair_and_each_planned_original_write(self):
        writes = 6 * (4 + 4 + 17 + 16)
        self.run_case("full", f"42 custom pairs {writes} full writes {writes * 405 * 4} bytes")

    def test_clear_after_earlier_custom_data(self):
        self.run_case("clear", "7 full zero pairs no table write")

    def test_repeated_target_needs_current_pair(self):
        self.run_case("repeats", "7 repeated publications 7 stale jobs refused")

    def test_strict_format_exclusive_start_and_plan_overflow(self):
        self.run_case("strict", "strict R2 plans buffers and one-shot ownership")

    def test_entire_job_binding(self):
        self.run_case("identity", "28 single field job mismatches refused")

    def test_only_a_single_prepared_unentered_pair_is_eligible(self):
        self.run_case("admission", "8 missing stages and 16 inadmissible queue states")

    def test_whole_reference_reader_capacity_and_overlap(self):
        self.run_case("buffers", "9524 bad reference bytes and independent bounded reader outputs")

    def test_no_premature_completion_or_writer_use(self):
        self.run_case("order", "no early completion no write before both returns")

    def test_channel_demand_and_missing_callback(self):
        self.run_case("demand", "channel bounds zero demand missing writer and excess refused")

    def test_ambiguous_writer_is_never_retried(self):
        self.run_case("unknown", "20 unknown write outcomes never retried")

    def test_reentry_and_revocation_inside_callback(self):
        self.run_case("reentry", "10 reentries or revoked callbacks have no retry")

    def test_recheck_all_four_segments_before_send_and_at_finish(self):
        self.run_case("revoked", "52 changed inputs or outputs withdrawn")

    def test_exclusive_deadline_even_after_both_queue_returns(self):
        self.run_case("deadline", "exclusive deadline and nonwrapping monotone owner time")

    def test_serial_owner_progress_and_lost_ownership(self):
        self.run_case("owner", "forward owner ticks allowed rollback cancellation and added jobs refused")


if __name__ == "__main__":
    unittest.main()

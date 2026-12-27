"""Native C cross-check for the two desktop message channels, with fabricated input."""
from pathlib import Path
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

TESTS = Path(__file__).resolve().parent
NATIVE = TESTS.parent / "tools/native_recipe"


def synthetic_offer():
    def pack(*words):
        return struct.pack(f"<{len(words)}I", *words)

    header = pack(0x52433741, 0x36, 8, 6, 1215, 191452, 994865281, 128,
                  128, 136026, 136156, 55296, 2, 63, 0, 0)
    members = b"".join(pack(size, *([i+1]*8))
                       for i, size in enumerate((191452, *range(1, 71), 18085024)))
    image = pack(37, 9, 3, 71) + header + pack(0x11111111) + members
    envelope = pack(0x324f4843, 2688) + image
    return envelope + pack(zlib.crc32(envelope))


@unittest.skipUnless(os.name == "posix" and sys.byteorder == "little" and shutil.which("cc"),
                     "Requires a little-endian POSIX desktop with a C11 compiler")
class TestProgressReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = tempfile.TemporaryDirectory(prefix="sd260-progress-review-")
        cls.addClassCleanup(d.cleanup)
        wd = Path(d.name)
        cls.probe = wd / "progress"
        opt = os.environ.get("A7CR_PROGRESS_OPT", "-O2")
        if opt not in ("-O0", "-O2", "-Os"):
            raise ValueError("A7CR_PROGRESS_OPT must be -O0, -O2 or -Os")
        flags = ["cc", "-std=c11", opt, "-Wall", "-Wextra", "-Werror", "-I", NATIVE]
        objects = []
        for side in ("cp", "ap"):
            for source in ("firstframe_progress", "firstframe_post", "colour_handoff"):
                if side == "ap" and source == "colour_handoff":
                    continue
                target = wd / f"{source}-{side}.o"
                args = ["-DHANDOFF_AP=1"] if side == "ap" else []
                subprocess.run([*flags, *args, "-c", NATIVE / f"{source}.c", "-o", target],
                               cwd=wd, check=True, timeout=30)
                objects.append(target)
        subprocess.run([*flags, TESTS / "sd260_firstframe_progress_review.c", *objects,
                        "-o", cls.probe], cwd=wd, check=True, timeout=30)
        cls.payload = synthetic_offer()

    def check(self, suite, expected):
        self.assertEqual(len(self.payload), 2688)
        result = subprocess.run([self.probe, suite], input=self.payload,
                                cwd=self.probe.parent, capture_output=True, timeout=25)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout.decode("ascii").strip(), expected)

    def test_normal(self):
        self.check("normal", "normal=48")

    def test_guard_disagreement(self):
        self.check("guards", "guard_rejections=20242 cumulative=4")

    def test_all_two_bit_pairs(self):
        self.check("pairs", "two_bit_rejections=294144 other_legal_tag=4")

    def test_stale_ticket_wrong_actor_and_operation(self):
        self.check("stale", "identity=14 mismatched=20")

    def test_limits(self):
        self.check("limits", "clock_rejections=24 late_completion=2")

    def test_intercall_and_empty_clock(self):
        self.check("water", "cp_rewind=2 ap_rewind=6 delayed=12 equal_time=8")

    def test_lease_lifetime(self):
        self.check("leases", "empty=4 quarantined=6 fresh=6")

    def test_synchronous_callbacks_and_main_poll(self):
        self.check("nested", "nested=12 primary_failed=12 primary_done=12 no_borrow=4")

    def test_cc1_pair_and_sources(self):
        self.check("cc1", "cc1_ok=12 cc1_wrong=24 source_mismatches=16")

    def test_channel_isolation(self):
        self.check("isolation", "misrouted=24 wrong_queue=2 manifest_drift=2")


if __name__ == "__main__":
    unittest.main()

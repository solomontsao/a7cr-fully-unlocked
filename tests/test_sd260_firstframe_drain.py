"""Self-contained C11 host tests. The optional four-input comparison reads
only authorized lab.windows[].state observations. No raw records are saved.
"""
import argparse
import json
import mmap
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
NATIVE = TESTS.parent / "tools/native_recipe"
CC = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
WINDOWS = None


def samples(path):
    """Decode the one lab window list separately from large trace streams."""
    with path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        lab = re.search(rb'"lab"\s*:\s*\{', data)
        if not lab:
            raise ValueError("missing lab")
        head = re.compile(rb'"windows"\s*:\s*\[').search(data, lab.end())
        if not head:
            raise ValueError("missing lab.windows")
        cursor, decoder = head.end(), json.JSONDecoder()
        while cursor < len(data):
            segment = data[cursor:cursor + 65536].decode("utf-8", "replace")
            start = len(segment) - len(segment.lstrip())
            if segment[start] == "]":
                return
            if segment[start] == ",":
                cursor += start + 1
                continue
            window, used = decoder.raw_decode(segment, start)
            body = window["state"]
            if not re.fullmatch("[0-9a-fA-F]{1536}", body):
                raise ValueError("expected 192 little-endian state words")
            yield struct.unpack("<192I", bytes.fromhex(body))
            cursor += len(segment[:used].encode("utf-8"))
        raise ValueError("incomplete lab.windows")


@unittest.skipUnless(CC, "A C11 compiler (cc, clang or gcc) is required")
class Drain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="read-drain-")
        cls.addClassCleanup(tmp.cleanup)
        cls.program = Path(tmp.name) / ("drain.exe" if os.name == "nt" else "drain")
        opt = os.environ.get("A7CR_DRAIN_OPT", "-O2")
        if opt not in ("-O0", "-O2", "-Os"):
            raise ValueError("A7CR_DRAIN_OPT must be -O0, -O2 or -Os")
        subprocess.run([CC, "-std=c11", "-pedantic", opt, "-Wall", "-Wextra", "-Werror",
                        "-I", NATIVE, NATIVE / "firstframe_drain.c",
                        TESTS / "sd260_firstframe_drain.c", "-o", cls.program],
                       cwd=tmp.name, check=True, timeout=35)

    def invoke(self, case, text=""):
        p = subprocess.run([self.program, case], input=text, cwd=self.program.parent,
                           capture_output=True, timeout=10, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")
        return p.stdout.strip()

    def test_independent_masks(self):
        self.assertEqual(self.invoke("masks"), "aux=5 timer_slots=32 timer_job=9 target=3")

    def test_sticky_budget_cutoff(self):
        self.assertEqual(self.invoke("limits"), "bounded=64 ignored=10000")

    def test_split_and_occupied(self):
        self.assertEqual(self.invoke("observations"),
                         "unstable=192 blocked_fields=58 split_summary=2")

    def test_external_provenance(self):
        self.assertEqual(self.invoke("external"), "bad_proof=54 missing_or_empty=4")

    def test_late_returns_and_fresh_session(self):
        self.assertEqual(self.invoke("recovery"), "event_advice=2 repeats=0 rejected_not_returned=1")

    def test_no_regression_or_slot_reuse(self):
        self.assertEqual(self.invoke("regressions"), "regressions=7")

    def test_observation_provenance(self):
        self.assertEqual(self.invoke("chronology"), "wrong_origin=6 wrong_time_or_sequence=6")

    def test_host_sizes(self):
        self.assertEqual(self.invoke("sizes"),
                         "watch=180 report=136 sample=1568 exit=84 key=24 session=16")

    def decode(self, words):
        text = "".join(" ".join(f"{v:x}" for v in row) + "\n" for row in words)
        raw = self.invoke("samples", text)
        return [tuple(map(int, line.split())) for line in raw.splitlines()]

    def test_no_unobserved_quiet(self):
        data = self.decode([[0] * 192, [0xffffffff] * 192])
        self.assertEqual(len(data), 2)
        self.assertTrue(all(row[-1] & 1 << 17 for row in data))

    def compare(self):
        summaries = []
        for i, path in enumerate(WINDOWS):
            rows = self.decode(samples(path))
            self.assertEqual(len(rows), 16 if i == 0 else 20)
            for epoch in range(1, 4):
                settled = rows[8 + epoch * 2]
                self.assertEqual(settled[:8], (epoch, 0, 4, 4, 4 + epoch, 0, 0, epoch))
                self.assertEqual(settled[-1], 0)
            last = rows[-1]
            self.assertEqual(last[:2], (4, 4))
            self.assertEqual(last[4:8], (8, 8, 8, 3))
            self.assertTrue(last[-1] & (1 << 9))
            self.assertFalse(last[-1] & (1 << 17))
            if i == 0:
                self.assertEqual(last[2:4], (3, 2))
                self.assertEqual(last[8:14], (16, 8, 0, 0, 0, 0))
            elif i == 1:
                self.assertEqual(last[2:4], (4, 2))
                self.assertEqual(last[8:14], (16, 8, 0, 9, 0, 0))
                self.assertEqual(last[16], 3)
            else:
                for row in rows[15:]:
                    self.assertEqual(row[2:4], (4, 4))
                    self.assertEqual(row[8:18], (0, 0, 0, 9, 0, 256, 56, 56, 0, 256))
                    self.assertEqual(row[-1], (1 << 7) | (1 << 8) | (1 << 9) |
                                     (1 << 10) | (1 << 16))
            summaries.append(dict(windows=len(rows), workers=list(last[2:4]),
                                  aux=list(last[8:10]), timer_running=last[13],
                                  published=last[7], source=last[5]))
        print(json.dumps(summaries))


if __name__ == "__main__":
    args = argparse.ArgumentParser(add_help=False)
    args.add_argument("--windows", nargs=4, type=Path,
                      metavar=("SHORT", "LONG", "EXTENDED", "RESET"))
    parsed, rest = args.parse_known_args()
    WINDOWS = parsed.windows
    if WINDOWS:
        if not CC:
            raise RuntimeError("A C11 compiler is required")
        Drain.test_supplied_windows = Drain.compare
    unittest.main(argv=[__file__, *rest])

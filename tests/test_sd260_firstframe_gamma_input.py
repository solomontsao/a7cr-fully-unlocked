"""R2 Gamma input observations. Standard library only. No camera, code or binary execution."""
from collections import Counter
from itertools import groupby
import json
import os
from pathlib import Path
import struct
import unittest

# (tick, external availability, sample count). Token is zero throughout.
PHASES = ((0, 0, 14), (4, 0, 13), (5, 0, 13), (6, 0, 13), (7, 1, 34),
          (9, 1, 2), (10, 1, 34), (11, 1, 2), (12, 1, 34), (13, 1, 2),
          (14, 1, 34), (15, 1, 2), (16, 1, 6), (16, 0, 25), (17, 0, 27),
          (19, 0, 31), (21, 0, 6))
# (tick, WORK readiness, current inner bank, sample count).
POINTS = ((14, 1, 1, 14), (14, 0, 1, 3), (14, 1, 1, 61),
          (15, 1, 1, 37), (15, 1, 0, 1), (16, 1, 0, 14),
          (16, 0, 0, 50), (17, 0, 0, 60), (18, 0, 0, 9),
          (19, 0, 0, 63), (20, 0, 0, 9), (21, 0, 0, 14))


def require(value, message):
    if not value:
        raise ValueError(message)


def series(counts):
    return [tuple(data) for *data, count in counts for _ in range(count)]


def runs(samples):
    return tuple((*key, len(tuple(items))) for key, items in groupby(samples))


def external(phases):
    """Read bytes in recorded order. A token change and an availability change differ."""
    samples = []
    for tick, pair in phases:
        require(type(tick) is int and isinstance(pair, str) and len(pair) == 4, "input shape")
        values = bytes.fromhex(pair)
        require(len(values) == 2 and values[0] == 0 and values[1] in (0, 1), "input bytes")
        samples.append((tick, values[1]))
    require(runs(samples) == PHASES, "external sample order or counts")
    return next(i for i, s in enumerate(samples) if s == (16, 0))


def readiness(points):
    points = tuple(points)
    require(runs(points) == POINTS, "WORK or bank order or counts")
    return next(i for i, s in enumerate(points) if s == (16, 0, 0))


def bracket(keys, samples):
    """Seven phase samples around the change. Only the two endpoints have peers."""
    require(len(keys) == len(set(keys)) == 7, "ambiguous phase identities")
    matches = Counter(k for k, _ in samples)
    require([matches[k] for k in keys] == [1, 0, 0, 0, 0, 0, 1], "changed sampling boundary")
    near = [(k, x) for k, x in samples if k in keys]
    require(near == [(keys[0], (1, 0)), (keys[-1], (0, 0))], "invalid WORK/bank bracket")


def check_workers(success, missing, mark):
    # Each triplet records WORK, whether the builder input was registered, and Gamma status.
    require(mark in (1, 6), "unexpected policy")
    require(runs(success) == ((1, False, 0, 4), (0, False, 0, 2),
                              (0, True, 0, 1), (1, True, mark, 6 if mark == 1 else 5)),
            "successful fourth generation")
    require(runs(missing) == ((1, False, 0, 4), (0, False, 0, 5)), "incomplete fifth generation")


def state(row):
    return struct.unpack("<192I", bytes.fromhex(row["state"]))


def number(value):
    return value if type(value) is int else int(value, 16)


def check_recording(path, reset):
    final_path = path.with_name("final.json")
    for file in (path, final_path):
        require(file.is_file() and not file.is_symlink(), "local record required")
    require(path.name.endswith("trace.json"), "unexpected record name")
    final = json.loads(final_path.read_text(encoding="utf-8"))
    with path.open(encoding="utf-8") as stream:
        trace = json.load(stream)
    require(final["stamp"] == trace["sha256"], "unpaired application samples")
    require([(r["frame"], r["external_gamma_input"]) for r in trace["controlled_gamma"]]
            == [(7, [0, 1])], "unexpected controlled input")

    phases = final["phases"]
    edge = external((r[0], r[7]) for r in phases)
    # These opaque event identities never leave the process. No register
    # values, samples or paths are printed, serialized or used as test labels.
    keys = [(r[0], r[1], number(r[2]), number(r[3])) for r in phases[edge-3:edge+4]]
    matching, points = [], []
    for row in trace["lab"]["pts"]:
        if row["frame"] < 14 or not row.get("state") or not row.get("inputs"):
            continue
        tick, work, bank = row["frame"], *map(number, row["inputs"][5:7])
        points.append((tick, work, bank, state(row)))
        key = (tick, row["core"], number(row["pc"]), number(row["lr"]))
        matching.append((key, (work, bank)))
    bracket(keys, matching)
    zero = readiness((tick, work, bank) for tick, work, bank, _ in points)
    tail = points[zero:]
    require(len(tail) == 205 and tail[0][3][6:8] == (3, 3), "unobserved worker transition")
    require(all(work == bank == s[51] == s[48] == s[58] == s[37] == 0 and s[109] == 4
                for _, work, bank, s in tail), "post-change gate differs")
    flip, = [s for tick, _, bank, s in points if tick == 15 and bank == 0]
    require((flip[51], flip[36], flip[91], flip[109]) == (1, 2, 15, 3), "collection boundary")

    def running(tick, generation):
        return [(work, bool(s[48]), s[58]) for t, work, _, s in points
                if t == tick and s[33] == generation and s[36] == 1 and s[6] == 3]

    mark = 6 if reset else 1
    check_workers(running(14, 4), running(16, 5), mark)
    windows = [(w["frame"], state(w)) for w in trace["lab"]["windows"] if w["frame"] >= 14]
    require([t for t, _ in windows] == list(range(14, 22)), "window membership")
    for (tick, s), epoch in zip(windows, (4, 4, 5, 6, 6, 7, 7, 8), strict=True):
        expected = mark if epoch <= 5 else 6
        stages = (expected, expected, 0, expected if epoch == 4 else 0, expected)
        require(s[1] == s[33] == epoch and s[40] == (2 if reset else 4), "incorrect policy or epoch")
        require(s[55:60] == (stages if tick != 21 else (0,) * 5), "stage results")
        require(s[6:8] == ((4, 4) if tick != 21 else (3, 2)), "worker state")
        require(s[25] == int(tick == 15) and s[109] == (3 if tick == 14 else 4),
                "publication window")
    return len(phases), len(points), len(tail)


class GammaInputs(unittest.TestCase):
    def test_external_change_belongs_to_tick_16(self):
        data = [(tick, f"000{available}") for tick, available in series(PHASES)]
        self.assertEqual(external(data), 203)
        self.assertEqual(len(data), 292)
        self.assertEqual([(k, len(list(g))) for k, g in groupby(pair for _, pair in data)],
                         [("0000", 53), ("0001", 150), ("0000", 89)])
        self.assertEqual([pair for tick, pair in data if tick == 16], ["0001"] * 6 + ["0000"] * 25)

    def test_changed_token_or_shifted_edge_is_not_the_observed_input(self):
        data = [(tick, f"000{available}") for tick, available in series(PHASES)]
        for encoded in ("0100", "0001", "0002", "00", "000000", "0 00"):
            with self.subTest(value=encoded), self.assertRaises(ValueError):
                external([*data[:203], (16, encoded), *data[204:]])

    def test_work_recovers_before_normal_bank_switch(self):
        points = series(POINTS)
        start = readiness(points)
        self.assertEqual((len(points), len(points[start:])), (335, 205))
        self.assertEqual(points[start - 1:start + 1], [(16, 1, 0), (16, 0, 0)])
        self.assertEqual(Counter((work, bank) for tick, work, bank in points if tick == 15),
                         {(1, 1): 37, (1, 0): 1})
        with self.assertRaises(ValueError):
            readiness((t, bank, work) for t, work, bank in points)
        with self.assertRaises(ValueError):
            readiness([*points[:-1], (21, 1, 0)])

    def test_gamma_binding_can_follow_a_temporary_zero(self):
        for mark, count in ((1, 6), (6, 5)):
            success = [(1, False, 0)] * 4 + [(0, False, 0)] * 2 + [(0, True, 0)] + [(1, True, mark)] * count
            missing = [(1, False, 0)] * 4 + [(0, False, 0)] * 5
            check_workers(success, missing, mark)
            with self.assertRaises(ValueError):
                check_workers(success, [*missing[:-1], (1, True, mark)], mark)
            with self.assertRaises(ValueError):
                check_workers(success, missing, 7 - mark)

    def test_two_streams_do_not_prove_write_order(self):
        keys = list(range(7))
        ends = [(0, (1, 0)), (6, (0, 0))]
        bracket(keys, ends)
        for changed in (ends[::-1], ends + ends, ends[:1], [ends[0], (3, (0, 0)), ends[1]]):
            with self.assertRaises(ValueError):
                bracket(keys, changed)

    @unittest.skipUnless(os.environ.get("A7CR_GAMMA_INPUT_COMPARE") == "1", "requires local observations")
    def test_four_local_recordings(self):
        for run in ("ABSENT", "AWAIT"):
            for label in ("260", "RESET"):
                with self.subTest(run=run, label=label):
                    path = Path(os.environ[f"A7CR_GAMMA_INPUT_{run}_{label}"])
                    self.assertEqual(check_recording(path, label == "RESET"), (292, 335, 205))


if __name__ == "__main__":
    unittest.main()

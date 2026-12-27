"""Read-only projection of two application messages. No CPU, firmware or device I/O.

The default cases use synthetic queue snapshots. The optional comparison reads only
the video_tracking collection in each of four local recordings. Never log raw rows.
"""
from __future__ import annotations

import ast
import json
import os
import struct
import unittest
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORD = struct.calcsize("<I")
PAIR = ("offer-video", "first-offered", "offer-video", "second-offered")
SOURCES = ("253", "270", "260", "RESET")


def require(ok, label):
    if not ok:
        raise ValueError(label)


def declaration(tree, function):
    method = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function)
    cases = next(n.value for n in method.body if isinstance(n, ast.Assign)
                 and getattr(n.targets[0], "id", "") == "cases")
    return tuple((ast.literal_eval(c.elts[0]), ast.literal_eval(c.elts[-2])) for c in cases.elts)


def catalogue():
    """Read existing fixture declarations without importing or running any tracing machinery."""
    source = ROOT / "tools/native_recipe/cp_publication_ack_probe.py"
    producer = ROOT / "tests/sd260_native_queue_support.py"
    reference = ast.parse(source.read_text(encoding="utf-8"))
    native = ast.parse(producer.read_text(encoding="utf-8"))
    sites = declaration(reference, "queue_callbacks")
    require(sites == declaration(native, "producers") and len(set(sites)) == 10, "inventory changed")
    labels = {"PRIMARY", "OTHER", "WRAPPER", "HEAD", "POOL", "CAPACITY"}
    constants = {}
    for item in reference.body + native.body:
        if not isinstance(item, ast.Assign):
            continue
        dest = item.targets[0]
        pairs = (zip(dest.elts, item.value.elts) if isinstance(dest, ast.Tuple)
                 and isinstance(item.value, ast.Tuple) else [(dest, item.value)])
        for key, value in pairs:
            if isinstance(key, ast.Name) and key.id in labels:
                constants[key.id] = ast.literal_eval(value)
    require(set(constants) == labels and constants["CAPACITY"] == 32, "incomplete constants")
    # Compare the recorded return site of each call to the exact producer list.
    returns = {(end + WORD) | 1: i for i, (_, end) in enumerate(sites, 1)}
    require(len(returns) == 10, "duplicate enqueue sites")
    return constants, returns


def word(value):
    if isinstance(value, str) and value.startswith("0x"):
        value = int(value, 16)
    require(type(value) is int and 0 <= value < 1 << 32, "invalid observation word")
    return value


def fields(row, label, count):
    result = tuple(map(word, row[label]))
    require(len(result) == count, "incomplete " + label)
    return result


@dataclass(frozen=True)
class Observation:
    tick: int
    sites: tuple
    subsequent_snapshots: int
    similar_wrappers: int
    matching_descriptors: int
    pool_returns: int
    matching_returns: int


def project(rows, identities=None):
    """Check what the observed queue can establish, without crediting a reader."""
    ref, returns = catalogue()
    positions = [i for i, r in enumerate(rows) if r["point"] in PAIR]
    require(len(positions) == 4 and positions == list(range(positions[0], positions[0] + 4)),
            "missing, repeated or interrupted pair")
    pair = [rows[i] for i in positions]
    require(tuple(r["point"] for r in pair) == PAIR, "pair ordering")
    a, first, b, second = pair
    require(all((r["frame"], r["core"], r["task"]) == (a["frame"], a["core"], a["task"])
                for r in pair), "mixed contexts")
    sites = tuple(returns.get(word(r["lr"])) for r in (a, b))
    head, pool, size = ref["HEAD"], ref["POOL"], ref["CAPACITY"]
    first_node, second_node = (fields(r, "args", 10)[0] for r in (first, second))
    require(first_node and second_node and len({head, first_node, second_node}) == 3, "node reuse")
    views = ((head, head, 0, pool), (first_node, first_node, 1, pool),
             (first_node, first_node, 1, pool), (first_node, second_node, 2, pool))
    for r, expected in zip(pair, views):
        require(fields(r, "video_head", 4) == fields(r, "q", 4) == expected, "queue disagreement")
        require(fields(r, "pool", 3)[1:] == (size, size - 1 - expected[2]), "pool accounting")
    require((fields(a, "pool", 3)[0], fields(b, "pool", 3)[0]) == (first_node, second_node),
            "wrong allocation")
    t1, t2 = (fields(r, "video_tail", 10) for r in (first, second))
    require(t1 == fields(b, "video_tail", 10), "intervening descriptor change")
    require(t1[:2] == (head, head) and t2[:2] == (head, first_node), "tail links")
    body = fields(a, "args", 10)[2]
    require(body and fields(a, "args", 10)[2:4] == fields(b, "args", 10)[2:4] == (body, 0),
            "different submitted objects or selector")
    for row, tail in ((first, t1), (second, t2)):
        require(fields(row, "args", 10)[3] == tail[7] == tail[9] == body, "subject disagreement")
        require((tail[3], tail[5], tail[6], tail[8]) == (0, 0, 0, 0), "descriptor shape")
    require(t1[2] == ref["WRAPPER"] + 1 and t1[4] == ref["PRIMARY"] + 1, "primary changed")
    require(t2[2] and t2[4] and t2[2] != t1[2] and t2[4] not in (ref["OTHER"] + 1, t1[4]),
            "secondary role changed")

    # Observe until the end of this trace only. A matching wrapper, payload,
    # timer or pool does not identify either node. Reject unsupported progress.
    seen = similar = matched = freed = returned = 0
    for r in rows[positions[-1] + 1:]:
        if "video_head" in r or "video_tail" in r:
            require(fields(r, "video_head", 4) == views[-1] and fields(r, "video_tail", 10) == t2,
                    "queue changed after insert")
            seen += 1
        if r["point"] == "other-wrapper":
            descriptor, obj, kind, wrapper = fields(r, "args", 10)[:4]
            similar += int((obj, kind, wrapper) == (body, t2[8], t2[2]))
            matched += int(descriptor in (first_node + 2 * WORD, second_node + 2 * WORD))
        elif r["point"] == "free":
            collection, node = fields(r, "args", 10)[:2]
            freed += int(collection == pool)
            returned += int(collection == pool and node in (first_node, second_node))
        else:
            require(r["point"] in ("recycle", "prepare"), "unclassified subsequent event")
    require(seen, "no later queue snapshot")
    if identities is not None:
        # Compare call and callback identities privately, never persist them.
        identities.add((word(a["lr"]), word(b["lr"]), t1[2], t1[4], t2[2], t2[4]))
    return Observation(a["frame"], sites, seen, similar, matched, freed, returned)

def synthetic():
    """Generate two independent nodes and misleading events on a shared subject."""
    ref, returns = catalogue()
    head, pool = ref["HEAD"], ref["POOL"]
    body, left, right, spare = 7, 10, 20, 30
    wrap, aux = 3, 5
    first = [head, head, ref["WRAPPER"] + 1, 0, ref["PRIMARY"] + 1, 0, 0, body, 0, body]
    second = [head, left, wrap, 0, aux, 0, 0, body, 0, body]
    ninth = next(site for site, index in returns.items() if index == 9)

    def event(point, depth, args, site=0):
        queue = ((head, head), (left, left), (left, right))[depth]
        view = [*queue, depth, pool]
        tail = ([], first, second)[depth]
        return dict(point=point, frame=1, task=["test"], core=1, q=view.copy(),
                    video_head=view, video_tail=tail.copy(), lr=site,
                    pool=[[left, right, spare][depth], 32, 31 - depth], args=args + [0] * (10 - len(args)))

    return [event("offer-video", 0, [0, 0, body], ninth),
            event("first-offered", 1, [left, 1, 0, body]),
            event("offer-video", 1, [0, 0, body], 1),
            event("second-offered", 2, [right, 2, 0, body]),
            event("other-wrapper", 2, [spare + 2 * WORD, body, 0, wrap]),
            event("free", 2, [pool, spare])]


def recording(key, identities):
    """Private inputs stay local. A requested comparison cannot fall back to synthetic data."""
    file = Path(os.environ["A7CR_VIDEO_PAIR_" + key])
    require(file.is_file() and not file.is_symlink() and file.name.endswith("trace.json")
            and file.stat().st_size <= 150_000_000, "expected local trace")
    with file.open(encoding="utf-8") as stream:
        rows = json.load(stream)["video_tracking"]
    return project(rows, identities)


class VideoPair(unittest.TestCase):
    def test_common_object_and_pool_do_not_identify_node(self):
        rows = synthetic()
        self.assertEqual(project(rows), Observation(1, (9, None), 2, 1, 0, 1, 0))
        rows.insert(0, rows[-2].copy())  # same wrapper before this pair exists
        self.assertEqual(project(rows), Observation(1, (9, None), 2, 1, 0, 1, 0))

    def test_matching_event_must_be_counted_separately_from_pool_return(self):
        rows = synthetic()
        node = rows[3]["args"][0]
        rows[4]["args"][0] = node + 2 * WORD
        self.assertEqual(project(rows), Observation(1, (9, None), 2, 1, 1, 1, 0))
        rows[5]["args"][1] = node
        self.assertEqual(project(rows), Observation(1, (9, None), 2, 1, 1, 1, 1))
        rows[5]["args"][0] = 1  # wrong pool
        self.assertEqual(project(rows).matching_returns, 0)

    def test_site_classification_uses_the_recorded_caller(self):
        rows = synthetic()
        _, returns = catalogue()
        for site, ordinal in returns.items():
            rows[0]["lr"] = site
            self.assertEqual(project(rows).sites, (ordinal, None))
        rows[0]["lr"], rows[2]["lr"] = rows[2]["lr"], rows[0]["lr"]
        self.assertEqual(project(rows).sites, (None, 10))

    def test_legacy_or_inconsistent_projection_is_rejected(self):
        ref, _ = catalogue()
        rows = synthetic()
        rows[1]["video_tail"][9] = rows[2]["video_tail"][9] = 0
        with self.assertRaisesRegex(ValueError, "subject disagreement"):
            project(rows)
        for index, field, position, value in (
            (0, "args", 2, 0), (1, "video_tail", 9, 0), (2, "video_tail", 8, 1),
            (2, "pool", 2, 0), (3, "args", 0, 10), (3, "video_head", 2, 1),
            (3, "video_tail", 1, 0), (3, "video_tail", 2, ref["WRAPPER"] + 1),
            (3, "video_tail", 4, ref["OTHER"] + 1), (3, "video_tail", 4, ref["PRIMARY"] + 1),
            (3, "video_tail", 7, 0), (3, "video_tail", 9, 0), (4, "video_head", 2, 0),
        ):
            with self.subTest(index=index, field=field, position=position):
                rows = synthetic()
                rows[index][field][position] = value
                with self.assertRaises(ValueError):
                    project(rows)

    def test_incomplete_or_changed_window_requires_new_review(self):
        rows = synthetic()
        for items in (rows[:4], rows[1:], rows + rows, rows[:1] + rows[2:]):
            with self.assertRaises(ValueError):
                project(items)
        for value in ("callback-done", "walk"):
            rows = synthetic()
            rows[4]["point"] = value
            with self.assertRaises(ValueError):
                project(rows)
        rows = synthetic()
        rows[2]["frame"] += 1
        with self.assertRaises(ValueError):
            project(rows)

    @unittest.skipUnless(os.environ.get("A7CR_VIDEO_PAIR_COMPARE") == "1", "needs local recordings")
    def test_four_local_observations(self):
        identities = set()
        for key, tick, later, similar, released in zip(
            SOURCES, (9, 13, 14, 14), (6, 14, 6, 6), (1, 2, 1, 1), (0, 3, 0, 0), strict=True
        ):
            with self.subTest(run=key):
                observed = recording(key, identities)
                self.assertEqual(observed, Observation(tick, (9, None), later, similar, 0, released, 0))
        self.assertEqual(len(identities), 1, "the four captures did not use the same pair")


if __name__ == "__main__":
    unittest.main()

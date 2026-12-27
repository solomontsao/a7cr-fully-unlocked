"""Read-only call/return checks for the application queue. No device or emulator.

Private identities are compared only in memory. Decisions and test failures use
ordinals, roles and counts. Synthetic fixtures below do not model hardware.
"""
from __future__ import annotations

import json
import os
import unittest
from dataclasses import dataclass
from pathlib import Path

if __package__:
    from .test_sd260_firstframe_video_pair import PAIR, WORD, catalogue, fields, require, synthetic, word
else:
    from test_sd260_firstframe_video_pair import PAIR, WORD, catalogue, fields, require, synthetic, word

PREFIX = ("post", "compare", "matched", "continue-post")
CALLS = ("walk", "wrapper", "primary", "transfer", "lock-transfer", "unlock-transfer",
         "reader-return", "other-wrapper", "other-handler", "reader-return")
CLEANUP = ("recycle", "free", "free", "exit")
OTHER = ("recycle", "free", "other-wrapper", "prepare")


@dataclass(frozen=True)
class Result:
    offer_tick: int
    walk_tick: int | None
    release_tick: int | None
    failed_compares: int
    handler_returns: int
    node_returns: int
    primary_transfers: int
    secondary_transfers: int
    unrelated_wrappers: int
    unrelated_frees: int
    final_depth: int


def args(row):
    return fields(row, "args", 10)


def span(rows):
    return tuple(r["point"] for r in rows)


def check_pair(rows, origins):
    """Independently bind both links and all captured arguments to the original pair."""
    catalog, sites = catalogue()
    loc = [j for j, r in enumerate(rows) if r["point"] in PAIR]
    require(len(loc) == 4 and loc[-1] - loc[0] == 3, "incomplete or duplicated enqueue")
    offer = rows[loc[0]:loc[-1] + 1]
    require(span(offer) == PAIR, "wrong pair order")
    a, left, b, right = offer
    require(all((r["frame"], r["task"], r["core"]) == (a["frame"], a["task"], a["core"])
                for r in offer), "mixed producers")
    ref = word(a["lr"]), word(b["lr"])
    require((sites.get(ref[0]), sites.get(ref[1])) == (9, None), "different producer")
    head, pool = catalog["HEAD"], catalog["POOL"]
    first, second = args(left)[0], args(right)[0]
    require(first and second and len({head, first, second}) == 3, "duplicate nodes")
    full = (first, second, 2, pool)
    initial, single = (head, head, 0, pool), (first, first, 1, pool)
    for r, queue in zip(offer, (initial, single, single, full), strict=True):
        require(fields(r, "video_head", 4) == fields(r, "q", 4) == queue, "unexpected queue")
        require(fields(r, "pool", 3)[1:] == (32, 31 - queue[2]), "unexpected pool delta")
    require((fields(a, "pool", 3)[0], fields(b, "pool", 3)[0]) == (first, second), "node allocation")
    before = fields(left, "video_tail", 10)
    node, tail = fields(right, "video_node", 10), fields(right, "video_tail", 10)
    require(before == fields(left, "video_node", 10) == fields(b, "video_node", 10)
            == fields(b, "video_tail", 10), "first identity drift")
    require(before[:2] == (head, head) and node == (second, *before[1:])
            and tail[:2] == (head, first), "broken links")
    subject = args(a)[2]
    require(subject and args(a)[2:4] == args(b)[2:4] == (subject, 0), "offer body")
    for row, snapshot in ((left, node), (right, tail)):
        require(args(row)[3] == snapshot[7] == snapshot[9] == subject and snapshot[8] == 0,
                "payload or trailing subject mismatch")
        require(not any(snapshot[i] for i in (3, 5, 6)), "new shape")
    require(node[2] == catalog["WRAPPER"] + 1 and node[4] == catalog["PRIMARY"] + 1, "main route")
    require(tail[2] and tail[4] and tail[2] != node[2]
            and tail[4] not in (node[4], catalog["OTHER"] + 1), "auxiliary route")
    if origins is not None:
        origins.add((ref, node[2], node[4], tail[2], tail[4]))
    require(not any(fields(right, "ack", 16)), "unexpected receipt on admission")
    return right["frame"], rows[loc[-1] + 1:], (initial, full, node, tail)


def project(rows, origins=None):
    tick, rest, (empty, full, node, tail) = check_pair(rows, origins)
    first, second, _, pool = full
    head = empty[0]
    descriptors = (first + 2 * WORD, second + 2 * WORD)
    subject = node[7]
    # A blank field has no hardware semantics. A change needs a new review.
    require(all(not any(fields(r, "ack", 16)) for r in rest), "changed receipt observation")
    misses = unrelated = freed = completed = returned = main = auxiliary = 0
    walk = release = None
    current = full
    i = 0
    while i < len(rest):
        r = rest[i]
        if r["point"] in OTHER:
            require(fields(r, "q", 4) == current, "interleaved queue change")
            if r["point"] == "other-wrapper":
                require(args(r)[0] not in descriptors, "additional matching descriptor")
                unrelated += 1
            if r["point"] == "free":
                require(args(r)[0] == pool and args(r)[1] not in (first, second), "unpaired release")
                freed += 1
            i += 1
            continue

        require(r["point"] == "post" and current == full, "unclassified transition")
        post = args(r)[0]
        require(post and post == args(r)[1], "post argument")
        require(span(rest[i:i+2]) == PREFIX[:2], "incomplete comparison")
        compare = args(rest[i+1])
        require(compare[9] == post, "comparison belongs to another request")
        miss = compare[1] != post
        expected = ("post", "compare", "exit") if miss else PREFIX + CALLS + CLEANUP
        group = rest[i:i+len(expected)]
        require(span(group) == expected, "missing, repeated or out-of-order call")
        require(all((x["task"], x["core"]) == (r["task"], r["core"]) for x in group),
                "wrong consuming task")
        require(all(fields(x, "q", 4) == full for x in group[:-1]), "premature queue change")
        end = group[-1]
        require(fields(end, "body", 7)[5] == post, "wrong post result")
        i += len(group)
        if miss:
            require(fields(end, "q", 4) == full, "mismatched request drained queue")
            misses += 1
            continue

        require(args(group[2]) == compare and args(group[3])[9] == post, "wrong match")
        calls = group[len(PREFIX):-len(CLEANUP)]
        walk = calls[0]["frame"]
        require(args(calls[0])[9] == post, "wrong traversal")
        for event in calls:
            if event["point"] not in ("transfer", "lock-transfer", "unlock-transfer"):
                require(fields(event, "video_node", 10) == node
                        and fields(event, "video_tail", 10) == tail, "descriptor drift")
        for ordinal, (item, descriptor, payload, wrapper, handler, ret) in enumerate((
            (first, descriptors[0], node, calls[1], calls[2], calls[6]),
            (second, descriptors[1], tail, calls[7], calls[8], calls[9]),
        )):
            require(args(wrapper)[:4] == (descriptor, subject, payload[8], payload[2]), "wrapper inputs")
            known = ((subject, 0, 0, payload[4]) if ordinal == 0
                     else (subject, subject, payload[4], payload[2]))
            require(args(handler)[:4] == known, "handler target or body")
            for event in (wrapper, handler, ret):
                values = args(event)
                require(values[5:7] == (item, descriptor) and values[8:10] == (head, post),
                        "node, descriptor or request changed")
            completed += 1
        require(args(calls[3])[5] == subject, "transfer subject")
        main += span(calls[3:6]).count("transfer")
        auxiliary += span(calls[8:10]).count("transfer")
        # A free entry is a request. The next pool snapshot must show its effect.
        _, first_free, second_free, end = group[-4:]
        require(args(first_free)[:2] == (pool, first) and args(second_free)[:2] == (pool, second),
                "pool or returned node changed")
        count = fields(first_free, "pool", 3)[2]
        require(fields(second_free, "pool", 3) == (first, 32, count + 1)
                and fields(end, "pool", 3) == (second, 32, count + 2)
                and count + 2 <= 32, "pool return not confirmed")
        require(fields(end, "q", 4) == empty, "pair still queued")
        returned += 2
        release = end["frame"]
        current = empty
    return Result(tick, walk, release, misses, completed, returned, main, auxiliary,
                  unrelated, freed, current[2])

def example(miss=False):
    """Synthetic software events. Symbols in the public fixture are never executed."""
    rows = synthetic()[:4]
    for r in rows[1:]:
        r["video_node"] = r["video_tail"].copy()
    a, left, _, right = rows
    first, second, _, pool = right["q"]
    head = a["q"][0]
    node, tail = left["video_node"].copy(), right["video_tail"]
    node[0] = second
    right["video_node"] = node
    right["ack"] = [0] * 16
    body = node[7]

    def emit(point, params=(), *, empty=False, tick=2, free_count=29, latest=30):
        queue = a["q"] if empty else right["q"]
        event = dict(point=point, args=[*params, *([0] * (10 - len(params)))], frame=tick,
                     task=["consumer"], core=0, q=queue.copy(), pool=[latest, 32, free_count],
                     video_node=node.copy(), video_tail=tail.copy(), ack=[0] * 16)
        if point == "exit":
            event["body"] = [0, 0, 0, 0, 0, request, 0]
        rows.append(event)

    if miss:
        request = 1
        emit("post", (request, request))
        emit("compare", (0, 2, 0, 0, 0, 0, 0, 0, 0, request))
        emit("exit")
    request = 2
    emit("post", (request, request))
    for point in ("compare", "matched", "continue-post", "walk"):
        emit(point, (0, request, 0, 0, 0, 0, 0, 0, 0, request))
    for ident, item, wrapper, handler in ((first, node, "wrapper", "primary"),
                                         (second, tail, "other-wrapper", "other-handler")):
        descriptor = ident + 2 * WORD
        suffix = (0, ident, descriptor, 0, head, request)
        emit(wrapper, (descriptor, body, 0, item[2], *suffix))
        if ident == first:
            emit(handler, (body, 0, 0, item[4], *suffix))
            emit("transfer", (0, 0, 0, 0, 0, body))
            emit("lock-transfer")
            emit("unlock-transfer")
        else:
            emit(handler, (body, body, item[4], item[2], *suffix))
        emit("reader-return", (0, 0, 0, 0, *suffix))
    emit("recycle")
    emit("free", (pool, first))
    emit("free", (pool, second), free_count=30, latest=first)
    emit("exit", empty=True, tick=3, free_count=31, latest=second)
    return rows


def local(name, origins):
    file = Path(os.environ["A7CR_VIDEO_RETURN_" + name])
    require(file.is_file() and not file.is_symlink() and file.name.endswith("trace.json")
            and file.stat().st_size <= 200_000_000, "local application trace required")
    with file.open(encoding="utf-8") as source:
        rows = json.load(source)["video_tracking"]
    admitted = next(i for i, r in enumerate(rows) if r["point"] == "second-offered")
    expected = {"253": 33, "LONG_253": 24}.get(name, 0 if name.startswith("LONG_") else 15)
    require(len(rows) - admitted - 1 == expected, "observation window differs")
    return project(rows, origins)


class VideoReturns(unittest.TestCase):
    def test_distinguish_one_transfer_two_returns_and_two_pool_confirmations(self):
        self.assertEqual(project(example()), Result(1, 2, 3, 0, 2, 2, 1, 0, 0, 0, 0))
        self.assertEqual(project(example(miss=True)), Result(1, 2, 3, 1, 2, 2, 1, 0, 0, 0, 0))

    def test_last_available_observation_is_not_a_timeout(self):
        pair = example()[:4]
        self.assertEqual(project(pair), Result(1, None, None, 0, 0, 0, 0, 0, 0, 0, 2))
        unrelated = synthetic()[4:]
        for r in unrelated:
            r["ack"] = [0] * 16
        self.assertEqual(project(pair + unrelated), Result(1, None, None, 0, 0, 0, 0, 0, 1, 1, 2))

    def test_same_body_wrong_node_or_target_never_counts(self):
        cases = (("wrapper", 0), ("primary", 3), ("transfer", 5), ("other-wrapper", 3),
                 ("other-handler", 2), ("reader-return", 5), ("reader-return", 6),
                 ("reader-return", 9), ("free", 1))
        for point, pos in cases:
            with self.subTest(point=point, argument=pos):
                rows = example()
                event = next(r for r in rows if r["point"] == point)
                event["args"][pos] += 1
                with self.assertRaises(ValueError):
                    project(rows)
        rows = example()
        left, right = (r for r in rows if r["point"] == "reader-return")
        right["args"] = left["args"]
        with self.assertRaises(ValueError):
            project(rows)

    def test_changed_or_incomplete_observations_require_review(self):
        for label in ("reader-return", "free", "exit", "transfer", "matched", "lock-transfer"):
            with self.subTest(removed=label):
                rows = example()
                index = next(i for i, r in enumerate(rows) if r["point"] == label)
                with self.assertRaises(ValueError):
                    project(rows[:index] + rows[index + 1:])
        for field, position in (("body", 5), ("pool", 2), ("q", 2), ("ack", 0)):
            with self.subTest(changed=field):
                rows = example()
                rows[-1][field][position] += 1
                with self.assertRaises(ValueError):
                    project(rows)
        rows = example()
        rows[-3]["task"] = ["different"]
        with self.assertRaises(ValueError):
            project(rows)

    def test_unexpected_extra_transfer_needs_separate_attribution(self):
        rows = example()
        index = span(rows).index("other-handler") + 1
        rows.insert(index, rows[span(rows).index("transfer")].copy())
        with self.assertRaises(ValueError):
            project(rows)

    @unittest.skipUnless(os.environ.get("A7CR_VIDEO_RETURN_COMPARE") == "1", "needs local recordings")
    def test_private_groups(self):
        origins = set()
        expected = {
            "253": Result(9, 9, 9, 0, 2, 2, 1, 0, 3, 3, 0),
            "LONG_253": Result(9, 11, 12, 2, 2, 2, 1, 0, 0, 0, 0),
        }
        for label, tick in (("260", 14), ("RESET", 14), ("270", 13)):
            expected[label] = Result(tick, None, None, 0, 0, 0, 0, 0, 3, 3, 2)
            expected["LONG_" + label] = Result(tick, None, None, 0, 0, 0, 0, 0, 0, 0, 2)
        for label, claimed in expected.items():
            with self.subTest(name=label):
                self.assertEqual(local(label, origins), claimed)
        self.assertEqual(len(origins), 1, "different producer or callback identities")


if __name__ == "__main__":
    unittest.main()

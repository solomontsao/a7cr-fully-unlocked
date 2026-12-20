"""Synthetic fixtures only. Run python3 -B test_trace_review.py -v."""
from pathlib import Path
import tempfile
import unittest

import trace_review as tr


def predicate(mode, code):
    """One artificial caller-matched predicate sample, without a trace dump."""
    state = dict(k=1, r=[hex(mode)])
    return [dict(state, pc="0xa96c0c", lr="0x127b51"),
            dict(state, pc=tr.SELECT, commit=[code, code, 0, code, code]),
            dict(pc="0x127b52"), dict(pc="0x127b76" if mode == 1 else tr.APPLY)]


def window(irq, before, after, local, returned):
    values = [(before, 0), (after, 4), (after, local), (returned, returned)]
    return [dict(pc=pc, k=irq, r=[hex(reg)], mask=mask, raw=[0] * 13,
                 commit=[1, 1, 0, 1, 1])
            for pc, (mask, reg) in zip(tr.COLLECTION_SITES, values)]


def fixture():
    """Two toy publications. The second copy returns the first frame."""
    events, rows, copies = [], [], []
    for i in (1, 2):
        events.extend(window(i, 0, 4, 0, 0))
        for pc in (tr.APPLY, tr.POST, tr.RETURN):
            events.append(dict(pc=pc, k=i, epoch=i, pub=i, commit=[1, 1, 0, 1, 1]))
        rows.append(dict(irq=i, source=i, publication=i, mask=0, queues=[[65]],
                         slots=[2] + [0] * 55, frames=[[hex(i)]],
                         released=[] if i == 1 else ["0x1"]))
        copies.append(dict(why="copied", irq=i, source=i, publication=i,
                           slots=[[i, 2, i]], links=[[i, i]]))
    return dict(events=events, iterations=2, cp="synthetic", after_mode=3,
                trace=dict(error=None, faults=[], archive_sha256="synthetic",
                           hardware_acceptance="pending", rows=rows, census=copies))


class TraceTests(unittest.TestCase):
    def test_continuous_mode_1_is_not_a_stall_diagnosis(self):
        points = [tr.COLLECT, "0x4dd020"]
        sample = dict(core=0, task=158, frame=2, sp="0x40", mode=["0x1"], g=["0x2"],
                      life=["0x314c524e", "0x0", "0x0"], stages=["0x0"]*5)
        route = dict(pcs=points, events=[dict(sample, i=i, pc=p, busy=[hex(i*2)]) for i,p in enumerate(points)])
        counts = tr.continuous_windows(route, "270")
        self.assertEqual(counts["mode_1_r0_2_to_2"], 1)
        self.assertEqual(counts["shared_mask_0_to_2"], 1)
        self.assertEqual(counts["zero_serial_and_epoch_at_entry"], 1)
        self.assertEqual(counts["zero_stage_words_at_entry"], 1)
        route["events"][1]["task"] += 1
        with self.assertRaises(ValueError):
            tr.continuous_windows(route, "270")

    def test_unpaired_collector_cannot_be_spliced(self):
        route = dict(pcs=[tr.COLLECT, "0x4dd020"], events=[dict(pc=tr.COLLECT)])
        with self.assertRaises(ValueError):
            tr.continuous_windows(route, "253")

    def test_all_four_sixty_source_windows(self):
        for version in ("253", "270"):
            for mode in (1, 3):
                with self.subTest(version=version, mode=mode):
                    blocked = version == "270" and mode == 1
                    events = []
                    for source in range(1, 61):
                        before = 12 if blocked and source > 1 else 0
                        after = (before or 4) if version == "270" else 0
                        events.extend(window(source, before, after, 4 if blocked else 0,
                                             12 if blocked else 0))
                    if version == "270":
                        events.append(dict(pc=tr.SELECT, k=2 if blocked else 1))
                    result = tr.collection_windows(events, 60)
                    self.assertEqual(result["sources_raw_2_3_zero_at_all_four_sites"], 60)
                    expected = {"0->0": 60} if version == "253" else {"0->4": 60}
                    self.assertEqual(result["aux_shared_mask"],
                                     {"0->4": 1, "12->12": 59} if blocked else expected)
                    self.assertEqual(result["main_local_r0_to_returned_mask"],
                                     {"4->12": 60} if blocked else {"0->0": 60})
                    self.assertEqual(result["first_selector_round"],
                                     None if version == "253" else (2 if blocked else 1))

    def test_busy_raw_observation_changes_count(self):
        events = window(1, 0, 4, 0, 0)
        events[2]["raw"][3] = 1
        stats = tr.collection_windows(events, 1)
        self.assertEqual(stats["sources_raw_2_3_zero_at_all_four_sites"], 0)

    def test_monitor_must_match_same_round(self):
        events = window(1, 0, 4, 0, 0)
        events[2]["k"] = 2
        with self.assertRaises(ValueError):
            tr.collection_windows(events, 1)

    def test_conflict_at_post_never_credited(self):
        data = fixture()
        next(e for e in data["events"] if e["pc"] == tr.POST)["commit"][3] = 7
        with self.assertRaises(ValueError):
            tr.segment(data, "270", 3)

    def test_zero_secondary_is_not_missing_gamma(self):
        s = tr.receipts([1, 1, 0, 1, 1])
        self.assertEqual((s["cc1_secondary"], s["gamma"]), (0, 1))
        self.assertEqual(tr.receipts([1, 1, 1, 0, 1])["gamma"], 0)

    def test_short_receipt_array_rejected(self):
        with self.assertRaises(ValueError):
            tr.receipts([1, 1, 1, 1])

    def test_gamma_producer_and_skip_predicate_are_distinct(self):
        s = tr.selector_samples(predicate(1, 1) + predicate(1, 6), 1)
        self.assertEqual(s["getter_skip_predicate_samples"], 2)
        self.assertEqual(s["gamma_receipt_histogram"], {"1": 1, "6": 1})
        self.assertEqual(s["secondary_cc1_zero_samples"], 2)
        control = tr.selector_samples(predicate(3, 1), 3)
        self.assertEqual(control["getter_skip_predicate_samples"], 0)
        self.assertEqual(control["gamma_receipt_histogram"], {"1": 1})

    def test_unrelated_caller_rejected(self):
        events = predicate(1, 1)
        events[0]["lr"] = "0x1"
        with self.assertRaises(ValueError):
            tr.selector_samples(events, 1)

    def test_continuous_nonzero_word_never_proves_a_new_publication(self):
        route = dict(pcs=[tr.POST, tr.SELECT, *tr.POOL],
                     events=[dict(pc=tr.POST, pub=[x]) for x in ("0x0", "0x1", "0x1")])
        counts = tr.continuous(route, "270")
        self.assertEqual((counts["zero_pub"], counts["nonzero_pub_unverified"]), (1, 2))
        self.assertNotIn("verified_generation_posts", counts)
        self.assertEqual(tr.continuous(route, "253")["legacy_post"], 3)

    def test_synthetic_frame_lifecycle(self):
        counts = tr.segment(fixture(), "270", 3)
        self.assertEqual(counts["verified_generation_posts"], 2)
        self.assertEqual((counts["frames"], counts["released"], counts["held_at_end"]), (2, 1, 1))

    def test_stale_publication_rejected(self):
        data = fixture()
        data["trace"]["rows"][1]["publication"] = 1
        with self.assertRaises(ValueError):
            tr.segment(data, "270", 3)

    def test_missing_copy_link_rejected(self):
        data = fixture()
        data["trace"]["census"][0]["links"] = []
        with self.assertRaises(ValueError):
            tr.segment(data, "270", 3)

    def test_mismatched_return_rejected(self):
        data = fixture()
        data["trace"]["rows"][1]["released"] = ["0x2"]
        with self.assertRaises(ValueError):
            tr.segment(data, "270", 3)

    def test_hardware_claim_rejected(self):
        data = fixture()
        data["trace"]["hardware_acceptance"] = "passed"
        with self.assertRaises(ValueError):
            tr.segment(data, "270", 3)

    def test_unpinned_inventory_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "SHA256SUMS.txt").write_bytes(b"")
            with self.assertRaises(ValueError):
                tr.review(Path(folder))


if __name__ == "__main__":
    unittest.main()

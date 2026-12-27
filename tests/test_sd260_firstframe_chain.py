"""Recompile the linked C delivery. Verify each actual result and each refusal."""
from hashlib import sha256
import tempfile
import unittest
from unittest.mock import patch

from tests import sd260_firstframe_arm_record as archive
from tests import sd260_firstframe_chain as chain
from tests import sd260_firstframe_schedule as schedule


def exit_after_result(ch, lib, fault):
    chain.bus._peer(ch, lib, fault)
    raise RuntimeError("result transmitted but no confirmed exit")


def damaged_audit(ch, lib, fault):
    data = chain.bus._peer(ch, lib, fault)
    return data[:-1] + bytes([data[-1] ^ 1])


def forged(ops, counts, table):
    tx = sum(1 + chain.bus.EXTENT[o & 127][0] for o in ops)
    rx = sum(1 + (0 if o & 128 else chain.bus.EXTENT[o][1]) for o in ops)
    frame = tx + rx + 32 * len(ops)
    a = chain.bus.HEADER.pack(1, tx, rx, frame, len(ops)) + ops
    b = chain.bus.HEADER.pack(2, rx, tx, frame, len(ops)) + ops
    return a, b + chain.bus.AUDIT.pack(*counts) + table * (counts[0] + counts[1])


class LinkedDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="r2-delivery-")
        cls.addClassCleanup(temp.cleanup)
        cls.libs = chain.build(temp.name)
        cls.data = chain.measure(cls.libs)
        cls.rows = cls.data["rows"]

    def test_complete_unmodified_reference(self):
        self.assertEqual(archive.canonical(self.data), archive.canonical(archive.read(chain.DOC.read_bytes())))
        self.assertEqual(len(self.rows), 60)
        self.assertEqual(sum(r["software_note"] for r in self.rows), 30)
        self.assertEqual({(r["case"], r["slot"]) for r in self.rows},
                         {(c, i) for c in chain.CASES for i in range(1, 7)})
        self.assertTrue(all(v is False for k, v in self.data.items() if k not in ("rows", "schema")))

    def test_offline_view_uses_the_complete_observations(self):
        html = chain.DOC.with_name("timeline.html").read_text(encoding="utf8")
        marker = '<script id="data" type="application/json">'
        self.assertEqual(html.count(marker), 1)
        report = archive.read(html.split(marker)[1].split("</script>")[0])
        self.assertEqual(archive.canonical(report["connected"]), archive.canonical(self.data))

    def test_both_output_copies(self):
        raw = chain.relay.inputs("activate")
        pairs = {slot: sha256(chain.relay.planes.independent(raw, slot)[1] * 2).hexdigest()
                 for slot in range(1, 7)}
        self.assertEqual(len(set(pairs.values())), 6)
        empty = sha256(bytes(19048)).hexdigest()
        for r in self.rows:
            self.assertEqual(r["readback_sha256"], empty if r["case"] == "clear" else pairs[r["slot"]])
            self.assertEqual(r["application_bytes"], 2844 if r["software_note"] else 2804)
            self.assertEqual(r["channel_bytes"], r["application_bytes"] + r["peer_link_bytes"])

    def test_receiver_only_and_both_channels(self):
        for case, count, uploads, peer, both in (
                ("forced", 19, 165240, 169188, 186252), ("stable", 67, 38880, 73884, 90948),
                ("reset", 72, 48600, 94944, 112008), ("loss", 70, 48600, 94320, 111384)):
            group = [r for r in self.rows if r["case"] == case]
            self.assertEqual([r["transactions"] for r in group], [count] * 6)
            self.assertTrue(all(r["software_note"] and r["confirmed"] == r["receiver_actions"] == 17
                                and r["pending"] == r["unconfirmed"] == 0 for r in group))
            self.assertEqual(sum(r["lut_body_bytes"] for r in group), uploads)
            self.assertEqual(sum(r["peer_link_bytes"] for r in group), peer)
            self.assertEqual(sum(r["channel_bytes"] for r in group), both)

    def test_clear_is_only_a_cpu_clear(self):
        for r in self.rows:
            if r["case"] != "clear":
                continue
            self.assertEqual((r["operations_hex"], r["transactions"], r["peer_link_bytes"]), ("00", 1, 34))
            self.assertTrue(r["software_note"])
            self.assertEqual((r["receiver_actions"], r["confirmed"], r["lut_body_bytes"],
                              r["pending"], r["resets"], r["losses"]), (0,) * 6)

    def test_ambiguous_completion_and_no_software_note(self):
        negative = {"vanish", "changed", "old-completion", "bad-barrier", "old-end"}
        self.assertEqual({r["case"] for r in self.rows if not r["software_note"]}, negative)
        for r in self.rows:
            k = r["case"]
            if k in negative:
                self.assertFalse(r["software_note"])
                self.assertEqual(r["confirmed"], 6)
                self.assertEqual(r["receiver_actions"], 7 if k == "old-end" else 6)
                self.assertEqual(r["unconfirmed"], int(k == "old-end"))
                self.assertEqual(r["pending"], int(k in ("vanish", "changed", "old-completion")))

    def test_totals_without_matching_messages_never_establish_success(self):
        table = chain.relay.planes.independent(chain.relay.inputs("activate"), 5)[1][-1620:]
        for case, ops, counters, count in (
                ("stable", bytes([0]), (0, 17, 0, 0, 0, 0), 17),
                ("clear", bytes([5, 0]), (0, 0, 1, 0, 0, 0), 0),
                ("clear", bytes([0]), (0, 0, 0, 1, 0, 0), 0),
                ("clear", bytes([0]), (0, 0, 0, 0, 0, 2), 0),
                ("old-end", schedule.schedule("old-end"), (3, 4, 1, 0, 0, 0), 7),
                ("stable", schedule.schedule("stable"), (3, 14, 1, 0, 0, 2), 17),
                ("reset", schedule.schedule("stable"), (3, 14, 1, 0, 0, 0), 17)):
            a, b = forged(ops, counters, table)
            with self.subTest(case=case, counters=counters), self.assertRaises(ValueError):
                chain.peer_observation(a, b, table, count, case)

    def test_each_schedule_rejects_a_missing_message(self):
        deletions = 0
        for r in self.rows:
            case = r["case"]
            ops = bytes.fromhex(r["operations_hex"])
            ordinary = sum(ops.count(k) for k in range(11, 15))
            measures = (ordinary, r["receiver_actions"] - ordinary, r["monitored_uploads"],
                        r["resets"], r["losses"], r["pending"])
            schedule.verify(case, ops, measures, r["confirmed"])
            for i in range(len(ops)):
                with self.assertRaisesRegex(ValueError, "sequence"):
                    schedule.verify(case, ops[:i] + ops[i+1:], measures, r["confirmed"])
                deletions += 1
            for i in range(6):
                altered = list(measures)
                altered[i] ^= 1
                with self.assertRaisesRegex(ValueError, "receiver counters"):
                    schedule.verify(case, ops, altered, r["confirmed"])
            with self.assertRaisesRegex(ValueError, "confirmed count"):
                schedule.verify(case, ops, measures, r["confirmed"] ^ 1)
        self.assertEqual(deletions, 2178)

    def test_audit_after_the_last_message_is_required(self):
        # Pass a distinct child function via the parent only. Spawn imports
        # unmodified helpers so the child can perform the actual exchange.
        with patch.object(chain.bus, "_peer", exit_after_result):
            with self.assertRaisesRegex(chain.trio.IsolationError, "^Peer callback failed$"):
                chain.trial(self.libs, "stable", 5)
        with patch.object(chain.bus, "_peer", damaged_audit):
            with self.assertRaisesRegex(ValueError, "actual receiver contents"):
                chain.trial(self.libs, "stable", 5)

    def test_both_cpu_interpreter_builds_match_desktop(self):
        data = archive.read(chain.DOC.with_name("chain-arm.json").read_bytes())
        self.assertEqual(set(data), {"builds", "versions", "schema", "rows", "scope", "receiver"})
        self.assertEqual(data["schema"], "a7cr-r2-three-process-arm-1")
        self.assertEqual(data["receiver"], "desktop-c")
        self.assertEqual(archive.canonical(data["scope"]), archive.canonical(archive.FENCES))
        self.assertEqual(data["versions"], archive.VERSIONS)
        self.assertEqual(sha256(archive.canonical(data["builds"])).hexdigest(),
                         "8fbbda044639aa19fb8f8737894a1f79d2f0efbbd4425e83f5f906af062ff1ea")
        expected = [dict(style=s, **r) for s in archive.MODES for r in self.rows]
        self.assertEqual(archive.canonical(data["rows"]), archive.canonical(expected))


if __name__ == "__main__":
    unittest.main()

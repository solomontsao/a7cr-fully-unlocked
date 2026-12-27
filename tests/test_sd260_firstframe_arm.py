"""Recheck the published record without a compiler or CPU interpreter."""
import copy
import unittest

from tests import sd260_firstframe_arm_record as record


class ArmArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = record.read(record.DOC.read_bytes())

    def test_public_reference(self):
        self.assertEqual(record.verify(self.doc), (24, 46))
        self.assertEqual(len(self.doc["source_sha256"]), 24)

    def test_receipt_guards_are_not_c_rejections(self):
        rows = self.doc["refused"]
        guards = [r for r in rows if ":guard:" in r["refused_by"]]
        self.assertEqual(len(guards), 8)
        self.assertEqual({r["fault"] for r in guards}, {"selector", "raw"})
        self.assertEqual(sum(":c:" in r["refused_by"] for r in rows), 38)

    def test_account_once_per_channel(self):
        rows = self.doc["passed"]
        self.assertEqual(sum(sum(r["messages"]) for r in rows), 66720)
        self.assertEqual(sum(r["framed_bytes_per_side"] for r in rows), 68256)
        self.assertEqual(sum(9524*r["reads"] + r["extra_cpu_table_bytes"] for r in rows), 496032)
        self.assertEqual(len({r["both_outputs_sha256"] for r in rows}), 7)

    def test_reject_fabricated_sizes_hashes_and_wrong_types(self):
        for path, value in (
            (("builds", "cp", "queue", "ro_bytes"), 1),
            (("builds", "ap", "queue", "ro_sha256"), "0" * 64),
            (("builds", "cp-lto", "harness", "static_bytes"), 10416),
            (("builds", "ap-lto", "harness", "entries"), True),
            (("scope", "hardware_completed"), 0),
            (("passed", 0, "epoch"), True),
            (("passed", 1, "messages"), [40, 2688, 12, 0]),
            (("passed", 5, "both_outputs_sha256"), "0" * 64),
            (("refused", 3, "slot"), 5.0),
            (("refused", 2, "refused_by"), "cp:c:13"),
        ):
            with self.subTest(path=path):
                obj = copy.deepcopy(self.doc)
                target = obj
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                with self.assertRaises(AssertionError):
                    record.verify(obj)
        with self.assertRaisesRegex(ValueError, "duplicate field"):
            record.read('{"x":1,"x":2}')


if __name__ == "__main__":
    unittest.main()

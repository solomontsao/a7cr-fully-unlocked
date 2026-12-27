"""Portable, read-only QA for the public launch record. No CPU emulation here."""
import copy
import itertools
import json
import unittest
from hashlib import sha256
from struct import pack
from pathlib import Path

from tools.native_recipe.firstframe_launch import verify

RECORD = Path(__file__).resolve().parents[1] / "docs/validation/sd260-firstframe/launch.json"


class LaunchEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(RECORD.read_text(encoding="utf-8"))

    def test_scope(self):
        result = self.report
        verify(result["canonical"])
        self.assertIs(result["same_results_excluding_app_sha256"], True)
        self.assertEqual(set(result["application_sha256"]), {"2.11", "2.53", "2.70"})
        self.assertEqual(len(set(result["application_sha256"].values())), 3)
        self.assertEqual(len(result["common_module_sha256"]), 8)
        self.assertEqual(len(result["common_startup_script_sha256"]), 5)
        self.assertEqual(result["hardware_acceptance"], "pending")
        for name in ("camera_io", "installable", "native_platform_transport"):
            self.assertIs(result[name], False)

    def test_no_promotion_of_partial_evidence(self):
        canonical = self.report["canonical"]
        for name, value in canonical["application"].items():
            for changed in (None, int(value) if type(value) is bool else True):
                with self.subTest(name=name, value=changed):
                    row = copy.deepcopy(canonical)
                    row["application"][name] = changed
                    with self.assertRaises(ValueError):
                        verify(row)
        for key, change in (("fault", "hold-4"), ("requests", 128), ("order", [True, 2, 4]),
                            ("joined", [1, 2]), ("group15_join_returned", True),
                            ("observations", canonical["observations"][::-1])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify({**canonical, key: change})
        with self.assertRaises(ValueError):
            verify({**canonical, "installable": True})

    def test_observed_orders(self):
        schedules = self.report["schedules"]
        self.assertEqual([tuple(s["order"]) for s in schedules], list(itertools.permutations((1, 2, 4))))
        self.assertEqual({s["mount_request"] for s in schedules}, {45, 66, 90, 111})
        for row in schedules:
            self.assertEqual(row["detect_request"], row["mount_request"] + 1)
            self.assertLess(row["detect_request"], 131)

    def test_unavailable_service_or_execution(self):
        faults = {row["fault"]: row for row in self.report["fault_deltas"]}
        self.assertEqual(len(faults), 9)
        for i, group in enumerate((1, 2, 4)):
            row = faults[f"hold-{group}"]
            self.assertEqual(row["requests"], 128)
            self.assertEqual(row["joined"], [1, 2, 4][:i])
            self.assertIs(row["application_requested"], False)
        normal = self.report["canonical"]["application"]
        for prefix in ("missing", "refuse", "defer"):
            for ident in (131, 642):
                row = faults[f"{prefix}-{ident}"]
                event = {**normal, **{k: v for k, v in row.items() if k in normal}}
                self.assertEqual(row["requests"], 133)
                self.assertIs(event["application_requested"], True)
                self.assertIs(event["icdt_receive_called"], ident != 642)
                self.assertIs(event["application_thread_entered"], ident != 131)
                with self.assertRaises(ValueError):
                    verify({**self.report["canonical"], "application": event})
        self.assertEqual(faults["refuse-131"]["application_init_result"], 0)
        self.assertEqual(faults["refuse-642"]["icdt_init_result"], 0xFFFFFFFF)

    def test_ee_request_and_host_replies(self):
        evidence = json.loads(RECORD.with_name("launch-ee.json").read_text(encoding="utf-8"))
        self.assertIs(evidence["host_reply_format_verified_on_cp"], False)
        self.assertIs(evidence["frame_service_observed"], False)
        self.assertEqual(set(evidence["application_sha256"].values()),
                         set(self.report["application_sha256"].values()))
        idle, *active = evidence["requests"]
        self.assertEqual((idle["branch"], idle["messages"]), (0, 0))
        cases = evidence["host_reply_controls"]
        self.assertEqual(len(cases), 8)
        for req in active:
            opcode = {2: 0x3012, 3: 0x3000}[req["branch"]]
            self.assertEqual((req["source"], req["destination"]), (0x80020002, 0x90030001))
            self.assertEqual((req["opcode"], req["bytes"], req["reply_bytes"]), (opcode, 24, 12))
            self.assertEqual(req["sequence"], 0x80000001)
            self.assertIs(req["native_constructor"], True)
            self.assertIs(req["native_sequence"], True)
            self.assertIs(req["wait_entered"], True)
            self.assertIs(req["reply_received"], False)
            self.assertIs(req["application_returned"], False)
            self.assertIs(req["camera_ready"], False)
            selected = [c for c in cases if c["opcode"] == opcode]
            states = {(row["state_word"], row["host_status"]) for row in selected}
            self.assertEqual(states, set(itertools.product((0, 0x11223344), (0, 0xF000))))
            for row in selected:
                raw = pack("<6I", opcode << 16, 0x80000002, 0, 0, 0, 0)
                self.assertEqual(row["request_sha256"], sha256(raw).hexdigest())
                self.assertEqual(row["wrapper_result"], int(row["host_status"] != 0xF000))
                self.assertIs(row["camready_marker"], opcode == 0x3000)
                self.assertIs(row["same_wait_word_notified"], True)
                self.assertIs(row["original_run_returned"], True)
                self.assertIs(row["camera_ready"], False)
                self.assertIs(row["isp_completion"], False)
                self.assertEqual(row["reply_provider"], "host")

    def test_ee_start_requires_an_earlier_response(self):
        evidence = json.loads(RECORD.with_name("launch-start.json").read_text(encoding="utf-8"))
        self.assertIs(evidence["natural_boot_to_ee_confirmed"], False)
        self.assertEqual(len(evidence["start_ee"]), 6)
        for case in evidence["start_ee"]:
            self.assertIs(case["native_constructor"], True)
            self.assertIs(case["native_sequence"], True)
            self.assertIs(case["application_returned"], False)
            self.assertIs(case["reply_received_from_cp"], False)
            self.assertIs(case["camera_ready"], False)
            self.assertEqual([x["opcode"] for x in case["prerequisites"]], [0x406A, 0x21])
            self.assertEqual([x["reply_bytes"] for x in case["prerequisites"]], [0, 20])
            if case["host_prerequisite_reply"]:
                code, width = {2: (0x3003, 16), 3: (0x3000, 12)}[case["branch"]]
                self.assertEqual((case["opcode"], case["reply_bytes"]), (code, width))
                expected = pack("<6I", code << 16, 0x80000001, 0, 0, 0, 0)
                self.assertEqual(case["request_sha256"], sha256(expected).hexdigest())
            else:
                self.assertIsNone(case["opcode"])
                self.assertIsNone(case["destination"])

    def test_whole_configuration(self):
        evidence = json.loads(RECORD.with_name("launch-start.json").read_text(encoding="utf-8"))
        self.assertIs(evidence["hardware_mode_mapping_confirmed"], False)
        self.assertEqual(evidence["total_pairs"], 2448)
        self.assertEqual(evidence["configuration"]["253"], evidence["configuration"]["270"])
        self.assertEqual(evidence["bulk_packet_bytes"], 2564)
        self.assertEqual(evidence["direct_packet_bytes"], 12)
        for version, rows in evidence["configuration"].items():
            self.assertEqual([row["cap"] for row in rows], list(range(4)))
            for row in rows:
                cap = row["cap"]
                self.assertEqual(row["pairs"], 204)
                self.assertEqual(row["colour_dependent_bytes"], 1)
                self.assertIs(row["literal_0320_or_0302"], False)
                expected = [0] * 6 if version == "211" else list(range(249, 255))
                self.assertEqual(row["custom_selectors"], expected)
                mode = row["submessage_values"]
                self.assertEqual(mode["0x4016"], [5, 0, 1, 2][cap])
                self.assertEqual(mode["0x4017"], int(cap == 0))
                self.assertEqual(mode["0x405a"], int(cap == 2))
                self.assertEqual(mode["0x405b"], int(cap == 3))

    def test_graphics_controls(self):
        original, modeled = self.report["graphics"]
        self.assertEqual([original["im_requests"], modeled["im_requests"]], [31, 133])
        self.assertIs(original["grm_init_entered"], True)
        self.assertIs(original["resource_declined"], True)
        self.assertIs(original["application_requested"], False)
        self.assertEqual(original["boundary"], "graphics-provider-assertion")
        self.assertEqual(modeled["thread_requests"], ["uxengine_res1", "uxengine_res2"])
        self.assertIs(modeled["uxengine_init2_entered"], True)
        for case in (original, modeled):
            self.assertIs(case["uxengine_init2_returned"], False)
            self.assertIs(case["proves_natural_colour_message"], False)
            self.assertEqual(case["initializers"], 31)

    def test_transport_controls(self):
        result = self.report["transport"]
        self.assertEqual(len(set(result["queues"].values())), 4)
        self.assertEqual(result["queues"]["icdt_receive"], "0x0282078f")
        self.assertIs(result["proves_delivery"], False)
        rows = result["cases"]
        self.assertEqual([r["return_u32"] for r in rows], [0x13572468, 0, 0xA5A5A5A5, 5, 5, None])
        self.assertEqual([r["free_calls"] for r in rows], [1, 1, 1, 0, 1, 0])
        self.assertFalse(rows[-1]["function_returned"])
        for row in rows:
            self.assertEqual(row["allocation_requested"], 48)
            self.assertEqual(row["input_bytes_read"], 0 if row["case"] == "no-allocation" else 40)


if __name__ == "__main__":
    unittest.main()

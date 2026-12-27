"""Desktop regressions for ordinary application readiness. No device or card I/O."""
import json
import os
import unittest
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs/validation/sd260-firstframe"
QUEUE = 0x80D9016E
MOUNT = 0x00B08170
DETECT = 0x00AF816F


class AppReadiness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((FOLDER / "appready.json").read_text(encoding="utf-8"))
        cls.held, cls.media_first, cls.app_first = cls.report["cases"]

    def test_sources(self):
        launch = json.loads((FOLDER / "launch.json").read_text(encoding="utf-8"))
        self.assertEqual(self.report["applications"], launch["application_sha256"])
        shared = self.report["shared_files"]
        old = launch["common_module_sha256"]
        self.assertEqual({k: shared[k] for k in old}, old)
        self.assertEqual(set(shared) - set(old),
                         {"lib/libMWF.so", "lib/libSysDef.so",
                          "lib/libInfraMediaMount.so", "lib/libInfraMediaDetect.so"})
        self.assertEqual(len(set(shared.values())), 12)
        for digest in shared.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertIs(self.report["same_observations"], True)

    def test_held_query_never_supplies_a_reply(self):
        row = self.held
        self.assertEqual(row["schedule"], "query-held")
        self.assertEqual(row["im_requests"], 67)
        self.assertEqual(row["initializers_entered"], [151, 176, 175])
        self.assertEqual(row["initializers_returned"], [151, 176])
        self.assertEqual(row["query_queues"], [QUEUE])
        self.assertEqual(row["sync_callbacks"], 4)
        self.assertEqual(row["fixed_media_queues"], [MOUNT])
        self.assertEqual(row["thread_requests"], ["mwf_monitor_input", "IMD-Default"])
        self.assertEqual(row["mount_u32"], 0)
        for key in ("detect_u32", "rm_config_u32", "event_count"):
            self.assertIsNone(row[key])
        self.assertIs(row["app_created"], False)
        self.assertIs(row["ux_init_entered"], False)
        self.assertEqual(row["waits"], {})

    def test_media_initializers_return_despite_failed_config(self):
        for row in (self.media_first, self.app_first):
            self.assertEqual(row["im_requests"], 133)
            self.assertEqual(row["initializers_entered"], [151, 176, 175])
            self.assertEqual(row["initializers_returned"], row["initializers_entered"])
            self.assertEqual(row["query_queues"], [QUEUE, QUEUE])
            self.assertEqual(row["rm_config_u32"], 6)
            self.assertEqual((row["mount_u32"], row["detect_u32"]), (0, 0))
            self.assertEqual(row["sync_callbacks"], 5)
            self.assertEqual(row["fixed_media_queues"], [MOUNT, DETECT])
            self.assertEqual(row["event_count"], 0)
            self.assertIs(row["app_created"], True)
            self.assertIs(row["ux_init_entered"], True)

    def test_distinct_condition_waits_on_opposite_schedules(self):
        expected = {
            "IMD-Default": "pthread_cond_wait", "IMD-RM": "pthread_cond_timedwait",
            "AppFw": "osal_create_waitable_thread",
            "uxengine_res1": "pthread_cond_wait", "uxengine_res2": "pthread_cond_wait",
        }
        for row, schedule, order in (
            (self.media_first, "media-first", list(expected)),
            (self.app_first, "app-first", ["AppFw", "uxengine_res2", "uxengine_res1", "IMD-RM", "IMD-Default"]),
        ):
            self.assertEqual(row["schedule"], schedule)
            self.assertEqual(row["waits"], expected)
            self.assertEqual(list(row["waits"]), order)
            self.assertEqual(row["distinct_wait_pairs"], 4)
            self.assertEqual(row["thread_requests"],
                             ["mwf_monitor_input", "IMD-Default", "IMD-RM", "uxengine_res1", "uxengine_res2"])

    def test_no_delivery_or_device_claim(self):
        for row in self.report["cases"]:
            self.assertEqual(row["callback_invocations"], 0)
            self.assertEqual(row["receive_calls"], 0)
            self.assertEqual(row["colour_queue_sends"], 0)
            self.assertIs(row["ux_init_returned"], False)
        for key in ("camera_connected", "scan_observed", "natural_colour_selected"):
            self.assertIs(self.report[key], False)
        for key in ("emulated_os", "emulated_graphics_service"):
            self.assertIs(self.report[key], True)

    @unittest.skipUnless(os.environ.get("A7CR_LAUNCH_COMPARE") == "1", "needs three local fixtures")
    def test_real_userspace_replay(self):
        from sd260_firstframe_appready import compare
        from sd260_firstframe_launch import PINS
        previous = dict(PINS)
        actual = compare()
        self.assertEqual(previous, PINS)
        self.assertEqual(actual, self.report)
        self.assertEqual([list(r["waits"]) for r in actual["cases"]],
                         [list(r["waits"]) for r in self.report["cases"]])


if __name__ == "__main__":
    unittest.main()

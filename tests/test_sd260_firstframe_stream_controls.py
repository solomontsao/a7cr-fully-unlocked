"""Pure standard-library controls. No desktop SDK, camera or fixtures needed."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from threading import Event, current_thread
import unittest

from tools.native_recipe import firstframe_stream_audit as audit
from tools.sd_lut.runtime import firstframe_stream_lease as lease
from tools.sd_lut.runtime.firstframe_stream import Media, media_word
from tools.sd_lut.runtime import firstframe_stream_services as services

KEY = (8, 3, 8)
MEDIUM = Media(KEY, 1, "B", True, True, True, True)
EXIT = lease.Exit(MEDIUM, 0, 0, True, False, True, True, True)


def finish(controller, proof=EXIT, m=MEDIUM):
    thread = []
    ready = Event()

    def job():
        thread.append(current_thread())
        ready.set()
        return proof

    if not controller.start(m, 10, 20, job):
        raise AssertionError("Expected start")
    if not ready.wait(5):
        raise AssertionError("No worker")
    thread[0].join(5)
    if thread[0].is_alive():
        raise AssertionError("No thread exit")
    return controller.poll(11, m)


class TestMedium(unittest.TestCase):
    def test_exact_current_snapshot(self):
        self.assertEqual(media_word(KEY, MEDIUM), (1 << 8) + ord("B"))
        self.assertEqual(media_word(KEY, replace(MEDIUM, drive="Z", generation=0xffffff)),
                         0xffffff5a)
        for field in ("enumerated", "mounted", "scanned", "capture_idle"):
            for value in (0, 1, None, False, "yes"):
                self.assertEqual(media_word(KEY, replace(MEDIUM, **{field: value})), 0)
        for key in (None, (0,1,1), (8,3,8.0), (8,3,True), list(KEY),
                    (9,3,8), (8,4,8), (8,3,9), (8,3,8,9), (8,3,1 << 32)):
            self.assertEqual(media_word(key, MEDIUM), 0)
            self.assertEqual(media_word(KEY, replace(MEDIUM, identity=key)), 0)
        for bad in (-1, 0, True, 1.0, 1 << 24):
            self.assertEqual(media_word(KEY, replace(MEDIUM, generation=bad)), 0)
        for bad in ("a", "A:", "\x00", "XA", "Ａ", b"A", None):
            self.assertEqual(media_word(KEY, replace(MEDIUM, drive=bad)), 0)

    def test_exit_requires_exact_evidence(self):
        self.assertEqual(finish(lease.ReadLease()), lease.RETIRED)
        malformed = [
            None, {}, replace(EXIT, medium=replace(MEDIUM, generation=2)),
            replace(EXIT, medium=replace(MEDIUM, identity=(8,3,8.0))),
            replace(EXIT, medium=replace(MEDIUM, capture_idle=1)),
            replace(EXIT, status=-205), replace(EXIT, status=False),
            replace(EXIT, status=-203, stop_confirmed=True),
            replace(EXIT, raw_close=False), replace(EXIT, raw_close=-5),
            replace(EXIT, guard_returned=1), replace(EXIT, resources_clear=False),
            replace(EXIT, operation_idle=False), replace(EXIT, durable_state_verified=1),
            replace(EXIT, stop_confirmed=0),
        ]
        for invalid in malformed:
            with self.subTest(proof=invalid):
                ctl = lease.ReadLease()
                self.assertEqual(finish(ctl, invalid), lease.QUARANTINED)
                self.assertFalse(ctl.start(replace(MEDIUM, identity=(8,3,9), generation=2),
                                           20, 30, lambda: EXIT))

    def test_one_controller_and_non_repeating_epoch(self):
        ctl = lease.ReadLease()
        for t, limit in ((0, 0), (1, True), (2.0, 8), (0, 2**64), (-1, 10)):
            self.assertFalse(ctl.start(MEDIUM, t, limit, lambda: EXIT))
        self.assertEqual(finish(ctl), lease.RETIRED)
        for key, generation in ((KEY,1), ((8,3,9),1), (KEY,2), ((8,3,7),2),
                                ((8,4,9),2), ((9,3,9),2)):
            self.assertFalse(ctl.start(replace(MEDIUM, identity=key, generation=generation),
                                       12, 14, lambda: EXIT))
        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.assertRaises(RuntimeError):
                pool.submit(ctl.poll, 11, MEDIUM).result(timeout=3)


class TestEvidence(unittest.TestCase):
    def test_public_archive(self):
        result = audit.validate(audit.parse(audit.RESULTS.read_bytes()))
        self.assertEqual(result["passed"], 44)
        self.assertEqual(result["protected_mixed"], 0)
        self.assertEqual(result["blocked_polls"], 70000)
        self.assertFalse(result["installable"])
        self.assertTrue(result["submission_error_woke_sender"])

    def test_service_control(self):
        data = audit.parse(services.ARCHIVE.read_bytes())
        report = services.validate(data)
        self.assertEqual(report["shared_library_matches"], 3)
        for field in ("per_handle_cancel_proven", "close_duration_bounded",
                      "device_calls", "physical_acceptance"):
            with self.assertRaises(ValueError):
                services.validate({**data, field: True})

    def test_tamper_controls(self):
        data = audit.parse(audit.RESULTS.read_bytes())
        for section, name, key, value in (
                ("owners", "concurrent", "admissions", 257),
                ("copy", "overlap-control", "copies", ["old"]),
                ("copy", "read-first", "copies", ["mixed","new"]),
                ("copy", "write-first", "pending", 1),
                ("video", "refused", "peer_consumed", True),
                ("video", "early-callback", "body_accesses", False),
                ("video", "pending", "software_wait_returned", True),
                ("video", "late-callback", "hardware_receipt", True),
                ("retire", "masked-close", "raw_close", 0),
                ("retire", "removed", "guard_alone_released", True),
                ("retire", "exit-lost", "fresh_offer", True),
                ("recovery", "backup-damage", "journal_retained", False),
                ("reader", "unconfirmed", "opens", 1),
                ("reader", "header-7-2", "offered", True),
                ("reader", "cap-1007", "eof_checked", True),
                ("reader", "reset-Z", "revision", 1)):
            copy = deepcopy(data)
            copy["rows"][section][name][key] = value
            with self.subTest(case=name):
                with self.assertRaises(ValueError):
                    audit.validate(copy)
        with self.assertRaises(ValueError):
            audit.parse('{"receipt": true, "receipt": false}')
        del data["rows"]["video"]["pending"]
        with self.assertRaises(ValueError):
            audit.validate(data)


if __name__ == "__main__":
    unittest.main()

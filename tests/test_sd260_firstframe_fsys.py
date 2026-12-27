"""First-party, memory-only file-service lifetime checks. No system SDK calls."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Event, current_thread
import unittest

from tools.sd_lut.runtime import firstframe_stream_lease as supervisor

TESTS = Path(__file__).resolve().parent
RUNTIME = TESTS.parent / "tools/sd_lut/runtime"


@unittest.skipUnless(os.name == "posix" and sys.byteorder == "little" and shutil.which("cc"),
                     "Requires a little-endian POSIX desktop, pthreads and C11")
class FileLifetimeReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="firstframe-fsys-")
        cls.addClassCleanup(tmp.cleanup)
        cls.program = Path(tmp.name) / "fsys"
        opt = os.getenv("A7CR_FSYS_OPT", "-O2")
        if opt not in ("-O0", "-O2", "-Os"):
            raise ValueError("A7CR_FSYS_OPT must be -O0, -O2 or -Os")
        subprocess.run(["cc", "-std=c11", "-pthread", opt, "-Wall", "-Wextra", "-Werror",
                        "-I", RUNTIME, TESTS / "sd260_firstframe_fsys.c", "-o", cls.program],
                       cwd=tmp.name, check=True, timeout=30)

    def run_case(self, case, **expected):
        result = subprocess.run([self.program, case], cwd=self.program.parent,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        words = [entry.split("=") for entry in result.stdout.split()]
        self.assertEqual(len(words), len(expected))
        values = {key: int(value) for key, value in words}
        self.assertEqual(values, expected)
        return values

    def test_synchronous_contract_and_unknown(self):
        self.run_case("ordinary", open=1, read=26, close=1, bytes=191452,
                      no_contract=0, with_contract=1)

    def test_blocked_open_header_body_eof_and_close(self):
        reads = (0, 1, 2, 26, 26)
        for i, name in enumerate(("open", "header", "body", "eof", "close")):
            with self.subTest(name=name):
                self.run_case(name, point=i, reads=reads[i], pre_release=0, close=1,
                              raw=0, status=-203, reuse=1)
        self.run_case("badclose", point=4, reads=26, pre_release=0, close=1,
                      raw=-5, status=-133, reuse=0)

    def test_blocked_submit_rechecks_stop_before_queue(self):
        self.run_case("submit", read=2, queued=0, stopped=1, close=1, returned=-131, reuse=1)

    def outstanding(self):
        return self.run_case("outstanding", local_exit=1, queued_reuse=0, notified_reuse=0,
                             dropped_reuse=0, late_read=8192, joined_reuse=1,
                             unknown_reuse=0, wrong_tokens=5)

    def test_callback_uses_buffer_after_return_and_notification(self):
        self.outstanding()

    def test_staged_success_and_failed_close(self):
        self.run_case("finish", cancel_sent=0, cancelled=0, service_read=8192, copied=1,
                      returned=0, close=1, raw=0, reuse=1)
        self.run_case("failed", cancel_sent=0, cancelled=0, service_read=8192, copied=1,
                      returned=-133, close=1, raw=-5, reuse=0)

    def test_stopped_before_or_after_notification(self):
        for case in ("cancelled", "late", "notified", "dropped"):
            with self.subTest(case=case):
                self.run_case(case, cancel_sent=int(case in ("cancelled", "late")),
                              cancelled=int(case == "cancelled"),
                              service_read=0 if case == "cancelled" else 8192, copied=0,
                              returned=-131, close=1, raw=0, reuse=1)

    def test_controller_depends_on_provenance_of_resources_clear(self):
        # Replay individual snapshots captured under six different moments or
        # assumptions. No held C pointer or volume crosses the process boundary.
        sample = self.outstanding()
        medium = supervisor.Media((1, 2, 3), 7, "P", True, True, True, True)
        next_medium = supervisor.Media((1, 2, 4), 8, "P", True, True, True, True)
        for field in ("local_exit", "queued_reuse", "notified_reuse", "dropped_reuse",
                      "joined_reuse", "unknown_reuse"):
            with self.subTest(field=field):
                lease = supervisor.ReadLease()
                ready, owner = Event(), []

                def finish():
                    owner.append(current_thread())
                    ready.set()
                    return supervisor.Exit(medium, 0, 0, True, False, True,
                                           bool(sample[field]), True)

                self.assertTrue(lease.start(medium, 1, 10, finish))
                self.assertTrue(ready.wait(5))
                owner[0].join(timeout=5)
                self.assertFalse(owner[0].is_alive())
                if field in ("local_exit", "joined_reuse"):
                    # The first is deliberately incomplete evidence. The
                    # supervisor cannot tell these two "True" values apart.
                    self.assertEqual(lease.poll(2, medium), supervisor.RETIRED)
                    self.assertFalse(lease.start(medium, 3, 10, finish))
                else:
                    self.assertEqual(lease.poll(2, medium), supervisor.QUARANTINED)
                    self.assertFalse(lease.start(next_medium, 3, 10, finish))

    def test_stopped_job_needs_clearance_before_starting_fresh_generation(self):
        sample = self.run_case("late", cancel_sent=1, cancelled=0, service_read=8192,
                               copied=0, returned=-131, close=1, raw=0, reuse=1)
        medium = supervisor.Media((1, 2, 3), 7, "P", True, True, True, True)
        same_card_ticket = supervisor.Media((1, 2, 4), 7, "P", True, True, True, True)
        same_work_ticket = supervisor.Media((1, 2, 3), 8, "P", True, True, True, True)
        replacement = supervisor.Media((1, 2, 4), 8, "P", True, True, True, True)
        for attested in (False, True):
            with self.subTest(attested=attested):
                lease = supervisor.ReadLease()
                entered, release, finished, owners = Event(), Event(), Event(), []

                def stopped():
                    owners.append(current_thread())
                    entered.set()
                    if not release.wait(5):
                        return None
                    return supervisor.Exit(medium, sample["returned"], sample["raw"], True,
                                           lease.stop_requested, True,
                                           attested and bool(sample["reuse"]), True)

                def new_worker():
                    owners.append(current_thread())
                    finished.set()
                    return supervisor.Exit(replacement, 0, 0, True, False, True, True, True)

                self.assertTrue(lease.start(medium, 1, 5, stopped))
                try:
                    self.assertTrue(entered.wait(5))
                    self.assertEqual(lease.poll(5, medium), supervisor.DRAINING)
                    self.assertFalse(lease.start(replacement, 6, 10, new_worker))
                finally:
                    release.set()
                owners[0].join(timeout=5)
                self.assertFalse(owners[0].is_alive())
                if not attested:
                    self.assertEqual(lease.poll(6, medium), supervisor.QUARANTINED)
                    self.assertFalse(lease.start(replacement, 7, 10, new_worker))
                    self.assertFalse(finished.is_set())
                    continue
                self.assertEqual(lease.poll(6, medium), supervisor.RETIRED)
                self.assertFalse(lease.start(same_card_ticket, 7, 10, new_worker))
                self.assertFalse(lease.start(same_work_ticket, 7, 10, new_worker))
                self.assertTrue(lease.start(replacement, 7, 10, new_worker))
                self.assertTrue(finished.wait(5))
                owners[1].join(timeout=5)
                self.assertFalse(owners[1].is_alive())
                self.assertEqual(lease.poll(8, replacement), supervisor.RETIRED)


if __name__ == "__main__":
    unittest.main()

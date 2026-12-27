"""Offline tests. Service, operation data, journal and clocks are synthetic."""
from dataclasses import replace
from threading import Event, Thread
from time import monotonic
import unittest

from tools.sd_lut import a7cr6, native_bin
from tools.sd_lut.runtime import firstframe_fsys_lease as f

MEDIUM = f.Media((11, 22, 1), 31, "P", True, True, True, True)
NEXT = replace(MEDIUM, identity=(11, 22, 2), generation=32)
BASE = f.Snapshot.freeze({f"file-{j:02}": bytes([j]) for j in range(71)}, 5)
STAGES = (f.OPEN, "header", "body", "eof", f.EMPTY, f.CLOSE, f.VERIFY)


def make_package(revision=2):
    slots = [dict(name=f"Test {i}", code=f"T{i}", table=bytes(1215),
                  icon_sel=bytes(5600), icon_unsel=bytes(5600),
                  icon_compact=bytes(3840), icon_portrait=bytes(3840))
             for i in range(1, 7)]
    v7 = a7cr6.build(slots, format_version=7)
    return native_bin.build(v7, [None] * 6, native_contract=revision)


def stage(ticket):
    if ticket.operation != f.READ:
        return ticket.operation
    return {0: "header", 64: "body", f.FILE_SIZE: "eof"}.get(ticket.offset, "later")


class Service:
    def __init__(self, data, hook=None):
        self.data, self.hook = data, hook
        self.calls = []
        self.chunk = 8192
        self.files = dict(BASE.files)
        self.flags = BASE.mount_flags
        self.journal = None

    def __call__(self, request):
        key = request.ticket
        self.calls.append(key)
        if key.operation == f.OPEN:
            answer = f.Reply(key, handle=79)
        elif key.operation == f.READ:
            stop = key.offset + min(key.size, self.chunk)
            answer = f.Reply(key, data=self.data[key.offset:stop])
        elif key.operation == f.VERIFY:
            current = f.Snapshot.freeze(self.files, self.flags, self.journal)
            answer = f.Reply(key, snapshot=current)
        else:
            answer = f.Reply(key)
        return self.hook(request, answer) if self.hook is not None else answer

    def count(self, operation):
        return sum(t.operation == operation for t in self.calls)


class TestFsysLease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = make_package()

    def wait(self, lease, now=2, current=MEDIUM):
        ceiling = monotonic() + 8.0
        quantum = Event()
        while lease.poll(now, current) in (f.READING, f.DRAINING):
            if monotonic() > ceiling:
                self.fail("host worker failed to finish")
            quantum.wait(.001)
        return lease.state

    def run_one(self, service, expected):
        lease = f.FsysLease()
        self.assertTrue(lease.start(MEDIUM, 1, 10, service, BASE))
        self.assertEqual(self.wait(lease), expected)
        if expected == f.QUARANTINED:
            self.assertEqual(lease.receipts, ())
            self.assertFalse(lease.start(NEXT, 3, 20, service, BASE))
            self.assertEqual(lease.poll(4, NEXT), f.QUARANTINED)
        if expected != f.READY:
            self.assertIsNone(lease.take(4, MEDIUM))
        return lease

    def test_verified_r2_once_and_strictly_new_owners(self):
        service = Service(self.data)
        lease = self.run_one(service, f.READY)
        self.assertEqual(service.count(f.READ), 26)
        self.assertEqual([r.ticket for r in lease.receipts], service.calls)
        self.assertEqual([r.ticket.sequence for r in lease.receipts], list(range(1, 31)))
        self.assertEqual([t.operation for t in service.calls[-3:]], [f.EMPTY, f.CLOSE, f.VERIFY])
        self.assertEqual(service.calls[0].handle, 0)
        self.assertTrue(all(t.handle == 79 for t in service.calls[1:-1]))
        self.assertEqual(service.calls[-1].handle, 0)
        self.assertTrue(all(r.joined == 1 for r in lease.receipts))
        self.assertFalse(lease.start(NEXT, 3, 20, service, BASE))
        self.assertEqual(lease.take(3, MEDIUM), self.data)
        self.assertEqual(lease.state, f.RETIRED)
        self.assertIsNone(lease.take(3, MEDIUM))
        for stale in (MEDIUM, replace(NEXT, identity=MEDIUM.identity),
                      replace(NEXT, generation=MEDIUM.generation),
                      replace(NEXT, identity=(12, 22, 2)), replace(NEXT, identity=(11, 23, 2))):
            self.assertFalse(lease.start(stale, 4, 20, service, BASE))
        self.assertTrue(lease.start(NEXT, 4, 20, service, BASE))
        self.assertFalse(lease.cancel(MEDIUM))
        self.assertEqual(self.wait(lease, 5, NEXT), f.READY)
        self.assertEqual(lease.take(6, NEXT), self.data)

    def test_blocked_before_completion_stops_without_reuse_or_forced_close(self):
        for point in STAGES:
            with self.subTest(point=point):
                entered, release = Event(), Event()
                observations = []

                def hold(request, reply):
                    if stage(reply.ticket) == point:
                        entered.set()
                        if not release.wait(8):
                            raise TimeoutError
                        observations.append(request.stop_requested)
                    return reply

                lease = f.FsysLease()
                service = Service(self.data, hold)
                self.assertTrue(lease.start(MEDIUM, 1, 10, service, BASE))
                try:
                    self.assertTrue(entered.wait(5))
                    before = tuple(service.calls)
                    self.assertEqual(lease.poll(10, MEDIUM), f.DRAINING)
                    for _ in range(25):
                        self.assertFalse(lease.start(NEXT, 11, 20, Service(self.data), BASE))
                        self.assertIsNone(lease.take(11, NEXT))
                    self.assertEqual(before, tuple(service.calls))
                    self.assertEqual(lease.receipts, ())
                finally:
                    release.set()
                self.assertEqual(self.wait(lease, 12), f.RETIRED)
                self.assertEqual(observations, [True])
                self.assertEqual(service.count(f.CLOSE), 1)
                self.assertEqual(service.count(f.EMPTY), 1)
                self.assertEqual(service.count(f.VERIFY), 1)
                self.assertIsNone(lease.take(13, MEDIUM))
                self.assertFalse(lease.start(MEDIUM, 14, 20, service, BASE))
                self.assertTrue(lease.start(NEXT, 14, 20, Service(self.data), BASE))
                self.assertEqual(self.wait(lease, 15, NEXT), f.READY)
                self.assertEqual(lease.take(16, NEXT), self.data)

    def test_notification_and_return_do_not_clear_nested_callback(self):
        for point in STAGES:
            with self.subTest(point=point):
                busy, release = Event(), Event()
                done = []

                def hook(request, reply):
                    if stage(reply.ticket) != point:
                        return reply

                    def tail(call):
                        busy.set()
                        if not release.wait(8):
                            raise TimeoutError
                        done.append((call.ticket, len(reply.data)))

                    def notify(call):
                        if not call.notify(reply) or not call.defer(tail):
                            raise RuntimeError

                    if not request.defer(notify):
                        raise RuntimeError
                    return None

                lease = f.FsysLease()
                api = Service(self.data, hook)
                self.assertTrue(lease.start(MEDIUM, 1, 10, api, BASE))
                try:
                    self.assertTrue(busy.wait(5))
                    self.assertEqual(lease.poll(2, MEDIUM), f.READING)
                    self.assertEqual(stage(api.calls[-1]), point)
                    self.assertIsNone(lease.take(3, MEDIUM))
                    self.assertFalse(lease.start(NEXT, 4, 20, api, BASE))
                    self.assertEqual(done, [])
                    self.assertTrue(lease.cancel(MEDIUM))
                    self.assertFalse(lease.cancel(MEDIUM))
                    self.assertEqual(lease.poll(4, MEDIUM), f.DRAINING)
                finally:
                    release.set()
                self.assertEqual(self.wait(lease, 5), f.RETIRED)
                self.assertEqual(len(done), 1)
                self.assertEqual([r.joined for r in lease.receipts if stage(r.ticket) == point], [3])
                if point == "body":
                    self.assertEqual(done[0][1], 8192)
                self.assertIsNone(lease.take(6, MEDIUM))

    def test_cancel_or_expire_after_all_joins(self):
        for reason in ("cancel", "deadline", "backward", "replacement", "missing"):
            with self.subTest(reason=reason):
                lease = self.run_one(Service(self.data), f.READY)
                self.assertFalse(lease.cancel(NEXT))
                if reason == "cancel":
                    self.assertTrue(lease.cancel(MEDIUM))
                now = {"deadline": 10, "backward": 1}.get(reason, 3)
                current = {"replacement": NEXT, "missing": None}.get(reason, MEDIUM)
                self.assertIsNone(lease.take(now, current))
                self.assertEqual(lease.state, f.RETIRED)
                self.assertTrue(lease.stop_requested)
                self.assertIsNone(lease.take(4, MEDIUM))

    def test_all_missing_receipts_permanently_isolate(self):
        for point in STAGES:
            with self.subTest(point=point):
                def drop(request, reply):
                    return None if stage(reply.ticket) == point else reply
                api = Service(self.data, drop)
                self.run_one(api, f.QUARANTINED)
                self.assertEqual(stage(api.calls[-1]), point)
                self.assertLessEqual(api.count(f.CLOSE), 1)

    def test_key_sequence_handle_and_extent_are_exact(self):
        for part in ("boot", "owner", "generation", "drive", "media", "sequence",
                     "operation", "handle", "offset", "size", "typed_float"):
            with self.subTest(part=part):
                def stale(request, reply):
                    t = reply.ticket
                    if stage(t) != "body":
                        return reply
                    variants = {
                        "boot": replace(MEDIUM, identity=(10, 22, 1)),
                        "owner": replace(MEDIUM, identity=(11, 21, 1)),
                        "generation": replace(MEDIUM, identity=(11, 22, 2)),
                        "drive": replace(MEDIUM, drive="Q"),
                        "media": replace(MEDIUM, generation=30),
                    }
                    if part in variants:
                        wrong = replace(t, medium=variants[part])
                    elif part == "operation":
                        wrong = replace(t, operation=f.EMPTY)
                    elif part == "typed_float":
                        wrong = replace(t, sequence=float(t.sequence))
                    else:
                        wrong = replace(t, **{part: getattr(t, part) - 1})
                    return replace(reply, ticket=wrong)
                provider = Service(self.data, stale)
                self.run_one(provider, f.QUARANTINED)
                self.assertEqual(stage(provider.calls[-1]), "body")

    def test_retired_ticket_cannot_be_reused_by_new_owner(self):
        saved = []

        def original(request, reply):
            if stage(reply.ticket) == "body":
                saved.append((request, reply))
            return reply

        lease = self.run_one(Service(self.data, original), f.READY)
        self.assertEqual(lease.take(3, MEDIUM), self.data)
        old, reply = saved[0]
        self.assertFalse(old.notify(reply))
        self.assertFalse(old.defer(lambda request: None))

        def replay(request, current):
            return reply if stage(current.ticket) == "body" else current

        self.assertTrue(lease.start(NEXT, 4, 10, Service(self.data, replay), BASE))
        self.assertEqual(self.wait(lease, 5, NEXT), f.QUARANTINED)
        self.assertIsNone(lease.take(6, NEXT))
        self.assertEqual(lease.receipts, ())

    def test_duplicate_unregistered_and_abnormal_task_exit(self):
        for issue in ("duplicate", "foreign", "exit", "raw", "missing_child"):
            with self.subTest(issue=issue):
                evidence = []

                def hook(request, reply):
                    if stage(reply.ticket) != "header":
                        return reply
                    if issue == "raw":
                        return True
                    if issue == "foreign":
                        helper = Thread(target=lambda: evidence.append(request.notify(reply)))
                        helper.start()
                        helper.join()
                    if issue == "duplicate":
                        evidence.append(request.notify(reply))
                    if issue == "exit":
                        evidence.append(request.notify(reply))
                        raise RuntimeError("service left before cleanup")
                    if issue == "missing_child":
                        def failed_callback(child):
                            raise RuntimeError("callback did not finish")
                        evidence.append(request.defer(failed_callback))
                    return reply

                self.run_one(Service(self.data, hook), f.QUARANTINED)
                self.assertEqual(evidence, [] if issue == "raw" else [issue != "foreign"])

    def test_snapshot_mismatch_close_error_and_pending_handle(self):
        for fault in ("flags", "mount", "journal", "content", "missing_file", "empty",
                      "failed_close", "unknown_handle", "ambiguous_open", "failed_verify",
                      "data_in_empty", "raw_snapshot", "overreported", "boolean_code"):
            with self.subTest(fault=fault):
                def damage(request, reply):
                    op = reply.ticket.operation
                    if op == f.OPEN:
                        if fault == "unknown_handle":
                            return replace(reply, handle=0)
                        if fault == "ambiguous_open":
                            return replace(reply, status=-4)
                        if fault == "boolean_code":
                            return replace(reply, status=False)
                    if fault == "overreported" and op == f.READ:
                        return replace(reply, data=reply.data + b"x")
                    if op == f.EMPTY:
                        if fault == "empty":
                            return replace(reply, status=-1)
                        if fault == "data_in_empty":
                            return replace(reply, data=b"still pending")
                    if op == f.CLOSE and fault == "failed_close":
                        return replace(reply, status=-5)
                    if op == f.VERIFY:
                        if fault == "failed_verify":
                            return f.Reply(reply.ticket, status=-6)
                        variants = {
                            "flags": replace(BASE, mount_flags=7),
                            "mount": replace(BASE, mount_flags=4),
                            "journal": replace(BASE, journal=b""),
                            "content": replace(BASE, files=BASE.files[:-1] + (("file-70", b"other"),)),
                            "missing_file": replace(BASE, files=BASE.files[:-1]),
                            "raw_snapshot": True,
                        }
                        return replace(reply, snapshot=variants.get(fault, BASE))
                    return reply

                api = Service(self.data, damage)
                self.run_one(api, f.QUARANTINED)
                self.assertLessEqual(api.count(f.CLOSE), 1)
                if fault == "failed_close":
                    self.assertEqual((api.count(f.CLOSE), api.count(f.VERIFY)), (1, 0))

    def test_snapshot_input_invalid_or_incomplete(self):
        lease = f.FsysLease()
        for bad in (True, None, replace(BASE, files=()), replace(BASE, mount_flags=True),
                    replace(BASE, journal=b""), replace(BASE, mount_flags=4),
                    replace(BASE, files=(("a", b"a"), ("a", b"b"))),
                    replace(BASE, files=(("a", bytearray(1)),))):
            self.assertFalse(lease.start(MEDIUM, 1, 10, Service(self.data), bad))
        self.assertFalse(lease.start(replace(MEDIUM, scanned=False), 1, 10, Service(self.data), BASE))
        self.assertFalse(lease.start(MEDIUM, 5, 5, Service(self.data), BASE))
        self.assertEqual(lease.state, f.IDLE)

    def test_read_failures_and_wrong_revision_retire_without_delivery(self):
        corrupted = self.data[:-1] + bytes([self.data[-1] ^ 1])
        for data in (make_package(1), make_package(3), self.data[:-1],
                     self.data + b"x", corrupted):
            service = Service(data)
            self.run_one(service, f.RETIRED)
            self.assertEqual(service.count(f.CLOSE), 1)
            if data[48:52] != self.data[48:52]:
                self.assertEqual(service.count(f.READ), 1)
        for point in (f.OPEN, "header", "body", "eof"):
            def fail(request, reply):
                return f.Reply(reply.ticket, status=-1) if stage(reply.ticket) == point else reply
            api = Service(self.data, fail)
            self.run_one(api, f.RETIRED)
            self.assertEqual(api.count(f.CLOSE), int(point != f.OPEN))

    def test_short_reads_keep_eof_inside_budget(self):
        for cap, reads, expected in ((1024, 189, f.READY), (1008, 192, f.READY),
                                     (1007, 192, f.RETIRED)):
            with self.subTest(cap=cap):
                api = Service(self.data)
                api.chunk = cap
                lease = self.run_one(api, expected)
                self.assertEqual(api.count(f.READ), reads)
                self.assertEqual(api.count(f.CLOSE), 1)
                self.assertEqual(lease.take(5, MEDIUM), self.data if expected == f.READY else None)

    def test_stopped_read_still_checks_current_durable_files(self):
        for changed in ("content", "journal", "mount", "close"):
            with self.subTest(changed=changed):
                held, release = Event(), Event()

                def withdraw(request, reply):
                    point = stage(reply.ticket)
                    if point == "body":
                        held.set()
                        if not release.wait(8):
                            raise TimeoutError
                    if point == f.CLOSE and changed == "close":
                        return replace(reply, status=-5)
                    return reply

                service = Service(self.data, withdraw)
                lease = f.FsysLease()
                self.assertTrue(lease.start(MEDIUM, 1, 10, service, BASE))
                try:
                    self.assertTrue(held.wait(5))
                    self.assertTrue(lease.cancel(MEDIUM))
                    if changed == "content":
                        service.files["file-01"] = b"drift"
                    elif changed == "journal":
                        service.journal = b"pending"
                    elif changed == "mount":
                        service.flags = 4
                finally:
                    release.set()
                self.assertEqual(self.wait(lease), f.QUARANTINED)
                self.assertEqual(service.count(f.CLOSE), 1)
                self.assertIsNone(lease.take(3, MEDIUM))
                self.assertFalse(lease.start(NEXT, 4, 10, Service(self.data), BASE))

    def test_cancel_after_queueing_without_dropping_registered_children(self):
        first, proceed, second, release = Event(), Event(), Event(), Event()
        trace = []

        def hold(request, answer):
            if stage(answer.ticket) != "body":
                return answer

            def late(call):
                trace.append(("child", call.stop_requested))
                second.set()
                if not release.wait(8):
                    raise TimeoutError
                return answer

            first.set()
            if not proceed.wait(8):
                raise TimeoutError
            trace.append(("root", request.stop_requested))
            if not request.defer(late):
                raise RuntimeError
            return None

        api = Service(self.data, hold)
        lease = f.FsysLease()
        self.assertTrue(lease.start(MEDIUM, 1, 10, api, BASE))
        try:
            self.assertTrue(first.wait(5))
            self.assertTrue(lease.cancel(MEDIUM))
            proceed.set()
            self.assertTrue(second.wait(5))
            self.assertEqual(lease.poll(2, MEDIUM), f.DRAINING)
            self.assertEqual(api.count(f.CLOSE), 0)
        finally:
            proceed.set()
            release.set()
        self.assertEqual(self.wait(lease), f.RETIRED)
        self.assertEqual(trace, [("root", True), ("child", True)])
        self.assertEqual(api.count(f.CLOSE), 1)
        self.assertIsNone(lease.take(4, MEDIUM))

    def test_only_controller_can_dispatch(self):
        lease = f.FsysLease()
        denied = []

        def hook(request, reply):
            if reply.ticket.operation == f.OPEN:
                for dispatch in (lambda: lease.cancel(MEDIUM), lambda: lease.poll(2, MEDIUM),
                                 lambda: lease.take(2, MEDIUM),
                                 lambda: lease.start(NEXT, 2, 10, None, BASE)):
                    try:
                        dispatch()
                    except RuntimeError:
                        denied.append(True)
            return reply

        self.assertTrue(lease.start(MEDIUM, 1, 10, Service(self.data, hook), BASE))
        self.assertEqual(self.wait(lease), f.READY)
        self.assertEqual(denied, [True] * 4)
        self.assertEqual(lease.take(3, MEDIUM), self.data)


if __name__ == "__main__":
    unittest.main()

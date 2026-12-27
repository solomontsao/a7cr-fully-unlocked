"""One-boot C dispatcher with ordinary local, synthetic queue messages.

All platform calls are test doubles. Only the blocking tests use an OS pipe.
"""
from concurrent.futures import ThreadPoolExecutor
import ctypes as c
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Barrier, Event, Thread
import unittest

if __package__:
    from . import test_sd260_firstframe_exchange_review as base
else:
    import test_sd260_firstframe_exchange_review as base

W, P = base.Word, base.Ptr
IDLE, READING, POSTING, PENDING, CONFIRMING, DRAINING, TICK, CANCEL = range(9, 17)
READY, DONE = base.READY_TAG, base.DONE_TAG
SOFTWARE, CLOSED, UNCERTAIN, SENT = base.SOFTWARE, base.CLOSED, base.UNCERTAIN, base.SENT


class State(c.Structure):
    _fields_ = [("ap", W*10), ("mail", P), ("offer", P), ("lane", c.c_uint64)]


class Actor(base.Channel):
    def __init__(self, lib, key):
        super().__init__(lib, key)
        self.state = State()
        self.accepted = None
        self.deliveries = []

    def bind(self, deadline=50):
        return self.lib.ff_notify_bind(c.byref(self.state), (W*6)(*self.key),
                                       c.byref(self.mail), self.outgoing, deadline)

    def phase(self, key=None):
        return self.lib.ff_notify_status(c.byref(self.state), (W*6)(*(key or self.key)))

    def signal(self, event, when=10, key=None):
        return self.lib.ff_notify_event(c.byref(self.state), (W*6)(*(key or self.key)),
                                        event, when)

    def push(self, kind, envelope, now=10):
        if len(envelope) != 40:
            raise ValueError("Invalid test message length")
        self.pending.append(envelope)
        return self.signal(kind, now)

    def post(self, endpoint, buf):
        result = super().post(endpoint, buf)
        if not result and self.accepted:
            # The underlying callback has copied the offer and accepted its
            # lease. Synchronous local software may start before post returns.
            try:
                self.accepted()
            except BaseException as error:
                self.errors.append(repr(error))
        return result

    def ready(self):
        status, ready = self.step(base.READY)
        if status != base.READY:
            raise AssertionError("Test receiver could not start")
        return self.push(READY, ready)

    def consume(self):
        if self.step(base.OFFER, body=self.sent[0])[0] != base.CHOSEN:
            raise AssertionError("Offer failed")
        if self.step(base.SELECTED)[0] != base.SELECTED:
            raise AssertionError("Selection failed")
        result, done = self.step(base.SOFTWARE)
        if result != SOFTWARE:
            raise AssertionError("Software completion missing")
        status = self.push(DONE, done)
        self.deliveries.append(status)
        return status


class NotifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which("cc")
        if (not cc or sys.byteorder != "little" or c.sizeof(P) != 8
                or sys.platform not in ("linux", "darwin")):
            raise unittest.SkipTest("Requires 64-bit little-endian host C compiler")
        tmp = tempfile.TemporaryDirectory(prefix="notify-")
        cls.addClassCleanup(tmp.cleanup)
        store = Path(tmp.name)
        opt = os.getenv("A7CR_EXCHANGE_CC_OPT", "-O2")
        if opt not in ("-O0", "-O2", "-Os"):
            raise ValueError("Expected -O0, -O2 or -Os")
        objects = []
        for name, src, flags in (("tx", "firstframe_post", ["-DHANDOFF_AP=1"]),
                                  ("rx", "firstframe_post", []),
                                  ("validate", "colour_handoff", []),
                                  ("notify", "firstframe_notify", [])):
            dest = store/(name+".o")
            subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIC", opt,
                            *flags, "-c", str(base.NATIVE/(src+".c")), "-o", str(dest)],
                           check=True)
            objects.append(str(dest))
        dll = store/"laboratory.so"
        subprocess.run([cc, "-dynamiclib" if sys.platform == "darwin" else "-shared",
                        *objects, "-o", str(dll)], check=True)
        cls.lib = c.CDLL(str(dll))
        for name, args in (("ff_step", (P,P,P,P,P)), ("ff_notify_bind", (P,P,P,P,W)),
                           ("ff_notify_event", (P,P,W,W)), ("ff_notify_status", (P,P))):
            fn = getattr(cls.lib, name)
            fn.argtypes, fn.restype = args, W

    def fresh(self, idx=0, bind=True):
        key = base.change(base.KEY, 3, base.KEY[3]+idx)
        ch = Actor(self.lib, base.change(key, 5, 249+idx % 6))
        self.addCleanup(self.assertEqual, ch.errors, [])
        if bind:
            self.assertEqual(ch.bind(), IDLE)
            self.assertEqual(ch.phase(), IDLE)
        return ch

    def complete(self, ch):
        self.assertEqual(ch.phase(), SOFTWARE)
        self.assertEqual(ch.sent, [ch.message])
        self.assertFalse(ch.pending or ch.leases)
        self.assertEqual(ch.events.count("receive"), 2)
        self.assertEqual(ch.events.count("release-in"), 2)
        self.assertEqual(ch.events.count("post"), 1)
        self.assertNotIn("release-out", ch.events)
        self.sealed(ch, SOFTWARE)

    def sealed(self, ch, result):
        before = list(ch.events), dict(ch.leases), list(ch.pending), list(ch.sent)
        for event in (READY, DONE, TICK, CANCEL):
            self.assertEqual(ch.signal(event), 0)
        self.assertEqual(ch.bind(), 0)
        self.assertEqual(ch.phase(), result)
        self.assertEqual(before, (ch.events, ch.leases, ch.pending, ch.sent))

    def test_synchronous_and_deferred_six_slots(self):
        for idx in range(6):
            for nested in (True, False):
                ch = self.fresh(idx)
                if nested:
                    ch.accepted = ch.consume
                    self.assertEqual(ch.ready(), SOFTWARE)
                    self.assertEqual(ch.deliveries, [PENDING])
                else:
                    self.assertEqual(ch.ready(), SENT)
                    self.assertEqual(ch.phase(), SENT)
                    self.assertEqual(ch.consume(), SOFTWARE)
                self.complete(ch)

    def test_full_identity_before_every_turn(self):
        ch = self.fresh()
        def stale():
            phase = ch.phase()
            for i in range(6):
                wrong = base.change(ch.key, i, ch.key[i]+1)
                self.assertEqual(ch.phase(wrong), 0)
                for event in (READY, DONE, CANCEL, TICK):
                    self.assertEqual(ch.signal(event, 99, wrong), 0)
            self.assertEqual(ch.phase(), phase)
        stale()
        ch.hooks["receive"] = stale
        ch.hooks["post"] = stale
        self.assertEqual(ch.ready(), SENT)
        stale()
        ch.hooks["release-in"] = stale
        self.assertEqual(ch.consume(), SOFTWARE)
        stale()
        self.complete(ch)

    def test_posting_arms_only_one_pending_turn(self):
        ch = self.fresh()
        def on_accept():
            self.assertEqual(ch.phase(), POSTING)
            self.assertEqual(ch.signal(READY, 0), 0)
            self.assertEqual(ch.consume(), PENDING)
            self.assertEqual(ch.phase(), PENDING)
            for _ in range(100):
                self.assertEqual(ch.signal(DONE, 0), 0)
            self.assertEqual(ch.events.count("receive"), 1)
            self.assertEqual(ch.pending, [ch.done()])
        ch.accepted = on_accept
        self.assertEqual(ch.ready(), SOFTWARE)
        self.complete(ch)

    def test_pre_submission_completion_never_succeeds(self):
        ch = self.fresh()
        self.assertEqual(ch.signal(DONE), CLOSED)
        self.assertFalse(ch.events)
        self.sealed(ch, CLOSED)
        for event in ("receive", "release-in", "allocate", "source"):
            ch = self.fresh()
            def early():
                self.assertEqual(ch.phase(), READING)
                self.assertEqual(ch.push(DONE, ch.done()), DRAINING)
            ch.hooks[event] = early
            self.assertEqual(ch.ready(), CLOSED)
            self.assertFalse(ch.sent or ch.leases)
            self.assertEqual(ch.pending, [ch.done()])
            self.sealed(ch, CLOSED)

    def test_deferred_turn_rechecks_actual_envelope(self):
        for mode in ("wrong-key", "wrong-epoch", "old-ready", "empty", "release-failed"):
            ch = self.fresh()
            def reject():
                if mode == "empty":
                    self.assertEqual(ch.signal(DONE), PENDING)
                    return
                body = {"wrong-key": base.note(base.change(ch.key, 3, 2), DONE, 0,
                                                ch.outgoing[-1], 1),
                        "wrong-epoch": ch.done(2),
                        "old-ready": base.note(ch.key)}.get(mode, ch.done())
                if mode == "release-failed":
                    ch.failure.add("release-in")
                self.assertEqual(ch.push(DONE, body), PENDING)
            ch.accepted = reject
            self.assertEqual(ch.ready(), UNCERTAIN)
            self.assertEqual(ch.sent, [ch.message])
            self.assertEqual(bool(ch.leases), mode == "release-failed")
            self.sealed(ch, UNCERTAIN)

    def test_cancellation_after_pending_is_final(self):
        for when in ("pending", "confirming", "release"):
            ch = self.fresh()
            def revoke():
                self.assertEqual(ch.phase(), PENDING if when == "pending" else CONFIRMING)
                self.assertEqual(ch.signal(CANCEL), DRAINING)
                self.assertEqual(ch.signal(DONE), 0)
            def on_accept():
                self.assertEqual(ch.consume(), PENDING)
                if when == "pending":
                    revoke()
                else:
                    ch.hooks["receive" if when == "confirming" else "release-in"] = revoke
            ch.accepted = on_accept
            self.assertEqual(ch.ready(), UNCERTAIN)
            self.assertEqual(ch.pending, [ch.done()] if when == "pending" else [])
            self.assertFalse(ch.leases)
            self.sealed(ch, UNCERTAIN)

    def test_deadline_and_regression_at_each_clock_call(self):
        # Four provider clocks in READY and two more in DONE. The expiry
        # after post cannot be reinterpreted as an unposted offer.
        for n in range(6):
            for invalid in (0, 9, 50, 0xffffffff):
                ch = self.fresh()
                ch.times = [10]*n + [invalid]
                ch.accepted = ch.consume
                status = CLOSED if n < 3 else UNCERTAIN
                self.assertEqual(ch.ready(), status, (n, invalid))
                self.assertEqual(len(ch.sent), int(n >= 3))
                self.assertEqual(ch.events.count("release-out"), int(n == 2))
                self.assertFalse(ch.leases)
                self.sealed(ch, status)
        for when in (0, 19, 50):
            ch = self.fresh()
            self.assertEqual(ch.signal(TICK, 20), IDLE)
            self.assertEqual(ch.signal(READY, when), CLOSED)
            self.assertFalse(ch.events)
            self.sealed(ch, CLOSED)
            ch = self.fresh()
            self.assertEqual(ch.ready(), SENT)
            self.assertEqual(ch.signal(TICK, 20), SENT)
            self.assertEqual(ch.signal(TICK, when), UNCERTAIN)
            self.assertEqual(ch.consume(), 0)
            self.assertEqual(ch.pending, [ch.done()])
            self.sealed(ch, UNCERTAIN)

    def test_failed_ownership_transfers(self):
        for faults, terminal, remaining, outgoing_releases in (
                (["receive"], CLOSED, [], 0),
                (["receive", "ambiguous-receive"], UNCERTAIN, [base.AP], 0),
                (["release-in"], UNCERTAIN, [base.AP], 0),
                (["allocate"], CLOSED, [], 0),
                (["empty-allocate"], CLOSED, [], 0),
                (["allocate", "ambiguous-allocate"], UNCERTAIN, [base.PEER], 0),
                (["post"], CLOSED, [], 1),
                (["post", "release-out"], UNCERTAIN, [base.PEER], 1)):
            ch = self.fresh()
            ch.failure.update(faults)
            self.assertEqual(ch.ready(), terminal)
            self.assertEqual(list(ch.leases.values()), remaining)
            self.assertEqual(ch.events.count("release-out"), outgoing_releases)
            self.assertFalse(ch.sent)
            self.sealed(ch, terminal)

    def test_stalled_service_retains_owner_until_external_return(self):
        # No simulated join or SDK abort. The host test must supply a byte
        # after all controller checks, even when the call was revoked.
        matrix = [
            ("receive", READING, [], CLOSED),
            ("release-in", READING, [base.AP], CLOSED),
            ("allocate", READING, [], CLOSED),
            ("source", READING, [base.PEER], CLOSED),
            ("post", POSTING, [base.PEER], UNCERTAIN),
            ("receive", CONFIRMING, [], UNCERTAIN),
            ("release-in", CONFIRMING, [base.AP], UNCERTAIN),
        ]
        for point, phase, lease, terminal in matrix:
            with self.subTest(service=point, phase=phase):
                ch = self.fresh()
                started = Event()
                reader, writer = os.pipe()
                replies = []
                def block():
                    started.set()
                    self.assertEqual(os.read(reader, 1), b"r")
                if phase == CONFIRMING:
                    self.assertEqual(ch.ready(), SENT)
                ch.hooks[point] = block
                callback = ch.consume if phase == CONFIRMING else ch.ready
                worker = Thread(target=lambda: replies.append(callback()))
                worker.start()
                try:
                    self.assertTrue(started.wait(10))
                    self.assertEqual(ch.phase(), phase)
                    self.assertEqual(list(ch.leases.values()), lease)
                    before = list(ch.events), dict(ch.leases), list(ch.sent)
                    self.assertEqual(ch.signal(TICK, 50), DRAINING)
                    for _ in range(1000):
                        self.assertEqual(ch.signal(CANCEL), 0)
                        self.assertEqual(ch.signal(DONE), 0)
                        self.assertEqual(ch.signal(READY), 0)
                        self.assertEqual(ch.phase(), DRAINING)
                    self.assertEqual(ch.bind(), 0)
                    self.assertTrue(worker.is_alive())
                    self.assertFalse(replies)
                    self.assertEqual((ch.events, ch.leases, ch.sent), before)
                finally:
                    os.write(writer, b"r")
                    worker.join(10)
                    os.close(reader)
                    os.close(writer)
                self.assertFalse(worker.is_alive())
                self.assertEqual(replies, [terminal])
                self.assertFalse(ch.leases)
                self.assertEqual(len(ch.sent), int(terminal == UNCERTAIN))
                self.sealed(ch, terminal)

    def test_old_session_never_confirms_a_new_one(self):
        old, new = self.fresh(), self.fresh(10)
        self.assertEqual(old.ready(), SENT)
        self.assertEqual(old.signal(CANCEL), UNCERTAIN)
        self.assertEqual(new.ready(), SENT)
        self.assertEqual(old.consume(), 0)
        self.assertEqual(old.pending, [old.done()])
        self.assertEqual(new.signal(DONE, 49, old.key), 0)
        self.assertEqual(new.phase(), SENT)
        self.assertEqual(new.consume(), SOFTWARE)
        self.complete(new)
        self.sealed(old, UNCERTAIN)

    def test_tls_restores_nested_independent_channel(self):
        outer, inner = self.fresh(1), self.fresh(2)
        def run_inner():
            self.assertEqual(outer.phase(), READING)
            self.assertEqual(inner.ready(), SOFTWARE)
            self.assertEqual(outer.phase(), READING)
        outer.hooks["source"] = run_inner
        inner.accepted, outer.accepted = inner.consume, outer.consume
        self.assertEqual(outer.ready(), SOFTWARE)
        self.complete(outer)
        self.complete(inner)

    def test_independent_threads_do_not_share_post_context(self):
        actors = [self.fresh(i) for i in range(8)]
        barrier = Barrier(len(actors), timeout=10)
        def run(ch):
            ch.accepted = ch.consume
            ch.hooks["source"] = barrier.wait
            return ch.ready()
        with ThreadPoolExecutor(max_workers=len(actors)) as pool:
            self.assertEqual(list(pool.map(run, actors)), [SOFTWARE]*len(actors))
        for ch in actors:
            self.complete(ch)

    def test_notification_racing_sender_retirement(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            for i in range(32):
                ch = self.fresh(i)
                barrier = Barrier(2, timeout=10)
                def committed():
                    ch.pending.append(ch.done())
                    barrier.wait()
                def receive():
                    barrier.wait()
                    return ch.signal(DONE)
                ch.accepted = committed
                a, b = pool.submit(ch.ready), pool.submit(receive)
                pair = a.result(15), b.result(15)
                self.assertIn(pair, ((SOFTWARE, PENDING), (SENT, SOFTWARE)))
                self.complete(ch)

    def test_initial_bind_is_single_use_and_checks_inputs(self):
        for index in range(6):
            ch = self.fresh(bind=False)
            ch.key = base.change(ch.key, index, 0)
            self.assertEqual(ch.bind(), 0)
            self.assertFalse(ch.events)
        for field, signature in base.Mailbox._fields_:
            ch = self.fresh(bind=False)
            setattr(ch.mail, field, 0 if signature == W else signature())
            self.assertEqual(ch.bind(), 0)
            self.assertFalse(ch.events)
        for index in range(5):
            ch = self.fresh(bind=False)
            ch.outgoing[index] ^= 1
            self.assertEqual(ch.bind(), 0)
        ch = self.fresh(bind=False)
        self.assertEqual(ch.signal(CANCEL), 0)
        self.assertEqual(ch.bind(1), 0)
        self.assertEqual(ch.bind(), IDLE)
        self.assertEqual(ch.bind(), 0)
        self.assertEqual(ch.signal(CANCEL), CLOSED)
        self.sealed(ch, CLOSED)

    def test_failed_post_cannot_promote_pending_confirmation(self):
        for failed_release in (False, True):
            ch = self.fresh()
            ch.failure.add("post")
            if failed_release:
                ch.failure.add("release-out")
            def premature():
                self.assertEqual(ch.push(DONE, ch.done()), PENDING)
            ch.hooks["post"] = premature
            final = UNCERTAIN if failed_release else CLOSED
            self.assertEqual(ch.ready(), final)
            self.assertFalse(ch.sent)
            self.assertEqual(ch.pending, [ch.done()])
            self.assertEqual(ch.events.count("receive"), 1)
            self.assertEqual(ch.events.count("release-out"), 1)
            self.assertEqual(bool(ch.leases), failed_release)
            self.sealed(ch, final)

    def test_expiry_while_provider_is_sampling_final_clock(self):
        ch = self.fresh()
        self.assertEqual(ch.ready(), SENT)
        def revoke_after_receive():
            self.assertEqual(ch.phase(), CONFIRMING)
            self.assertEqual(ch.signal(TICK, 50), DRAINING)
        def arm_final_clock():
            ch.hooks["time"] = revoke_after_receive
        ch.hooks["release-in"] = arm_final_clock
        self.assertEqual(ch.consume(), UNCERTAIN)
        self.assertEqual(ch.events.count("release-in"), 2)
        self.assertFalse(ch.leases or ch.pending)
        self.sealed(ch, UNCERTAIN)


if __name__ == "__main__":
    unittest.main()

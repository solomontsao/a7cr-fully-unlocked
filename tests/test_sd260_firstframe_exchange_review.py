"""Independent host C checks with a wholly synthetic colour message exchange.

No interpreter, camera libraries, firmware, real transport or hardware calls.
Compile the ordinary mailbox and local manifest logic in separate objects.
"""
import ctypes as c
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from threading import Event, Thread
import unittest
import zlib

NATIVE = Path(__file__).resolve().parents[1] / "tools/native_recipe"
WAIT, READY, OFFER, CHOSEN, SELECTED, SOFTWARE, CLOSED, UNCERTAIN, SENT = range(9)
READY_TAG, DONE_TAG = 0x32594452, 0x32474d49
KEY = (37, 9, 3, 61, 113, 253)
AP, PEER = 11, 12
Word, Ptr, Int = c.c_uint32, c.c_void_p, c.c_int
ALLOC = c.CFUNCTYPE(Int, Word, c.POINTER(Ptr), Word, Word)
SOURCE = c.CFUNCTYPE(None, Ptr, Word)
MSG = c.CFUNCTYPE(Int, Word, Ptr)
RECEIVE = c.CFUNCTYPE(Int, Word, c.POINTER(Ptr), Word)
META = c.CFUNCTYPE(Word, Ptr)
CLOCK = c.CFUNCTYPE(Word)


class Mailbox(c.Structure):
    _fields_ = [("destination", Word), ("local", Word), ("allocate", ALLOC),
                ("source", SOURCE), ("post", MSG), ("release", MSG),
                ("receive", RECEIVE), ("sender", META), ("length", META),
                ("clock", CLOCK)]


def words(*values):
    return struct.pack("<%dI" % len(values), *values)


def vector(data):
    return (Word*(len(data)//4)).from_buffer_copy(data)


def synthetic(key=KEY):
    # Deliberately artificial per-item records for the ordinary R2 contract.
    head = words(0x52433741, 0x36, 8, 6, 1215, 191452, 994865281, 128,
                 128, 136026, 136156, 55296, 2, 63, 0, 0)
    items = b"".join(words(n, *([index + 1]*8)) for index, n in
                     enumerate((191452, *range(1, 71), 18085024)))
    return words(*key[:3], 71) + head + words(0x11111111) + items


def offer(image):
    body = words(0x324f4843, 2688) + image
    return body + words(zlib.crc32(body))


def note(key=KEY, tag=READY_TAG, capacity=2688, crc=0, epoch=0):
    return words(*key, tag, capacity, crc, epoch)


def change(values, index, replacement):
    return (*values[:index], replacement, *values[index+1:])


class Channel:
    """Host-only queue with explicit ownership. Log callback violations out
    of band because ctypes must not propagate Python errors through C.
    """
    def __init__(self, lib, key=KEY):
        self.lib, self.key = lib, key
        self.ap = (Word*10)(*key, WAIT, 0, 0, 50)
        self.cp = (Word*685)()
        self.cp[:6], self.cp[8:11], self.cp[-1] = key, key[:3], 50
        self.manifest = synthetic(key)
        self.message = offer(self.manifest)
        self.outgoing = vector(self.message)
        self.times, self.pending, self.leases, self.sent = [10], [], {}, []
        self.hooks, self.errors, self.events = {}, [], []
        self.origin, self.input_size = PEER, 40
        self.failure = set()
        self.inbound, self.outbound = (Word*10)(), (Word*672)()
        self.rx, self.tx = c.addressof(self.inbound), c.addressof(self.outbound)
        self.mail = Mailbox(PEER, AP, ALLOC(self.allocate), SOURCE(self.source), MSG(self.post),
                            MSG(self.release), RECEIVE(self.receive), META(self.sender),
                            META(self.length), CLOCK(self.now))

    def event(self, name, ok):
        if not ok:
            self.errors.append(name)
        self.events.append(name)
        if name in self.hooks:
            try:
                self.hooks.pop(name)()
            except BaseException as exc:
                self.errors.append(str(exc))
        return -3 if name in self.failure else 0

    def allocate(self, endpoint, ptr, n, mode):
        result = self.event("allocate", (endpoint, n, mode) == (PEER, 2688, 0)
                            and not self.leases)
        if not result or "ambiguous-allocate" in self.failure:
            if "empty-allocate" not in self.failure:
                self.leases[self.tx] = PEER
                ptr[0] = self.tx
        return result

    def source(self, buf, sender):
        self.event("source", sender == AP and self.leases.get(buf) == PEER)

    def post(self, endpoint, buf):
        result = self.event("post", endpoint == PEER and self.leases.get(buf) == PEER)
        if not result:
            self.sent.append(bytes(self.outbound))
            self.leases.pop(buf, None)
        return result

    def release(self, endpoint, buf):
        result = self.event("release-in" if endpoint == AP else "release-out",
                            self.leases.get(buf) == endpoint)
        if not result:
            self.leases.pop(buf, None)
        return result

    def receive(self, endpoint, ptr, mode):
        result = self.event("receive", endpoint == AP and not mode and not self.leases)
        if not self.pending:
            return -1
        if not result or "ambiguous-receive" in self.failure:
            if "empty-receive" not in self.failure:
                self.leases[self.rx] = AP
                c.memmove(self.rx, self.pending.pop(0), 40)
                ptr[0] = self.rx
        return result

    def sender(self, buf):
        self.event("sender", self.leases.get(buf) == AP)
        return self.origin

    def length(self, buf):
        self.event("length", self.leases.get(buf) == AP)
        return self.input_size

    def now(self):
        self.event("time", True)
        return self.times.pop(0) if len(self.times) > 1 else self.times[0]

    def poll(self, incoming=None, expected=0, with_offer=True):
        if incoming is not None:
            if len(incoming) != 40:
                raise ValueError("Expected one 40-byte test envelope")
            self.pending.append(incoming)
        return self.lib.ff_poll(self.ap, c.byref(self.mail),
                                self.outgoing if with_offer else None, expected)

    def step(self, op, now=10, key=None, value=None, observed=None,
             image=None, body=None, loaded=None):
        key = key if key is not None else self.key
        v, seen = {READY: (2688, 6), SELECTED: (1, self.key[5]),
                   SOFTWARE: (1, 1)}.get(op, (0, 0))
        if body is None:
            body = {SELECTED: words(0x402f0005, key[4], key[5]),
                    OFFER: self.message}.get(op, b"")
        if loaded is None:
            loaded = op in (OFFER, SOFTWARE)
        event = vector(words(*key, now, op, len(body), v if value is None else value,
                             seen if observed is None else observed))
        output = (Word*10)()
        state = self.lib.ff_step(self.cp, event, vector(body) if body else None,
                                 vector(image or self.manifest) if loaded else None, output)
        return state, bytes(output)

    def done(self, epoch=1):
        return note(self.key, DONE_TAG, 0, self.outgoing[-1], epoch)

class TestExchangeReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which("cc")
        if not cc or sys.byteorder != "little" or sys.platform not in ("darwin","linux"):
            raise unittest.SkipTest("Host cc on little-endian macOS or Linux required")
        cls.work = tempfile.TemporaryDirectory(prefix="exchange-review-")
        cls.addClassCleanup(cls.work.cleanup)
        folder = Path(cls.work.name)
        post = NATIVE/"firstframe_post.c"
        opt = os.getenv("A7CR_EXCHANGE_CC_OPT", "-O2")
        if opt not in ("-O0", "-O2", "-Os"):
            raise ValueError("Expected -O0, -O2 or -Os")
        cmd = [cc, "-std=c11", opt, "-fPIC"]
        objects = []
        for name, source, flags in (("ap", post, ["-DHANDOFF_AP=1"]),
                                    ("cp", post, []),
                                    ("choice", NATIVE/"colour_handoff.c", [])):
            target = folder/(name+".o")
            subprocess.run([*cmd, *flags, "-c", str(source), "-o", str(target)], check=True)
            objects.append(str(target))
        path = folder/"local.so"
        subprocess.run([cc, "-dynamiclib" if sys.platform == "darwin" else "-shared",
                        *objects, "-o", str(path)], check=True)
        cls.lib = c.CDLL(str(path))
        cls.lib.ff_poll.argtypes = Ptr, Ptr, Ptr, Word
        cls.lib.ff_poll.restype = Word
        cls.lib.ff_step.argtypes = Ptr, Ptr, Ptr, Ptr, Ptr
        cls.lib.ff_step.restype = Word

    def fresh(self, key=KEY):
        ch = Channel(self.lib, key)
        self.addCleanup(self.assertEqual, ch.errors, [])
        return ch

    def test_all_six_exchanges_one_transfer_each(self):
        for marker in range(249, 255):
            ch = self.fresh(change(KEY, 5, marker))
            self.assertEqual(ch.step(READY), (READY, note(ch.key)))
            self.assertEqual(ch.poll(note(ch.key)), SENT)
            self.assertEqual(ch.sent, [ch.message])
            self.assertEqual(ch.step(OFFER, body=ch.sent[0]), (CHOSEN, bytes(40)))
            self.assertEqual(ch.step(SELECTED), (SELECTED, bytes(40)))
            self.assertEqual(ch.step(SOFTWARE), (SOFTWARE, ch.done()))
            self.assertEqual(ch.poll(ch.done(), 1, False), SOFTWARE)
            self.assertEqual(ch.events.count("release-in"), 2)
            self.assertNotIn("release-out", ch.events)
            self.assertFalse(ch.leases)
            self.assertEqual(ch.step(SOFTWARE), (0, bytes(40)))
            self.assertEqual(ch.poll(), 0)

    def test_waiter_and_simultaneous_poll_never_share_a_lease(self):
        for point in ("receive", "sender", "length", "release-in", "allocate", "source", "post"):
            with self.subTest(point=point):
                ch = self.fresh()
                blocked, leave = Event(), Event()
                def pause():
                    blocked.set()
                    self.assertTrue(leave.wait(5))
                ch.hooks[point] = pause
                result = []
                tx = Thread(target=lambda: result.append(ch.poll(note())))
                tx.start()
                try:
                    self.assertTrue(blocked.wait(5))
                    before = list(ch.events), dict(ch.leases)
                    self.assertEqual(ch.poll(), 0)
                    self.assertEqual((ch.events, ch.leases), before)
                finally:
                    leave.set()
                    tx.join(5)
                self.assertFalse(tx.is_alive())
                self.assertEqual(result, [SENT])
                self.assertEqual(ch.poll(ch.done(), 1, False), SOFTWARE)
                self.assertEqual(ch.sent, [ch.message])
                self.assertFalse(ch.leases)

    def test_nested_done_needs_a_new_turn(self):
        ch, result = self.fresh(), []
        ch.hooks["post"] = lambda: result.append(ch.poll(ch.done(), 1, False))
        self.assertEqual(ch.poll(note()), SENT)
        self.assertEqual(result, [0])
        self.assertEqual(ch.pending, [ch.done()])
        self.assertEqual(ch.events.count("receive"), 1)
        self.assertEqual(ch.poll(None, 1, False), SOFTWARE)
        self.assertFalse(ch.leases or ch.pending)
        self.assertEqual(ch.sent, [ch.message])

    def test_disposition_for_every_failed_handover(self):
        for failed, status, residual, release_count in [
                (["receive"], CLOSED, [], 0),
                (["empty-receive"], CLOSED, [], 0),
                (["receive","ambiguous-receive"], UNCERTAIN, [AP], 0),
                (["release-in"], UNCERTAIN, [AP], 1),
                (["allocate"], CLOSED, [], 1),
                (["empty-allocate"], CLOSED, [], 1),
                (["allocate","ambiguous-allocate"], UNCERTAIN, [PEER], 1),
                (["post"], CLOSED, [], 2),
                (["post","release-out"], UNCERTAIN, [PEER], 2)]:
            ch = self.fresh()
            ch.failure.update(failed)
            self.assertEqual(ch.poll(note()), status, failed)
            self.assertFalse(ch.sent)
            self.assertEqual(list(ch.leases.values()), residual)
            self.assertEqual(sum(v.startswith("release-") for v in ch.events), release_count)
            before = list(ch.events)
            ch.failure.clear()
            self.assertEqual(ch.poll(), 0)
            self.assertEqual(ch.events, before)

    def test_late_time_and_positive_clock_regression(self):
        for at in range(4):
            for gap in (0, 9, 50, 0xffffffff):
                ch = self.fresh()
                ch.times = [10]*(at+1)
                ch.times[at] = gap
                if at == 0 and gap == 9:
                    ch.ap[8] = 10
                self.assertEqual(ch.poll(note()), UNCERTAIN if at == 3 else CLOSED)
                self.assertEqual(len(ch.sent), int(at == 3))
                self.assertFalse(ch.leases)
                self.assertEqual(ch.events.count("release-out"), int(at == 2))
                self.assertEqual(ch.poll(), 0)
        for ticks in ([9], [10,9], [10,50], [0], [50]):
            ch = self.fresh()
            self.assertEqual(ch.poll(note()), SENT)
            ch.times = list(ticks)
            self.assertEqual(ch.poll(ch.done(), 1, False), UNCERTAIN)
            self.assertEqual(ch.poll(ch.done(), 1, False), 0)
            self.assertFalse(ch.leases)

    def test_stale_keys_rejected_without_clock_or_state_change(self):
        ch = self.fresh()
        for op, expected in ((READY, READY), (OFFER, CHOSEN), (SELECTED, SELECTED), (SOFTWARE, SOFTWARE)):
            for n in range(6):
                key = change(KEY, n, KEY[n]+1)
                before = bytes(ch.cp)
                self.assertEqual(ch.step(op, now=0xffffffff, key=key), (0, bytes(40)))
                self.assertEqual(bytes(ch.cp), before)
            self.assertEqual(ch.step(op)[0], expected)

    def test_valid_key_wrong_phase_is_final(self):
        order = (READY, OFFER, SELECTED, SOFTWARE)
        for at in range(4):
            for wrong in sorted(set(range(9))-{order[at]}):
                ch = self.fresh()
                for op in order[:at]:
                    self.assertNotEqual(ch.step(op)[0], CLOSED)
                self.assertEqual(ch.step(wrong), (CLOSED, bytes(40)))
                self.assertEqual(ch.step(order[at]), (0, bytes(40)))
        for op in order:
            ch = self.fresh()
            ch.cp[-2] = 20
            for prev in order[:order.index(op)]:
                self.assertNotEqual(ch.step(prev, 20)[0], CLOSED)
            self.assertEqual(ch.step(op, 19), (CLOSED, bytes(40)))

    def test_sender_refuses_unpaired_fields(self):
        for at, bad in ((0, 0), (3, 1), (4, 0), (5, 254), (6, DONE_TAG), (7, 2687), (8, 1), (9, 1)):
            ch = self.fresh()
            envelope = vector(note())
            envelope[at] = bad
            self.assertEqual(ch.poll(bytes(envelope)), CLOSED)
            self.assertFalse(ch.sent or ch.leases)
        for invalid in ("done-with-offer", "expected-zero", "wrong-epoch", "lost-notice", "wrong-source",
                        "length", "receive", "release-in"):
            ch = self.fresh()
            self.assertEqual(ch.poll(note()), SENT)
            ch.origin = AP if invalid == "wrong-source" else PEER
            ch.input_size = 41 if invalid == "length" else 40
            if invalid in ("receive", "release-in"):
                ch.failure.add(invalid)
            incoming = None if invalid == "lost-notice" else ch.done()
            result = ch.poll(incoming, {"wrong-epoch": 6, "expected-zero": 0}.get(invalid,1),
                             invalid=="done-with-offer")
            self.assertEqual(result, UNCERTAIN)
            self.assertEqual(len(ch.sent), 1)
            self.assertEqual(bool(ch.leases), invalid == "release-in")
            self.assertEqual(ch.poll(ch.done(), 1, False), 0)

    def test_local_and_peer_key_validity(self):
        for position, bad in [*((i, 0) for i in range(6)), (5, 248), (5, 255), (5, 0xffffffff)]:
            ch = self.fresh(change(KEY, position, bad))
            self.assertEqual(ch.poll(note(ch.key)), CLOSED)
            self.assertEqual(ch.step(READY), (CLOSED, bytes(40)))
            self.assertFalse(ch.events or ch.sent or ch.leases)
        ch = self.fresh()
        ch.ap[7] = ch.cp[7] = 1
        self.assertEqual(ch.poll(note()), CLOSED)
        self.assertEqual(ch.step(READY), (CLOSED, bytes(40)))
        self.assertFalse(ch.events or ch.sent or ch.leases)

    def test_incomplete_queue_binding_does_not_enter_any_service(self):
        for field, signature in Mailbox._fields_:
            for issued in (False, True):
                ch = self.fresh()
                if issued:
                    self.assertEqual(ch.poll(note()), SENT)
                before = list(ch.events)
                setattr(ch.mail, field, 0 if signature == Word else signature())
                result = ch.poll(ch.done(), 1, False) if issued else ch.poll(note())
                self.assertEqual(result, UNCERTAIN if issued else CLOSED)
                self.assertEqual(before, ch.events)
                self.assertEqual(len(ch.sent), int(issued))
                self.assertFalse(ch.leases)
        ch = self.fresh()
        ch.mail.destination = ch.mail.local
        self.assertEqual(ch.poll(note()), CLOSED)
        self.assertFalse(ch.events)

    def test_redundant_fields_and_initial_epoch(self):
        order = (READY, OFFER, SELECTED, SOFTWARE)
        for op, kwargs in [(READY, {"loaded": True}),
                           (OFFER, {"value": 1}), (OFFER, {"observed": 6}),
                           (SELECTED, {"loaded": True}),
                           (SOFTWARE, {"value": 1, "observed": 2})]:
            ch = self.fresh()
            for prev in order[:order.index(op)]:
                self.assertNotEqual(ch.step(prev)[0], CLOSED)
            self.assertEqual(ch.step(op, **kwargs), (CLOSED, bytes(40)))
            self.assertEqual(ch.step(op), (0, bytes(40)))
        for epoch in (0, 2, 7, 0xffffffff):
            ch = self.fresh()
            self.assertEqual(ch.poll(note()), SENT)
            for prev in order[:3]:
                self.assertNotEqual(ch.step(prev)[0], CLOSED)
            self.assertEqual(ch.step(SOFTWARE, value=epoch, observed=epoch), (CLOSED, bytes(40)))
            self.assertEqual(ch.poll(ch.done(epoch), epoch, False), UNCERTAIN)
            self.assertEqual(ch.poll(ch.done(1), 1, False), 0)
            self.assertFalse(ch.leases)

    def test_late_nested_done_and_recovery_with_a_fresh_channel(self):
        for mode in ("late", "receive-lost", "release-lost"):
            ch, calls = self.fresh(), []
            ch.hooks["post"] = lambda: calls.append(ch.poll(ch.done(), 1, False))
            ch.times = [10, 11, 12, 50 if mode == "late" else 13]
            self.assertEqual(ch.poll(note()), UNCERTAIN if mode == "late" else SENT)
            self.assertEqual(calls, [0])
            self.assertEqual(ch.pending, [ch.done()])
            if mode == "late":
                self.assertEqual(ch.poll(None, 1, False), 0)
            else:
                ch.failure.add("receive" if mode == "receive-lost" else "release-in")
                self.assertEqual(ch.poll(None, 1, False), UNCERTAIN)
            self.assertEqual(ch.ap[6], UNCERTAIN)
            ch.failure.clear()
            self.assertEqual(ch.poll(None, 1, False), 0)
            self.assertEqual(ch.sent, [ch.message])
            self.assertEqual(bool(ch.leases), mode == "release-lost")
            # A separate boot and transport. Keep the old channel isolated.
            new = self.fresh(change(KEY, 0, KEY[0]+1))
            self.assertEqual(new.poll(note(new.key)), SENT)
            self.assertEqual(new.poll(new.done(), 1, False), SOFTWARE)
            self.assertFalse(new.pending or new.leases)
            self.assertEqual(ch.sent, [ch.message])

    def test_loaded_snapshot_lengths_and_last_bytes_consistent_at_two_stages(self):
        for index in range(72):
            for offset in (0, 35):
                ch = self.fresh()
                changed = bytearray(ch.manifest)
                changed[84 + 36*index + offset] ^= 1
                snapshot = bytes(changed)
                self.assertEqual(ch.step(READY)[0], READY)
                self.assertEqual(ch.step(OFFER, image=snapshot), (CLOSED, bytes(40)))
                ch = self.fresh()
                self.assertEqual(ch.step(READY)[0], READY)
                self.assertEqual(ch.step(OFFER)[0], CHOSEN)
                self.assertEqual(ch.step(SELECTED)[0], SELECTED)
                self.assertEqual(ch.step(SOFTWARE, image=snapshot), (CLOSED, bytes(40)))
                self.assertEqual(ch.step(SOFTWARE), (0, bytes(40)))

    def test_duplicate_during_second_poll_cannot_change_the_final_disposition(self):
        for point in ("time", "receive", "sender", "length", "release-in"):
            for mode in ("normal", "late", "release-lost"):
                with self.subTest(point=point, mode=mode):
                    ch = self.fresh()
                    self.assertEqual(ch.poll(note()), SENT)
                    if mode == "release-lost":
                        ch.failure.add("release-in")
                    ch.times = [49, 50 if mode == "late" else 49]
                    blocked, leave = Event(), Event()
                    def pause():
                        blocked.set()
                        self.assertTrue(leave.wait(5))
                    ch.hooks[point] = pause
                    result = []
                    tx = Thread(target=lambda: result.append(ch.poll(ch.done(), 1, False)))
                    tx.start()
                    try:
                        self.assertTrue(blocked.wait(5))
                        before = list(ch.events), dict(ch.leases)
                        self.assertEqual(ch.poll(ch.done(), 1, False), 0)
                        self.assertEqual((ch.events, ch.leases), before)
                    finally:
                        leave.set()
                        tx.join(5)
                    self.assertFalse(tx.is_alive())
                    expected = SOFTWARE if mode == "normal" else UNCERTAIN
                    self.assertEqual(result, [expected])
                    self.assertEqual(ch.ap[6], expected)
                    self.assertEqual(ch.events.count("receive"), 2)
                    self.assertEqual(ch.events.count("release-in"), 2)
                    self.assertEqual(ch.pending, [ch.done()])
                    self.assertEqual(ch.sent, [ch.message])
                    self.assertEqual(bool(ch.leases), mode == "release-lost")
                    before = list(ch.events), dict(ch.leases)
                    self.assertEqual(ch.poll(None, 1, False), 0)
                    self.assertEqual((ch.events, ch.leases), before)


if __name__ == "__main__":
    unittest.main()

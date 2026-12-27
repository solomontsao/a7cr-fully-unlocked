"""Actual spawn, bounded mailbox and exit checks on disposable host data."""
import multiprocessing
import os
from pathlib import Path
import struct
import sys
import threading
import time
import unittest
from unittest import mock

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.native_recipe import firstframe_isolate as iso

# Include interpreter startup in the deadline on cold Windows runners.
_BLOCK_TIME = 5.0 if os.name == "nt" else 2.0


def _echo(channel, label, other):
    me = os.getpid()
    channel.send_bytes(struct.pack("<Q", me) + label)
    packet = channel.recv_bytes()
    if packet[8:] != other:
        raise ValueError("wrong peer")
    for i in range(40):
        payload = bytes([i]) * (11 * i)
        channel.send_bytes(payload)
        if channel.recv_bytes() != payload:
            raise ValueError("missing frame boundary")
    return struct.pack("<Q", me) + packet


def _large(channel, byte):
    # Both directions can fill before either starts reading.
    channel.send_bytes(byte * iso.MAX_BYTES)
    return channel.recv_bytes()


def _done(channel, data=b"ok"):
    return data


def _exception(channel):
    raise RuntimeError("local failure")


def _abrupt(channel, code):
    os._exit(code)


def _receive(channel, waiting=None):
    if waiting is not None:
        waiting.value = 1
    return channel.recv_bytes()


def _unclaimed(channel):
    channel.send_bytes(b"last")
    return b"partial"


def _stuck_writer(channel, waiting):
    channel.send_bytes(b"first")
    waiting.value = 1
    channel.send_bytes(b"second")
    return b"partial"


def _invalid_send(channel, data):
    try:
        channel.send_bytes(data)
    except iso.IsolationError:
        pass
    return b"must not escape"


def _late_exit(channel):
    # The callback finishes but interpreter shutdown must wait on this thread.
    threading.Thread(target=threading.Event().wait, daemon=False).start()
    return b"returned before exit"


def _thread_failure(channel, use_channel):
    def background():
        if not use_channel:
            raise RuntimeError("background thread failed")
        try:
            channel.send_bytes(b"wrong thread")
        except iso.IsolationError:
            pass

    thread = threading.Thread(target=background)
    thread.start()
    thread.join()
    return b"wrong"


def _flag(channel, started):
    started.value = 1
    return b"started"


def _invalid_result(channel):
    return b"!" * (iso.MAX_BYTES + 1)


class Isolated(unittest.TestCase):
    def tearDown(self):
        active = [p.name for p in multiprocessing.active_children()
                  if p.name in ("firstframe-AP", "firstframe-CP")]
        self.assertEqual(active, [])

    def test_distinct_processes_and_ordered_binary_exchange(self):
        a, b = iso.run(_echo, _echo, (b"A\0", b"B\xff"), (b"B\xff", b"A\0"))
        ap, cp = struct.unpack("<QQ", a[:16])
        self.assertEqual(b[:16], struct.pack("<QQ", cp, ap))
        self.assertEqual((a[16:], b[16:]), (b"B\xff", b"A\0"))
        self.assertEqual(len({ap, cp, os.getpid()}), 3)
        self.assertEqual(iso.run(_done, _done, (b"",), (b"",)), (b"", b""))

    def test_both_peers_send_max_size_before_reading(self):
        self.assertGreaterEqual(iso.MAX_BYTES, 200000)
        self.assertLessEqual(iso.MAX_BYTES, 1 << 20)
        a, b = iso.run(_large, _large, (b"A",), (b"B",))
        self.assertEqual(a, b"B" * iso.MAX_BYTES)
        self.assertEqual(b, b"A" * iso.MAX_BYTES)

    def test_unreceived_tail_prevents_success(self):
        with self.assertRaisesRegex(iso.IsolationError, "unconsumed"):
            iso.run(_done, _unclaimed)

    def test_caught_send_errors_are_permanent(self):
        for data in (bytearray(b"not bytes"), b"x" * (iso.MAX_BYTES + 1)):
            with self.subTest(length=len(data)):
                with self.assertRaisesRegex(iso.IsolationError, "AP invalid channel"):
                    iso.run(_invalid_send, _done, (data,))

    def test_bad_results_and_failed_peer_cancel_blocked_actor(self):
        for fn, args, why in (
            (_done, (None,), "invalid result"),
            (_invalid_result, (), "invalid result"),
            (_exception, (), "callback failed"),
            (_abrupt, (0,), "exited without a complete result"),
            (_abrupt, (7,), "exited with code 7"),
        ):
            with self.subTest(fn=fn.__name__, reason=why):
                with self.assertRaisesRegex(iso.IsolationError, "CP " + why):
                    iso.run(_receive, fn, (), args, timeout=6)

    def test_two_waiting_readers_or_two_blocked_writers(self):
        for fn in (_receive, _stuck_writer):
            with self.subTest(fn=fn.__name__):
                ctx = multiprocessing.get_context("spawn")
                a, b = ctx.RawValue("B", 0), ctx.RawValue("B", 0)
                start = time.monotonic()
                with self.assertRaisesRegex(iso.IsolationError, "timeout"):
                    iso.run(fn, fn, (a,), (b,), timeout=_BLOCK_TIME)
                self.assertLess(time.monotonic() - start, _BLOCK_TIME + 4)
                self.assertEqual((a.value, b.value), (1, 1))
        self.assertEqual(iso.run(_done, _done), (b"ok", b"ok"))

    def test_result_already_written_but_actor_not_exited(self):
        observed = {}
        watch = iso._watch

        def capture(workers, ready, go, deadline):
            try:
                return watch(workers, ready, go, deadline)
            finally:
                for role, p, output in workers:
                    observed[role] = (output.status.value, p.exitcode)

        with mock.patch.object(iso, "_watch", capture):
            with self.assertRaisesRegex(iso.IsolationError, "timeout"):
                iso.run(_late_exit, _done, timeout=_BLOCK_TIME)
        self.assertEqual(observed["AP"], (iso._RETURNED, None))
        self.assertEqual(observed["CP"], (iso._RETURNED, 0))

    def test_short_record_cannot_yield_partial_results(self):
        watch = iso._watch

        def shorten(workers, ready, go, deadline):
            watch(workers, ready, go, deadline)
            frame = workers[1][2].frame
            frame.storage = bytes(frame.storage[:iso._HEADER.size + 1])

        with mock.patch.object(iso, "_watch", shorten):
            with self.assertRaisesRegex(iso.IsolationError, "boundary"):
                iso.run(_done, _done)

    def test_framing_length_sequence_and_content(self):
        frame = iso._Frame(multiprocessing.get_context("spawn"))
        frame.write(1, b"abc")
        with self.assertRaises(iso.IsolationError):
            frame.read(2)
        frame.storage[iso._HEADER.size] ^= 1
        with self.assertRaisesRegex(iso.IsolationError, "inconsistent"):
            frame.read(1)
        with self.assertRaisesRegex(iso.IsolationError, "sequence exhausted"):
            frame.write(iso._MAX_SEQ + 1, b"")
        frame.storage = b"\0"
        with self.assertRaisesRegex(iso.IsolationError, "truncated"):
            frame.read(1)

    def test_unverified_exit_report_is_distinct(self):
        p = mock.Mock(exitcode=None)
        with mock.patch.object(iso.time, "monotonic", side_effect=range(20)):
            with self.assertRaisesRegex(iso.IsolationError, "exit not proven for CP"):
                iso._cleanup([("CP", p, None)])
        p.terminate.assert_called_once()
        p.kill.assert_called_once()
        p.join.assert_not_called()
        p.close.assert_not_called()

    def test_query_failure_keeps_exit_unknown_and_closes_other_peer(self):
        missing, stopped = mock.Mock(), mock.Mock(exitcode=0)
        type(missing).exitcode = mock.PropertyMock(side_effect=OSError("no status"))
        with mock.patch.object(iso.time, "monotonic", side_effect=range(20)):
            with self.assertRaisesRegex(iso.IsolationError, "exit not proven for AP"):
                iso._cleanup([("AP", missing, None), ("CP", stopped, None)])
        missing.close.assert_not_called()
        stopped.join.assert_called_once_with(timeout=0)
        stopped.close.assert_called_once()

    def test_thread_failure_or_foreign_channel_use_is_fatal(self):
        for use, why in ((False, "thread failed"), (True, "invalid channel")):
            with self.subTest(use=use):
                with self.assertRaisesRegex(iso.IsolationError, "AP " + why):
                    iso.run(_thread_failure, _done, (use,))

    def test_second_start_failure_cleans_waiting_first_actor(self):
        ctx = multiprocessing.get_context("spawn")
        original = ctx.Process.start
        for late in (False, True):
            first_started = ctx.RawValue("B", 0)
            spawned = []

            def start(p):
                if p.name != "firstframe-CP" or late:
                    original(p)
                    spawned.append(p.pid)
                if p.name == "firstframe-CP":
                    raise OSError("simulated second startup failure")

            with self.subTest(after_pid=late), mock.patch.object(ctx.Process, "start", start):
                with self.assertRaises(iso.IsolationError):
                    iso.run(_flag, _done, (first_started,))
                self.assertEqual(len(spawned), 2 if late else 1)
                self.assertEqual(first_started.value, 0)

    def test_timeout_and_callables_checked_before_start(self):
        for t in (0, -1, True, float("inf"), float("nan"), "10"):
            with self.subTest(timeout=t):
                with self.assertRaises(iso.IsolationError):
                    iso.run(_done, _done, timeout=t)
        with self.assertRaises(iso.IsolationError):
            iso.run(_done, None)


if __name__ == "__main__":
    unittest.main()

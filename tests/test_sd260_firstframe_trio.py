"""Host-only integration tests for the two independent colour message links."""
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
from tools.native_recipe import firstframe_trio as trio

_BLOCK_TIME = 5.0 if os.name == "nt" else 2.5


def _private(label, scratch):
    if scratch or multiprocessing.get_start_method() != "spawn":
        raise ValueError("missing process isolation")
    scratch.append(label)


def _ap(channel, scratch):
    _private("AP", scratch)
    channel.send_bytes(b"A" * trio.MAX_BYTES)
    if channel.recv_bytes() != b"A\0" or channel.recv_bytes() != b"":
        raise ValueError("AP reply")
    channel.send_bytes(b"ack")
    return struct.pack("<4I", os.getpid(), *channel.traffic())


def _cp(ap_channel, peer_channel, scratch):
    _private("CP", scratch)
    if ap_channel is peer_channel:
        raise ValueError("aliased links")
    # Fill all four directional mailboxes before reading the opposite sides.
    ap_channel.send_bytes(b"A\0")
    if peer_channel.traffic() != (0, 0, 0):
        raise ValueError("AP traffic leaked into Peer")
    peer_channel.send_bytes(b"C" * 200001)
    if ap_channel.recv_bytes() != b"A" * trio.MAX_BYTES:
        raise ValueError("source")
    ap_channel.send_bytes(b"")
    if ap_channel.recv_bytes() != b"ack":
        raise ValueError("AP acknowledgement")
    if peer_channel.traffic() != (200001, 0, 200017):
        raise ValueError("mixed traffic counters")
    if peer_channel.recv_bytes() != b"P" * 1620:
        raise ValueError("receiver")
    return struct.pack("<7I", os.getpid(), *ap_channel.traffic(), *peer_channel.traffic())


def _peer(channel, scratch):
    _private("Peer", scratch)
    channel.send_bytes(b"P" * 1620)
    if channel.recv_bytes() != b"C" * 200001:
        raise ValueError("Peer reply")
    return struct.pack("<4I", os.getpid(), *channel.traffic())


def _endpoint(channel, send=False):
    if send:
        channel.send_bytes(b"")
    return b""


def _middle(ap, peer, send=None):
    if send is not None:
        (ap, peer)[send].send_bytes(b"")
    return b""


def _raise_error(*channels):
    raise RuntimeError("actor error")


def _waiting(*channels):
    return channels[0].recv_bytes()


def _invalid_second(ap, peer):
    try:
        peer.send_bytes(b"!" * (iso.MAX_BYTES + 1))
    except iso.IsolationError:
        pass
    try:
        ap.send_bytes(b"pretend success")
    except iso.IsolationError:
        pass
    return b"discarded"


def _abrupt(channel):
    os._exit(0)


def _source(channel):
    channel.send_bytes(b"start")
    return channel.recv_bytes()


def _forward(ap, peer):
    peer.send_bytes(ap.recv_bytes())
    ap.send_bytes(peer.recv_bytes())
    return b"ok"


def _response(channel, reply):
    data = channel.recv_bytes()
    channel.send_bytes(reply)
    return data


def _linger(channel):
    if channel.recv_bytes() != b"start":
        raise ValueError("forwarding")
    threading.Thread(target=threading.Event().wait, daemon=False).start()
    return b"not exited"


class Trio(unittest.TestCase):
    def tearDown(self):
        names = {"firstframe-AP", "firstframe-CP", "firstframe-Peer"}
        self.assertEqual([p.name for p in multiprocessing.active_children()
                          if p.name in names], [])

    def test_three_spawned_actors_and_independent_bidirectional_traffic(self):
        scratch = []
        a, c, r = trio.run(_ap, _cp, _peer, (scratch,), (scratch,), (scratch,))
        self.assertEqual(scratch, [])
        ap, *ac = struct.unpack("<4I", a)
        cp, *middle = struct.unpack("<7I", c)
        peer, *rc = struct.unpack("<4I", r)
        self.assertEqual(len({ap, cp, peer, os.getpid()}), 4)
        self.assertEqual(ac, [iso.MAX_BYTES + 3, 2, iso.MAX_BYTES + 5 + 4 * 16])
        self.assertEqual(rc, [1620, 200001, 1620 + 200001 + 2 * 16])
        self.assertEqual(middle[:3], [ac[1], ac[0], ac[2]])
        self.assertEqual(middle[3:], [rc[1], rc[0], rc[2]])

    def test_request_and_reply_pass_through_the_middle(self):
        reply = b"applied\0" + b"\x13" * 1620
        self.assertEqual(trio.run(_source, _forward, _response, peer_args=(reply,)),
                         (reply, b"ok", b"start"))

    def test_all_four_directions_reject_unconsumed_even_empty_messages(self):
        for label, left, center, right in (
            ("AP -> CP", True, None, False), ("CP -> AP", False, 0, False),
            ("CP -> Peer", False, 1, False), ("Peer -> CP", False, None, True)
        ):
            with self.subTest(direction=label):
                with self.assertRaisesRegex(iso.IsolationError, "unconsumed.*" + label):
                    trio.run(_endpoint, _middle, _endpoint, (left,), (center,), (right,))
        self.assertEqual(trio.run(_endpoint, _middle, _endpoint), (b"", b"", b""))

    def test_failure_of_any_role_stops_waiting_actors(self):
        for index, role in enumerate(("AP", "CP", "Peer")):
            callbacks = [_waiting, _waiting, _waiting]
            callbacks[index] = _raise_error
            with self.subTest(role=role):
                with self.assertRaisesRegex(iso.IsolationError, role + " callback failed"):
                    trio.run(*callbacks, timeout=6)

    def test_cp_peer_channel_error_is_not_recoverable_on_ap_channel(self):
        with self.assertRaisesRegex(iso.IsolationError, "CP invalid channel"):
            trio.run(_endpoint, _invalid_second, _endpoint)

    def test_clean_exit_without_peer_result_is_not_completion(self):
        with self.assertRaisesRegex(iso.IsolationError, "Peer exited without"):
            trio.run(_endpoint, _middle, _abrupt)

    def test_blocked_chain_and_peer_result_before_real_exit(self):
        observed = {}
        watch = iso._watch

        def capture(workers, ready, go, deadline):
            try:
                watch(workers, ready, go, deadline)
            finally:
                for role, p, output in workers:
                    observed[role] = (output.status.value, p.exitcode)

        start = time.monotonic()
        with mock.patch.object(iso, "_watch", capture):
            with self.assertRaisesRegex(iso.IsolationError, "timeout waiting for AP, CP, Peer"):
                trio.run(_source, _forward, _linger, timeout=_BLOCK_TIME)
        self.assertLess(time.monotonic() - start, _BLOCK_TIME + 4)
        self.assertEqual(observed, {"AP": (0, None), "CP": (0, None),
                                    "Peer": (iso._RETURNED, None)})

    def test_spawn_failure_after_peer_pid_cleans_up_everyone(self):
        ctx = multiprocessing.get_context("spawn")
        original = ctx.Process.start
        pids = []

        def start(p):
            original(p)
            pids.append(p.pid)
            if len(pids) == 3:
                raise OSError("failed to finish starting Peer")

        with mock.patch.object(ctx.Process, "start", start):
            with self.assertRaisesRegex(iso.IsolationError, "Peer startup failed"):
                trio.run(_waiting, _waiting, _waiting)
        self.assertEqual(len(set(pids)), 3)

    def test_truncated_middle_result_discards_both_others(self):
        watch = iso._watch

        def damage(workers, ready, go, deadline):
            watch(workers, ready, go, deadline)
            workers[1][2].frame.storage = b"short"

        with mock.patch.object(iso, "_watch", damage):
            with self.assertRaisesRegex(iso.IsolationError, "CP truncated header"):
                trio.run(_endpoint, _middle, _endpoint)

    def test_bad_calls_reuse_the_existing_exception(self):
        self.assertIs(trio.IsolationError, iso.IsolationError)
        for timeout in (-1, 0, True, float("inf"), float("nan"), "1"):
            with self.subTest(timeout=timeout):
                with self.assertRaises(iso.IsolationError):
                    trio.run(_endpoint, _middle, _endpoint, timeout=timeout)
        with self.assertRaisesRegex(iso.IsolationError, "Peer callback"):
            trio.run(_endpoint, _middle, None)


if __name__ == "__main__":
    unittest.main()

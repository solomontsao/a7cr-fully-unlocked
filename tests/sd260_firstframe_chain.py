"""One controlled R2 application session with AP, CP and an independent peer.

The CP's C driver transfers the table read from its own queue. The peer has
only its own code, a fault number and a channel. All three exits and the
separate receiver history are necessary for a confirmed test result.
"""
from __future__ import annotations

import ctypes as ct
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

from tests import sd260_firstframe_relay as relay
from tests import sd260_firstframe_bus as bus
from tests import sd260_firstframe_schedule as oracle
from tools.native_recipe import firstframe_trio as trio

DOC = bus.DOC.with_name("chain.json")
CASES = dict(bus.TRIALS, clear=(0, 0))
HEAD = struct.Struct("<5I")
RESULT = struct.Struct("<2I")
need = bus.need


def build(folder):
    cc = shutil.which("clang" if os.name == "nt" else "cc")
    need(cc and sys.byteorder == "little", "a little-endian C11 host is required")
    path = Path(folder).resolve()
    src = relay.SRC
    options = [cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(src)]
    if os.name != "nt":
        options.append("-fPIC")
    obj = path / ("chainpost.obj" if os.name == "nt" else "chainpost.o")
    lib = path / ("chain.dll" if os.name == "nt" else "chain.so")
    subprocess.run([*options, "-DHANDOFF_AP=1", "-c", str(src / "firstframe_post.c"),
                    "-o", str(obj)], cwd=path, check=True, timeout=90)
    units = ("firstframe_batch", "firstframe_defer", "firstframe_post", "colour_handoff",
             "continuity_isp", "firstframe_colour", "firstframe_budget", "firstframe_output")
    subprocess.run([*options, "-dynamiclib" if sys.platform == "darwin" else "-shared",
                    str(obj), *(str(src / (s + ".c")) for s in units),
                    str(relay.HERE / "sd260_firstframe_chain.c"), "-o", str(lib)],
                   cwd=path, check=True, timeout=120)
    return ("desktop", str(lib)), bus.build(path)[1]


class Refused(Exception):
    """An actual C return of -1. Never treat a program error as a refusal."""


class Link:
    def __init__(self, ch):
        self.ch = ch
        self.ops = bytearray()
        self.errors = []

    def exchange(self, op, data, capacity):
        need(not self.errors and op in bus.EXTENT and op != 0 and
             bus.EXTENT[op] == (len(data), capacity), "transfer arguments")
        value = bus._exchange(self.ch, op, data)
        self.ops.append(op | 128 if value is None else op)
        return value

    def finish(self):
        need(not self.errors, "transport raised")
        need(bus._exchange(self.ch, 0, b"") == b"", "transport close")
        self.ops.append(0)
        return bus.HEADER.pack(os.getpid(), *self.ch.traffic(), len(self.ops)) + self.ops


class Desktop:
    def __init__(self, library, link):
        self.lib = lib = ct.CDLL(library)
        u = ct.c_uint
        self.call = lib.chain if link else lib.relay
        self.call.restype = ct.c_int
        self.call.argtypes = [u, ct.c_char_p, u, ct.c_void_p, u]
        if link:
            @bus.CALLBACK
            def transfer(op, src, size, dst, capacity):
                try:
                    need(bool(src) == bool(size) and bool(dst) == bool(capacity), "storage")
                    need(bus.EXTENT.get(op) == (size, capacity), "callback sizes")
                    result = link.exchange(op, ct.string_at(src, size) if size else b"", capacity)
                    if result is None:
                        return -1
                    if result:
                        ct.memmove(dst, result, len(result))
                    return len(result)
                except BaseException as exc:
                    link.errors.append(exc)
                    return -1
            self.keep = transfer
            lib.attach.restype = ct.c_int
            lib.attach.argtypes = [bus.CALLBACK]
            need(lib.attach(transfer) == 0, "transport attach")

    def __call__(self, op, data=b"", length=0):
        need(type(data) is bytes and len(data) <= (194156 if op == 3 else relay.LIMIT), "input")
        out = ct.create_string_buffer(relay.LIMIT)
        n = self.call(op, data, len(data), out, relay.LIMIT)
        if n == -1:
            need(not any(out.raw), "unexpected result after refusal")
            raise Refused(op)
        need(0 <= n == length <= relay.LIMIT, "incorrect result size")
        return out.raw[:n]


def client(config, link=None):
    if config[0] == "desktop":
        return Desktop(config[1], link)
    from tests.sd260_firstframe_chain_arm import cpu
    return cpu(config, link)


def _ap(ch, config, raw, key, offer, selection, slot):
    port = client(config)
    relay._verify_binding(raw, offer[8:-4], key, slot)
    mode, authored = relay.planes.project(raw, slot)
    ready = ch.recv_bytes()
    need(len(ready) == 40 and selection == relay._words(0x402f0005) + key[-8:], "setup")
    sent = port(1, key + offer + ready, 2688)
    need(sent == offer, "AP proposal changed")
    ch.send_bytes(sent)
    ch.send_bytes(selection)
    receipt = ch.recv_bytes()
    need(len(receipt) in (0, 40), "terminal extent")
    if receipt:
        port(2, receipt)
    # A zero-length desktop cancellation carries no software or hardware credit.
    return HEAD.pack(os.getpid(), *ch.traffic(), mode) + receipt + authored


def _cp(ch, peer, config, raw, key, manifest, slot, enabled):
    link = Link(peer)
    port = client(config, link)
    relay._verify_binding(raw, manifest, key, slot)
    mode, reference = relay.planes.independent(raw, slot)
    ready = port(3, key + manifest + relay._words(mode) + raw, 40)
    ch.send_bytes(ready)
    port(4, ch.recv_bytes())
    selection = ch.recv_bytes()
    need(selection == relay._words(0x402f0005) + key[-8:], "selection")
    port(5, selection)
    kind, authored = relay.planes.project(raw, slot)
    need(mode == kind, "decode")
    for index in (3, 1, 2, 0):
        start = sum(relay.SHAPES[:index])
        port(6 + index, authored[start:start + relay.SHAPES[index]])
    port(10, reference)
    port(20, relay._words(enabled))
    main = port(11, b"", 9524)
    aux = port(12, b"", 9524)
    need(main == aux == (reference if mode == 1 else bytes(9524)), "CP readback")
    status = port(21, b"", 8)
    count, done = RESULT.unpack(status)
    summary = link.finish()
    if done in (2, 3):
        receipt = port(13, b"", 40)
    else:
        need(done == 0 and count < 17, "invalid final state")
        try:
            port(13, b"", 40)
        except Refused as exc:
            need(exc.args == (13,), "wrong refusal")
        else:
            raise ValueError("software receipt after a failed delivery")
        receipt = b""
    ch.send_bytes(receipt)
    return HEAD.pack(os.getpid(), *ch.traffic(), mode) + status + receipt + main + aux + summary


def unpack_channel(data):
    pid, tx, rx, size, n = bus.HEADER.unpack_from(data)
    end = bus.HEADER.size + n
    need(pid > 0 and 1 <= n <= 256 and end <= len(data), "link header")
    return pid, tx, rx, size, data[bus.HEADER.size:end], data[end:]


def peer_observation(data, other, table, count, case):
    pid, tx, rx, total, records, remainder = unpack_channel(data)
    p, back, forth, size, second, audit = unpack_channel(other)
    need(not remainder and (tx, rx, total, records) == (forth, back, size, second),
         "independent traffic")
    need(records[-1] == 0 and records.count(0) == 1, "closing frame")
    need(tx == sum(1 + bus.EXTENT[o & 127][0] for o in records) and
         rx == sum(1 + (0 if o & 128 else bus.EXTENT[o][1]) for o in records) and
         total == tx + rx + len(records) * 32, "byte accounting")
    ordinary, monitored, uploads, resets, losses, pending = bus.AUDIT.unpack_from(audit)
    oracle.verify(case, records, (ordinary, monitored, uploads, resets, losses, pending), count)
    need(total == oracle.accounting(records), "link observation differs from independent accounting")
    used = ordinary + monitored
    need(0 <= count <= used <= 17 and used - count <= 1 and uploads == records.count(5)
         and ordinary == sum(records.count(i) for i in range(11, 15)), "operation counters")
    need(audit[bus.AUDIT.size:] == table * used, "actual receiver contents")
    return pid, p, dict(receiver_actions=used, pending=pending, unconfirmed=used-count,
                        resets=resets, losses=losses, monitored_uploads=uploads,
                        lut_body_bytes=1620*(ordinary+uploads), transactions=len(records),
                        peer_link_bytes=total, operations_hex=records.hex())


def trial(libs, case, slot, timeout=40):
    config, peer_lib = libs
    provider, fault = CASES[case]
    action = "neutralize" if case == "clear" else "activate"
    raw = relay.inputs(action)
    key, offer, manifest, selection = relay.envelopes(raw, action, slot)
    ticket = next(relay._tickets)
    need(ticket < 0xffffffff, "new supervisor required")
    key = key[:12] + relay._words(ticket) + key[16:]
    a, b, c = trio.run(_ap, _cp, bus._peer,
                       (config, raw, key, offer, selection, slot),
                       (config, raw, key, manifest, slot, provider),
                       (peer_lib, fault), timeout=timeout)
    apid, sent, received, framed, kind = HEAD.unpack_from(a)
    cpid, back, forth, size, decoded = HEAD.unpack_from(b)
    count, done = RESULT.unpack_from(b, HEAD.size)
    custom = action == "activate"
    need(done in (0, 2 if custom else 3) and kind == decoded == (1 if custom else 2), "result")
    note = key + relay._words(0x32474d49, 0) + offer[-4:] + relay._words(1) if done else b""
    need((sent, received, framed) == (forth, back, size) ==
         (2700, 40 + len(note), 2804 + len(note)), "application framing")
    reference = relay.planes.independent(raw, slot)[1]
    expected = reference if custom else bytes(9524)
    need(a[HEAD.size:] == note + reference, "AP result")
    start = HEAD.size + RESULT.size
    end = start + len(note) + 2 * len(expected)
    need(b[start:end] == note + expected * 2, "CP result or owner copies")
    client_id, peer_id, info = peer_observation(b[end:], c, expected[-1620:], count, case)
    need(cpid == client_id and len({apid, cpid, peer_id, os.getpid()}) == 4, "process separation")
    need(bool(done) == (not info["pending"] and not info["unconfirmed"] and
                        count == (17 if custom else 0)), "unjustified software receipt")
    return dict(case=case, slot=slot, application_bytes=framed, software_note=bool(note),
                readback_sha256=sha256(expected * 2).hexdigest(), confirmed=count,
                channel_bytes=framed + info["peer_link_bytes"], **info)


def measure(libs):
    rows = [trial(libs, case, slot) for case in CASES for slot in range(1, 7)]
    return dict(schema="a7cr-r2-three-process-1", camera_io=False, platform_ipc=False,
                device_recovery=False, hardware_completion=False, installable=False, rows=rows)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="r2-trio-") as folder:
        print(json.dumps(measure(build(folder)), indent=2, sort_keys=True))

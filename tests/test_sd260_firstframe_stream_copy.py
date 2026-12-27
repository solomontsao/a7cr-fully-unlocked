"""Local arbitration of two existing scheduled tasks at a 48-byte snapshot.

The scheduler, analog sample, media and service responses remain fixtures.
No queue element, timer arm, CPU success result or busy flag is synthesized.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
import struct
from threading import Barrier
from unittest.mock import patch

import pytest
from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_MEM_READ, UC_PROT_READ, UC_MEM_WRITE

import sd260_continuity_start as start
import sd260_continuity_joint as joint
from sd260_firstframe_stream import SingleDrive, sample, build
from sd260_firstframe_stream_owner import READ, WRITE, owner, library
from sd260_guard_support import KEY
from sd260_handoff import SUCCESS
from sd260_session import sha
from test_sd_native_transaction import CP, durable
from tools.native_recipe.continuity_video_queue34 import QUEUE, TASK, OBJECT, BODY, DATA
from test_native_cp_irq_schedule import TIMER
from test_sd260_continuity_video_drive import FLAG


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    return library(tmp_path_factory.mktemp("copy-owner"))


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    if not all(os.environ.get(k) for k in ("A7CR_NATIVE_CP_SOURCE", "A7CR_NATIVE_N15_SOURCE",
                                            "A7CR_ROUTE1_PARAMETER_ARCHIVE")):
        pytest.skip("Local CP, user interface and parameter fixtures required")
    with patch.object(joint, "build", build):
        session, built = joint.components(tmp_path_factory.mktemp("copy-app"))
    pair = start.inputs.__wrapped__()
    fs = start.baseline.__wrapped__(session, pair, lambda *_: None)
    return session, built, pair, fs


def test_concurrent_admission(lib, record_property):
    with owner(lib, 0) as (take, _):
        assert not take(READ)
    with owner(lib, 2, 0xfffffff8) as (take, end):
        last = take(WRITE)
        assert last == 0x2fffffffe and end(last) == 1
        assert not take(WRITE) and not take(READ)
    rounds = 256
    with owner(lib, 3) as (take, end):
        assert not take(0) and not take(3) and not take(4)
        barrier = Barrier(2, timeout=10)
        def attempt(role):
            barrier.wait()
            return take(role)
        with ThreadPoolExecutor(max_workers=2) as pool:
            for index in range(1, rounds+1):
                left, right = pool.submit(attempt, READ), pool.submit(attempt, WRITE)
                reader, writer = left.result(timeout=15), right.result(timeout=15)
                assert bool(reader) != bool(writer)
                ticket = reader or writer
                assert ticket == (3 << 32 | index << 2 | (READ if reader else WRITE))
                for stale in (ticket ^ 3, ticket ^ (1 << 32), ticket-4, ticket+4, 0):
                    assert end(stale) == 0 and not take(READ) and not take(WRITE)
                assert end(ticket) == 1 and end(ticket) == 0
        token = take(READ)
        assert token and end(token, 0) == -1
        assert not take(WRITE) and not take(READ) and not end(token)
    record_property("firstframe_stream_owners", json.dumps(dict(
        case="concurrent", rounds=rounds, admissions=rounds, stale_denied=rounds*5,
        no_wrap=True, poison_terminal=True, host_threads=2,
        hardware_receipt=False, camera_io=False, installable=False), sort_keys=True))


@pytest.mark.parametrize("order", ["overlap-control", "read-first", "write-first"])
def test_queue_snapshots(source, lib, order, record_property):
    session, built, pair, fs = source
    baseline = deepcopy(fs)
    baseline[CP].data = session.expected(pair[1])
    expected = durable(baseline) | {CP: session.expected(pair[0])}
    app = SingleDrive(built, baseline, pair[0], expected, media=sample(KEY))
    assert app.boot(0)["changed_targets"] == 1
    assert app.publish_result()[0] == SUCCESS and app.frozen.files == expected
    tick = joint.receivers.tick
    log, denied, copies, state = [], [], [], {}

    class Done(Exception):
        """End just after the consumer returns, before an unrelated comparator."""

    class Reader(joint.receivers.Consumers):
        def init_rings(self):
            super().init_rings()
            def track(u, kind, addr, width, value, _):
                if "old" not in state:
                    return
                if kind == UC_MEM_WRITE:
                    assert self.task == 147
                    log.append(("write", addr-DATA, width))
                elif self.task == TASK and u.reg_read(self.a.UC_ARM_REG_PC) in (0x3BC66C, 0x3BC678):
                    assert width == 4
                    log.append(("read", addr-DATA, width))
            self.u.hook_add(UC_HOOK_MEM_WRITE | UC_HOOK_MEM_READ, track, begin=DATA, end=DATA+47)
            self.u.ctl_flush_tb()

        def _code(self, u, pc, size, unused):
            if getattr(self, "task", None) == TASK and pc == 0x3BC67E:
                copies.append(bytes(u.mem_read(u.reg_read(self.a.UC_ARM_REG_SP)+24, 48)))
            return super()._code(u, pc, size, unused)

    def observe(m, value):
        if value != 0x1359:
            return tick(m, value)
        ring = m.ring(QUEUE)
        assert m.queue99 == OBJECT and ring[-1] == 1
        record = struct.pack("<7I", *BODY)
        assert m._read_slot(QUEUE, ring[2]) == record and m.u.mem_read(FLAG, 1) == b"\1"
        state["old"] = bytes(m.u.mem_read(DATA, 48))
        # Same desktop sample used in the continuity timer regression.
        adc = 0xF1040000
        m.u.mem_map(adc, 8192)
        for channel in (0, 1):
            for offset in range(0x14, 0x44, 4):
                m.u.mem_write(adc+channel*4096+offset, struct.pack("<H", 426))
        m.u.mem_protect(adc, 8192, UC_PROT_READ)
        m.u.ctl_flush_tb()
        m.activate(TASK, OBJECT)
        m.arm(TASK, OBJECT)
        parent = joint.video.PARENT
        assert m.read32(parent+24) == 60 and not m.ring(60)[-1]
        for index in range(1, 5):
            timer = struct.unpack("<8I", m.u.mem_read(TIMER, 32))
            assert timer[5:] == (0x4DC615, 1, index)
            before = len(m.sent)
            assert m.call(0x7A78EE, TIMER, count=1000000) == 1
            jobs = m.sent[before:]
            assert len(jobs) == m.ring(60)[-1] == (0 if index % 2 else 3)
            for i, (h, data) in enumerate(jobs):
                assert h == 60 and struct.unpack("<7I", data)[2] == (0x4DA0D9,0x4DB379,0x4DB7CD)[i]
                if (index, i) != (4, 0):
                    m.run_task(parent)
                    continue
                # Producer is poised before the first store. Let the test
                # scheduler request the second operation before retiring
                # the first. Only the C gate decides if it may start.
                finish_write = m.run_task(parent, stop=0x3BC48C)
                assert not log and m.ring(QUEUE) == ring
                if order == "write-first":
                    token = take(WRITE)
                    assert token and not take(READ)
                    denied.append("read")
                    finish_write()
                    assert end(token) == 1
                elif order == "read-first":
                    token = take(READ)
                    assert token
                    finish_read = m.run_task(OBJECT, stop=0x3BC678)
                    assert len(log) == 6 and not take(WRITE)
                    denied.append("write")
                    finish_read()
                    assert m.u.mem_read(FLAG, 1) == b"\0" and not m.ring(QUEUE)[-1]
                    assert end(token) == 1
                    token = take(WRITE)
                    assert token
                    finish_write()
                    assert end(token) == 1
                else:
                    finish_read = m.run_task(OBJECT, stop=0x3BC678)
                    assert len(log) == 6
                    finish_write()
                    finish_read()
            assert not m.ring(60)[-1]
        state["new"] = bytes(m.u.mem_read(DATA, 48))
        if order != "overlap-control":
            assert m.ring(QUEUE)[-1] == 1
            token = take(READ)
            assert token
            m.run_task(OBJECT)
            assert end(token) == 1
        assert not m.ring(QUEUE)[-1] and m.u.mem_read(FLAG, 1) == b"\0"
        sent = [r for h, r in m.sent if h == QUEUE]
        consumed = [r for h, r in m.taken if h == QUEUE]
        assert sent == consumed == [record]*len(copies)
        raise Done

    with owner(lib, 3) as (take, end), patch.object(joint.receivers, "Consumers", Reader), \
            patch.object(joint.receivers, "tick", observe), pytest.raises(Done):
        joint.schedule(session, app, route=1, slot=4, parameter=21, final_ack="delivered")
    old, new = state["old"], state["new"]
    changed = [i for i, (a,b) in enumerate(zip(old,new)) if a != b]
    assert changed == [0, 8, 36]
    reads = [("read", pos, 4) for pos in range(0,48,4)]
    writes = [item for item in log if item[0] == "write"]
    assert len(writes) == 15 and len({i for _,p,n in writes for i in range(p,p+n)}) == 45
    mixed = old[:24] + new[24:]
    assert mixed not in (old,new)
    expected_log, expected_copies = {
        "read-first": (reads+writes+reads, [old,new]),
        "write-first": (writes+reads, [new]),
        "overlap-control": (reads[:6]+writes+reads[6:], [mixed]),
    }[order]
    assert log == expected_log and copies == expected_copies
    labels = {old:"old", new:"new", mixed:"mixed"}
    record_property("firstframe_stream_copy", json.dumps(dict(
        case=order, ap_sha256=app.code["sha256"], cp_sha256=sha(app.files[CP].data),
        route=1, slot=5, parameter=21, format=8, revision=2,
        queue=QUEUE, consumer=TASK, producer=147, copies=[labels[x] for x in copies],
        message_size=28, snapshot_size=48, changed=changed, returned=len(copies),
        stores=len(writes), loads=len(log)-len(writes), denied=denied,
        sequence="".join(k[0] for k, _, _ in log), flag_after=0, pending=0,
        host_arbitration=order!="overlap-control", physical_overlap=False,
        hardware_receipt=False, camera_io=False, installable=False,
        post_executed=False, host_schedule=True), sort_keys=True))

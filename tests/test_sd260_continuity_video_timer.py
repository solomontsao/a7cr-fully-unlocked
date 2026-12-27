"""Delay CAM_AF_DRIVE while the registered one-shot timer naturally dispatches.

The host selects the timer expiry instant after the first real request and
before the following comparator. Neither timer arming nor callbacks are
manufactured. No CP queue values, worker status or success results are set.
"""
import json
import os
import struct
from unittest.mock import patch

import pytest
from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_MEM_READ, UC_PROT_READ, UC_MEM_WRITE

import sd260_continuity_start as start
import sd260_continuity_joint as joint
from sd260_session import sha
from tools.native_recipe.continuity_video_queue34 import QUEUE, TASK, OBJECT, BODY, DATA
from test_native_cp_irq_schedule import TIMER
from test_sd260_continuity_video_drive import FLAG


@pytest.fixture(scope='module')
def timer_inputs(tmp_path_factory):
    session, built = joint.components(tmp_path_factory.mktemp('timer'))
    pair = start.inputs.__wrapped__()
    fs = start.baseline.__wrapped__(session, pair, lambda *_: None)
    return session, built, pair, fs


@pytest.mark.parametrize('split', [True, False], ids=['split', 'pending'])
@pytest.mark.skipif(not all(os.environ.get(k) for k in (
    'A7CR_NATIVE_CP_SOURCE', 'A7CR_NATIVE_N15_SOURCE', 'A7CR_ROUTE1_PARAMETER_ARCHIVE')),
    reason='native CP and ordinary parameter fixtures required')
def test_registered_timer_before_pickup(timer_inputs, split, record_property):
    writes, callback, shots, snapshots, states, samples = [], [], [], {}, [], []
    sequence, masks, task_layout = [], [], []
    tick = joint.receivers.tick

    class HoldBoundary(Exception):
        """End this isolated probe before the next comparator, without reporting a frame."""

    class Recorder(joint.receivers.Consumers):
        def init_rings(self):
            super().init_rings()

            def track(u, kind, address, size, value, _):
                if kind == UC_MEM_WRITE and 'before' in snapshots:
                    writes.append((u.reg_read(self.a.UC_ARM_REG_PC), self.task, address, size))
                    sequence.append(('write', address-DATA))
                if kind != UC_MEM_WRITE and self.task == TASK:
                    pc = u.reg_read(self.a.UC_ARM_REG_PC)
                    if pc in (0x3BC66C, 0x3BC678):
                        assert size == 4
                        sequence.append(('read', address-DATA))
            self.u.hook_add(UC_HOOK_MEM_WRITE | UC_HOOK_MEM_READ, track, begin=DATA, end=DATA+47)
            self.u.ctl_flush_tb()

        def _code(self, u, pc, size, unused):
            if pc in (0x3BC48C, 0x3BC4C2, 0x3BC66C, 0x3BC678):
                masks.append((pc, self.task, u.reg_read(self.a.UC_ARM_REG_CPSR) & 0xC0,
                              self.state()['lock'], self.read32(0x1B845E0)))
            if pc in (0x4DC614, 0x4DA0D8, 0x3BC48C, 0x3BC4C2, 0x3BC506, 0x3BC66C, 0x3BC6C6):
                callback.append((pc, getattr(self, 'task', None), u.mem_read(FLAG, 1)[0]))
            if getattr(self, 'task', None) == TASK and pc == 0x3BC67E:
                snapshots['private'] = bytes(u.mem_read(u.reg_read(self.a.UC_ARM_REG_SP)+24, 48))
            return super()._code(u, pc, size, unused)

    def observe(m, value):
        if value != 0x1359:
            return tick(m, value)
        assert m.queue99 == OBJECT and len(m.sent) == 15
        ring = m.ring(QUEUE)
        assert ring[-1] == 1
        record = m._read_slot(QUEUE, ring[2])
        assert record == struct.pack('<7I', *BODY)
        assert m.u.mem_read(FLAG, 1) == b'\x01'
        snapshots['before'] = bytes(m.u.mem_read(DATA, 48))
        # Same declared 16-bit analogue sample as the cold-boot fixture.
        # No status bit, interrupt, timer arm or callback result is set.
        adc = 0xF1040000
        m.u.mem_map(adc, 8192)
        for channel in (0, 1):
            for offset in range(0x14, 0x44, 4):
                m.u.mem_write(adc + channel*4096 + offset, struct.pack('<H', 426))
        m.u.mem_protect(adc, 8192, UC_PROT_READ)

        def sample(u, kind, address, width, value, _):
            channel, offset = divmod(address-adc, 4096)
            assert width == 2 and offset in range(0x14, 0x44, 4)
            assert u.reg_read(m.a.UC_ARM_REG_PC) == 0xBF51C4
            samples.append((m.task, channel, offset))
        m.u.hook_add(UC_HOOK_MEM_READ, sample, begin=adc, end=adc+8191)
        m.u.ctl_flush_tb()
        parent = m.read32(joint.video.PARENT+24)
        assert parent == 60 and not m.ring(parent)[-1]
        m.activate(TASK, OBJECT)
        m.arm(TASK, OBJECT)
        for tid, core in ((147, 3), (TASK, 4)):
            assert m.read32(m.control[tid]+20) == m.blocks[core-1]
            descriptor = m.read32(m.control[tid]+8)
            task_layout.append((tid, descriptor, m.read32(descriptor+12),
                                m.read32(descriptor+32), m.read32(descriptor+36)))
        assert task_layout == [(147, 0xEB25D0, 11, 3, 4), (99, 0xEB1E50, 51, 4, 8)]
        resume_reader = None
        for index in range(1, 5):
            timer = struct.unpack('<8I', m.u.mem_read(TIMER, 32))
            state = [m.read32(at) for at in (0x110F4DC,0x1A6959C,0x1A695A0,0x172EC00+0x3D5C)]
            states.append(state)
            assert timer[5:] == (0x4DC615, 1, index)
            sent = len(m.sent)
            assert m.call(0x7A78EE, TIMER, count=1000000) == 1
            jobs = [(h, list(struct.unpack('<7I', item))) for h, item in m.sent[sent:]]
            shots.append(dict(timer=list(timer), jobs=jobs))
            assert m.ring(parent)[-1] == len(jobs) == (3 if index % 2 == 0 else 0)
            for i, (h, words) in enumerate(jobs):
                assert h == parent and words[2] == (0x4DA0D9,0x4DB379,0x4DB7CD)[i]
                if split and index == 4 and i == 0:
                    # Both jobs are in their respective native task bodies.
                    # Preserve every register at these two stop points.
                    resume_writer = m.run_task(joint.video.PARENT, stop=0x3BC48C)
                    assert not writes and m.ring(QUEUE) == ring
                    resume_reader = m.run_task(OBJECT, stop=0x3BC678)
                    assert m.taken[-1] == (QUEUE, record)
                    assert not m.ring(QUEUE)[-1]
                    sp = m.u.reg_read(m.a.UC_ARM_REG_SP)
                    assert bytes(m.u.mem_read(sp+24, 24)) == snapshots['before'][:24]
                    resume_writer()
                else:
                    m.run_task(joint.video.PARENT)
            assert not m.ring(parent)[-1]
            if not resume_reader:
                assert m.ring(QUEUE) == ring and m._read_slot(QUEUE, ring[2]) == record
            assert m.u.mem_read(FLAG, 1) == b'\x01'
        snapshots['after'] = bytes(m.u.mem_read(DATA, 48))
        if split:
            resume_reader()
        else:
            m.run_task(OBJECT)
        assert m.u.mem_read(FLAG, 1) == b'\0' and not m.ring(QUEUE)[-1]
        assert [v for v in m.sent if v[0] == QUEUE] == [(QUEUE, record)]
        assert [v for v in m.taken if v[0] == QUEUE] == [(QUEUE, record)]
        raise HoldBoundary

    session, built, pair, fs = timer_inputs
    app, header = start.make_case(session, fs, pair, built, 'activate', sdk=True)
    with patch.object(joint.receivers, 'Consumers', Recorder), patch.object(joint.receivers, 'tick', observe):
        with pytest.raises(HoldBoundary):
            joint.schedule(session, app, route=1, slot=4, parameter=21, final_ack='delivered')
    delta = [i for i, (x, y) in enumerate(zip(snapshots['before'], snapshots['after'])) if x != y]
    assert delta == [0, 8, 36]
    assert samples == [(147,0,20)]*2
    assert len(writes) == 15 and all(row[1] == 147 for row in writes)
    assert len({byte for _,_,p,n in writes for byte in range(p,p+n)}) == 45
    reads = [('read', i) for i in range(0,48,4)]
    stores = [('write', row[2]-DATA) for row in writes]
    expected = reads[:6]+stores+reads[6:] if split else stores+reads
    assert sequence == expected
    assert len(masks) == 6 and all(tuple(m[2:]) == (0, 0, 0) for m in masks)
    private = snapshots['private']
    if split:
        assert private == snapshots['before'][:24]+snapshots['after'][24:]
        assert private not in (snapshots['before'], snapshots['after'])
    else:
        assert private == snapshots['after']
    record_property('continuity_timer', json.dumps(dict(
        format=8, revision=2, route=1, slot=5, parameter=21, cp_sha256=header['cp_sha256'],
        source_sha256=header['input_sha256'], task=TASK, queue=QUEUE, record=BODY,
        snapshot_sha256={k:sha(v) for k,v in snapshots.items()},
        snapshot_words={k:struct.unpack('<12I',v) for k,v in snapshots.items()},
        task_layout=task_layout,
        timing=callback, timer=shots, timer_state=states, later_writes=writes, delta=delta,
        adc_sample=426, adc_reads=samples, adc_hardware=False, interrupted_copy=split,
        mixed_snapshot=split, sequence=sequence, masks=masks, physical_overlap_proven=False,
        callback_returned=True, queue_empty=True, flag_after=0, post_executed=False,
        host_schedule=True, hardware_latch=False, lens_response=False, camera_io=False,
        installable=False, synthetic_capability=True,
    ), sort_keys=True))

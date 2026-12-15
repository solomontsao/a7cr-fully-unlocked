"""In-flight frames, repeated collector withdrawal and a fresh native source.

Only offline input is accepted. The successful parent fixture models rejection
of the six unrelated queue transports and supplies the native SetFlag input.
The overlapping collector uses its real registration ABI. Frame tokens are
held across specific instruction boundaries without fabricating stage results.
"""
import os
from pathlib import Path
import struct
from types import SimpleNamespace

import pytest

from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_frames_probe import (
    DST, MODE, OWNER, JointFrames, compact_expansion_oracle,
)
from tools.native_recipe.cp_workers_parent_probe import ParentMachine, run_parent
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler


def test_held_frame_and_two_late_cancellations_require_a_fresh_native_source():
    """Replay two mid-collector cancellations and both recovery-queue windows."""
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to the pinned offline CP')
    from unicorn import UC_HOOK_CODE

    cp = Path(path).read_bytes()
    bundle = build_bundle(cp, frames=True)
    joint = JointFrames(cp, bundle, machine_factory=ParentMachine)
    m, images = joint.machine, SimpleNamespace(**joint.images)
    a, u = m.a, m.u
    publication = images.publication.entries
    commit, pub = 0x111D80, 0x111E80
    m.fixture['slot'] = 5
    for offset in (0x14, 0x18):
        m.write32(0x1A694F8 + offset, 12)

    def parent():
        report = run_parent(m, images, {}, isolate_recipe=True, domain_match=True)
        assert report['complete_parent_returned'] and not report['error']
        jobs = [record for record in m.records[-report['queue_records']:] if record[0] in (1, 2)]
        assert len(jobs) == 2
        return jobs

    def workers(jobs, epoch):
        assert m.state()['epoch'] == epoch and m.state()['native_only'] == int(epoch != 1)
        assert [handle for handle, _ in jobs] == [1, 2]
        for job in jobs:
            assert not m.receive(job)
        expected = (1, 1, 0, 1, 1) if epoch == 1 else (6, 6, 0, 6, 6)
        assert struct.unpack('<5I', u.mem_read(commit + 92, 20)) == expected
        if epoch > 1:
            assert not m.call(publication['np_read_try'])

    def enqueue(tick, handle):
        if handle == 12:
            assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
        before = len(m.records)
        m.call(0x4D6CB4, tick, count=400000)
        assert len(m.records) == before + int(handle != 0)
        if handle:
            assert m.records[-1][0] == handle

    def cancel_after_first_apply(epoch):
        stop = 0x4DD3B2
        hook = u.hook_add(UC_HOOK_CODE, lambda cpu, *args: cpu.emu_stop(), begin=stop, end=stop)
        m.receiver, m.delivered, m.incoming = True, False, [m.records[-1]]
        u.reg_write(a.UC_ARM_REG_R0, 0x1A694F8)
        u.reg_write(a.UC_ARM_REG_SP, 0x300BE000)
        u.reg_write(a.UC_ARM_REG_LR, 0x300EF001)
        u.emu_start(0x510241, 0x300EF000, count=16000000)
        assert u.reg_read(a.UC_ARM_REG_PC) == stop
        u.hook_del(hook)
        saved = u.context_save()
        assert m.read32(commit + 16) == 2 and m.read32(commit + 228) == 1
        assert m.read32(pub + 12) == epoch and m.read32(pub + 60) == 1
        # Register a second collector and hold a real frame token while the
        # original callback finishes. Neither is a simulated apply receipt.
        assert m.call(publication['np_collector_enter']) == 1
        token = m.call(publication['np_frame_begin'])
        assert token & 0x80000003 == 0x80000003
        assert m.call('nl_cancel', epoch) == 1
        u.context_restore(saved)
        u.emu_start(stop | 1, 0x300EF000, count=16000000)
        assert u.reg_read(a.UC_ARM_REG_PC) == 0x510266
        m.receiver = False
        assert m.read32(commit + 16) == 2 and m.read32(pub + 60) == 1
        assert m.read32(pub + 12) == epoch and not m.call(publication['np_read_try'])
        assert m.call(publication['np_collector_end']) == 1
        assert m.read32(commit + 16) == 1 and m.read32(commit + 20) == 41
        assert m.read32(commit + 228) == 1 and m.read32(pub + 76) == epoch
        assert m.read32(pub + 64) == 1 and not m.read32(pub + 12)
        assert not m.call(publication['np_read_try'])
        assert not m.call(publication['np_write_try'], epoch)
        assert not m.call(publication['np_write_try'], epoch + 1)
        return token

    workers(parent(), 1)
    enqueue(0x1358, 12)
    # An older frame can still hold the previous bank before the writer.
    old = m.call(publication['np_frame_begin'])
    assert old == (0x2003518 | 3)
    assert not m.call(publication['np_write_try'], 1) and m.read32(pub + 24) == 1
    m.call(publication['np_frame_end'], old)
    token = cancel_after_first_apply(1)
    m.kernel.call(0x749C94, joint.first_frame + DST, OWNER, MODE, 0)
    assert not m.call(images.frame_pool.entries['nf_frame_epoch'], joint.first_frame + DST)
    # A frame started inside the writer is still held when the recovery
    # scheduler first sees the failed generation. No restart may be sent.
    enqueue(0x1359, 0)
    assert m.read32(pub + 64) == 1 and m.state()['epoch'] == 1
    m.call(publication['np_frame_end'], token)
    enqueue(0x135A, 10)
    # Starting a second copy after enqueue must also defer execution.
    # The real receiver consumes the action, which a later IRQ retries.
    second = m.call(publication['np_frame_begin'])
    assert second & 0x80000003 == 0x80000003
    before = len(m.records)
    receive_scheduler(m, m.records[-1], 0x1A69478)
    assert len(m.records) == before and m.state()['epoch'] == 1
    assert m.read32(pub + 76) == 1 and not m.call(publication['np_read_try'])
    m.call(publication['np_frame_end'], second)
    assert m.read32(pub + 64) == 0 and not m.state()['recovery_queued_epoch']
    enqueue(0x135B, 10)
    receive_scheduler(m, m.records[-1], 0x1A69478)
    workers(m.records[-2:], 2)
    enqueue(0x135C, 12)
    token = cancel_after_first_apply(2)
    m.call(publication['np_frame_end'], token)
    enqueue(0x135D, 10)
    receive_scheduler(m, m.records[-1], 0x1A69478)
    assert not m.state()['epoch'] and m.state()['source_phase'] == 5
    assert m.state()['recovery_pending'] == 1 and m.read32(pub + 76) == 2
    assert m.call(images.source.entries['ns_collector_return']) == 1
    assert m.state()['source_lease'] == m.read32(pub + 56) == 0
    assert not m.call(publication['np_read_try'])
    # Exhausting the same-source retry does not open video readers.
    # The new parent must still run both workers in native-only mode.
    workers(parent(), 3)
    assert m.state()['source_lease'] == 2 and m.read32(pub + 76) == 2
    enqueue(0x135E, 12)
    receive_scheduler(m, m.records[-1], 0x1A694F8)
    assert m.state()['epoch'] == m.state()['source_lease'] == 0
    assert not m.state()['recovery_pending'] and not m.read32(pub + 64)
    assert not m.read32(pub + 76) and m.read32(pub + 52) == 3
    assert m.read32(commit + 228) == 3 and m.read32(commit + 16) == 3
    assert m.call(publication['np_read_try']) == 1
    assert m.call(publication['np_read_end']) == 1
    m.kernel.call(0x749C94, joint.first_frame + DST, OWNER, MODE, 0)
    expected = compact_expansion_oracle(cp, joint.native)
    joint.frames.append((joint.first_frame, 3, expected, m.read32(joint.first_frame + 0x33F4)))
    joint.verify_retained()

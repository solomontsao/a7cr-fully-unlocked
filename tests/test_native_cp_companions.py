"""Pinned parent-to-frame replay, including the six auxiliary worker queues.

The RTOS transport copies records by value. The initial IRQ enters at
4D71B2 and uses a declared lease. Collector events are explicit schedule
inputs. Queue arrival, pre-publication withdrawal and a paused POST reader use
real callbacks. The RTOS inputs do not model a complete IRQ or parallel CPUs.
"""
import hashlib
import struct
from types import SimpleNamespace

import pytest

from tools.native_recipe.cp_gamma_worker_probe import GAMMA_BANK, GAMMA_BYTES
from tools.native_recipe.cp_joint_frames_probe import (
    DST, MODE, OWNER, JointFrames, compact_expansion_oracle,
)
from tools.native_recipe.cp_workers_parent_probe import (
    ParentMachine, initialize_parent, run_parent,
)
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler


# Native queue object, static initializer, task ID, transport ID, callback, busy index.
AUXILIARY = {
    3: (0x18B6DC8, 0x9944B8, 0x5C, 0x1B, 0x39E689, 1),
    4: (0x186E1C8, 0x8D1650, 0x56, 0x15, 0x8CEE79, 7),
    6: (0x18AD7C8, 0x934FF2, 0x5B, 0x1A, 0x93457D, 6),
    7: (0x1A22488, 0xAEA4D6, 0x72, 0x2E, 0x45B6BD, 5),
    8: (0x1870558, 0x8DE314, 0x59, 0x18, 0x366B85, 9),
    9: (0x1A6B2AC, 0xB3A3DC, 0x69, 0x28, 0x504F81, 4),
}
PARENT, POST, COLLECTOR = 0x1A69478, 0x1A69498, 0x1A694F8
GAMMA, COLOUR = 0x186DAE8, 0x179C69C


class CompanionMachine(ParentMachine):
    # HS_Main executes ARMv8 STL at 42642E. The default emulated core
    # rejects this instruction. Keep the native instruction unchanged.
    armv8_queue_model = True

    def _code(self, u, address, size, unused):
        a = self.a
        if hasattr(self, 'async_callback') and address == self.async_callback:
            identity = u.reg_read(a.UC_ARM_REG_R0)
            lr = u.reg_read(a.UC_ARM_REG_LR)
            if (identity, lr) == (0x811006E9, 0x35336F):
                # Same declared asynchronous transport as Gamma. Only
                # retain the exact allocation made by the native caller.
                pointer = u.reg_read(a.UC_ARM_REG_R1)
                item = self.allocations.get(pointer)
                assert item == dict(identity=identity, length=20, result=0, state='allocated')
                assert not self.reject_async
                item['state'] = 'queued'
                self.async_messages.append(dict(
                    identity=hex(identity), pointer=hex(pointer), bytes=20,
                    sha256=hashlib.sha256(u.mem_read(pointer, 20)).hexdigest(),
                    accepted_into_offline_queue=True, consumer_executed=False,
                ))
                u.reg_write(a.UC_ARM_REG_R0, 0)
                u.reg_write(a.UC_ARM_REG_PC, lr)
                return
        return super()._code(u, address, size, unused)


def _initialize(m):
    a, u = m.a, m.u

    def constructor_slice(start, end):
        # Retain the native memory stores, restoring only the caller's
        # register context across the unexecuted destructor registration.
        saved = u.context_save()
        u.reg_write(a.UC_ARM_REG_SP, 0x300FC000)
        u.emu_start(start | 1, end, count=200000)
        assert u.reg_read(a.UC_ARM_REG_PC) == end
        u.context_restore(saved)

    def verify(queue, task, handle):
        assert [m.read32(queue+i) for i in (8, 16, 20, 24)] == [
            0x510241, queue, task, handle,
        ]

    for queue, ctor, task, handle, _, _ in AUXILIARY.values():
        m.call(ctor)
        verify(queue, task, handle)
    assert m.call(0x805932, 0x1504098) == 0x1504098
    initialize_parent(m, {})
    m.call(0xAC8804)
    assert m.read32(0x1A0AD84) == m.read32(0x1A0AD88) == 0x1A0AD84
    # Construct the PSF source object before the parent asks B2C984
    # for an optional resource. No PSF data was supplied in this fixture.
    assert m.call(0xB2C940, 0x172E238) == 0x172E238
    assert m.read32(0x172E238 + 0x14) == 1
    constructor_slice(0x8CF420, 0x8CF442)
    assert m.read32(0x186DE5C) == 0xD94DE0
    constructor_slice(0xB2EE4C, 0xB2EF6C)
    m.call(0x8C741C)
    # Keep the actual 74CCE6 zero in R5 at the queue initialization
    # slice. Do not reinitialize the active 39D service in the fixture.
    saved = u.context_save()
    u.emu_start(0x74CCE7, 0x74CCE8, count=1)
    assert u.reg_read(a.UC_ARM_REG_R5) == 0
    constructor_slice(0x74CD18, 0x74CD44)
    u.context_restore(saved)
    for queue, task, handle in (
        (PARENT, 0x93, 0x3C), (POST, 0x9C, 0x41), (COLLECTOR, 0x9E, 0x43),
        (GAMMA, 0x55, 0x14), (COLOUR, 0x4B, 0x0E),
    ):
        verify(queue, task, handle)
    # The original trace ring at 603274 uses these pinned ROM constants.
    assert (m.read32(0x11F63EC), m.read32(0x11F63F0)) == (0x3400000, 0x200000)
    u.mem_map(0x3400000, 0x200000)



@pytest.fixture(scope='module')
def linked_companion_images(frame_linked):
    return frame_linked


@pytest.mark.parametrize('scenario', ('complete', 'pause_post', 'revoke_before_finish', 'busy_after_hs'))
def test_all_six_auxiliaries_and_hs_main_return_before_publication(linked_companion_images, scenario):
    from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ

    cp, bundle = linked_companion_images
    joint = JointFrames(cp, bundle, machine_factory=CompanionMachine)
    m, images = joint.machine, SimpleNamespace(**joint.images)
    a, u = m.a, m.u
    m.fixture['slot'] = 5
    _initialize(m)
    start = len(m.records)
    sent = []

    def capture_queue(cpu, address, size, data):
        sent.append(cpu.reg_read(a.UC_ARM_REG_R0))

    u.hook_add(UC_HOOK_CODE, capture_queue, begin=0x51013C, end=0x51013C)
    assert not m.reject
    report = run_parent(m, images, {}, real_queues=True)
    assert report['complete_parent_returned'] and report['error'] is None
    assert not report['rejected_transport_handles']
    assert report['final_marker'] == 254 and report['queue_records'] == 10
    assert m.read32(0x17354A0) == m.read32(0x17354A4) == 0
    assert sent == [PARENT, PARENT, GAMMA, AUXILIARY[3][0], AUXILIARY[4][0],
                    COLOUR, *(AUXILIARY[i][0] for i in (6, 7, 8, 9))]

    def receive(index, queue, target=None):
        handle, raw = record = m.records[start+index]
        assert sent[index] == queue and handle == m.read32(queue+24)
        if target is not None:
            assert struct.unpack_from('<I', raw, 8)[0] == target
        receive_scheduler(m, record, queue)
        assert m.delivered and not m.incoming

    def busy():
        return {i for i in range(13) if m.read32(0x1A695CC+4*i)}

    remaining = {1, 2, 3, 4, 5, 6, 7, 9}
    assert busy() == remaining
    receive(2, GAMMA)
    receive(5, COLOUR)
    remaining -= {2, 3}
    assert busy() == remaining and m.state()['gamma'] == m.state()['colour'] == 4
    assert struct.unpack('<5I', u.mem_read(0x111D80+92, 20)) == (1, 1, 0, 1, 1)
    if scenario == 'busy_after_hs':
        receive(1, PARENT, 0x4DA0D9)
        assert not m.state()['source_aux'] and busy() == remaining
        # Even a stale zero aggregate cannot bypass six active callbacks.
        assert m.call(images.lifecycle.entries['nl_publication_seal'], 1) == 0
        assert m.call(images.commit.entries['nc_collector_mask'], 0) == 12
        assert m.selector() == m.gamma_selector() == m.read32(0x111E80+52) == 0
        assert not m.state()['failed'] and m.state()['source_lease']
        return
    for index, (queue, _, _, _, target, component) in AUXILIARY.items():
        receive(index, queue, target)
        remaining.remove(component)
        assert busy() == remaining and m.state()['source_aux'] == 1
        assert m.selector() == m.gamma_selector() == 0
    assert any(msg['identity'] == '0x811006e9' for msg in m.async_messages)
    assert not busy() and m.call(images.recovery.entries['nq_pump']) == 0
    assert len(m.records) == start+10 and m.state()['source_lease']
    receive(1, PARENT, 0x4DA0D9)
    assert not busy() and m.state()['source_aux'] == 0 and not m.reject
    assert not m.state()['failed'] and m.state()['source_lease']
    m.call(0x4D6CB4, 0x1358, count=400000)
    assert len(m.records) == start+11 and sent[-1] == COLLECTOR
    # Explicit schedule inputs, delivered with the native event primitive.
    assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0

    def pause(queue, stop):
        m.receiver, m.delivered, m.incoming = True, False, [m.records[-1]]
        u.reg_write(a.UC_ARM_REG_R0, queue)
        u.reg_write(a.UC_ARM_REG_SP, 0x300BE000)
        u.reg_write(a.UC_ARM_REG_LR, 0x300EF001)
        u.emu_start(0x510241, stop, count=16000000)
        assert u.reg_read(a.UC_ARM_REG_PC) == stop and m.delivered
        return u.context_save()

    def resume(saved, stop):
        u.context_restore(saved)
        u.emu_start(stop | 1, 0x300EF000, count=16000000)
        assert u.reg_read(a.UC_ARM_REG_PC) == 0x510266 and not m.incoming
        m.receiver = False

    pub = images.publication.entries
    if scenario == 'revoke_before_finish':
        # The native send site has run. Both apply calls have returned,
        # but the event setter has not committed the candidate.
        saved = pause(COLLECTOR, 0x4DD4BC)
        assert m.read32(u.reg_read(a.UC_ARM_REG_R7) + 12) == 1
        assert m.read32(u.reg_read(a.UC_ARM_REG_R7) + 16) == 0x1357
        assert m.read32(0x111D80 + 228) == 3 and sent[-1] == COLLECTOR
        assert m.read32(0x111E80 + 12) == 1 and not m.read32(0x111E80 + 52)
        assert m.call('nl_cancel', 1) == 1
        resume(saved, 0x4DD4BC)
        assert m.read32(0x111E80 + 76) == 1 and not m.read32(0x111E80 + 60)
        assert m.read32(0x111D80 + 20) == 41 and not m.read32(0x111E80 + 52)
        assert m.read32(0x111F20) == m.read32(0x111F24) == 0
        assert len(m.records) == start + 11 and sent[-1] == COLLECTOR
        assert not m.call(pub['np_read_try'])
        m.call(0x4D6CB4, 0x1359, count=400000)
        assert len(m.records) == start + 12 and sent[-1] == PARENT
        receive(11, PARENT)
        assert m.state()['epoch'] == 2 and m.state()['native_only'] == 1
        assert sent[-2:] == [GAMMA, COLOUR]
        receive(12, GAMMA)
        receive(13, COLOUR)
        assert struct.unpack('<5I', u.mem_read(0x111D80 + 92, 20)) == (6, 6, 0, 6, 6)
        assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
        m.call(0x4D6CB4, 0x135A, count=400000)
        assert len(m.records) == start + 15 and sent[-1] == COLLECTOR
        receive(14, COLLECTOR)
        epoch, bank, index, grid = 2, 0, 15, joint.native
    else:
        receive(10, COLLECTOR)
        epoch, bank, index, grid = 1, 1, 11, joint.grids[5]

    assert m.selector() == m.gamma_selector() == bank
    assert m.read32(0x111D80 + 228) == 3
    assert m.read32(0x111E80 + 52) == epoch and not m.read32(0x111E80 + 76)
    assert m.state()['source_lease'] == 1 and not m.state()['epoch']
    assert m.read32(0x111E80 + 60) == m.read32(0x111F24) == 1
    assert not m.call('nl_source_try', 0x1358)
    frame = joint.first_frame
    m.kernel.call(0x749C94, frame + DST, OWNER, MODE, 0)
    assert joint.pool.call('nf_frame_epoch', frame + DST) == epoch
    assert joint.pool.payload(frame) == compact_expansion_oracle(cp, grid)
    assert len(m.records) == start + index + 1 and sent[-1] == POST
    handle, raw = m.records[-1]
    assert handle == 0x41
    assert struct.unpack('<7I', raw) == (
        pub['np_post_callback'] | 1, 0, 0x4DD5F9, 0, 0x1357, 0x1357, 1,
    )
    gamma_reads = []

    def watch_gamma(cpu, access, address, size, value, data):
        gamma_reads.append((cpu.reg_read(a.UC_ARM_REG_PC), address, size))

    u.hook_add(UC_HOOK_MEM_READ, watch_gamma, begin=GAMMA_BANK,
               end=GAMMA_BANK+GAMMA_BYTES*2-1)
    assert m.kernel.call(0x5E9A4C, 0x3A, 0x8080, thumb=False) == 0
    # This is still the fixture's single active RTOS task. The seven
    # targets of the optional affinity request have real ROM descriptors
    # and are initialized by 5E8BC0, without placing them on a run queue.
    # They are dormant in this model, so the real migration service returns
    # -41 and the original 59D27A accepts it. No CPU migration is claimed.
    tids = [m.read32(0xEA51A0+16*i) for i in range(7)]
    assert tids == [107, 168, 94, 166, 169, 85, 75]
    first = m.read32(0x1B2F930)
    for tid in tids:
        task = first+(tid-1)*88
        descriptor = 0xEB0F00+(tid-1)*40
        assert not m.read32(descriptor) and not m.read32(0x1B2F930+(tid-1)*4)
        m.kernel.put(0x1B2F930+(tid-1)*4, task)
        m.kernel.put(task+8, descriptor)
        m.kernel.put(task+0x14, m.kernel.base)
        m.kernel.call(0x5E8BC0, task, thumb=False)
        priority = m.read32(descriptor+12)
        assert u.mem_read(task+12, 3) == bytes((0, priority, priority))
    affinity_returns = []

    def affinity(cpu, address, size, data):
        affinity_returns.append((cpu.reg_read(a.UC_ARM_REG_R6), cpu.reg_read(a.UC_ARM_REG_R0)))

    u.hook_add(UC_HOOK_CODE, affinity, begin=0x59D27A, end=0x59D27A)

    if scenario == 'pause_post':
        # Pause after the request check, immediately before the bank read.
        saved = pause(POST, 0x4DDA14)
        assert m.read32(0x111F28) == 0x80000001 and not gamma_reads
        assert m.state()['source_lease'] == 1 and not m.state()['epoch']
        assert not m.call('nl_source_try', 0x1358)
        assert not m.call('nl_cancel', 1)
        assert not m.call(pub['np_source_end'], 1)
        assert not m.call(pub['np_source_try'], 2)
        assert not m.call(pub['np_write_try'], 2)
        assert not m.call(images.source.entries['ns_post_return'])
        u.mem_write(0x30005000, raw)
        assert not m.call(pub['np_post_run'], 0x30005000, 0x1357, 1)
        m.call(0x4D6CB4, 0x1358, count=400000)
        assert m.read32(0x111F28) == 0x80000001 and m.read32(0x111E80 + 60) == 1
        assert m.state()['source_lease'] == 1 and len(m.records) == start + index + 1
        assert m.read32(OWNER + 0x40) == GAMMA_BANK + GAMMA_BYTES and not gamma_reads
        resume(saved, 0x4DDA14)
    else:
        receive(index, POST, 0x4DD5F9)
    assert len(m.records) == start + index + 1 and not busy()
    expected_gamma = GAMMA_BANK + bank * GAMMA_BYTES
    assert gamma_reads == [(0x4DDA18, expected_gamma + 0x70C, 4)]
    assert m.read32(OWNER + 0x40) == expected_gamma
    assert affinity_returns == [(tid, 0xFFFFFFD7) for tid in reversed(tids)]
    assert m.read32(0x111E80 + 60) == m.read32(0x111F24) == 0
    assert m.selector() == m.gamma_selector() == bank
    assert m.state()['source_lease'] == m.state()['epoch'] == 0
    assert m.call('nl_source_try', 0x1358) == 2
    assert m.call(pub['np_source_try'], 2) == 1
    receive_scheduler(m, (handle, raw), POST)
    assert m.state()['source_lease'] == 2 and m.read32(0x111E80 + 56) == 2
    assert gamma_reads == [(0x4DDA18, expected_gamma + 0x70C, 4)]

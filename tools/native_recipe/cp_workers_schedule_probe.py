"""Pinned native queue construction and wait boundaries, not an RTOS oracle.

The queue constructor 51013C executes and its 28-byte record is transported
without changing its contents. Wait probes stop at the actual 5EA744 entry;
they never turn a blocked native wait into a successful return.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

from .cp_lifecycle import build_lifecycle
from .cp_lifecycle_probe import LifecycleMachine
from .cp_pack import CP_SHA256


def probe_schedule(cp):
    from unicorn import UC_HOOK_CODE
    image = build_lifecycle()
    m = LifecycleMachine(cp, image)
    a, u = m.a, m.u
    queues = {0x1A69478: 10, 0x1A694B8: 11, 0x1A694F8: 12}
    for queue, handle in queues.items():
        m.write32(queue+0x14, handle)
        m.write32(queue+0x18, handle)
    request, packed, stack = 0x1357, (0x1357 << 8) | 3, 0x300FC000

    def run(start, end, registers):
        u.reg_write(a.UC_ARM_REG_SP, stack)
        u.reg_write(a.UC_ARM_REG_LR, 0x300FF001)
        for register, value in registers.items():
            u.reg_write(register, value)
        previous = len(m.records)
        u.emu_start(start | 1, end, count=200000)
        assert u.reg_read(a.UC_ARM_REG_PC) == end
        assert u.reg_read(a.UC_ARM_REG_SP) == stack
        return [dict(handle=handle, words=list(struct.unpack('<7I', raw)))
                for handle, raw in m.records[previous:]]

    dispatch = run(0x4D71B2, 0x4D71FE, {
        a.UC_ARM_REG_R8: 0, a.UC_ARM_REG_R9: request, a.UC_ARM_REG_R11: packed})
    assert [row['handle'] for row in dispatch] == [10, 10]
    assert [row['words'][2] for row in dispatch] == [0x4D76A1, 0x4DA0D9]
    assert [row['words'][5] for row in dispatch] == [request, packed]
    companion = run(0x4D7262, 0x4D72A8, {
        a.UC_ARM_REG_R9: request, a.UC_ARM_REG_R10: 0x870A91})
    assert [row['handle'] for row in companion] == [11, 11]
    assert [row['words'][2] for row in companion] == [0x4DBFA5, 0x4DC2D1]
    m.write32(stack+4, packed)
    timer = run(0x4DC7C8, 0x4DC7F6, {})
    assert len(timer) == 1 and timer[0]['handle'] == 10
    assert timer[0]['words'][2] == 0x4DA0D9
    gamma_collector = run(0xB2DE46, 0xB2DE72, {
        a.UC_ARM_REG_R4: request, a.UC_ARM_REG_R5: 0})
    assert len(gamma_collector) == 1 and gamma_collector[0]['handle'] == 12
    assert gamma_collector[0]['words'][2] == 0x4DDB25

    waits = []
    def wait_entry(cpu, at, size, unused):
        if at != 0x5EA744:
            return
        sp = cpu.reg_read(a.UC_ARM_REG_SP)
        waits.append(dict(event=cpu.reg_read(a.UC_ARM_REG_R0),
            mask=cpu.reg_read(a.UC_ARM_REG_R1), mode=cpu.reg_read(a.UC_ARM_REG_R2),
            output=cpu.reg_read(a.UC_ARM_REG_R3)-stack,
            timeout=m.read32(sp), return_address=cpu.reg_read(a.UC_ARM_REG_LR)&~1))
        cpu.emu_stop()
    hook = u.hook_add(UC_HOOK_CODE, wait_entry, begin=0x5EA744, end=0x5EA744)
    for start, after, label in ((0x4DBFEA, 0x4DBFFA, 'companion_before_4DC2D0'),
                                (0x4DC30A, 0x4DC31A, '4DC2D0_before_set_100'),
                                (0x4DD36C, 0x4DD37E, 'collector_before_apply')):
        u.reg_write(a.UC_ARM_REG_SP, stack)
        u.emu_start(start | 1, after, count=1000)
        assert u.reg_read(a.UC_ARM_REG_PC) == 0x5EA744
        waits[-1]['role'] = label
    u.hook_del(hook)
    assert [(x['event'], x['mask'], x['mode'], x['timeout']) for x in waits] == [
        (0x3A, 0x22, 2, 4), (0x3A, 0x40, 2, 8), (0x3A, 0x100, 2, 4)]
    return dict(schema=1, passed=True, cp_sha256=hashlib.sha256(cp).hexdigest(),
        queue_records=dict(initial_producer=dispatch, companion=companion,
                           timer_reentry=timer, gamma_only_collector=gamma_collector),
        queues={hex(queue):handle for queue,handle in queues.items()}, waits=waits,
        full_initial_dispatch_contains_snapshot_producer=True,
        tested_timer_slice_contains_snapshot_producer=False,
        companion_and_parent_different_queues=True,
        companion_has_prior_wait_dependencies=True,
        native_wait_return_modeled=False, full_parent_or_timer_executed=False,
        forced_regeneration_rearm_proven=False,
        infinite_parent_wait_authorized=False, production_parent_patch_enabled=False,
        source_lifetime_exclusion_proven=False, camera_io=False)


def probe_events(cp):
    """Execute native event init/set/query and the parent's real clear slice."""
    from unicorn import UC_HOOK_CODE
    from .cp_kernel_probe import NativeKernelFixture
    m = LifecycleMachine(cp, build_lifecycle())
    kernel = NativeKernelFixture(m.u)
    kernel.initialize()
    a, u = m.a, m.u
    # Only event-object storage is an authored OS fixture. The original
    # initializer obtains all 90 attribute/initial-value pairs from CP ROM.
    for index in range(90):
        m.write32(0x1B2FDA4+index*4, kernel.base+0x30000+index*16)
    assert kernel.call(0x5E9964, thumb=False) == 0
    kernel.enable_task_context()  # original ready-list insertion and dispatch-enable
    event = m.read32(0x1B2FDA4+57*4)
    attribute_pointer = m.read32(event+8)
    assert attribute_pointer == 0xEAE324 and m.read32(attribute_pointer) == 2
    assert kernel.call(0x5E9A4C, 0x3A, 0x100, thumb=False) == 0
    output = kernel.base+0x40000
    queries = []
    def query(mode, mask):
        m.write32(output, 0xABCDEF00)
        result = kernel.call(0x5EA744, 0x3A, mask, mode, output, 0, thumb=False)
        row = dict(mode=mode, mask=mask, timeout=0, result=result,
                   observed=m.read32(output), retained_flags=m.read32(event+12))
        queries.append(row)
        return result
    assert query(2, 0x100) == query(2, 0x100) == 0
    assert query(2, 0x102) == 0xFFFFFFCE
    assert query(1, 0x102) == 0
    assert all(row['retained_flags'] == 0x100 for row in queries)
    clears = []
    def capture_clear(cpu, at, size, unused):
        clears.append(dict(event=cpu.reg_read(a.UC_ARM_REG_R0),
                           mask=cpu.reg_read(a.UC_ARM_REG_R1)))
    hook = u.hook_add(UC_HOOK_CODE, capture_clear, begin=0x5EA048, end=0x5EA048)
    for field, expected_mask in ((0, 0xFC1F801D), (1, 0xFC1F001D)):
        assert kernel.call(0x5E9A4C, 0x3A, 0x100, thumb=False) == 0
        assert query(2, 0x100) == 0
        for cpu in range(4):
            m.write32(kernel.base+cpu*0x100+0x40, 1)
        m.write32(0x173DD98+0xC, 0x172FA18)
        m.write32(0x172FA18+0x120, field)
        u.reg_write(a.UC_ARM_REG_R5, 0x173DD98)
        u.reg_write(a.UC_ARM_REG_SP, kernel.stack)
        u.emu_start(0x4D718F, 0x4D71B2, count=10000)
        assert u.reg_read(a.UC_ARM_REG_PC) == 0x4D71B2
        assert u.reg_read(a.UC_ARM_REG_R0) == 0
        assert clears[-1] == dict(event=0x3A, mask=expected_mask)
        assert m.read32(event+12) == 0
        for cpu in range(4):
            m.write32(kernel.base+cpu*0x100+0x40, 0)
        assert query(2, 0x100) == 0xFFFFFFCE
    u.hook_del(hook)
    return dict(schema=1, passed=True, cp_sha256=CP_SHA256,
        original_event_initializer='5E9964', event=0x3A, attribute_pointer=hex(attribute_pointer),
        original_attribute=2, queries=queries, parent_clears=clears,
        mode2_is_and=True, mode1_is_or=True, event3a_default_wait_consumes=False,
        zero_timeout_miss_is_minus_50=True,
        original_clear_performs_bitwise_and=True,
        parent_can_clear_100_after_successful_preflight=True,
        modeled_wait_return=False, actual_blocking_wait_executed=False,
        non_task_context_is_explicit_fixture=True,
        collector_preflight_alone_proves_no_wait=False,
        production_parent_patch_enabled=False, camera_io=False)


def probe_source_admission(cp):
    """Real comparator registration/dispatch and initial-parent queue rejection.

    Comparator registers are explicitly authored emulated MMIO. A successful
    admission pauses at the original IRQ body's prologue; the body is never
    replaced with a successful return. The queue/epilogue is a separately
    declared native slice, not a claim that the full parent has executed.
    """
    from unicorn import UC_HOOK_CODE
    from .cp_lifecycle import prototype_patches
    image = build_lifecycle(source_guard=True)
    patches = prototype_patches(cp,image,experimental_source_guard=True)
    m = LifecycleMachine(cp,image,patches=patches)
    u,a = m.u,m.a
    u.mem_map(0xF4830000,0x30000)
    comparator = 0x17A72B8
    # Original comparator-object initialization supplies group/index.
    m.call(0x7A7532,comparator,0,0)
    stack=0x300FC000
    u.reg_write(a.UC_ARM_REG_SP,stack)
    u.reg_write(a.UC_ARM_REG_R4,0)
    u.emu_start(0x4B7481,0x4B74A6,count=20000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x4B74A6
    descriptor=bytes(u.mem_read(comparator,36))
    assert struct.unpack('<9I',descriptor)==(0,0,0x16,1,0x63728D,0,0x4D6CB5,0,0)
    assert m.read32(0xF4830040)==0x16
    assert m.read32(0xF48300B8)==1
    assert m.read32(0xF4830010)&1

    original_entries=[]
    def reached_original(cpu,at,size,unused):
        original_entries.append(dict(tick=cpu.reg_read(a.UC_ARM_REG_R0),pc=hex(at)))
        cpu.emu_stop()
    hook=u.hook_add(UC_HOOK_CODE,reached_original,begin=0x4D6CB8,end=0x4D6CB8)
    def fire(tick,*,allow_original=False):
        # Only the hardware event-status/captured-counter inputs are modeled.
        m.write32(0xF4830004,1)
        m.write32(0xF4830020,tick)
        if not allow_original:
            m.call(0x7A775E,0)
            assert m.read32(0xF4830008)==1  # original IRQ acknowledgement write
            return
        u.reg_write(a.UC_ARM_REG_R0,0)
        u.reg_write(a.UC_ARM_REG_SP,stack)
        u.reg_write(a.UC_ARM_REG_LR,0x300FF001)
        u.emu_start(0x7A775F,0x300FF000,count=20000)
        assert u.reg_read(a.UC_ARM_REG_PC)==0x4D6CB8

    lease=m.call('nl_source_try',100)
    assert lease==1
    fire(101);fire(102)
    assert not original_entries and not m.records
    denied=m.state()
    assert denied['source_lease']==lease and denied['source_pending_tick']==102
    assert denied['source_pending']==1 and denied['source_denied']==2
    assert bytes(u.mem_read(comparator,36))==descriptor

    # Run the actual producer queue construction with a declared saved frame.
    # Rejection executes the real native queue error return, then the patched
    # branch to the original IRQ epilogue, before any A0D8/companion submission.
    m.write32(0x1A69478+0x14,10)
    m.write32(0x1A69478+0x18,10)
    m.reject={10}
    saved=(0x88008800,0x99009900,0xAA00AA00,0xBB00BB00,
           0x44004400,0x55005500,0x66006600,0x77007700,0x300FF001)
    u.mem_write(stack+0x3C,struct.pack('<9I',*saved))
    u.reg_write(a.UC_ARM_REG_SP,stack)
    u.reg_write(a.UC_ARM_REG_R8,0)
    u.reg_write(a.UC_ARM_REG_R9,100)
    u.reg_write(a.UC_ARM_REG_R11,(100<<8)|3)
    u.emu_start(0x4D71B3,0x300FF000,count=200000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x300FF000
    assert u.reg_read(a.UC_ARM_REG_SP)==stack+0x60
    assert [u.reg_read(getattr(a,'UC_ARM_REG_R'+str(n))) for n in (8,9,10,11,4,5,6,7)]==list(saved[:-1])
    assert not m.records and m.state()['source_phase']==5
    sends=[x for x in m.events if x['kind']=='native_send']
    assert len(sends)==1 and sends[0]['handle']==10
    record=struct.unpack('<7I',bytes.fromhex(sends[0]['record']))
    assert record[2]==image.entries['nl_source_parent']|1 and record[5]==lease
    assert m.call('nl_source_rejected_end',lease+1)==0
    assert m.call('nl_source_rejected_end',lease)==1
    assert m.state()['source_lease']==0 and m.state()['recovery_pending']==1
    assert m.call('nl_source_collector_end',0)==0
    fire(103,allow_original=True)
    assert original_entries==[dict(tick=103,pc='0x4d6cb8')]
    assert m.state()['source_lease']==2 and m.state()['source_tick']==103
    assert bytes(u.mem_read(comparator,36))==descriptor
    u.hook_del(hook)
    return dict(schema=1,passed=True,cp_sha256=CP_SHA256,
        lifecycle_bytes=len(image.code),lifecycle_sha256=hashlib.sha256(image.code).hexdigest(),
        registration=dict(original_slice=['4B7480','4B74A6'],object=hex(comparator),
                          descriptor=list(struct.unpack('<9I',descriptor))),
        irq_dispatch=['7A775E','7A7596','63728C','4D6CB4'],
        busy_callbacks=[101,102],denied_state=denied,
        rejected_native_queue_record=list(record),original_admitted_entries=original_entries,
        retained_registration=True,after_rejection_next_real_irq_reaches_original_body=True,
        modeled_comparator_registers=True,blocking_or_success_return_stub=False,
        full_irq_body_executed=False,full_parent_executed=False,
        failed_generation_drain_proven=False,cold_collector_handshake_integrated=False,
        source_lifetime_exclusion_proven=False,production_parent_patch_enabled=False,
        camera_io=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cp', type=Path)
    parser.add_argument('--json', type=Path, required=True)
    parser.add_argument('--events', action='store_true')
    parser.add_argument('--source-admission',action='store_true')
    args = parser.parse_args(argv)
    cp = args.cp.read_bytes()
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP required')
    operation = probe_source_admission if args.source_admission else probe_events if args.events else probe_schedule
    result = operation(cp)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(dict(passed=result['passed'], native_wait_return_modeled=False)))


if __name__ == '__main__':
    main()

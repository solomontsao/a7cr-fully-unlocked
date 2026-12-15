"""Bounded startup replay, including a deliberately out-of-order restart.

No operating-system boot or task scheduling is inferred from this experiment.
An existing accepted publication at SYS_EVENT_START is a negative input, not
a claim that the device starts this task again. Never treat unchanged frame
bytes as proof that the paired native banks survived a second initialization.
"""
import struct

import pytest

from tools.native_recipe.cp_joint_frames_probe import JointFrames, MASTER, OWNER
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_publication import STATE_VA as NP
from tools.native_recipe.cp_publication_mutex import STATE as NX
from tools.native_recipe.cp_workers_probe import COLOUR_BANK, COLOUR_BYTES
from test_native_cp_joint_frames import source  # shared fixture definition, never a success stub

CONFIG = 0x31500000
MARKER, REQUEST = MASTER+0x964, MASTER+0xD68
BINDINGS = (MASTER+0x4E3C, MASTER+0x4E44, OWNER+0x40, OWNER+0x68, OWNER+0x8C,
            OWNER+0x48, OWNER+0x78, OWNER+0xA4)


def startup_inputs(j):
    """Supply just the three BK4 records used in this startup branch."""
    m = j.machine
    k = m.kernel
    count = 0xE8
    data = 0x100+count*6
    raw = bytearray(data+101*6)
    raw[12:15] = b'BK4'
    struct.pack_into('<I', raw, 16, count)
    for bank, n, start in ((0x92, 97, 0), (0xE7, 4, 97)):
        struct.pack_into('<HI', raw, 0x100+bank*6, n, start)
    for i in range(101):
        struct.pack_into('<HI', raw, data+i*6, 0, 0xFFFFFFFF)
    for i, value in ((31, b'\x01'), (96, bytes(4)), (100, bytes(4))):
        struct.pack_into('<HI', raw, data+i*6, 0, len(value)<<24 | len(raw))
        raw += value
    m.u.mem_map(CONFIG, 0x10000)
    m.u.mem_write(CONFIG, bytes(raw))
    assert k.call(0x55E1B4, CONFIG) == k.call(0x55E22C, CONFIG) == 0
    count = k.read32(0xEB453C)
    assert count == 110 and not k.read32(0x1B2AE90)
    for i in range(count):
        k.put(0x1B2AE90+i*4, k.base+0x50000+i*16)
    k.call(0x5E210C, thumb=False)
    assert m.call(0x565F3C, 0x32, 3, 0x1A526A4) == 0
    # Authored upstream SyncTask mode, empty master input, no service
    # task descriptors. Native task-object validation refuses the 8 starts.
    m.u.mem_write(0x1AC4295, b'\x01')
    k.put(CONFIG+0x300C, CONFIG+0x4000)


def replay_master(j, *, held, writer=False):
    from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE
    m = j.machine
    k, a, u = m.kernel, m.a, m.u
    writes, bank_access, getters, events, starts = [], [], [], [], []
    before = tuple(m.read32(at) for at in BINDINGS)
    gamma, colour = 0x203FBF8, COLOUR_BANK+COLOUR_BYTES
    assert before == (gamma, colour, gamma, gamma+0x90C, gamma+0x75C,
                      colour, colour+0x19E4, colour+0x2DC)
    assert m.read32(MARKER) == 249 and m.read32(OWNER+4) == REQUEST
    assert m.read32(REQUEST) == 0x1357
    banks = bytes(u.mem_read(COLOUR_BANK, COLOUR_BYTES*2))

    def memory(cpu, kind, at, size, value, _):
        if at in (*BINDINGS, MARKER, REQUEST) and kind == UC_MEM_WRITE:
            writes.append((at, cpu.reg_read(a.UC_ARM_REG_PC), m.read32(NP+8)))
        if COLOUR_BANK <= at < COLOUR_BANK+COLOUR_BYTES*2 or 0x203F2D8 <= at < 0x2040518:
            bank_access.append(at)

    def observe(cpu, pc, size, _):
        if pc in (0x8C9A5A, 0x74C408):
            getters.append((pc, m.read32(NP+8)))
        if pc == 0x5E9A4C:
            events.append((cpu.reg_read(a.UC_ARM_REG_R0), cpu.reg_read(a.UC_ARM_REG_R1)))
        if pc == 0xB4343A:
            starts.append(m.read32(cpu.reg_read(a.UC_ARM_REG_R0)+20))

    watch = u.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, memory, begin=MASTER, end=0x2040517)
    calls = u.hook_add(UC_HOOK_CODE, observe)
    u.ctl_flush_tb()
    activations = k.calls['0x5ef040']
    try:
        assert k.call(0xB2DF9E, CONFIG+0x3000, 0, 0) == 0
    finally:
        u.hook_del(calls)
        u.hook_del(watch)
    assert starts == [0]*8 and k.calls['0x5ef040'] == activations
    assert events == [(0x3A, 0x1F8105), (0x3C, 7), (0x3B, 1)]
    assert not bank_access and u.mem_read(COLOUR_BANK, COLOUR_BYTES*2) == banks
    assert before == tuple(m.read32(at) for at in BINDINGS)
    assert not m.read32(MARKER) and not m.read32(REQUEST)
    assert writes[0] == (MARKER, 0x61E858, held)
    assert writes[-1] == (REQUEST, 0xB27818, held)
    if writer:
        assert not getters and len(writes) == 2
    else:
        assert getters == [(0x8C9A5A, held+1), (0x74C408, held+1)]
        assert tuple(at for at, _, _ in writes[1:-1]) == BINDINGS
        assert all(readers == held+1 for _, _, readers in writes[1:-1])
    assert m.read32(NP+8) == held and m.read32(NP+52) == 1
    assert not m.read32(NP+48)
    j.verify_retained()


def hold_preparation(j):
    """Suspend an active native reader. Explicit interleave, no real IRQ."""
    m = j.machine
    a, u, frame = m.a, m.u, j.first_frame
    u.mem_write(0x1A52758, bytes(72*64))
    u.mem_write(0x1A52758+5, b'\x01')
    u.mem_write(frame+0x14AF, b'\x01'+bytes(72))
    u.mem_write(frame+0x1089, bytes(3))
    u.reg_write(a.UC_ARM_REG_R0, frame)
    u.reg_write(a.UC_ARM_REG_SP, 0x300BE000)
    u.reg_write(a.UC_ARM_REG_LR, 0x300EF001)
    u.emu_start(0xB2BF55, 0xB2BF6C, count=1000000)
    assert u.reg_read(a.UC_ARM_REG_PC) == 0xB2BF6C
    assert m.read32(NP+8) == 1 and m.read32(NX+12) == m.read32(m.kernel.base)
    return u.context_save()


def test_master_rebinding_keeps_active_frame_but_resets_source_and_request(source):
    j = JointFrames(*source)
    assert j.generation(0)['published_epoch'] == 1
    startup_inputs(j)
    m = j.machine
    a, u = m.a, m.u
    context = hold_preparation(j)
    replay_master(j, held=1)
    u.context_restore(context)
    u.emu_start(0xB2BF6D, 0x300EF000, count=1000000)
    assert u.reg_read(a.UC_ARM_REG_PC) == 0x300EF000
    assert u.reg_read(a.UC_ARM_REG_SP) == 0x300BE000
    assert not m.read32(NP+8) and not m.read32(NX+12)
    j.verify_retained()
    # Repeat with an active writer. Binding refusal cannot stop the other
    # source writes or event sets. This is not a concurrent boot guarantee.
    m.write32(MARKER, 249)
    m.write32(REQUEST, 0x1357)
    ticket = m.call(j.publication['np_write_try'], 2)
    assert ticket
    replay_master(j, held=0, writer=True)
    assert m.call(j.publication['np_write_end'], 2, ticket, 0) == 1
    u.mem_write(0x1AC4295, b'\x00')
    with pytest.raises(AssertionError, match='Native diagnostic.*00b2e6d3'):
        m.kernel.call(0xB2DF9E, CONFIG+0x3000, 0, 0)


def test_forced_restart_clears_both_banks_even_when_retained_frames_survive(source):
    """A negative control, not evidence of a repeated SYS_EVENT_START."""
    from unicorn import UC_HOOK_CODE
    j = JointFrames(*source)
    assert j.generation(0)['published_epoch'] == 1
    startup_inputs(j)
    replay_master(j, held=0)
    m = j.machine
    k, a, u = m.kernel, m.a, m.u
    # JointFrames assigns the colour task handle 2. Supply its empty queue
    # and TCB, then use the original initializer and activation. Only the
    # ready-list insertion executes, never a scheduled service task.
    task, desc = k.base+0x10000+88, 0xEB0F28
    assert k.read32(0x179C6B0) == 2 and not k.read32(0x1B2F934)
    assert k.read32(desc+12) == 34
    head = k.base+0x60+8*34
    assert not k.read32(head) and not k.read32(head+4)
    for at, value in ((0x1B2F934, task), (task+8, desc), (task+20, k.base),
                      (head, head), (head+4, head)):
        k.put(at, value)
    k.call(0x5E8BC0, task, thumb=False)
    assert not u.mem_read(task+12, 1)[0]
    before = bytes(u.mem_read(COLOUR_BANK, 2*COLOUR_BYTES))
    assert m.read32(COLOUR_BANK+COLOUR_BYTES+0x684)
    seen = []

    def observe(cpu, pc, size, _):
        if pc == 0x74C58E:
            assert cpu.reg_read(a.UC_ARM_REG_R0) == COLOUR_BANK
            assert cpu.reg_read(a.UC_ARM_REG_R1) == 2*COLOUR_BYTES
            assert cpu.mem_read(COLOUR_BANK, 2*COLOUR_BYTES) == before
        elif pc == 0x74C592:
            assert cpu.mem_read(COLOUR_BANK, 2*COLOUR_BYTES) == bytes(2*COLOUR_BYTES)
        elif pc not in (0x74C7D2, 0x74C820, 0x5EF040, 0x5E8BEC):
            return
        seen.append(pc)

    hook = u.hook_add(UC_HOOK_CODE, observe)
    u.ctl_flush_tb()
    count = len(j.service.requests)
    j.service.enabled = True
    try:
        assert k.call(0x74C508, k.call(0xB2DC62)) == 1
    finally:
        j.service.enabled = False
        u.hook_del(hook)
    assert seen == [0x74C58E, 0x74C592, 0x74C7D2, 0x74C820, 0x5EF040, 0x5E8BEC]
    assert len(j.service.requests) == count+1 and j.service.requests[-1]['resource'] == 0x39D
    assert u.mem_read(task+12, 1)[0] == 1 and k.read32(head) == task
    assert any(u.mem_read(COLOUR_BANK, COLOUR_BYTES*2))
    assert not any(m.read32(COLOUR_BANK+index*COLOUR_BYTES+0x684) for index in (0, 1))
    assert m.selector() == m.gamma_selector() == m.read32(NP+52) == 1
    j.verify_retained()


def test_startup_registration_and_order_do_not_prove_single_activation(source, monkeypatch):
    from tools.native_recipe import cp_publication_trace as trace
    cp, _ = source
    targets = (0x4B6E10, 0xB2DF9E, 0x74C508, 0xADB132)
    monkeypatch.setattr(trace, 'TARGETS', {at: hex(at) for at in targets})
    rows = trace.trace(cp)
    assert not rows['split_pointer_candidates']
    assert [(r['at'], r['target']) for r in rows['aligned_literal_candidates']] == [
        ('0xeb26c8', '0x4b6e11')]
    assert [(r['at'], r['target']) for r in rows['direct_branch_candidates']] == [
        ('0x4b72a6', '0xb2df9e'), ('0x4b73a4', '0x74c508'), ('0x4b7404', '0x74c508'),
        ('0x4b7436', '0xadb132'), ('0x4b7464', '0xadb132')]
    assert cp[0x4B74D8-CP_BASE:0x4B74E8-CP_BASE] == b'SYS_EVENT_START\x00'
    # Native 5E89EC/5E8A20-28 indexes this table as base+(id-1)*40.
    # The descriptor has no auto-activation bit. This does not rule out
    # later activations by a task ID or an indirectly registered service.
    assert struct.unpack_from('<10I', cp, 0xEB0F00+40*(0x99-1)-CP_BASE) == (
        0, 0, 0x4B6E11, 6, 0x2000, 0x2C46000, 0, 0, 3, 4)

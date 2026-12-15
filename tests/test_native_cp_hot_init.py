"""Forced in-session startup, its original control and the linked guard.

Cold entry slices do not boot the OS. A repeated task activation is a test
input, not evidence of its occurrence on hardware or an external ISP reset.
"""
from dataclasses import replace
import struct

import pytest

from tools.native_recipe.cp_joint_frames_probe import JointFrames, MASTER, OWNER
from tools.native_recipe.cp_hot_start import SITES, STATE_VA as START, REGISTER
from tools.native_recipe.cp_lifecycle import STATE_VA as LIFE
from tools.native_recipe.cp_pack import CP_BASE, PROPOSED_VA, PACK_BYTES
from tools.native_recipe.cp_publication import STATE_VA as NP
from tools.native_recipe.cp_publication_mutex import STATE as NX
from tools.native_recipe.cp_workers_probe import COLOUR_BANK, COLOUR_BYTES
from test_native_cp_joint_frames import source  # shared fixture definition, never a success stub

CONFIG = 0x31500000
MARKER, REQUEST = MASTER+0x964, MASTER+0xD68
BINDINGS = (MASTER+0x4E3C, MASTER+0x4E44, OWNER+0x40, OWNER+0x68, OWNER+0x8C,
            OWNER+0x48, OWNER+0x78, OWNER+0xA4)
CALLS = (
    (0x4B72A6, 0x4B731E, 0x4B7404, 0x4B7464, 0x4B74A2),
    (0x4B72A6, 0x4B72FE, 0x4B73A4, 0x4B7436, 0x4B74A2),
)


def original_startup(source):
    """Remove only the six new entry redirects from the negative control."""
    cp, bundle = source
    assert 'startup' in bundle.images and all(at-CP_BASE in bundle.fragments for at in SITES)
    original = {at: data for at, data in bundle.fragments.items() if at+CP_BASE not in SITES}
    return JointFrames(cp, replace(bundle, fragments=original))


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


def prepare_colour_task(j):
    """An empty queue and TCB, with no scheduled service-task execution."""
    k, u = j.machine.kernel, j.machine.u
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
    return task, head


def test_original_master_keeps_active_frame_but_resets_source_and_request(source):
    j = original_startup(source)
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


def test_original_forced_restart_clears_both_banks_even_when_retained_frames_survive(source):
    """A negative control, not evidence of a repeated SYS_EVENT_START."""
    from unicorn import UC_HOOK_CODE
    j = original_startup(source)
    assert j.generation(0)['published_epoch'] == 1
    startup_inputs(j)
    replay_master(j, held=0)
    m = j.machine
    k, a, u = m.kernel, m.a, m.u
    # JointFrames assigns the colour task handle 2. Supply its empty queue
    # and TCB, then use the original initializer and activation. Only the
    # ready-list insertion executes, never a scheduled service task.
    task, head = prepare_colour_task(j)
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
    targets = (0x4B6E10, 0xB2DF9E, 0x8C9A62, 0x8C6FF6, 0x74C508, 0xADB132)
    monkeypatch.setattr(trace, 'TARGETS', {at: hex(at) for at in targets})
    rows = trace.trace(cp)
    assert not rows['split_pointer_candidates']
    assert [(r['at'], r['target']) for r in rows['aligned_literal_candidates']] == [
        ('0xeb26c8', '0x4b6e11')]
    assert [(r['at'], r['target']) for r in rows['direct_branch_candidates']] == [
        ('0x4b72a6', '0xb2df9e'), ('0x4b72fe', '0x8c9a62'), ('0x4b731e', '0x8c9a62'),
        ('0x4b73a4', '0x74c508'), ('0x4b7404', '0x74c508'),
        ('0x4b7436', '0xadb132'), ('0x4b7464', '0xadb132'), ('0x8c9a62', '0x8c6ff6')]
    assert cp[0x4B74D8-CP_BASE:0x4B74E8-CP_BASE] == b'SYS_EVENT_START\x00'
    # Native 5E89EC/5E8A20-28 indexes this table as base+(id-1)*40.
    # The descriptor has no auto-activation bit. This does not rule out
    # later activations by a task ID or an indirectly registered service.
    assert struct.unpack_from('<10I', cp, 0xEB0F00+40*(0x99-1)-CP_BASE) == (
        0, 0, 0x4B6E11, 6, 0x2000, 0x2C46000, 0, 0, 3, 4)


def check_restart(j):
    """Try the task and each child directly while other operations are live."""
    from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
    m = j.machine
    u, k = m.u, m.kernel

    def snapshot():
        return (m.selector(), m.gamma_selector(), m.bank(0), m.bank(1),
                m.gamma_bank(0), m.gamma_bank(1), bytes(u.mem_read(MASTER, 0x5088)),
                bytes(u.mem_read(OWNER, 0xC8)), bytes(u.mem_read(0x111D00, 0x300)),
                len(j.service.requests), len(m.records), len(m.events))

    prior = snapshot()
    seen = []

    def observe(cpu, pc, size, _):
        if pc in (REGISTER, 0x74C58E, 0x5EF040, 0x5E9A4C, 0xB4343A) or pc-4 in SITES:
            seen.append(pc)

    def modified(cpu, kind, address, size, value, _):
        # Exclude only the shared admission lock. Catch transient writes
        # even if an initializer happened to restore the original bytes.
        assert address == LIFE+64 and size == 4 and value in (0, 1), hex(address)

    watch = u.hook_add(UC_HOOK_CODE, observe)
    writes = u.hook_add(UC_HOOK_MEM_WRITE, modified, begin=LIFE, end=0x2040517)
    u.ctl_flush_tb()
    try:
        for at in (0x4B6E10, 0xB2DF9E, 0x8C9A62, 0x8C6FF6, 0x74C508, 0xADB132):
            assert k.call(at, MASTER, OWNER, 0, 0) == 0
        # Repeat through the actual callers, including valid link registers.
        # A wrong-caller check alone cannot satisfy this negative control.
        for site in sorted(set(CALLS[0] + CALLS[1])):
            values, lr, _, sp, _ = cold_prefix(m, site, site+4)
            assert values[0] == 0 and lr == site+5 and sp == 0x300CE000
    finally:
        u.hook_del(watch)
        u.hook_del(writes)
    assert not seen
    assert prior == snapshot()
    j.verify_retained()


def test_restart_before_admission_with_source_lease_then_rejected_dispatch(source):
    j = JointFrames(*source)
    m = j.machine
    lease = m.call('nl_source_try', 82)
    assert lease == 1 and not m.state()['serial']
    check_restart(j)
    assert m.call('nl_source_rejected_end', lease)
    check_restart(j)
    epoch = m.admit()
    assert epoch == 1 and m.call('nl_cancel', epoch)
    check_restart(j)
    m.call('nl_dispatch_end', epoch)
    assert m.call('nl_retire', epoch) and m.state()['recovery_pending']
    check_restart(j)
    assert j.generation(5, recover=True)['published_epoch'] == 2
    assert j.generation(0)['published_epoch'] == 3


def test_restart_while_native_read_or_write_owns_publication(source):
    j = JointFrames(*source)
    assert j.generation(0)['published_epoch'] == 1
    m = j.machine
    u, a = m.u, m.a
    context = hold_preparation(j)
    check_restart(j)
    u.context_restore(context)
    u.emu_start(0xB2BF6D, 0x300EF000, count=1000000)
    assert u.reg_read(a.UC_ARM_REG_PC) == 0x300EF000
    assert u.reg_read(a.UC_ARM_REG_SP) == 0x300BE000
    assert not m.read32(NP+8) and not m.read32(NX+12)
    ticket = m.call(j.publication['np_write_try'], 2)
    assert ticket
    check_restart(j)
    assert m.call(j.publication['np_write_end'], 2, ticket, 0) == 1
    check_restart(j)
    assert j.generation(1)['published_epoch'] == 2


def test_restart_during_real_workers_and_whole_recovery(source, monkeypatch):
    exercise_worker_restarts(JointFrames(*source), monkeypatch)


def exercise_worker_restarts(j, monkeypatch):
    m = j.machine
    receive = m.receive
    paused = []

    def interleave(record):
        queue = record[0]
        key, pc = {1: ('gamma', 0x351788), 2: ('colour', 0x23CF20)}[queue]
        assert receive(record, pause_at=pc)
        assert m.state()[key] == 3
        paused.append((m.state()['epoch'], queue, m.state()['native_only']))
        check_restart(j)
        m.resume()
        assert m.state()[key] == 4
        return m.paused

    monkeypatch.setattr(m, 'receive', interleave)
    assert j.generation(0)['published_epoch'] == 1
    assert j.generation(5, fault=True)['published_epoch'] == 1
    assert m.state()['recovery_pending']
    check_restart(j)
    assert j.generation(5, recover=True)['published_epoch'] == 3
    assert j.generation(5)['published_epoch'] == 4
    assert paused == [(n, q, int(n == 3)) for n in range(1, 5) for q in (1, 2)]
    assert [r['original_apply_bits'] for r in j.history] == [3, 0, 3, 3]
    assert j.history[2]['stages'] == [6, 6, 0, 6, 6]
    assert j.history[3]['stages'] == [1, 1, 0, 1, 1]
    j.verify_retained()


def cold_prefix(m, start, stop):
    """Execute an original caller through the prologue, never fake its return."""
    u, a = m.u, m.a
    stack = 0x300CE000
    regs = [getattr(a, f'UC_ARM_REG_R{i}') for i in range(12)]
    for i, r in enumerate(regs):
        u.reg_write(r, 0x30070000+i*0x40)
    u.reg_write(a.UC_ARM_REG_SP, stack)
    u.reg_write(a.UC_ARM_REG_LR, 0x300CF001)
    u.emu_start(start | 1, stop, count=250000)
    assert u.reg_read(a.UC_ARM_REG_PC) == stop
    sp = u.reg_read(a.UC_ARM_REG_SP)
    return (tuple(u.reg_read(r) for r in regs), u.reg_read(a.UC_ARM_REG_LR),
            u.reg_read(a.UC_ARM_REG_CPSR) & 0xDF, sp, bytes(u.mem_read(sp, stack-sp)))


def test_cold_master_and_colour_bodies_run_once_without_minting_receipts(source):
    """Execute both destructive initializers on an unadmitted fixture.

    Gamma stops at its original prologue. Its hardware register reads are
    outside this fixture. The colour-service reply and TCB are test inputs.
    """
    exercise_cold_master_colour(JointFrames(*source))


def exercise_cold_master_colour(j):
    """Shared instruction check; Gamma's hardware-dependent body is excluded."""
    from tools.native_recipe.cp_publication_ack import STATE as ACK, BYTES
    startup_inputs(j)
    m = j.machine
    k, a, u = m.kernel, m.a, m.u

    def actual_call(site, *args):
        for reg, value in zip((a.UC_ARM_REG_R0, a.UC_ARM_REG_R1, a.UC_ARM_REG_R2), args):
            u.reg_write(reg, value)
        u.reg_write(a.UC_ARM_REG_SP, k.stack)
        u.reg_write(a.UC_ARM_REG_LR, k.return_pc | 1)
        k.active = True
        try:
            u.emu_start(site | 1, site+4, count=5000000)
        finally:
            k.active = False
        assert u.reg_read(a.UC_ARM_REG_PC) == site+4 and u.reg_read(a.UC_ARM_REG_SP) == k.stack
        return u.reg_read(a.UC_ARM_REG_R0)

    assert m.read32(MARKER) == 249 and m.read32(REQUEST) == 0x1357
    assert u.mem_read(ACK, BYTES) == bytes(BYTES) and m.read32(START) == 0
    cold_prefix(m, 0x4B6E10, 0x4B6E14)
    assert actual_call(0x4B72A6, CONFIG+0x3000, 0, 0) == 0
    assert not m.read32(MARKER) and not m.read32(REQUEST) and m.read32(START) == 2
    m.write32(REQUEST, 0x1357)
    assert actual_call(0x4B72A6, CONFIG+0x3000, 0, 0) == 0
    assert m.read32(REQUEST) == 0x1357 and m.read32(START) == 2
    cold_prefix(m, 0x4B731E, 0x8C6FFA)
    task, head = prepare_colour_task(j)
    count = len(j.service.requests)
    j.service.enabled = True
    try:
        assert actual_call(0x4B7404, k.call(0xB2DC62)) == 1
        assert actual_call(0x4B73A4, k.call(0xB2DC62)) == 0
    finally:
        j.service.enabled = False
    assert len(j.service.requests) == count+1 and j.service.requests[-1]['resource'] == 0x39D
    assert u.mem_read(task+12, 1)[0] == 1 and k.read32(head) == task
    assert m.read32(START) == 4 and not m.state()['serial'] and not m.state()['source_serial']
    assert not m.read32(NP+52) and u.mem_read(ACK, BYTES) == bytes(BYTES)


@pytest.mark.parametrize('verbose', [False, True])
@pytest.mark.parametrize('input_kind', ['empty', 'last_byte', 'recipe'])
def test_cold_entry_order_and_argument_preservation(source, verbose, input_kind):
    """Two callsite sequences, both managed and old zero-native-pack routes.

    These slices do not exercise the body between calls, allocate services,
    or register an IRQ. Native callbacks receive no completion in this test.
    """
    from tools.native_recipe.cp_lifecycle_probe import LifecycleMachine
    from tools.native_recipe.cp_pack import compile_pack
    from tools.native_recipe.cp_joint_workers_probe import authored_recipe
    from tools.native_recipe.cp_expanded_probe import authored_grids
    cp, bundle = source
    life = bundle.images['lifecycle']
    native = LifecycleMachine(cp, life, patches={})
    m = LifecycleMachine(cp, life, patches=bundle.fragments)
    if input_kind == 'recipe':
        pack, _ = compile_pack(cp, [authored_recipe(0)]+[None]*5,
                               authored_grids(), contract=2)
    elif input_kind == 'last_byte':
        pack = bytes(PACK_BYTES-1)+b'\x01'
    else:
        pack = bytes(PACK_BYTES)
    for machine in (native, m):
        machine.u.mem_write(PROPOSED_VA, pack)
    assert not m.read32(START)
    flags = (0x4B6E10, *CALLS[verbose])
    targets = [0x4B6E14, 0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136, REGISTER]
    for step, (site, stop) in enumerate(zip(flags, targets, strict=True), 1):
        if input_kind != 'empty' and step > 1:
            # Out-of-order or direct calls cannot advance the startup sequence.
            assert not m.call('nl_start_claim', step, 0x300CF001)
            assert not m.call('nl_start_claim', step+1, flags[min(step, 5)]+5)
        expected = cold_prefix(native, site, stop)
        assert cold_prefix(m, site, stop) == expected
        if input_kind == 'empty':
            assert not m.read32(START) and cold_prefix(m, site, stop) == expected
            continue
        assert m.read32(START) == step
        assert not m.call(0x4B6E10)
        if step > 1:
            repeat = cold_prefix(m, site, site+4)
            assert repeat[0][0] == 0 and repeat[3] == 0x300CE000
        if step < 6:
            assert not m.admit() and not m.call('nl_source_try', step)
            assert not m.state()['serial'] and not m.state()['source_serial']
            assert not m.state()['source_lease'] and m.read32(START) == step
    if input_kind != 'empty':
        assert m.call('nl_source_try', 99) == 1
        assert m.call('nl_source_rejected_end', 1)
        assert m.admit() == 1
        assert not m.call(0x4B6E10)
    assert m.u.mem_read(PROPOSED_VA, PACK_BYTES) == pack


def test_startup_linking_uses_only_the_reserved_word_and_verified_entries(source):
    from tools.native_recipe.cp_hot_start import build_hot_start, startup_patches
    from tools.native_recipe.cp_publication_mutex import STATE, BYTES
    cp, bundle = source
    hot = bundle.images['startup']
    assert hot.claim == bundle.images['lifecycle'].entries['nl_start_claim']
    assert STATE + BYTES <= START and START + 4 <= PROPOSED_VA
    assert set(startup_patches(cp, hot)) == {
        START-CP_BASE, hot.base-CP_BASE, *(site-CP_BASE for site in SITES)}
    with pytest.raises(ValueError, match='source lifecycle'):
        build_hot_start(replace(bundle.images['lifecycle'], source_guard=False))
    with pytest.raises(ValueError, match='outside'):
        startup_patches(cp, replace(hot, entries={**hot.entries, 'task': hot.base+len(hot.code)}))

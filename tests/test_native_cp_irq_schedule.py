"""AP v8 -> comparator -> queues -> real workers -> retained frame -> CPU copy.

One CPU is time sliced at a native Gamma instruction. RTOS event producers,
task backing storage and the comparator tick are explicit fixture inputs.
No claim about hardware IRQ timing, ISP latch or physical processor parallelism.
"""
import struct

from test_native_cp_companions import (
    AUXILIARY, COLLECTOR, COLOUR, GAMMA, PARENT, POST, CompanionMachine, _initialize,
)
from test_native_cp_hot_init import cold_prefix, CALLS
from test_native_cp_joint_frames import install_ap_window
from tools.native_recipe.cp_absolute_profile_probe import install_profile21, profile_inputs
from tools.native_recipe.cp_joint_frames_probe import (
    DST, MASTER, MODE, OWNER, JointFrames, compact_expansion_oracle,
)
from tools.native_recipe.cp_publication_ack import STATE as ACK
from tools.native_recipe.cp_publication_ack_probe import (
    configure, TransferObserver, HANDLE, TARGETS, PRIMARY,
)
from tools.native_recipe.cp_workers_probe import SNAPSHOT
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler

COMPARATOR, TIMER, SECONDARY = 0x17A72B8, 0x17A7638, 0x1A694B8
STAGES, PUBLICATION = 0x111D80, 0x111E80


class ComparatorMachine(CompanionMachine):
    def _code(self, u, pc, size, unused):
        a = self.a
        if hasattr(self, 'async_callback') and pc == self.async_callback:
            identity = u.reg_read(a.UC_ARM_REG_R0)
            caller = u.reg_read(a.UC_ARM_REG_LR)
            if (caller, identity) == (0xA48CEB, 0x807A0020):
                # Retain the exact native allocation. The asynchronous
                # consumer is outside the fixture and never signals completion.
                ptr = u.reg_read(a.UC_ARM_REG_R1)
                item = self.allocations[ptr]
                assert item == dict(identity=identity, length=20, result=0, state='allocated')
                assert not self.reject_async
                item['state'] = 'queued'
                self.extra_messages.append((ptr, bytes(u.mem_read(ptr, 20))))
                u.reg_write(a.UC_ARM_REG_R0, 0)
                u.reg_write(a.UC_ARM_REG_PC, caller)
                return
        return super()._code(u, pc, size, unused)


def prepare_comparator(m):
    from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_READ
    a, u = m.a, m.u
    # Execute the startup guards and original registration, not the OS boot.
    stops = (0x4B6E14, 0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136)
    for site, stop in zip((0x4B6E10, *CALLS[0][:-1]), stops, strict=True):
        cold_prefix(m, site, stop)
    upstream = bytearray(u.mem_read(SNAPSHOT, 0xD64))
    struct.pack_into('<I', upstream, 0x964, 249 + m.fixture['slot'])
    u.mem_write(0x1659720, bytes(upstream))
    u.mem_write(0x1A51854, bytes(upstream[6:8]+upstream[10:12]))
    request = m.read32(OWNER+4)
    assert m.read32(request) == 0x1357
    u.mem_write(request+0x38, bytes([m.read32(request+0x18)]))
    offsets = (4, 8, 12, 16, 32, 64, 0xB8, 0xBC, 0xC4, 0x110, 0x114, 0x118, 0x11C)
    m.mmio_registers.update({0xF4830000+i: 0 for i in offsets})
    m.mmio_registers[0xF5410800] = 0
    u.mem_map(0xF5411000, 4096)

    def storage(cpu, access, address, size, value, data):
        assert access == UC_MEM_READ and size == 4
        assert address in (0xF5411410, 0xF5411414, 0xF5411418)

    u.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, storage, begin=0xF5411000, end=0xF5411FFF)
    m.call(0x7A7532, COMPARATOR, 0, 0)
    u.reg_write(a.UC_ARM_REG_SP, 0x300FC000)
    u.reg_write(a.UC_ARM_REG_R4, 0)
    u.emu_start(0x4B7481, 0x4B74A6, count=20000)
    assert u.reg_read(a.UC_ARM_REG_PC) == 0x4B74A6
    m.call(0x7A7532, TIMER, 0, 1)
    # Zeroed input parameter page for the comparator's optional resource.
    u.mem_map(0x31D00000, 4096)
    m.write32(0x18BC1D0, 0x31D00000)
    return request


def interrupt(m, tick):
    m.write32(0xF4830004, 1)
    m.write32(0xF4830020, tick)
    fields = [m.kernel.base+i*0x100+0x40 for i in range(4)]
    previous = [m.read32(field) for field in fields]
    for field in fields:
        m.write32(field, 1)
    try:
        m.call(0x7A775E, 0, count=1000000)
    finally:
        for field, value in zip(fields, previous, strict=True):
            m.write32(field, value)


def test_irq_preempts_gamma_other_queues_finish_before_all_four_stages(frame_linked, compiled):
    cp, bundle = frame_linked
    window = install_ap_window(frame_linked, compiled, contract=3)
    joint = JointFrames(cp, bundle, machine_factory=ComparatorMachine, contract=3, ap_window=window)
    replay_irq(cp, bundle, joint, profile21=True)


def replay_irq(cp, bundle, joint, *, profile21):
    """Use the same preemption points and transfer checks with either colour input."""
    m = joint.machine
    m.extra_messages = []
    a, u = m.a, m.u
    m.fixture['slot'] = 5
    _initialize(m)
    if profile21:
        install_profile21(m)
        profile_inputs(m, MASTER, SNAPSHOT)
    joint.pool.call(0xADB6A2)
    request = prepare_comparator(m)
    start = len(m.records)

    def receive(index, queue):
        record = m.records[start+index]
        assert record[0] == m.read32(queue+24)
        receive_scheduler(m, record, queue)
        assert m.delivered and not m.incoming

    def stages():
        return struct.unpack('<5I', u.mem_read(STAGES+92, 20))

    def external_event(mask):
        assert m.kernel.call(0x5E9A4C, 0x3A, mask, thumb=False) == 0

    interrupt(m, 0x1357)
    assert m.read32(request) == 0 and m.state()['source_phase'] == 2
    assert len(m.records) == start+6 and m.read32(TIMER+28) == 1
    receive(0, PARENT)
    assert len(m.records) == start+14 and m.state()['epoch'] == 1
    assert len({ptr for ptr, raw in m.extra_messages}) == len(m.extra_messages) == 4

    # Suspend inside the original Gamma callback on a private task stack.
    stop = 0x351788
    m.receiver, m.delivered, m.incoming = True, False, [m.records[start+6]]
    u.reg_write(a.UC_ARM_REG_R0, GAMMA)
    u.reg_write(a.UC_ARM_REG_SP, 0x300EE000)
    u.reg_write(a.UC_ARM_REG_LR, 0x300EF001)
    u.emu_start(0x510241, stop, count=16000000)
    assert u.reg_read(a.UC_ARM_REG_PC) == stop and m.delivered and not m.incoming
    saved = u.context_save()
    m.receiver = False
    assert m.state()['gamma'] == 3
    interrupt(m, 0x1358)
    assert m.state()['source_lease'] == 1 and len(m.records) == start+14
    for i in range(3, 10):
        receive(i+4, COLOUR if i == 5 else AUXILIARY[i][0])
    assert m.state()['gamma'] == 3 and m.state()['colour'] == 4
    param = 21 if profile21 else 0
    assert m.read32(STAGES+60) == param+1 and m.parameters[-16:] == [param]*16
    assert stages() == (1, 1, 0, 0, 1)
    assert m.call(0x7A78EE, TIMER, count=300000) == 1
    assert m.read32(TIMER+28) == 2 and len(m.records) == start+14
    assert m.call(joint.commit['nc_collector_mask'], 0) == 12
    assert m.selector() == m.gamma_selector() == m.read32(PUBLICATION+52) == 0

    u.context_restore(saved)
    m.receiver, m.delivered, m.incoming = True, True, []
    u.emu_start(stop | 1, 0x300EF000, count=16000000)
    m.receiver = False
    assert u.reg_read(a.UC_ARM_REG_PC) == 0x510266 and not m.incoming
    assert m.state()['gamma'] == 4 and m.read32(STAGES+68) == int(profile21)
    assert stages() == (1, 1, 0, 1, 1) and not m.read32(STAGES+20)

    # Respect FIFO within each queue. Let the native final companion set
    # bit 0x100 itself, and supply only the three external event masks.
    for index in (1, 2, 4, 3, 5):
        if index == 3:
            external_event(0xE0040)
        receive(index, PARENT if index < 4 else SECONDARY)
    assert not m.state()['source_aux'] and m.read32(0x30640390+12) & 0x100
    external_event(0x1000000)
    interrupt(m, 0x1359)
    assert len(m.records) == start+15
    receive(14, COLLECTOR)
    assert m.read32(STAGES+228) == 3 and m.read32(PUBLICATION+52) == 1
    assert m.selector() == m.gamma_selector() == 1
    assert len(m.records) == start+16 and m.state()['source_lease'] == 1
    frame = joint.first_frame
    m.kernel.call(0x749C94, frame+DST, OWNER, MODE, 0)
    expected = compact_expansion_oracle(cp, joint.grids[5])
    assert joint.pool.call('nf_frame_epoch', frame+DST) == 1
    assert joint.pool.payload(frame) == expected
    external_event(0x8080)
    # Supply the same seven backing task records as the isolated POST case.
    first = m.read32(0x1B2F930)
    for tid in (107, 168, 94, 166, 169, 85, 75):
        task = first+(tid-1)*88
        m.kernel.put(0x1B2F930+(tid-1)*4, task)
        m.kernel.put(task+8, 0xEB0F00+(tid-1)*40)
        m.kernel.put(task+0x14, m.kernel.base)
        m.kernel.call(0x5E8BC0, task, thumb=False)
    receive(15, POST)
    assert not m.state()['source_lease'] and not m.state()['epoch'] and not m.state()['failed']

    observer = TransferObserver(m.kernel, bundle.images['ack'])
    joint.frames.append((frame, 1, expected, m.read32(frame+0x33F4)))
    _, epoch, _, snapshot = configure(joint)
    m.write32(HANDLE+0x184, TARGETS[0])
    m.kernel.call(PRIMARY, frame, 6)
    row = observer.assert_success(expected, TARGETS[0])
    assert row['ticket'] and row['payload'] == snapshot and m.read32(ACK) == epoch
    m.kernel.call(PRIMARY, frame, 6)
    if 'sd_input' in bundle.report:
        assert bundle.report['upload_policy']['cpu_receipt_reuse'] is False
        assert len(observer.transfers) == 2
        assert observer.assert_success(expected, TARGETS[0])['ticket'] == row['ticket'] + 1
    else:
        assert len(observer.transfers) == 1
    assert not observer.pending

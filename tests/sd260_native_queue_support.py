"""Original video callbacks reached via the existing bounded CP IRQ replay.

The comparator ticks, dispatch times, by-value RTOS delivery, service inputs,
three external events and seven dormant task records follow the companion
fixtures. CPU affinity is requested but no migration or async consumer runs.
The selected producer slices and emulated target are inputs. CP code owns
the list, argument loads, indirect dispatch, traversal, and pool return.
"""
import struct

from test_native_cp_companions import (
    AUXILIARY, COLLECTOR, COLOUR, GAMMA, PARENT, POST, _initialize,
)
from test_native_cp_irq_schedule import (
    ComparatorMachine, SECONDARY, interrupt, prepare_comparator,
)
from tools.native_recipe.cp_absolute_profile_probe import install_profile21, profile_inputs
from tools.native_recipe.cp_joint_frames_probe import (
    DST, MASTER, MODE, OWNER, JointFrames, compact_expansion_oracle,
)
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_publication_ack_probe import (
    ACK, HANDLE, NP, NX, PRIMARY, TARGETS, TransferObserver, configure,
)
from tools.native_recipe.cp_workers_probe import SNAPSHOT
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler
from sd260_session import window

HEAD, POOL, CAPACITY, STRIDE = 0x1A688C4, 0x1A68064, 32, 40
ENQUEUE, WALK, RESET, FREE = 0xB289E8, 0xB29100, 0xB2915C, 0xB2941C
POST_BODY, WRAPPER, OTHER = 0x4DD5F8, 0xB2B310, 0xB2F4A8

# The comparator consumes and clears 0x1357 before the collector runs.
POST_REQUEST = 0
AFFINITY_TIDS = (107, 168, 94, 166, 169, 85, 75)


def prepare(session, data, raw, slot=4, parameter=21, *, before_initialize=None):
    assert 0 <= slot < 6 and parameter in (0, 21)
    session.verify(data, raw)

    class Loaded(ComparatorMachine):
        def _load_initial(self, cp, image, parent_guard, patches):
            assert cp is session.cp and image is session.bundle.images['lifecycle']
            self.u.mem_write(CP_BASE, data)
            assert self.u.mem_read(CP_BASE, len(data)) == data

    j = JointFrames(session.cp, session.bundle, sd_bin=raw, ap_window=window(data),
                    machine_factory=Loaded, preloaded=True)
    m = j.machine
    m.extra_messages = []
    m.fixture['slot'] = slot
    if before_initialize is not None:
        before_initialize(m)
    _initialize(m)
    if parameter == 21:
        install_profile21(m)
        profile_inputs(m, MASTER, SNAPSHOT)
    j.pool.call(0xADB6A2)
    request = prepare_comparator(m)
    start = len(m.records)

    def receive(index, queue):
        record = m.records[start+index]
        assert record[0] == m.read32(queue+24)
        receive_scheduler(m, record, queue)
        assert m.delivered and not m.incoming

    def external_event(mask):
        assert m.kernel.call(0x5E9A4C, 0x3A, mask, thumb=False) == 0

    interrupt(m, 0x1357)
    assert not m.read32(request) and m.state()['source_phase'] == 2
    assert len(m.records) == start+6
    receive(0, PARENT)
    assert len(m.records) == start+14 and m.state()['epoch'] == 1
    assert len({p for p, _ in m.extra_messages}) == len(m.extra_messages) == 4
    receive(6, GAMMA)
    for i in range(3, 10):
        receive(i+4, COLOUR if i == 5 else AUXILIARY[i][0])
    assert m.parameters[-16:] == [parameter]*16
    assert m.state()['gamma'] == m.state()['colour'] == 4
    for index in (1, 2, 4, 3, 5):
        if index == 3:
            external_event(0xE0040)
        receive(index, PARENT if index < 4 else SECONDARY)
    assert not m.state()['source_aux'] and m.read32(0x30640390+12) & 0x100
    external_event(0x1000000)
    interrupt(m, 0x1359)
    assert len(m.records) == start+15
    receive(14, COLLECTOR)
    assert m.read32(NP+52) == 1 and m.selector() == m.gamma_selector() == 1
    assert len(m.records) == start+16 and m.state()['source_lease'] == 1
    post = m.records[start+15]
    assert post[0] == m.read32(POST+24) == 0x41
    record = struct.unpack('<7I', post[1])
    assert record == (
        j.publication['np_post_callback'] | 1, 0, POST_BODY | 1, 0, POST_REQUEST, POST_REQUEST, 1,
    ), record
    frame = j.first_frame
    m.kernel.call(0x749C94, frame+DST, OWNER, MODE, 0)
    expected = compact_expansion_oracle(session.cp, j.grids[slot])
    assert j.pool.call('nf_frame_epoch', frame+DST) == 1
    assert j.pool.payload(frame) == expected
    j.frames.append((frame, 1, expected, m.read32(frame+0x33F4)))
    j.verify_retained()
    external_event(0x8080)
    # As in test_native_cp_companions, initialize dormant task records only.
    first = m.read32(0x1B2F930)
    assert [m.read32(0xEA51A0+16*i) for i in range(7)] == list(AFFINITY_TIDS)
    for tid in AFFINITY_TIDS:
        task = first+(tid-1)*88
        assert not m.read32(0x1B2F930+(tid-1)*4)
        m.kernel.put(0x1B2F930+(tid-1)*4, task)
        m.kernel.put(task+8, 0xEB0F00+(tid-1)*40)
        m.kernel.put(task+0x14, m.kernel.base)
        m.kernel.call(0x5E8BC0, task, thumb=False)
    _, _, _, snapshot = configure(j)
    m.write32(HANDLE+0x184, TARGETS[0])
    return j, post, snapshot


def producers(m, frame, indices=range(10)):
    # The ten original producer slices in cp_publication_ack_probe.queue_callbacks.
    # Do not use that helper's replacement list or supply callback selections.
    cases = (
        (0x4C2808, 0x4C282E, {10: frame, 11: frame+0x18C0}),
        (0x4C2AE2, 0x4C2B2A, {10: frame}),
        (0x4C3D4E, 0x4C3DAC, {8: frame}),
        (0x4C52C0, 0x4C52EE, {10: frame, 8: frame+0x18C0}),
        (0x4C61AC, 0x4C61CE, {2: frame, 3: 4}),
        (0x4C80A4, 0x4C80C2, {2: frame, 3: 1}),
        (0x4CA2D4, 0x4CA2F8, {11: frame, 6: 0x18C0}),
        (0x4CBD72, 0x4CBD96, {11: frame, 8: 0x18C0}),
        (0x4CC6B2, 0x4CC6D0, {2: frame, 3: 0}),
        (0x4CD832, 0x4CD850, {2: frame, 3: 0}),
    )
    for index in indices:
        start, end, args = cases[index]
        a, u = m.a, m.u
        stack = m.kernel.base + 0xD0000
        for r in range(12):
            u.reg_write(getattr(a, 'UC_ARM_REG_R'+str(r)), args.get(r, 0))
        u.reg_write(a.UC_ARM_REG_SP, stack)
        u.mem_write(stack, bytes(256))
        u.emu_start(start|1, end+4, count=300000)
        assert u.reg_read(a.UC_ARM_REG_PC) == end+4 and u.reg_read(a.UC_ARM_REG_SP) == stack
        u.mem_write(stack, b'\xa5'*256)


def inventory(m):
    """Read-only, exact node partition at quiescent points in this fixture."""
    assert m.read32(HEAD+12) == POOL and m.read32(POOL+4) == CAPACITY
    unused = {POOL+12+STRIDE*i for i in range(CAPACITY)}
    queue, free = [], []
    prev, node = HEAD, m.read32(HEAD)
    while node != HEAD:
        assert node in unused and m.read32(node+4) == prev
        unused.remove(node)
        queue.append(node)
        prev, node = node, m.read32(node)
    assert m.read32(HEAD+4) == prev and len(queue) == m.read32(HEAD+8)
    node = m.read32(POOL)
    while node:
        assert node in unused
        unused.remove(node)
        free.append(node)
        node = m.read32(node)
    # No unrelated list owns any of the 32 shared nodes in this schedule.
    assert not unused and len(free) == m.read32(POOL+8)
    return queue, free


def descriptor(m, node):
    wrapper, adjust, target, pad, second, frame, kind, owner = struct.unpack(
        '<8I', m.u.mem_read(node+8, 32))
    assert wrapper == WRAPPER+1 and target in (PRIMARY+1, OTHER+1)
    assert adjust == pad == second == owner == 0
    return (node+8, frame, target-1, kind)


class DispatchTrace:
    """Observe CP dispatch, argument loads and return-to-pool operations."""
    def __init__(self, j):
        from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ
        from tools.native_recipe.cp_upload_receipt_probe import UploadTrace
        self.m = m = j.machine
        self.observer = TransferObserver(m.kernel, j.images['ack'])
        self.stores = UploadTrace(m.u)
        self.post_run = j.publication['np_post_run']
        self.deliveries = []
        self.posts = []
        self.walks = []
        self.reset = []
        self.released = []
        self.entered = []
        self.loaded = []
        self.returned = []
        self.rejected = 0
        self.issued = 0
        self.affinity = []
        self.hooks = [m.u.hook_add(UC_HOOK_CODE, self._observe, begin=p, end=p)
                      for p in (ENQUEUE, self.post_run, POST_BODY, WALK, WRAPPER, PRIMARY, OTHER, RESET,
                                FREE, 0xB29134, 0xB2938C, 0x59D27A)]
        self.hooks.append(m.u.hook_add(UC_HOOK_MEM_READ, self._read, begin=POOL+12,
                                      end=POOL+12+CAPACITY*STRIDE-1))
        m.u.ctl_flush_tb()

    def _read(self, cpu, kind, address, size, value, _):
        pc = cpu.reg_read(self.m.a.UC_ARM_REG_PC)
        if pc in (0xB2911A, 0xB2911E, WRAPPER):
            self.loaded.extend(range(address, address+size, 4))

    def _observe(self, cpu, pc, size, _):
        m, a = self.m, self.m.a
        r0, r1, r2 = (cpu.reg_read(r) for r in (a.UC_ARM_REG_R0, a.UC_ARM_REG_R1,
                                                a.UC_ARM_REG_R2))
        if pc == ENQUEUE:
            self.issued += 1
        elif pc == 0xB2938C:
            self.rejected += 1
        elif pc == 0x59D27A:
            self.affinity.append((cpu.reg_read(a.UC_ARM_REG_R6), r0))
        elif pc == self.post_run:
            assert m.read32(r0+8) == POST_BODY+1 and m.read32(r0+12) == 0
            assert m.read32(r0+16) == r1
            self.deliveries.append((r1, r2, m.read32(0x111F28)))
        elif pc == POST_BODY:
            self.posts.append(r0)
        elif pc == WALK:
            self.walks.append(cpu.reg_read(a.UC_ARM_REG_LR))
        elif pc == RESET:
            self.reset.append((r0, len(self.returned), m.read32(HEAD+8)))
        elif pc == FREE:
            assert self.reset and r0 == POOL
            self.released.append((r1, m.read32(POOL+8)))
        elif pc == WRAPPER:
            assert not self.reset
            assert cpu.reg_read(a.UC_ARM_REG_LR) == 0xB29135
            self.current = (r0, r1, r2)
            self.assert_between_callbacks()
        elif pc in (PRIMARY, OTHER):
            d, frame, arg = self.current
            assert (r0, r1) == (frame, arg)
            self.entered.append((d, frame, pc, arg))
        elif pc == 0xB29134:
            assert len(self.entered) == len(self.returned)+1
            assert not m.read32(NX+12) and not m.read32(NX+24) and not m.read32(NP+8)
            assert not self.observer.pending and not m.read32(ACK+52)
            self.returned.append((len(self.observer.transfers), list(self.stores.writes),
                                  list(self.stores.reads)))
            self.stores.clear()

    def assert_between_callbacks(self):
        assert not self.stores.writes and not self.stores.reads

    def close(self):
        self.stores.close()
        for hook in self.hooks:
            self.m.u.hook_del(hook)


def interleave(j, post, trace):
    """Pause after the first callback and redeliver the same POST on a second stack."""
    m, frame = j.machine, j.first_frame
    u, a = m.u, m.a
    queue, free = inventory(m)
    stop = 0xB29134
    # Alternate stack for the paused receiver. receive_scheduler uses 0x300BE000.
    m.receiver, m.delivered, m.incoming = True, False, [post]
    u.reg_write(a.UC_ARM_REG_R0, POST)
    u.reg_write(a.UC_ARM_REG_SP, 0x300EE000)
    u.reg_write(a.UC_ARM_REG_LR, 0x300EF001)
    u.emu_start(0x510241, stop, count=16000000)
    m.receiver = False
    assert u.reg_read(a.UC_ARM_REG_PC) == stop and m.delivered and not m.incoming
    saved = u.context_save()

    def still_running():
        assert m.read32(0x111F28) == 0x80000001 and m.read32(NP+60) == 1
        assert m.state()['source_lease'] == 1
        assert trace.posts == [POST_REQUEST] and trace.walks == [0x4DD84B]
        assert len(trace.entered) == len(trace.observer.transfers) == 1
        assert not trace.released and not trace.reset
        assert inventory(m) == (queue, free)

    still_running()
    receive_scheduler(m, post, POST)
    assert m.delivered and not m.incoming
    still_running()
    producers(m, frame, [4])
    updated = inventory(m)
    assert updated == (queue+[free[0]], free[1:])
    u.context_restore(saved)
    m.receiver, m.delivered, m.incoming = True, True, []
    u.emu_start(stop | 1, 0x300EF000, count=16000000)
    m.receiver = False
    assert u.reg_read(a.UC_ARM_REG_PC) == 0x510266 and not m.incoming
    return updated

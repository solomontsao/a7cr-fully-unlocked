"""Offline execution of the original RTOS message rings for CP colour tasks.

The harness chooses when a receiver runs. The CP itself serializes messages,
moves them through initialized kernel rings and loads each receiver's stack.
This is one modeled CPU. Non-RTOS service notifications remain external.
"""
import struct

from sd260_native_queue_support import AFFINITY_TIDS, POST_BODY, POST_REQUEST
from sd260_session import window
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
from tools.native_recipe.cp_lifecycle import STATE_VA
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_publication_ack_probe import HANDLE, NP, TARGETS, configure
from tools.native_recipe.cp_workers_probe import SNAPSHOT

SEND, RECEIVE, INIT = 0x5ECD9C, 0x5EDBB0, 0x5EC498
RING, DESCRIPTORS = 0x1B2E4CC, 0xEB00C4
TASKS = 0xEB0F00
QUEUES = (PARENT, SECONDARY, GAMMA, COLOUR, COLLECTOR, POST,
          *(t[0] for t in AUXILIARY.values()))


def ctrl(handle):
    assert 1 <= handle <= 90
    return RING + (handle-1)*40


class RingMachine(ComparatorMachine):
    native = False

    def init_rings(self):
        assert not self.native
        assert self.read32(0xEB459C) == 90
        assert not any(self.u.mem_read(RING, 90*40))
        self.kernel.call(INIT, thumb=False)
        for h in range(1, 91):
            c = ctrl(h)
            d = DESCRIPTORS+(h-1)*16
            assert self.read32(c) == self.read32(c+4) == c
            assert self.read32(c+8) == d
            assert self.read32(c+12) == self.read32(c+16) == c+12
            assert self.read32(c+20) == self.read32(d+12) != 0
            assert self.read32(c+24) == self.read32(d+8)
            assert not any(self.u.mem_read(c+28, 12))
        self.native = True
        self.sent = []
        self.taken = []
        self.task_runs = []
        self.pending = None
        self.send_sites = []
        self.full = []
        self.task = None
        self.notices = []
        self.watched = {}
        self.notification_accesses = []
        self.notification_hooks = []
        self.polling = False

    def ring(self, handle):
        c = ctrl(handle)
        data, free, read, write, count = struct.unpack('<5I', self.u.mem_read(c+20, 20))
        capacity = self.read32(self.read32(c+8)+8)
        assert free + 32*count == capacity and (read + 32*count) % capacity == write
        return data, free, read, write, count

    def _read_slot(self, handle, offset):
        start = self.ring(handle)[0]
        capacity = self.read32(self.read32(ctrl(handle)+8)+8)
        n = min(32, capacity-offset)
        raw = bytes(self.u.mem_read(start+offset, n)) + bytes(self.u.mem_read(start, 32-n))
        assert struct.unpack_from('<I', raw)[0] == 28
        return raw[4:]

    def _code(self, u, pc, size, unused):
        if self.native and pc in (SEND, RECEIVE):
            # Replace only LifecycleMachine's host transport with observation.
            # Do not write any register, payload, queue state or result.
            a = self.a
            h, p, n, lr = [u.reg_read(reg) for reg in (a.UC_ARM_REG_R0, a.UC_ARM_REG_R1,
                                                       a.UC_ARM_REG_R2, a.UC_ARM_REG_LR)]
            assert not self.read32(STATE_VA+64) and self.pending is None
            ring = self.ring(h)
            if self.polling:
                assert pc == RECEIVE and not ring[-1] and n == 0
                return
            if pc == SEND:
                assert n == 28
                raw = bytes(u.mem_read(p, n))
            else:
                assert self.receiver and ring[-1] and n == 0xFFFFFFFF
                raw = self._read_slot(h, ring[2])
            self.pending = (lr&~1, pc, h, p, ring, raw)
            return
        if self.native and self.pending and pc == self.pending[0]:
            _, op, h, p, previous, raw = self.pending
            self.pending = None
            result = u.reg_read(self.a.UC_ARM_REG_R0)
            data, free, read, write, count = self.ring(h)
            if op == SEND:
                if result:
                    assert result == 0xFFFFFFCE and free < 32 and self.ring(h) == previous
                    self.full.append((h, result))
                    return super()._code(u, pc, size, unused)
                assert count == previous[-1]+1 and read == previous[2]
                assert self._read_slot(h, previous[3]) == raw
                self.send_sites.append(data+previous[3]+4)
                self.sent.append((h, raw))
            else:
                assert result == 28, (h, result)
                assert count == previous[-1]-1 and write == previous[3]
                assert bytes(u.mem_read(p, result)) == raw
                self.taken.append((h, raw))
                self.delivered = True
        if self.native and pc == self.async_callback:
            identity, ptr, link = (u.reg_read(r) for r in (
                self.a.UC_ARM_REG_R0, self.a.UC_ARM_REG_R1, self.a.UC_ARM_REG_LR))
            item = self.allocations[ptr]
            assert item['state'] == 'allocated' and item['identity'] == identity
            data = bytes(u.mem_read(ptr, item['length']))
            result = super()._code(u, pc, size, unused)
            self.notices.append((self.task, identity, link, ptr, data, item['state']))
            return result
        return super()._code(u, pc, size, unused)

    def watch_messages(self):
        from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE

        def access(u, kind, addr, size, value, _):
            self.notification_accesses.append((self.task, kind, addr, size))

        before = len(self.watched)
        for _, _, _, ptr, data, state in self.notices:
            if state != 'queued' or ptr in self.watched:
                continue
            assert self.u.mem_read(ptr, len(data)) == data
            self.watched[ptr] = data
            self.notification_hooks.append(self.u.hook_add(
                UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, access, begin=ptr, end=ptr+len(data)-1))
        if len(self.watched) != before:
            self.u.ctl_flush_tb()

    def replay(self, queue, index):
        """Resubmit a captured record from its original, unchanged ring storage."""
        handle, raw = self.sent[index]
        assert handle == self.read32(queue+24)
        address = self.send_sites[index]
        assert self.u.mem_read(address, 28) == raw
        count = len(self.sent)
        ok = self.kernel.call(0x51013C, queue, address, *struct.unpack_from('<2I', raw, 20))
        assert len(self.sent) == count+ok
        assert not ok or self.sent[-1] == self.sent[index]
        return ok

    def poll_empty(self, queue):
        handle = self.read32(queue+24)
        state = self.ring(handle)
        assert not state[-1]
        self.polling = True
        try:
            result = self.kernel.call(RECEIVE, handle, self.kernel.base+0xD0000, 0, thumb=False)
        finally:
            self.polling = False
        assert result == 0xFFFFFFCE and self.ring(handle) == state

    def run_task(self, queue, *, stop=None):
        a, u = self.a, self.u
        tid, handle = self.read32(queue+20), self.read32(queue+24)
        entry = self.read32(queue+8)
        assert entry == 0x510241 and self.read32(queue+16) == queue
        assert self.ring(handle)[-1] and not self.incoming
        size, stack = struct.unpack('<2I', u.mem_read(TASKS+40*(tid-1)+16, 8))
        assert size and stack
        assert self.task is None
        self.task = tid
        self.receiver, self.delivered = True, False
        self.minimum_stack = stack+size
        u.reg_write(a.UC_ARM_REG_R0, queue)
        u.reg_write(a.UC_ARM_REG_SP, stack+size)
        u.reg_write(a.UC_ARM_REG_LR, 0x300EF001)
        u.emu_start(entry, stop or 0x300EF000, count=16000000)
        self.receiver, self.task = False, None
        assert self.delivered and not self.incoming and self.pending is None

        def finish():
            assert u.reg_read(a.UC_ARM_REG_PC) == 0x510266
            assert stack <= self.minimum_stack < stack+size
            self.task_runs.append((tid, handle, stack+size-self.minimum_stack))

        if stop is None:
            return finish()
        assert u.reg_read(a.UC_ARM_REG_PC) == stop
        saved, low = u.context_save(), self.minimum_stack

        def resume():
            assert not self.receiver and self.task is None
            u.context_restore(saved)
            self.receiver, self.delivered = True, True
            self.task, self.minimum_stack = tid, low
            u.emu_start(stop | 1, 0x300EF000, count=16000000)
            self.receiver, self.task = False, None
            finish()

        return resume


def start(session, data, raw, slot=4, parameter=21, *, machine_factory=None, after_load=None):
    assert 0 <= slot < 6 and parameter in (0, 21)
    session.verify(data, raw)

    class Loaded(RingMachine):
        def _load_initial(self, cp, image, parent_guard, patches):
            assert cp is session.cp and image is session.bundle.images['lifecycle']
            self.u.mem_write(CP_BASE, data)
            assert self.u.mem_read(CP_BASE, len(data)) == data

    j = JointFrames(session.cp, session.bundle, sd_bin=raw, ap_window=window(data),
                    machine_factory=machine_factory or Loaded, preloaded=True)
    m = j.machine
    if after_load is not None:
        after_load(m)
    m.extra_messages = []
    m.fixture['slot'] = slot
    _initialize(m)
    m.init_rings()
    assert not m.incoming and len(m.records) == 2
    if parameter == 21:
        install_profile21(m)
        profile_inputs(m, MASTER, SNAPSHOT)
    j.pool.call(0xADB6A2)
    request = prepare_comparator(m)

    interrupt(m, 0x1357)
    assert not m.read32(request) and m.state()['source_phase'] == 2
    assert len(m.sent) == 6
    m.run_task(PARENT)
    assert m.taken == m.sent[:1]
    assert len(m.sent) == 14 and m.state()['epoch'] == 1
    assert len({p for p, _ in m.extra_messages}) == len(m.extra_messages) == 4
    m.watch_messages()
    return j


def external_event(m, mask):
    assert m.kernel.call(0x5E9A4C, 0x3A, mask, thumb=False) == 0


def workers(m, *, reject_gamma=False, cancel=False):
    resume = m.run_task(GAMMA, stop=0x351788)
    assert m.state()['gamma'] == 3 and m.state()['colour'] == 2
    if cancel:
        assert m.call('nl_cancel', 1) == 1
        assert not m.call('nl_retire', 1)
    for i in range(3, 10):
        m.run_task(COLOUR if i == 5 else AUXILIARY[i][0])
        m.watch_messages()
    assert m.state()['gamma'] == 3 and m.state()['colour'] == 4
    prior_frees = len(m.free_results)
    m.reject_async = reject_gamma
    try:
        resume()
    finally:
        m.reject_async = False
    m.gamma_frees = m.free_results[prior_frees:]
    m.watch_messages()
    assert m.state()['gamma'] == m.state()['colour'] == 4
    for index in (1, 2, 4, 3, 5):
        if index == 3:
            external_event(m, 0xE0040)
        m.run_task(PARENT if index < 4 else SECONDARY)
    assert not m.state()['source_aux'] and m.read32(0x30640390+12) & 0x100
    external_event(m, 0x1000000)
    interrupt(m, 0x1359)
    assert len(m.sent) == 15


def collect(j, *, epoch=1):
    m = j.machine
    m.run_task(COLLECTOR)
    m.watch_messages()
    assert m.read32(NP+52) == epoch and m.selector() == m.gamma_selector()
    assert m.state()['source_lease'] == 1 and m.state()['source_committed']
    post = m.sent[-1]
    assert post[0] == m.read32(POST+24) == 0x41
    record = struct.unpack('<7I', post[1])
    assert record == (
        j.publication['np_post_callback'] | 1, 0, POST_BODY | 1, 0, POST_REQUEST, POST_REQUEST, 1,
    ), record
    frame = j.first_frame
    m.kernel.call(0x749C94, frame+DST, OWNER, MODE, 0)
    table = j.native if m.state()['native_only'] else j.grids[m.fixture['slot']]
    expected = compact_expansion_oracle(j.cp, table)
    assert j.pool.call('nf_frame_epoch', frame+DST) == epoch
    assert j.pool.payload(frame) == expected
    j.frames.append((frame, epoch, expected, m.read32(frame+0x33F4)))
    j.verify_retained()
    external_event(m, 0x8080)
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
    return snapshot

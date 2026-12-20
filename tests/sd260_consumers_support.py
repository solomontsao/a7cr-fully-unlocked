"""Task entry, ring polling boundaries and retained receiver contexts.

All scheduling and kernel backing storage are inputs to a single interpreter.
A receiver can wait on an empty queue or resume when a record exists. The
host selects a saved context, never sets a queue handle, stack message, result
or indirect target. The current kernel owner for callback work is the existing
single-task fixture. No physical dispatch, external OS service or ISP is run.
"""
import struct

from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_READ

from sd260_async_support import (
    QUEUES, RECEIVE, SEND, TASKS, ctrl, RingMachine, external_event, workers, start,
)
from sd260_native_queue_support import AFFINITY_TIDS, POST_BODY, POST_REQUEST
from test_native_cp_companions import COLLECTOR, POST
from tools.native_recipe.cp_joint_frames_probe import (
    DST, MODE, OWNER, compact_expansion_oracle,
)
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_publication_ack_probe import HANDLE, NP, TARGETS, configure

CURRENT, TABLE, OBJECT_START = 0x1B2F308, 0x1B2F930, 0xB4343A
TCB_INIT, ACTIVATE, TASK_ENTRY, RECEIVER = 0x5E8BC0, 0x5EF040, 0xB43400, 0x510240
AFTER_CALLBACK, SWITCH = 0x510266, 0x5F5928


class Consumers(RingMachine):
    def init_rings(self):
        super().init_rings()
        self.control, self.contexts, self.stacks = {}, {}, {}
        self.activations, self.starts, self.waits = [], [], []
        self.preparing = self.blocking = self.waking = False
        self.direct_send = self.waiting = None
        k = self.kernel
        self.owner = self.read32(k.base)
        self.blocks = [k.base] + [k.base+0x30000+i*4096 for i in (1, 2, 3)]
        # Expand the fixture's secondary CPU backing areas so their priority
        # queues do not overlap. All state is in the private kernel allocation.
        for i, block in enumerate(self.blocks[1:], 1):
            old = self.read32(CURRENT+4*i)
            assert old == k.base+0x100*i
            for offset in (0, 4):
                k.put(block+offset, self.read32(old+offset))
            k.put(CURRENT+4*i, block)
        for q in QUEUES:
            tid = self.read32(q+20)
            if not self.ready and tid in AFFINITY_TIDS:
                continue
            self.activate(tid, q)
            self.arm(tid, q)
        assert len(set(self.starts)) == len(self.starts) == (12 if self.ready else 10)
        self.watch_notifications()
        assert not self.sent and not self.taken
        assert len({s[0] for s in self.stacks.values()}) == len(self.starts)

    def activate(self, tid, queue):
        k = self.kernel
        task = self.read32(TABLE)+(tid-1)*88
        desc = TASKS+(tid-1)*40
        priority = self.read32(desc+12)
        assert self.read32(desc+8) == TASK_ENTRY+1
        assert not self.read32(TABLE+(tid-1)*4)
        for block in self.blocks:
            head = block+0x60+priority*8
            if not self.read32(head):
                assert not self.read32(head+4)
                k.put(head, head)
                k.put(head+4, head)
        k.put(TABLE+(tid-1)*4, task)
        k.put(task+8, desc)
        k.put(task+20, self.blocks[self.read32(desc+32)-1])
        k.call(TCB_INIT, task, thumb=False)
        assert self.u.mem_read(task+12, 3) == bytes([0, priority, priority])
        if not self.ready and queue is None:
            self.control[tid] = task
            return
        before = k.calls[hex(ACTIVATE)], k.calls["0x5e8bec"]
        if queue:
            assert k.call(OBJECT_START, queue) == 1
        else:
            # A kernel task made ready for an affinity request has no
            # demonstrated queue binding. Never invoke its unknown body.
            assert k.call(ACTIVATE, tid, thumb=False) == 0
        assert (k.calls[hex(ACTIVATE)], k.calls["0x5e8bec"]) == tuple(i+1 for i in before)
        assert self.u.mem_read(task+12, 3) == bytes([1, priority, priority])
        begin = self.read32(desc+20)
        top = self.read32(task+24)
        assert begin and top == begin+self.read32(desc+16)
        self.control[tid] = task
        self.activations.append(tid)
        if queue:
            self.stacks[tid] = (begin, top)

    def _code(self, u, pc, size, unused):
        if self.native:
            if self.blocking and pc == RECEIVE:
                return  # Native receive on an empty queue, outside the buffered observer.
            if (self.blocking and pc == SWITCH) or (self.waking and pc == self.return_to):
                u.emu_stop()
                return
            if self.waiting and self.direct_observe(u, pc):
                return
        if self.native and self.preparing:
            if pc == TASK_ENTRY:
                self.starts.append(self.preparing)
            elif pc == RECEIVER:
                assert u.reg_read(self.a.UC_ARM_REG_R0) == self.queue
            elif pc == RECEIVE:
                # Stop before a potentially blocking kernel call. On resumption
                # the original receive executes with no arguments rewritten.
                u.emu_stop()
                return
        if self.native and pc == self.async_callback:
            super()._code(u, pc, size, unused)
            self.handed_off()
            return
        return super()._code(u, pc, size, unused)

    def arm(self, tid, queue):
        a, u, k = self.a, self.u, self.kernel
        task = self.control[tid]
        descriptor = self.read32(task+8)
        assert self.read32(k.base) == self.read32(k.base+4) == self.owner
        before = u.context_save()
        # Select a ready task for the task-ID lookup, then restore the fixture's
        # shared owner at the pending-receive boundary.
        k.put(k.base, task)
        k.put(k.base+4, task)
        self.preparing, self.queue = tid, queue
        u.reg_write(a.UC_ARM_REG_R0, self.read32(descriptor+4))
        u.reg_write(a.UC_ARM_REG_SP, self.read32(task+24))
        u.reg_write(a.UC_ARM_REG_LR, k.return_pc | 1)
        u.emu_start(self.read32(descriptor+8), k.return_pc, count=50000)
        self.park(tid, queue)
        k.put(k.base, self.owner)
        k.put(k.base+4, self.owner)
        u.context_restore(before)

    def park(self, tid, queue):
        a, u = self.a, self.u
        assert self.preparing == tid and tid not in self.contexts
        assert u.reg_read(a.UC_ARM_REG_PC) == RECEIVE
        h = u.reg_read(a.UC_ARM_REG_R0)
        assert h == self.read32(queue+24)
        assert u.reg_read(a.UC_ARM_REG_R2) == 0xFFFFFFFF
        address = u.reg_read(a.UC_ARM_REG_R1)
        low, high = self.stacks[tid]
        assert low <= u.reg_read(a.UC_ARM_REG_SP) <= address <= high-28
        self.waits.append((tid, h, address))
        self.contexts[tid] = u.context_save()
        self.preparing = False

    def run_task(self, queue, *, stop=None):
        a, u, k = self.a, self.u, self.kernel
        tid, h = self.read32(queue+20), self.read32(queue+24)
        if tid not in self.stacks:
            assert not self.ready and tid in AFFINITY_TIDS
            return super().run_task(queue, stop=stop)
        low, high = self.stacks[tid]
        direct = self.waiting and queue == POST
        assert (direct or self.ring(h)[-1]) and not self.incoming and self.task is None
        u.context_restore(self.contexts.pop(tid))
        if not direct:
            assert u.reg_read(a.UC_ARM_REG_PC) == RECEIVE and u.reg_read(a.UC_ARM_REG_R0) == h
        assert self.read32(k.base) == self.owner
        self.task, self.receiver, self.delivered = tid, True, False
        self.minimum_stack = high
        entry = self.wake_post(tid, h) if direct else RECEIVE
        u.emu_start(entry, stop or k.return_pc, count=16000000)
        assert self.delivered and self.pending is None and not self.incoming

        def finish():
            assert u.reg_read(a.UC_ARM_REG_PC) == AFTER_CALLBACK
            assert low <= self.minimum_stack < high
            self.task_runs.append((tid, h, high-self.minimum_stack))
            self.receiver, self.delivered, self.task = False, False, None
            self.preparing, self.queue = tid, queue
            u.emu_start(AFTER_CALLBACK | 1, k.return_pc, count=5000)
            self.park(tid, queue)

        if not stop:
            return finish()
        assert u.reg_read(a.UC_ARM_REG_PC) == stop
        saved, stack_min = u.context_save(), self.minimum_stack
        self.receiver, self.task = False, None

        def resume():
            assert self.task is None and not self.receiver and tid not in self.contexts
            u.context_restore(saved)
            self.minimum_stack = stack_min
            self.task, self.receiver, self.delivered = tid, True, True
            u.emu_start(stop | 1, k.return_pc, count=16000000)
            finish()

        return resume

    def wait_for_post(self):
        """Start an empty receive, stopping just before the kernel switch.

        The host gives the collector a turn while the waiter is linked.
        Its real send can deliver directly to a waiting stack. There is no
        intermediate ring entry to copy or kernel success value to inject.
        """
        k, u, a = self.kernel, self.u, self.a
        tid, h = self.read32(POST+20), self.read32(POST+24)
        waiter = self.control[tid]
        saved = u.context_save()
        u.context_restore(self.contexts.pop(tid))
        assert u.reg_read(a.UC_ARM_REG_PC) == RECEIVE and not self.ring(h)[-1]
        self.destination = u.reg_read(a.UC_ARM_REG_R1)
        self.return_to = u.reg_read(a.UC_ARM_REG_LR) & ~1
        assert self.return_to == 0x510272
        k.put(k.base, waiter)
        k.put(k.base+4, waiter)
        self.blocking = True
        u.emu_start(RECEIVE, k.return_pc, count=50000)
        assert u.reg_read(a.UC_ARM_REG_PC) == SWITCH
        self.blocking = False
        self.contexts[tid] = u.context_save()
        assert self.u.mem_read(waiter+12, 1) == b'\x5a'
        assert self.read32(waiter+0x44) == ctrl(h)
        assert self.read32(waiter+0x48) == self.destination
        assert self.read32(ctrl(h)+12) == self.read32(ctrl(h)+16) == waiter
        assert self.read32(waiter) == self.read32(waiter+4) == ctrl(h)+12
        k.put(k.base, self.owner)
        k.put(k.base+4, self.owner)
        u.context_restore(saved)
        self.waiting = (tid, waiter, h, self.ring(h))
        self.direct_writes = set()

        def writes(cpu, kind, addr, n, value, _):
            assert self.task == self.read32(COLLECTOR+20) and self.direct_send
            self.direct_writes.update(range(addr, addr+n))

        self.stack_hook = u.hook_add(UC_HOOK_MEM_WRITE, writes, begin=self.destination,
                                     end=self.destination+27)
        u.ctl_flush_tb()

    def direct_observe(self, u, pc):
        a = self.a
        tid, waiter, h, ring = self.waiting
        if pc == SEND and u.reg_read(a.UC_ARM_REG_R0) == h:
            assert not self.direct_send and not self.pending
            assert u.reg_read(a.UC_ARM_REG_R2) == 28
            assert self.task == self.read32(COLLECTOR+20)
            src = u.reg_read(a.UC_ARM_REG_R1)
            self.direct_send = (u.reg_read(a.UC_ARM_REG_LR) & ~1, bytes(u.mem_read(src, 28)))
            return True  # The real SEND runs. Skip only RingMachine's buffered-send observer.
        if self.direct_send and pc == self.direct_send[0]:
            _, raw = self.direct_send
            self.direct_send = None
            assert not u.reg_read(a.UC_ARM_REG_R0) and self.ring(h) == ring
            assert self.read32(ctrl(h)+12) == self.read32(ctrl(h)+16) == ctrl(h)+12
            assert u.mem_read(waiter+12, 1) == b'\1' and self.read32(waiter+36) == 28
            assert u.mem_read(self.destination, 28) == raw
            assert self.direct_writes == set(range(self.destination, self.destination+28))
            self.sent.append((h, raw))
            self.send_sites.append(None)  # No ring slot, never a replay source.
        return False

    def wake_post(self, tid, h):
        k, u, a = self.kernel, self.u, self.a
        expected_tid, waiter, handle, ring = self.waiting
        assert tid == expected_tid and h == handle and self.ring(h) == ring
        u.hook_del(self.stack_hook)
        k.put(k.base, waiter)
        k.put(k.base+4, waiter)
        assert u.reg_read(a.UC_ARM_REG_PC) == SWITCH
        self.waking = True
        u.emu_start(SWITCH, k.return_pc, count=50000)
        self.waking = False
        assert u.reg_read(a.UC_ARM_REG_PC) == self.return_to
        assert u.reg_read(a.UC_ARM_REG_R0) == 28
        raw = bytes(u.mem_read(self.destination, 28))
        assert (h, raw) == self.sent[-1]
        self.taken.append((h, raw))
        self.waiting, self.delivered = None, True
        k.put(k.base, self.owner)
        k.put(k.base+4, self.owner)
        return self.return_to | 1


    def bindings(self):
        return [self.blocks.index(self.read32(self.control[tid]+20))+1
                for tid in AFFINITY_TIDS]

    def watch_notifications(self):
        # Sender-side writes and later accesses are captured by one observer
        # on the two allocator regions used by the fixture. No test memcpy.
        self.authored_bytes = set()
        self.in_flight = {}
        self.before_handoff = []
        self.after_handoff = []
        self.regions = ((0x1C70000, 0x1C80000), (0x1E10000, 0x1E20000))

        def memory(u, kind, addr, size, value, _):
            if kind != UC_MEM_READ:
                self.authored_bytes.update((self.task, x) for x in range(addr, addr+size))
            for ptr, count in self.in_flight.items():
                if ptr < addr+size and addr < ptr+count:
                    self.after_handoff.append((self.task, kind, addr, size))

        for begin, end in self.regions:
            self.notification_hooks.append(self.u.hook_add(
                UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, memory, begin=begin, end=end-1))
        self.u.ctl_flush_tb()

    def handed_off(self):
        tid, identity, _, ptr, data, state = self.notices[-1]
        assert tid == self.task and ptr not in self.in_flight
        assert any(lo <= ptr <= hi-len(data) for lo, hi in self.regions)
        written = sum((tid, x) in self.authored_bytes for x in range(ptr, ptr+len(data)))
        assert written and identity == self.allocations[ptr]['identity']
        self.before_handoff.append(written)
        if state == 'queued':
            self.in_flight[ptr] = len(data)
        else:
            assert state == 'transport_rejected'


def tick(m, value):
    """The same injected comparator event, using separate CPU blocks."""
    m.write32(0xF4830004, 1)
    m.write32(0xF4830020, value)
    fields = [p+0x40 for p in m.blocks]
    old = [m.read32(addr) for addr in fields]
    for addr in fields:
        m.write32(addr, 1)
    try:
        m.call(0x7A775E, 0, count=1000000)
    finally:
        for addr, before in zip(fields, old, strict=True):
            m.write32(addr, before)


def schedule(session, data, raw, *, cancel=False, all_ready=False):
    from unittest.mock import patch
    import sd260_async_support as schedule_inputs

    class Loaded(Consumers):
        ready = all_ready
        def _load_initial(self, cp, image, parent_guard, patches):
            assert cp is session.cp and image is session.bundle.images['lifecycle']
            self.u.mem_write(CP_BASE, data)
            assert self.u.mem_read(CP_BASE, len(data)) == data

    # Only the externally injected ticks need larger, disjoint CPU areas.
    with patch.object(schedule_inputs, 'interrupt', tick):
        j = start(session, data, raw, machine_factory=Loaded)
        workers(j.machine, cancel=cancel)
    return j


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
    _, _, _, snapshot = configure(j)
    m.write32(HANDLE+0x184, TARGETS[0])
    return snapshot


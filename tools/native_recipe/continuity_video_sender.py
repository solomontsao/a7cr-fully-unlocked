"""Original notification sender up to, but not through, platform submission.

This is a two-input diagnostic exercise. The CPU sees the declared low
or high input on a private interpreter page. No actual GPIO, interrupt,
DMA, transfer result or hardware availability is modeled.
"""
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE

from .continuity_video import TASKS, TABLE, words, task_name, MigrationSchedule

PORT = 0xF102E000
READY = 0x1A7D820
PEEK, POP, SUBMIT = 0xBEEF00, 0xBEEED2, 0xBEE5AA


class SenderSchedule(MigrationSchedule):
    """Isolated sender exercise without unrelated runnable migration tasks."""
    def prepare(self):
        m = self.m
        for cpu, block in enumerate(m.blocks, 1):
            assert not m.read32(block+0x4C)
            m.kernel.put(block+0x4C, cpu)
        self.hooks.append(m.u.hook_add(UC_HOOK_CODE, self.observe,
                                       begin=0x5E0000, end=0x615000))
        m.u.ctl_flush_tb()

    def wait_for_empty(self, cpu):
        """Park consumers which are still marked runnable on the sender CPU."""
        m, u, a = self.m, self.u, self.a
        block = m.blocks[cpu-1]
        previous = u.context_save()
        parked = []
        for tid, task in m.control.items():
            if m.read32(task+20) != block:
                continue
            assert u.mem_read(task+12, 1) == b'\x01'
            self.select(cpu, tid, task)
            if not m.read32(block+12):
                assert not m.kernel.call(0x5E5268, 0, thumb=False)
            assert m.read32(block+12) == 1
            u.context_restore(m.contexts[tid])
            assert u.reg_read(a.UC_ARM_REG_PC) == 0x5EDBB0
            handle = u.reg_read(a.UC_ARM_REG_R0)
            assert not m.ring(handle)[-1]
            dst = u.reg_read(a.UC_ARM_REG_R1)
            m.blocking = True
            try:
                self.execute(0x5EDBB0, 0x5F5928)
            finally:
                m.blocking = False
            assert u.mem_read(task+12, 1) == b'\x5a'
            assert m.read32(task+0x44) == 0x1B2E4CC + (handle-1)*40
            assert m.read32(task+0x48) == dst
            m.contexts[tid] = u.context_save()
            parked.append(tid)
        u.context_restore(previous)
        return parked


def run_sender(schedule, *, ready_input):
    if type(ready_input) is not bool:
        raise TypeError('Boolean fixture input required')
    m, u, a = schedule.m, schedule.u, schedule.a
    k = m.kernel
    transport = m.notification_queues
    transport.verify()
    assert not m.read32(READY)
    channel = next(i for i in (0, 1) if transport.heads[2*i] in transport.handles)
    head = transport.heads[2*channel]
    expected = transport.handles[head]
    ptr = expected[0]
    assert len(expected) >= 2 and m.read32(head) == ptr-64
    cpu, tid = 3+channel, 195+channel*5
    desc = TASKS + 40*(tid-1)
    task = m.read32(TABLE) + 88*(tid-1)
    block = m.blocks[cpu-1]
    assert words(m, desc+8, 3) == (0xBEE72D, 34, 8192)
    assert words(m, desc+32, 2) == (cpu, 1 << (cpu-1))
    priority = block+0x60+8*m.read32(desc+12)
    assert not m.read32(TABLE+4*(tid-1))
    if not m.read32(priority):
        assert not m.read32(priority+4)
        k.put(priority, priority)
        k.put(priority+4, priority)
    k.put(TABLE+4*(tid-1), task)
    k.put(task+8, desc)
    k.put(task+20, block)
    k.call(0x5E8BC0, task, thumb=False)
    assert not k.call(0x5EF040, tid, thumb=False)
    assert u.mem_read(task+12, 3) == b'\x01\x22\x22'
    assert m.read32(task+24) == m.read32(desc+20)+8192
    waiting = schedule.wait_for_empty(cpu)
    assert m.read32(block+4) == task, (hex(task), [hex(x) for x in words(m, block, 2)], waiting)
    schedule.logical = 1
    # External comparison input only. Run the caller's own pin selection,
    # branching, readiness handler and wake operations, stopping before its
    # epilogue. The host never writes READY or the event flags.
    u.mem_map(PORT, 4096)
    if ready_input:
        m.write32(PORT+16, 4)
    reads, writes, calls = [], [], []

    def input_access(cpu, kind, addr, n, value, _):
        reads.append((cpu.reg_read(a.UC_ARM_REG_PC), addr, n))

    def trace_ready(cpu, kind, addr, n, value, _):
        writes.append((cpu.reg_read(a.UC_ARM_REG_PC), addr, n, value))

    def trace(cpu, pc, n, _):
        calls.append((pc, cpu.reg_read(a.UC_ARM_REG_R0)))

    hooks = [u.hook_add(UC_HOOK_MEM_READ, input_access, begin=PORT, end=PORT+4095),
             u.hook_add(UC_HOOK_MEM_WRITE, trace_ready, begin=READY, end=READY)]
    hooks += [u.hook_add(UC_HOOK_CODE, trace, begin=pc, end=pc)
              for pc in (0x56C3F4, 0x56C458, 0x56C45C, 0x56C464, 0x56C468, PEEK, POP)]
    try:
        schedule.execute(0x56AB79, 0x56AB88)
        assert reads == [(0xBF71D0, PORT, 4), (0xBF7228, PORT+16, 4)]
        assert writes == ([(0x56C8F8, READY, 1, 1)] if ready_input else [])
        assert m.read32(READY) == int(ready_input)
        schedule.select(cpu, tid, task)
        if not m.read32(block+12):
            assert not k.call(0x5E5268, 0, thumb=False)
        assert m.read32(block+12) == 1
        u.reg_write(a.UC_ARM_REG_R0, m.read32(desc+4))
        u.reg_write(a.UC_ARM_REG_SP, m.read32(task+24))
        stop = SUBMIT if ready_input else 0x56C456
        try:
            if ready_input:
                schedule.execute(m.read32(desc+8), stop)
            else:
                schedule.execute(m.read32(desc+8), 0x56C464)
                schedule.execute(0x56C465, stop)
        except AssertionError as error:
            raise AssertionError((hex(u.reg_read(a.UC_ARM_REG_LR)), calls,
                                  [hex(p) for p in words(m, block, 2)])) from error
        assert calls[0] == (0x56C3F4, channel) and calls[1][0] == 0x56C458
        assert calls[2][0] == 0x56C45C and calls[3] == (0x56C464, int(ready_input))
        if ready_input:
            assert calls[-2:] == [(PEEK, head), (POP, head)]
            assert m.read32(head) == expected[1]-64
            assert m.read32(head+4) == expected[-1]-64
            vec = u.reg_read(a.UC_ARM_REG_R0)
            assert m.read32(desc+20) <= vec <= m.read32(task+24)-72
            assert (u.reg_read(a.UC_ARM_REG_R1), u.reg_read(a.UC_ARM_REG_R2)) == (3, 1)
            assert words(m, vec, 2) == (ptr-64, 0)
            assert [m.read32(vec+24*i+16) for i in range(3)] == [32, 4, 4]
        else:
            assert len(calls) == 4
            transport.verify()
        assert m.allocations[ptr]['state'] == 'allocated'
        assert all(m.u.mem_read(p, len(data)) == data for p, data in m.watched.items())
        return dict(sender=tid, sender_name=task_name(m,tid), channel=channel,
                    gpio_test_input=ready_input, observed_ready=int(ready_input),
                    wait_returned=True, consumers_parked=waiting,
                    observed_calls=[hex(p) for p,_ in calls],
                    dequeued=int(ready_input), first_descriptor_bytes=[32,4,4] if ready_input else [],
                    linked_before=sum(len(v) for v in transport.handles.values()),
                    stop_pc=hex(stop), submit_executed=False, physical_io=False,
                    peer_receipt=False, resources_returned=False)
    finally:
        for hook in hooks:
            u.hook_del(hook)

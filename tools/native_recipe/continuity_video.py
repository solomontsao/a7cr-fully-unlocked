"""Bounded CP application replay, including the original migration managers.

Only for the existing R2 colour CPU fixture. One interpreter switches saved
task contexts. Logical processor IDs, pending-task scheduling and kernel
storage are explicit test inputs. No result is provided to an RTOS call.
"""
import struct

from unicorn import UcError, UC_HOOK_CODE, UC_HOOK_MEM_WRITE


TASKS, NAMES, TABLE = 0xEB0F00, 0xEB3EF8, 0x1B2F930
QUEUE_MAP, QUEUES, INITIALIZE = 0x1B2FD8C, 0xEAE114, 0x5F9A24
MANAGER, SEND, RECEIVE = 0x606964, 0x5F9C44, 0x5FABE8
MIGRATE, WAKE, SLEEP = 0x5EED94, 0x5F3674, 0x5F3258
REQUEST, RETURN, READY, SWITCH = 0x59D276, 0x59D27A, 0x606BD8, 0x5F5928
POST = 156
ORDER = (75, 85, 169, 166, 94, 168, 107)
NATIVE_NAMES = ('CAM_AWB', 'CAM_AE', 'CAM_ZPD_PRIOR', 'CAM_ZPD',
                'CAM_AF_SMP', 'CAM_ZPD_WORK', 'CAM_LIF')
# Queue constructor entry, receiver object, by-value ring handle. The first
# three ZPD receivers share a constructor, invoked only once.
EXTRA_RECEIVERS = {
    169: (0xB5F1A4, 0x1A72CF8, 76),
    166: (0xB5F1A4, 0x1A72C78, 73),
    94:  (0xA41756, 0x19EBD5C, 29),
    168: (0xB5F1A4, 0x1A72CB8, 75),
    107: (0xA968B8, 0x1A03008, 42),
}


def arm_receivers(m):
    """Run each original object constructor and stop at its first receive."""
    for entry in dict.fromkeys(row[0] for row in EXTRA_RECEIVERS.values()):
        m.call(entry)
    for tid, (_, obj, handle) in EXTRA_RECEIVERS.items():
        assert words(m, obj, 7) == (0x74CC7B, 0, 0x510241, 0, obj, tid, handle)
        assert not m.ring(handle)[-1]
        m.activate(tid, obj)
        m.arm(tid, obj)
        assert m.waits[-1][:2] == (tid, handle)


def words(m, addr, n):
    return struct.unpack('<%dI' % n, m.u.mem_read(addr, 4*n))


def task_name(m, tid):
    ptr = m.read32(NAMES + 4*(tid-1))
    return bytes(m.u.mem_read(ptr, 32)).split(b'\x00', 1)[0].decode('ascii')


class MigrationSchedule:
    """Consume POST's own requests from the native pointer queues.

    The sender owns each 20-byte request on its stack until the service
    completes the request and wakes it. Entries and stack ranges come from
    each static task descriptor. In particular the queue is selected by
    the target's current processor, *not* its requested destination.
    """
    def __init__(self, m):
        if not __debug__:
            raise RuntimeError('Instruction replay needs assertions')
        self.m, self.u, self.a = m, m.u, m.a
        self.logical = 1
        self.cpu_reads = [0]*4
        self.rows, self.writes, self.starts, self.managers = [], [], [], {}
        self.hooks = []
        self.request = None
        self.tid = POST
        self.calls = []
        self.blocks_observed = []
        self.boundary = None
        assert tuple(task_name(m, t) for t in ORDER) == NATIVE_NAMES
        assert all(m.read32(m.control[t]+8) == TASKS+(t-1)*40 for t in (POST, *ORDER))
        self.prepare()

    def prepare(self):
        m, k, u = self.m, self.m.kernel, self.u
        assert m.read32(0xEB4554) == 6
        assert words(m, 0x606BF4, 4) == (1, 2, 3, 4)
        assert m.read32(m.control[POST]+20) == k.base
        assert not any(u.mem_read(QUEUE_MAP, 24))
        for i in range(6):
            # Empty control-block storage only. Native initializer supplies
            # list heads, descriptors, counts and offsets.
            c = k.base + 0x37000 + 32*i
            assert not any(u.mem_read(c, 32))
            k.put(QUEUE_MAP+4*i, c)
        k.call(INITIALIZE, thumb=False)
        for i in range(6):
            c = m.read32(QUEUE_MAP + 4*i)
            assert words(m, c, 8) == (c, c, QUEUES+12*i, c+12, c+12, 0, 0, 0)
        for cpu, block in enumerate(m.blocks, 1):
            assert not m.read32(block+0x4C)
            k.put(block+0x4C, cpu)
            tid = 273 + cpu
            desc = TASKS + 40*(tid-1)
            first, count, entry, priority, size, base, _, _, core, mask = words(m, desc, 10)
            assert task_name(m, tid) == 'MIG_MNG_TSK%d' % cpu
            assert (first, count, entry, priority, size, core, mask) == (
                0, cpu, MANAGER, 0, 8192, cpu, 1 << (cpu-1))
            assert words(m, QUEUES+12*(cpu-1), 2) == (0, 16)
            assert not m.read32(TABLE+4*(tid-1))
            task = m.read32(TABLE) + (tid-1)*88
            head = block+0x60
            if not m.read32(head):
                assert not m.read32(head+4)
                k.put(head, head)
                k.put(head+4, head)
            k.put(TABLE+4*(tid-1), task)
            k.put(task+8, desc)
            k.put(task+20, block)
            k.call(0x5E8BC0, task, thumb=False)
            assert not k.call(0x5EF040, tid, thumb=False)
            assert words(m, task+24, 1) == (base+size,)
            assert u.mem_read(task+12, 3) == b'\1\0\0'
            self.managers[cpu] = (task, desc, None)
        self.initial = u.context_save()
        self.hooks.append(u.hook_add(UC_HOOK_CODE, self.observe, begin=REQUEST, end=0x615000))
        lo, hi = m.stacks[POST]
        self.hooks.append(u.hook_add(UC_HOOK_MEM_WRITE, self.store, begin=lo, end=hi-1))
        u.ctl_flush_tb()

    def observe(self, u, pc, size, unused):
        a = self.a
        if self.boundary == pc:
            u.emu_stop()
            return
        if size == 4 and not u.reg_read(a.UC_ARM_REG_CPSR) & 0x20:
            word = self.m.read32(pc)
            if word & 0xFFFF0FFF == 0xEE100FB0:
                # MPIDR is a host-provided logical core identity. No service
                # return, task assignment or completion flag is injected.
                dst = (word >> 12) & 15
                assert dst <= 12
                self.cpu_reads[self.logical-1] += 1
                u.reg_write(getattr(a, 'UC_ARM_REG_R%d' % dst), self.logical-1)
                u.reg_write(a.UC_ARM_REG_PC, pc+4)
                return
        if pc in (SEND, RECEIVE, MIGRATE, WAKE, SLEEP):
            args = tuple(u.reg_read(r) for r in (a.UC_ARM_REG_R0, a.UC_ARM_REG_R1))
            self.calls.append((pc, self.logical, self.tid, *args))
            if pc == SEND:
                assert self.request is None
                self.request = args[1]
                lo, hi = self.m.stacks[POST]
                assert lo <= self.request <= hi - 20
        if pc in (0x605E54, 0x605F88):
            raise AssertionError('Unexpected diagnostic at %x' % u.reg_read(a.UC_ARM_REG_LR))

    def store(self, u, kind, addr, size, value, unused):
        if self.request and self.request <= addr < self.request+20:
            self.writes.append((u.reg_read(self.a.UC_ARM_REG_PC), addr-self.request, size, value))

    def execute(self, start, end):
        u, a = self.u, self.a
        self.boundary = end
        try:
            # A previously compiled block can include a new stop PC. Flush
            # translated blocks when changing one-shot stop boundaries.
            u.ctl_flush_tb()
            u.emu_start(start, end, count=50000)
        except UcError as error:
            raise AssertionError((hex(start), hex(end), hex(u.reg_read(a.UC_ARM_REG_PC)),
                                  self.rows, self.calls[-5:])) from error
        finally:
            self.boundary = None
        pc = u.reg_read(a.UC_ARM_REG_PC)
        assert pc == end, (hex(start), hex(pc), hex(end))
        return u.reg_read(a.UC_ARM_REG_R0)

    def select(self, cpu, tid, task):
        self.logical, self.tid = cpu, tid
        m = self.m
        block = m.blocks[cpu-1]
        assert m.read32(task+20) == block
        m.kernel.put(block, task)
        m.kernel.put(block+4, task)

    def service(self, cpu, target, destination):
        m, u, a = self.m, self.u, self.a
        task, desc, context = self.managers[cpu]
        sender = u.context_save()
        old = words(m, m.blocks[cpu-1], 2)
        self.select(cpu, 273+cpu, task)
        if context is None:
            u.context_restore(self.initial)
            if not m.read32(m.blocks[cpu-1]+12):
                assert not m.kernel.call(0x5E5268, 0, thumb=False)
                assert m.read32(m.blocks[cpu-1]+12) == 1
            u.reg_write(a.UC_ARM_REG_R0, m.read32(desc+4))
            u.reg_write(a.UC_ARM_REG_SP, m.read32(task+24))
            self.execute(m.read32(desc+8), RECEIVE)
            self.starts.append(273+cpu)
        else:
            u.context_restore(context)
            assert u.reg_read(a.UC_ARM_REG_PC) == RECEIVE
        assert u.reg_read(a.UC_ARM_REG_R0) == cpu
        ptr = u.reg_read(a.UC_ARM_REG_R1)
        assert m.read32(desc+20) <= ptr <= m.read32(task+24)-4
        assert not self.execute(RECEIVE, 0x6069D0)
        assert m.read32(ptr) == self.request
        assert self.execute(0x6069D0, MIGRATE) == target
        assert u.reg_read(a.UC_ARM_REG_R1) == destination
        assert self.execute(MIGRATE, 0x606A44) == 0
        assert self.execute(0x606A44, WAKE) == POST
        assert self.writes == [(0x606A48, 12, 4, 0), (0x606A4C, 16, 4, 1)]
        assert self.execute(WAKE, 0x606A60) == 0
        self.execute(0x606A60, RECEIVE)
        self.managers[cpu] = (task, desc, u.context_save())
        for i, pointer in enumerate(old):
            m.kernel.put(m.blocks[cpu-1] + 4*i, pointer)
        self.logical, self.tid = 1, POST
        u.context_restore(sender)

    def run(self, *, parked=False):
        """Enter with POST stopped at its first original migration call."""
        m, u, a = self.m, self.u, self.a
        assert u.reg_read(a.UC_ARM_REG_PC) == REQUEST
        self.select(1, POST, m.control[POST])
        for index, target in enumerate(ORDER):
            if index:
                self.execute(RETURN | 1, REQUEST)
            assert u.reg_read(a.UC_ARM_REG_R0) == target
            dest = u.reg_read(a.UC_ARM_REG_R1)
            assert dest == m.read32(0xEA51A4+16*(6-index))
            task = m.control[target]
            cpu = m.blocks.index(m.read32(task+20))+1
            c = m.read32(QUEUE_MAP + (cpu-1)*4)
            pending, head, tail = words(m, c+20, 3)
            assert not pending and head == tail
            ring = m.read32(m.read32(c+8)+8)
            self.writes.clear()
            assert self.execute(REQUEST | 1, READY) == 0
            assert self.request and words(m, self.request, 5) == (target, dest, POST, 0xFFFFFFFB, 0)
            assert words(m, c+20, 3) == (1, head, (tail+1)%16)
            assert m.read32(ring+4*tail) == self.request
            assert m.state()['source_lease'] == 1
            if parked:
                self.execute(READY, SWITCH)
                assert u.mem_read(m.control[POST]+12, 1) == b'\x0a'
                assert words(m, self.request, 5) == (target, dest, POST, 0xFFFFFFFB, 0)
                assert m.state()['source_lease'] == 1
            self.service(cpu, target, dest)
            assert words(m, c+20, 3) == (0, (head+1)%16, (tail+1)%16)
            assert words(m, self.request, 5) == (target, dest, POST, 0, 1)
            assert m.blocks.index(m.read32(task+20))+1 == dest
            if parked:
                assert u.mem_read(m.control[POST]+12, 1) == b'\1'
                assert not m.read32(m.control[POST]+36)
                assert u.reg_read(a.UC_ARM_REG_PC) == SWITCH
                # Host selects the now-ready original task. The original
                # switch and post-wait load still execute in the interpreter.
                self.select(1, POST, m.control[POST])
                self.blocks_observed.append(target)
            assert self.execute(SWITCH if parked else READY, RETURN) == 0
            assert m.state()['source_lease'] == 1
            self.rows.append((target, cpu, dest, 273+cpu))
            self.request = None
        m.kernel.put(m.blocks[0], m.owner)
        m.kernel.put(m.blocks[0]+4, m.owner)
        return self.rows

    def close(self):
        for hook in self.hooks:
            self.u.hook_del(hook)
        self.u.ctl_flush_tb()

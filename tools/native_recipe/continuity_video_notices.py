"""Original CP send registration and linked notification queues in RAM.

Use only in a fresh R2 interpreter before the first instrumented send.
The fixture has no peer. Do not advance a real outbound consumer, notify
the AP, invent an acknowledgment, or free queued allocations.
"""
from .continuity_video import words


REGISTRATION = 0x1A7D718
TABLE = 0x11D648C
CALLBACK = 0xBEDFCE
ENQUEUE = 0xBEEC24
LINK = 0xBEEE90


class NotificationQueues:
    def __init__(self, m):
        self.m, self.pending, self.handles = m, None, {}
        self.trace = []
        assert m.read32(REGISTRATION) == 0x30310000
        assert m.read32(0x30310000) == m.async_callback | 1
        # Private local queue storage for the original initializers.
        m.u.mem_map(0x3F80000, 0x80000)
        assert m.kernel.call(0xBEDFC2) == 0 and not m.read32(REGISTRATION)
        m.kernel.call(0xBEE434)
        m.kernel.call(0xBEEAD6)
        assert m.kernel.call(0xBEDFAE) == 0 and m.read32(REGISTRATION) == TABLE
        assert m.read32(TABLE) == CALLBACK | 1
        self.heads = tuple(0x1748028+160*i+72*j+56 for i in range(2) for j in range(2))
        assert all(words(m, head, 2) == (0, 0) for head in self.heads)

    def observe(self, pc):
        m, u, a = self.m, self.m.u, self.m.a
        if pc == m.async_callback:
            raise AssertionError('Unexpected synthetic send')
        if pc == CALLBACK:
            assert self.pending is None
            identity, ptr, link = (u.reg_read(r) for r in (a.UC_ARM_REG_R0, a.UC_ARM_REG_R1,
                                                           a.UC_ARM_REG_LR))
            item = m.allocations[ptr]
            assert item['identity'] == identity and item['state'] == 'allocated'
            raw = bytes(u.mem_read(ptr, item['length']))
            self.pending = (m.task, identity, link, ptr, raw)
            self.trace.append((pc, m.task))
            self.channel = self.head = None
        if not self.pending:
            return
        task, identity, link, ptr, raw = self.pending
        assert task == m.task
        if pc == ENQUEUE:
            assert self.channel is None
            assert u.reg_read(a.UC_ARM_REG_R2) == ptr-64
            assert words(m, ptr-64, 4) == (ptr, 0, len(raw), identity)
            self.channel = u.reg_read(a.UC_ARM_REG_R0)
            assert self.channel in (0, 1)
            self.trace.append((pc, task))
        if pc == LINK:
            assert self.channel is not None
            self.head = u.reg_read(a.UC_ARM_REG_R0)
            assert self.head == self.heads[2*self.channel]
            assert u.reg_read(a.UC_ARM_REG_R1) == ptr-64
            self.trace.append((pc, task))
        if pc == link & ~1:
            assert u.reg_read(a.UC_ARM_REG_R0) == 0 and self.head in self.heads
            assert bytes(u.mem_read(ptr, len(raw))) == raw
            self.handles.setdefault(self.head, []).append(ptr)
            self.verify()
            m.notices.append((*self.pending, 'queued'))
            if task == 147:
                m.extra_messages.append((ptr, raw))
            m.handed_off()
            self.pending = None

    def verify(self):
        m = self.m
        for head in self.heads:
            first, last = words(m, head, 2)
            expected = self.handles.get(head, [])
            for ptr in expected:
                assert first == ptr-64 and m.read32(first) == ptr
                assert m.allocations[ptr]['state'] == 'allocated'
                first = m.read32(first+28)
            assert not first and last == (expected[-1]-64 if expected else 0)

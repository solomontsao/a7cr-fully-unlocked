"""Host FIFO for the twelve records written by queue_callbacks.

Only the named producers and the colour callback bodies run in the CP.
List removal, delivery order, free-list return and handling of the two
unrelated jobs are test inputs. No native dequeue task is supplied.
"""
from tools.native_recipe.cp_publication_ack_probe import PRIMARY, queue_callbacks

HEAD, STRIDE, CAPACITY = 0x1A688C4, 40, 12
WRAPPER, OTHER = 0xB2B310, 0xB2F4A8


class ColourQueue:
    def __init__(self, j, frame):
        self.m = m = j.machine
        self.pool = m.kernel.base + 0xB0000
        self.start = m.kernel.base + 0xC0000
        self.nodes = {self.start + STRIDE*i for i in range(CAPACITY)}
        self.held = {}
        self.original = queue_callbacks(j, frame)
        # Use the builder inventory only as an oracle. Delivery never indexes it.
        chain = self.check()
        assert len(chain) == CAPACITY and len(self.original) == 10
        assert [n+8 for n in chain if m.read32(n+16) == PRIMARY+1] == [
            r['descriptor'] for r in self.original]
        assert sum(m.read32(n+16) == OTHER+1 for n in chain) == 2

    def check(self):
        """Check every link and the partition between queued, held and free."""
        m = self.m
        assert m.read32(HEAD+12) == self.pool
        available = self.nodes - self.held.keys()
        for node, desc in self.held.items():
            assert m.u.mem_read(node+8, STRIDE-8) == desc
        chain = []
        prev, node = HEAD, m.read32(HEAD)
        while node != HEAD:
            assert node in available and m.read32(node+4) == prev
            available.remove(node)
            chain.append(node)
            prev, node = node, m.read32(node)
        assert m.read32(HEAD+4) == prev and len(chain) == m.read32(HEAD+8)
        assert len(available) == m.read32(self.pool+8)
        node = m.read32(self.pool)
        while node:
            assert node in available
            available.remove(node)
            node = m.read32(node)
        assert not available
        return chain

    def take(self):
        m = self.m
        if not self.check():
            return None
        node = m.read32(HEAD)
        nxt = m.read32(node)
        m.write32(HEAD, nxt)
        m.write32(nxt+4, HEAD)
        m.write32(HEAD+8, m.read32(HEAD+8)-1)
        self.held[node] = bytes(m.u.mem_read(node+8, STRIDE-8))
        self.check()
        return node+8

    def release(self, descriptor):
        self.check()
        m = self.m
        node = descriptor-8
        self.held.pop(node)
        m.write32(node, m.read32(self.pool))
        m.write32(self.pool, node)
        m.write32(self.pool+8, m.read32(self.pool+8)+1)
        self.check()

    def append_colour(self, frame):
        """Replay the one-record kind-4 producer on the existing free list."""
        m = self.m
        u, a = m.u, m.a
        stack = m.kernel.base + 0xD0000
        old = self.check()
        node = m.read32(self.pool)
        assert node in self.nodes
        for r in range(12):
            u.reg_write(getattr(a, 'UC_ARM_REG_R'+str(r)), {2: frame, 3: 4}.get(r, 0))
        u.reg_write(a.UC_ARM_REG_SP, stack)
        u.mem_write(stack, bytes(256))
        u.emu_start(0x4C61AD, 0x4C61CE+4, count=300000)
        assert u.reg_read(a.UC_ARM_REG_PC) == 0x4C61CE+4
        assert u.reg_read(a.UC_ARM_REG_SP) == stack
        u.mem_write(stack, b'\xa5'*256)
        assert self.check() == old + [node]
        d = node + 8
        assert m.read32(d) == WRAPPER+1 and m.read32(d+8) == PRIMARY+1
        assert m.read32(d+20) == frame and m.read32(d+24) == 4
        return d


class ReaderTrace:
    """Distinguish entering PRIMARY directly from reading a queued callback."""
    def __init__(self, queue):
        from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ
        from tools.native_recipe.cp_upload_receipt_probe import UploadTrace
        self.m = queue.m
        u = self.m.u
        self.events = []
        self.hooks = [u.hook_add(UC_HOOK_CODE, self._entry, begin=pc, end=pc)
                      for pc in (WRAPPER, PRIMARY)]
        self.hooks.append(u.hook_add(UC_HOOK_MEM_READ, self._read, begin=queue.start,
                                     end=queue.start + CAPACITY*STRIDE - 1))
        self.stores = UploadTrace(u)
        u.ctl_flush_tb()

    def _entry(self, u, pc, size, _):
        a = self.m.a
        self.events.append((pc, u.reg_read(a.UC_ARM_REG_R0), u.reg_read(a.UC_ARM_REG_R1)))

    def _read(self, u, access, addr, size, value, _):
        self.events.append(('read', addr, size))

    def clear(self):
        self.events.clear()
        self.stores.clear()

    def close(self):
        self.stores.close()
        for hook in self.hooks:
            self.m.u.hook_del(hook)

    def expected(self, descriptor):
        m = self.m
        assert m.read32(descriptor) == WRAPPER+1 and m.read32(descriptor+8) == PRIMARY+1
        frame, kind = m.read32(descriptor+20), m.read32(descriptor+24)
        return [(WRAPPER, descriptor, frame), ('read', descriptor+8, 4), (PRIMARY, frame, kind)]

    def invoke(self, descriptor):
        m = self.m
        expected = self.expected(descriptor)
        _, frame, kind = expected[-1]
        self.clear()
        m.u.mem_write(frame+0x14F7, b'\0')
        m.kernel.call(m.read32(descriptor)&~1, descriptor, frame, kind)
        assert self.events == expected
        return frame, kind

    def pause(self, descriptor, stop):
        """Stop inside the real callback on its own emulated stack."""
        m = self.m
        u, a, k = m.u, m.a, m.kernel
        expected = self.expected(descriptor)
        _, frame, kind = expected[-1]
        self.clear()
        u.mem_write(frame+0x14F7, b'\0')
        u.reg_write(a.UC_ARM_REG_R0, descriptor)
        u.reg_write(a.UC_ARM_REG_R1, frame)
        u.reg_write(a.UC_ARM_REG_R2, kind)
        u.reg_write(a.UC_ARM_REG_SP, k.stack-0x4000)
        u.reg_write(a.UC_ARM_REG_LR, k.return_pc|1)
        u.emu_start(m.read32(descriptor), stop, count=2000000)
        assert u.reg_read(a.UC_ARM_REG_PC) == stop
        assert self.events == (expected[:2] if stop == PRIMARY else expected)
        saved = u.context_save()

        def resume():
            u.context_restore(saved)
            u.emu_start(stop|1, k.return_pc, count=2000000)
            assert u.reg_read(a.UC_ARM_REG_PC) == k.return_pc
            assert u.reg_read(a.UC_ARM_REG_SP) == k.stack-0x4000
            assert self.events == expected
        return resume

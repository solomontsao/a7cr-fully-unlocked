"""Execute A7CR Thumb controller/consumer/uploader with synthetic RAM and MMIO.

Only memcpy, lock/unlock and logging boundaries are modeled. This is not an
ISP, DMA, video timing, cache coherency or physical image-quality simulation.
"""
from __future__ import annotations

import struct
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import *

BASE = 0x108000
OWNER = 0x1acc337
FRAME = 0x2003518
STRIDE = 0x19fc
STATE_OFFSET = 0x664
PARAM_OFFSET = 0x670
MMIOS = (0xf3830000, 0xf3930000, 0xf3a30000, 0xf3c30000)
ACKS = (2, 4, 8, 32)
CHUNKS = ((0xd000, 300), (0xd200, 240), (0xd300, 240), (0xd400, 192),
          (0xd500, 200), (0xd600, 160), (0xd700, 160), (0xd800, 128))
CONTEXT, ROOT, ENV = 0x30000000, 0x30001000, 0x30002000
OUTPUT, DEBUG, WORK, METADATA, CACHE, BANK = (0x30003000, 0x30003800, 0x30005000,
                                           0x30007000, 0x3000b000, 0x30009000)
DEV, CONTROL, PARAM_COPY, BANK2 = 0x30010000, 0x30012000, 0x30013000, 0x30015000
CONSUMER_DEV = 0x30011000
STACK = 0x3001f000
STOP = 0x31000000


class CutExecution(Exception):
    """A modeled boundary interruption, never a real camera operation."""


class Machine:
    def __init__(self, cp: bytes):
        self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.u.mem_map(BASE, (len(cp) + 4095) & ~4095)
        self.u.mem_write(BASE, cp)
        for at, size in ((0x1280000, 0x20000), (0x1790000, 0x10000),
                         (0x1ac0000, 0x10000), (0x2000000, 0x10000),
                         (0x30000000, 0x20000), (STOP, 4096)):
            self.u.mem_map(at, size)
        for at in MMIOS + (0xf3b30000, 0xf3d30000):
            self.u.mem_map(at, 0x10000)
        self.events = []
        self.counts = {'builds': 0, 'uploads': 0, 'queries': 0, 'copies': 0}
        self.on_copy = None
        self.intercepts = {}
        self.trace = []
        self.u.hook_add(UC_HOOK_CODE, self._hook)
        self.u.hook_add(UC_HOOK_MEM_WRITE, self._write)

    def read32(self, at):
        return struct.unpack('<I', self.u.mem_read(at, 4))[0]

    def write32(self, at, value):
        self.u.mem_write(at, struct.pack('<I', value))

    def byte(self, at):
        return self.u.mem_read(at, 1)[0]

    def set_byte(self, at, value):
        self.u.mem_write(at, bytes([value]))

    def state(self, index=0):
        return FRAME + index * STRIDE + STATE_OFFSET

    def parameter(self, index=0):
        return FRAME + index * STRIDE + PARAM_OFFSET

    def ret(self):
        self.u.reg_write(UC_ARM_REG_PC, self.u.reg_read(UC_ARM_REG_LR))

    def _write(self, u, access, at, size, value, _):
        if any(at == self.state(i) + 0x24 for i in (0, 1)):
            self.events.append({'op': 'dirty', 'address': at, 'value': value,
                                'pc': u.reg_read(UC_ARM_REG_PC)})

    def _hook(self, u, at, size, _):
        self.trace.append(at)
        if len(self.trace) > 64:
            del self.trace[:32]
        if at in self.intercepts:
            self.intercepts[at](self, at)
            return
        if at == 0x23dc4c:
            self.counts['builds'] += 1
        elif at == 0x42d15c:
            self.counts['queries'] += 1
        elif at == 0x78ac38:
            self.counts['uploads'] += 1
            self.events.append({'op': 'upload', 'caller': u.reg_read(UC_ARM_REG_LR)})
        elif at == 0x61e824:
            dst, src, n = (u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
            if not 0 <= n <= 0x10000:
                raise AssertionError(f'Unexpected memcpy size {n}')
            self.counts['copies'] += 1
            self.events.append({'op': 'memcpy', 'destination': dst, 'source': src, 'bytes': n})
            u.mem_write(dst, bytes(u.mem_read(src, n)))
            if self.on_copy:
                self.on_copy(self, dst, src, n)
            self.ret()
        elif at in (0x60747c, 0x6075dc):
            self.events.append({'op': 'lock' if at == 0x60747c else 'unlock'})
            self.ret()
        elif at == 0xb443d8:
            self.events.append({'op': 'log'})
            self.ret()

    def call(self, at, regs=None, *, stop=STOP, count=1500000, reset_stack=True):
        if reset_stack:
            self.u.reg_write(UC_ARM_REG_SP, STACK)
            self.u.reg_write(UC_ARM_REG_LR, STOP | 1)
        for reg, value in (regs or {}).items():
            self.u.reg_write(reg, value)
        self.u.emu_start(at | 1, stop, count=count)
        if self.u.reg_read(UC_ARM_REG_PC) != stop:
            raise AssertionError(f'Instruction budget exhausted at {self.u.reg_read(UC_ARM_REG_PC):x}')
        if stop == STOP and self.u.reg_read(UC_ARM_REG_SP) != STACK:
            raise AssertionError('Stack was not restored')

    def configure(self, *, flag=0, mode=0, domain=0, root3=0, bank=True, owner=0,
                  effect_off=False, invalid_table=False):
        self.set_byte(OWNER, owner)
        self.write32(CONTEXT, ROOT)
        self.write32(CONTEXT + 4, ENV)
        self.set_byte(ROOT + 1, flag)
        self.set_byte(ROOT + 3, root3)
        self.set_byte(ROOT + 0x2f, 8)
        self.set_byte(ROOT + 0x2cc, int(effect_off))
        self.write32(ROOT + 0x1f4, DEV)
        self.write32(ROOT + 0x1fc, DEV)
        self.set_byte(ENV + 3, 1)
        self.set_byte(ENV + 6, mode)
        self.set_byte(ENV + 0xc, domain)
        for i, value in enumerate((DEBUG, self.state(owner), WORK, METADATA, CACHE)):
            self.write32(OUTPUT + 4 + 4 * i, value)
        self.set_byte(self.state(owner) + 4, 0xff)
        self.write32(WORK + 0x6b0, BANK if bank else 0)
        if invalid_table:
            self.u.mem_write(0x110000, bytes(7322))
        self.write32(DEV + 0x184, MMIOS[0])

    def controller(self, marker, *, owner=None):
        if owner is not None:
            self.set_byte(OWNER, owner)
            self.write32(OUTPUT + 8, self.state(owner))
        self.set_byte(ROOT + 0x2e, marker)
        self.call(0x23d3a0, {UC_ARM_REG_R0: CONTEXT, UC_ARM_REG_R1: OUTPUT})
        at = self.read32(OUTPUT + 8)
        return {'enabled': self.byte(at + 0x18), 'dirty': self.byte(at + 0x24),
                'pointer': self.read32(at + 0x20), 'updating': self.byte(at + 0x28),
                'counter': self.byte(WORK + 0x27), 'descriptor': int.from_bytes(self.u.mem_read(at + 0x188, 2), 'little')}

    def consume(self, destination=0, *, parameter=None, copied=False, destination_address=None):
        address = MMIOS[destination] if destination_address is None else destination_address
        # A consumer destination must not mutate the producer's separate
        # device-query object; doing that legitimately rebuilds its LUT.
        self.write32(CONSUMER_DEV + 0x184, address)
        if parameter is None:
            parameter = self.parameter(self.byte(OWNER))
        self.u.mem_write(STACK, struct.pack('<2I', int(copied), BANK2 if copied else 0))
        self.call(0x42cf40, {UC_ARM_REG_R0: CONSUMER_DEV, UC_ARM_REG_R1: CONSUMER_DEV,
                            UC_ARM_REG_R2: CONTROL, UC_ARM_REG_R3: parameter})

    def hardware_bytes(self, destination=0):
        return b''.join(bytes(self.u.mem_read(MMIOS[destination] + offset, size)) for offset, size in CHUNKS)

    def mirror_frame(self, source=0):
        """Execute native frame copies used before a publication (no invented copy)."""
        before = FRAME + source * STRIDE
        after = FRAME + (source ^ 1) * STRIDE
        self.call(0x23cf56, {UC_ARM_REG_R8: after + 0x2dc, UC_ARM_REG_R5: before + 0x2dc}, stop=0x23cf7a)
        return after

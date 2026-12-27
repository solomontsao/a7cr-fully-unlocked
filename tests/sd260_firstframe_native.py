"""Exercise the ordinary colour-mode application dispatcher on an isolated CPU.

The transport to this test is an explicit memory copy. The test never borrows
bits of a native selector for its own identifiers. A successful return describes
one software field, not the separate LUT publication or an ISP completion.
"""

import os
from pathlib import Path
from struct import unpack

import unicorn as U
from unicorn import arm_const as A

from sd260_firstframe_osal import RECV, SELECTION, sha

CP_APPS = {
    '211': '7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306',
    '253': '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c',
    '270': '1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943',
}
BASE = 0x108000
DISPATCH = 0x35D0D0
CHECK = 0x35F9CC
SELECT = 0x3565E4
READ = 0x8DB3D0
FIELD = 0x165A084
TABLE = 0x10F9EFC
# Separate scratch area entirely outside all application images.
BOX = 0x63000000
STACK = BOX + 0x3F00
STOP = BOX + 0x3F80


def cp_input(version):
    paths = {
        '211': Path(os.environ['A7CR_TEST_PROGRAMS']).parents[1] / 'cnflasha8/root/cpapp-b.bin',
        '253': Path(os.environ['A7CR_NATIVE_CP_SOURCE']),
        '270': Path(os.environ['A7CR_CONTROL_270_CP']),
    }
    code = paths[version].read_bytes()
    assert sha(code) == CP_APPS[version]
    return code


def standalone(code):
    assert sha(code) in CP_APPS.values()
    cpu = U.Uc(U.UC_ARCH_ARM, U.UC_MODE_ARM)
    cpu.ctl_set_cpu_model(A.UC_CPU_ARM_MAX)
    cpu.mem_map(BASE, 0x2000000 - BASE)
    cpu.mem_write(BASE, code)
    return cpu


class ColourMode:
    def __init__(self, cpu):
        self.cpu = cpu
        assert unpack('<5I', cpu.mem_read(TABLE, 20)) == (0x402F, SELECT | 1, 1, 0, CHECK | 1)
        cpu.mem_map(BOX, 0x4000)
        self.history = []

    def read(self):
        return unpack('<I', self.cpu.mem_read(FIELD, 4))[0]

    def dispatch(self, message):
        """Single unmodified command through native table lookup and selector."""
        assert isinstance(message, bytes) and len(message) == 12
        kind, serial, value = unpack('<3I', message)
        assert kind == 0x402F0005 and serial != 0 and value in (*SELECTION, *range(249, 256))
        u = self.cpu
        saved = u.context_save()
        hits, written = [], []
        callbacks = []

        def reached(uc, address, size, data):
            hits.append(address)
            if address in (CHECK, SELECT):
                assert uc.reg_read(A.UC_ARM_REG_R0) == BOX

        def write(uc, access, address, size, new, data):
            written.append((address, size, new))

        try:
            for addr in (DISPATCH, CHECK, READ, SELECT):
                callbacks.append(u.hook_add(U.UC_HOOK_CODE, reached, begin=addr, end=addr))
            callbacks.append(u.hook_add(U.UC_HOOK_MEM_WRITE, write, begin=FIELD, end=FIELD+3))
            u.mem_write(BOX, message)
            u.reg_write(A.UC_ARM_REG_R0, BOX)
            u.reg_write(A.UC_ARM_REG_R1, RECV)
            u.reg_write(A.UC_ARM_REG_LR, STOP | 1)
            u.reg_write(A.UC_ARM_REG_SP, STACK)
            u.emu_start(DISPATCH | 1, STOP, count=5000)
            assert u.reg_read(A.UC_ARM_REG_PC) == STOP
            self.native_return = u.reg_read(A.UC_ARM_REG_R0)
            assert self.native_return == 1
            assert u.reg_read(A.UC_ARM_REG_SP) == STACK
            assert u.mem_read(BOX, 12) == message
            assert hits == [DISPATCH, CHECK, READ, SELECT]
            assert written == [(FIELD, 4, value)]
            assert self.read() == value
            self.history.append((serial, value))
            return value
        finally:
            for h in callbacks:
                u.hook_del(h)
            u.context_restore(saved)

    def close(self):
        self.cpu.mem_unmap(BOX, 0x4000)

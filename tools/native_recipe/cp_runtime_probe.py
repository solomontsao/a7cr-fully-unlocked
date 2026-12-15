"""Instruction harness for the controller using explicit synthetic CP RAM.

No hook integration or native scheduler is modeled by this harness. The native
consumer replay and bootstrap/MMU replay are separate, stronger source tests.
"""
from __future__ import annotations

import struct

from .cp_pack import (PROPOSED_VA, TEMPLATE_POINTERS, NATIVE_TABLE_VA,
                       NATIVE_ROUTES_VA, compile_pack_records)


class RuntimeMachine:
    context = 0x30000000
    root = 0x30001000
    environment = 0x30002000
    request = 0x30003000
    token = 0x30004000
    stack = 0x3001F000
    stop = 0x3001E000

    def __init__(self, image, templates, table_routes):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
        self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.image = image
        self.templates, self.table_routes = templates, table_routes
        for start, size in ((0x100000, 0x100000), (0xE00000, 0x10000),
                            (0x1208000, 0x2000), (0x1790000, 0x10000),
                            (self.context, 0x20000)):
            self.u.mem_map(start, size)
        self.u.mem_write(image.base, image.code)
        for at, raw in zip(TEMPLATE_POINTERS, templates):
            self.u.mem_write(at, raw)
        self.u.mem_write(NATIVE_TABLE_VA, table_routes[:1456])
        self.u.mem_write(NATIVE_ROUTES_VA, table_routes[1456:])
        self.u.mem_write(self.context, struct.pack('<2I', self.root, self.environment))
        self.u.mem_write(self.environment + 0x1A0, struct.pack('<3H', 1024, 1024, 1024))

    def configure_basis(self, recipe, matrix_bank=0, cc1_bank=0, override=False):
        self.u.mem_write(0x1794E60 + 0x196, bytes([matrix_bank]))
        self.u.mem_write(0x1792960 + 0x1200, bytes([cc1_bank]))
        effective_m = matrix_bank if matrix_bank <= 55 else 0
        effective_c = cc1_bank if cc1_bank <= 39 else 0
        if effective_m < 32:
            self.u.mem_write(0x1794E60 + 0x1E0 + 768*effective_m, bytes.fromhex(recipe['basis']['matrix_hex']))
        self.u.mem_write(0x1792960 + 0x1250 + 64*effective_c, bytes.fromhex(recipe['basis']['cc1_hex']))
        self.u.mem_write(self.root+3, bytes([bool(override)]))
        self.u.mem_write(self.root+0x1E0, struct.pack('<I', int(bool(override))))
        self.u.mem_write(self.root+0x6B, bytes([2 if override else 0]))
        self.u.mem_write(0x1794961, bytes([bool(override)]))

    def load_recipes(self, recipes, grids=None, *, contract=None):
        raw, _ = compile_pack_records(self.templates, self.table_routes, recipes,
                                      [bytes(1215)] * 6 if grids is None else grids, contract=contract)
        self.u.mem_write(PROPOSED_VA, raw)
        return raw

    def call(self, name, *args):
        from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
            UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
            UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
            UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
        regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        preserved = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                     UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)
        values = [0x77110000 + i*0x123 for i in range(8)]
        for register, value in zip(regs, args):
            self.u.reg_write(register, value)
        for register, value in zip(preserved, values):
            self.u.reg_write(register, value)
        self.u.reg_write(UC_ARM_REG_SP, self.stack)
        self.u.reg_write(UC_ARM_REG_LR, self.stop | 1)
        self.u.emu_start(self.image.entries[name] | 1, self.stop, count=12000000)
        if self.u.reg_read(UC_ARM_REG_PC) != self.stop or self.u.reg_read(UC_ARM_REG_SP) != self.stack:
            raise AssertionError('Native controller did not return with its original stack')
        if [self.u.reg_read(x) for x in preserved] != values:
            raise AssertionError('Native controller clobbered a callee-saved register')
        return self.u.reg_read(UC_ARM_REG_R0)

    def set_request(self, slot=0, parameter=0, domain=0, owner=0x51515151,
                    epoch=1, context=None, at=None):
        at = self.request if at is None else at
        context = self.context if context is None else context
        self.u.mem_write(at, struct.pack('<6I', owner, epoch, context, slot, parameter, domain))
        return at

    def prepare(self, token=None, request=None):
        return self.call('nr_prepare', self.token if token is None else token,
                         self.request if request is None else request)

    def components(self, token=None, request=None):
        return [self.call('nr_component', self.token if token is None else token,
                         self.request if request is None else request, stage) for stage in range(4)]

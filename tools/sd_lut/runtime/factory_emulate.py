"""Execute original AP hooks, real factory and its queued real worker callback.

pthread and filesystem are modeled; the compiled factory, atomic instructions,
hook register save/restore and worker instructions are executed by Unicorn.
Deterministic context interleaving tests the CAS loser while a winner is paused.
This does not model Sony scheduler timing or establish hardware acceptance.
"""
from __future__ import annotations

from pathlib import Path
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import *

from .emulate import Machine, elf_code
from .patch_ap import STUB_START, STUB_END, CALLS, BASE_FACTORY, retarget_stubs
from .patch_ap_252 import memory_layout
from ..startup_diagnostics import parse

ROOT = Path(__file__).resolve().parents[3]
HOOKS = ((0x337b04c, STUB_START, 0x337b050), (0x34a93f0, 0x3e95948, 0x34a93f4))
TRACE = '/tmp/a7cr.sync2.start'
FUNCTIONS = ('pthread_attr_init', 'pthread_attr_setdetachstate', 'pthread_attr_setstacksize',
             'pthread_create', 'pthread_attr_destroy')
OLD_ONCE = 0x8ec7acc


class FactoryMachine(Machine):
    def __init__(self, elf, languages, files, bin_data, *, ap=None, **kwargs):
        super().__init__(elf, languages, files, bin_data, **kwargs)
        _, address, code, self.symbols = elf_code(elf)
        self.factory = self.symbols['a7cr_sync_start'] + self.slide
        self.once = self.symbols['a7cr_once'] + self.slide
        self.created = []
        self.actions = []
        self.failure = None
        self.pause_at = None
        self.paused = None
        self._did_pause = False
        self.worker_runs = 0
        self.fake = {name: 0x30000100 + 16 * i for i, name in enumerate(FUNCTIONS)}
        self.map_pages(self.once, 256)
        self.map_pages(OLD_ONCE + self.slide, 4)
        self.map_pages(0x24000000, 0x40000)
        self.map_pages(0x165e8f0 + self.slide, 4)
        if ap is None:
            source = (ROOT / 'research/sd-lut/2.50/fixtures/original-249-hook-stubs.bin').read_bytes()
            stubs = retarget_stubs(source, self.factory - self.slide, BASE_FACTORY)
        else:
            memory_layout(ap, patched=True)
            assert ap[address:address + len(code)] == code
            stubs = ap[STUB_START:STUB_END]
            for at in CALLS:
                word = struct.unpack_from('<I', ap, at)[0]
                assert word == 0x94000000 | (((self.factory - self.slide - at) // 4) & 0x3ffffff)
        self.map_pages(STUB_START + self.slide, len(stubs))
        self.uc.mem_write(STUB_START + self.slide, stubs)
        for native, stub, resume in HOOKS:
            self.map_pages(native + self.slide, 8)
            branch = struct.pack('<I', 0x14000000 | (((stub - native) // 4) & 0x3ffffff))
            if ap is not None:
                assert ap[native:native + 4] == branch
            self.uc.mem_write(native + self.slide, branch)
        self.uc.hook_add(UC_HOOK_CODE, self.resolve, begin=0x165e8f0 + self.slide, end=0x165e8f0 + self.slide)
        for name, at in self.fake.items():
            self.uc.hook_add(UC_HOOK_CODE, self.pthread, user_data=name, begin=at, end=at)

    def map_pages(self, address, size):
        mapped = {p for start, end, _ in self.uc.mem_regions() for p in range(start, end + 1, 4096)}
        for page in range(address & ~4095, (address + size + 4095) & ~4095, 4096):
            if page not in mapped:
                self.uc.mem_map(page, 4096)

    def clobber(self, result):
        for r in range(1, 19):
            self.uc.reg_write(UC_ARM64_REG_X0 + r, 0x99990000 + r)
        for r in list(range(8)) + list(range(16, 32)):
            self.uc.reg_write(UC_ARM64_REG_Q0 + r, 0x987654321)
        self.uc.reg_write(UC_ARM64_REG_NZCV, 0xf0000000)
        self.ret(result, True)

    def resolve(self, uc, pc, size, user):
        name = self.cstr(self.reg(1))
        assert name in self.fake
        self.actions.append(('resolve', name))
        missing = self.failure == 'missing_symbol' and name == 'pthread_create' or self.failure == 'missing_symbol:' + name
        self.clobber(0 if missing else self.fake[name])

    def pthread(self, uc, pc, size, name):
        if self.pause_at == name:
            self.pause_at = None
            self._did_pause = True
            self.uc.emu_stop()
            return
        self.actions.append(('call', name))
        if name == 'pthread_attr_setdetachstate':
            assert self.reg(1) == 1
        if name == 'pthread_attr_setstacksize':
            assert self.reg(1) == 0x40000
        error = {'pthread_attr_init': 'attr_init', 'pthread_attr_setdetachstate': 'detach',
                 'pthread_attr_setstacksize': 'stack', 'pthread_create': 'create',
                 'pthread_attr_destroy': 'destroy'}[name]
        bad = self.failure == error or isinstance(self.failure, (tuple, list, set)) and error in self.failure
        if name == 'pthread_create':
            assert self.reg(2) == self.entry and self.reg(3) == 0
            if not bad:
                self.created.append(self.reg(2))
                uc.mem_write(self.reg(0), struct.pack('<Q', 1234))
        self.clobber(11 if bad else 0)

    def syscall(self, uc, intno, user):
        nr = uc.reg_read(UC_ARM64_REG_X8)
        # Independent PID fallback lets factory-only tests run against legacy
        # worker emulators as well. Other syscalls retain Machine's model.
        if nr == 172:
            self.ret(123)
            return
        pause = nr == 64 and self.pause_at == 'trace_write' and self.fds[self.reg(0)][0] == TRACE
        super().syscall(uc, intno, user)
        if pause:
            self.pause_at = None
            self._did_pause = True
            self.uc.emu_stop()

    def state(self):
        gate, attempts = struct.unpack('<II', bytes(self.uc.mem_read(self.once, 8)))
        return {'gate': gate, 'attempts': attempts}

    def start_snapshot(self):
        return parse(self.files[TRACE].data)

    def prepare_registers(self, alternate=False):
        identifiers = [UC_ARM64_REG_X0 + i for i in range(29)] + [UC_ARM64_REG_X29, UC_ARM64_REG_X30]
        regs = [0xabc00000 + 37 * i for i in range(31)]
        vectors = [(i + 1) * 0x0102030405060708090a0b0c0d0e0f for i in range(32)]
        for rid, value in zip(identifiers, regs):
            self.uc.reg_write(rid, value)
        for i, value in enumerate(vectors):
            self.uc.reg_write(UC_ARM64_REG_Q0 + i, value)
        stack = (0x24040000 if alternate else 0x20040000) - 16
        self.uc.reg_write(UC_ARM64_REG_SP, stack)
        for rid, value in ((UC_ARM64_REG_NZCV, 0xa0000000), (UC_ARM64_REG_FPCR, 0x400000), (UC_ARM64_REG_FPSR, 0x10)):
            self.uc.reg_write(rid, value)
        return identifiers, regs, vectors, stack

    def verify_registers(self, expected, resume):
        identifiers, regs, vectors, stack = expected
        assert self.uc.reg_read(UC_ARM64_REG_PC) == resume
        assert [self.uc.reg_read(rid) for rid in identifiers] == regs
        assert [self.uc.reg_read(UC_ARM64_REG_Q0 + i) for i in range(32)] == vectors
        assert self.uc.reg_read(UC_ARM64_REG_SP) == stack - 0x40
        assert bytes(self.uc.mem_read(stack - 0x40, 16)) == struct.pack('<QQ', regs[29], regs[30])
        assert self.uc.reg_read(UC_ARM64_REG_NZCV) == 0xa0000000
        assert self.uc.reg_read(UC_ARM64_REG_FPCR) == 0x400000
        assert self.uc.reg_read(UC_ARM64_REG_FPSR) == 0x10

    def invoke_hook(self, index=0, failure=None, old_once=None):
        assert index in (0, 1)
        self.failure = failure
        if old_once is not None:
            self.uc.mem_write(OLD_ONCE + self.slide, struct.pack('<I', old_once))
        expected = self.prepare_registers(alternate=self.paused is not None)
        native, _, resume = HOOKS[index]
        resume += self.slide
        self._did_pause = False
        self.uc.emu_start(native + self.slide, resume, timeout=1_000_000)
        if self._did_pause:
            self.paused = (self.uc.context_save(), expected, resume, failure)
        else:
            self.verify_registers(expected, resume)
        return self.state()

    def begin_paused_hook(self, index=0, pause_at='pthread_create', failure=None):
        assert self.paused is None
        self.pause_at = pause_at
        result = self.invoke_hook(index, failure)
        assert self.paused is not None, 'Requested interleaving point was not reached'
        return result

    def resume_hook(self):
        assert self.paused is not None
        context, expected, resume, self.failure = self.paused
        self.paused = None
        self.uc.context_restore(context)
        self.uc.emu_start(self.uc.reg_read(UC_ARM64_REG_PC), resume, timeout=1_000_000)
        self.verify_registers(expected, resume)
        return self.state()

    def run_created_worker(self):
        assert self.worker_runs < len(self.created), 'No pthread callback queued'
        self.entry = self.created[self.worker_runs]
        self.worker_runs += 1
        self.uc.reg_write(UC_ARM64_REG_X0, 0)
        self.uc.reg_write(UC_ARM64_REG_SP, 0x24040000 - 16)
        self.uc.reg_write(UC_ARM64_REG_X30, 0x30000000)
        return super().run()

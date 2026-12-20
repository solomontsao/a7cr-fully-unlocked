"""Two independently scheduled AArch64 contexts sharing one guard page.

Only application code and local emulated memory. The controller runs while
the worker stays inside the test SDK or a modeled filesystem operation.
This deterministic interleaving is not a multiprocessor timing test.
"""
import ctypes
import json
import struct
import subprocess
import sys
from typing import NamedTuple

from elftools.elf.elffile import ELFFile
import pytest
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_PROT_READ, UC_PROT_WRITE
from unicorn.arm64_const import UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0, UC_ARM64_REG_X30

from sd260_boot_support import BootMachine, SD_LOG, TMP
from sd260_session import sha
from test_sd_native_transaction import CP
from tools.sd_lut import diagnostics
from tools.sd_lut.runtime.build import ENTRY, END
from tools.sd_lut.runtime.emulate import elf_code, FileSystem
from tools.sd_lut.runtime.sd260_guard import BASE, SOURCE, worker_source

# Test storage, separate from the worker, CPU stack and file mappings.
CELL = 0x62000000
STACK = CELL+0x10000
RETURN = STACK+0x1000
KEY = (34, 2, 11)
BIN_PATH = 'A:/A7CR6.BIN'
OLD_LOG = b'preserve this diagnostic'
EXPIRED = -203
OPEN, STOP_NEW, STAGING, STOP_STAGING, FINAL, STOP_DELIVERY, CLAIMED = range(7)


class Guard(NamedTuple):
    boot: int
    owner: int
    generation: int
    started: int
    decision: int
    returned: int
    status: int
    bin_close: int


def build(folder):
    zig = [sys.executable, '-m', 'ziglang']
    assert subprocess.check_output(zig+['version'], text=True).strip() == '0.13.0'
    program = folder/'guarded.c'
    program.write_text(worker_source(), encoding='utf-8')
    script = folder/'guarded.ld'
    script.write_text((SOURCE/'link.ld').read_text()+f'\nsd260_guard_cell = {CELL};\n')
    elf = folder/'guarded.elf'
    subprocess.run(zig+['cc', '-DA7CR_SD260=1', '-DCOLOUR_EMULATION=1',
        '-target', 'aarch64-linux-gnu', '-Oz', '-g', '-fno-lto',
        '-fno-vectorize', '-fno-slp-vectorize', '-I', str(SOURCE),
        '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin', '-fno-stack-protector',
        '-mno-outline-atomics', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
        '-ffunction-sections', '-fdata-sections', '-Wl,--gc-sections',
        '-Wl,-u,sd260_guard_cancel', '-Wl,-u,sd260_guard_claim',
        '-nostdlib', '-static', '-Wl,--script='+str(script), '-Wl,--entry=a7cr_sync_entry',
        '-Wl,--no-undefined', '-Wl,--build-id=none', '-o', str(elf), str(program),
        str(SOURCE/'sync_factory.c'), str(SOURCE/'languages.c')], check=True)
    with elf.open('rb') as stream:
        e = ELFFile(stream)
        assert e.header['e_machine'] == 'EM_AARCH64'
        assert all(s.name == '.code' or not s['sh_flags'] & 2 or not s['sh_size']
                   for s in e.iter_sections())
        assert all(s['sh_type'] not in ('SHT_RELA', 'SHT_REL') or not s['sh_size']
                   for s in e.iter_sections())
    entry, start, code, symbols = elf_code(elf)
    assert start == entry == ENTRY == symbols['a7cr_sync_entry']
    assert symbols['sd260_guard_cell'] == CELL
    active = ('a7cr_sync_start', 'a7cr_languages', 'guard_worker', 'sync_crc',
              'sd260_guard_cancel', 'sd260_guard_claim')
    assert all(start <= symbols[k] < start+len(code) for k in active)
    return elf, dict(code_bytes=len(code), margin=END-ENTRY-len(code), code_sha256=sha(code),
                     compiler='zig 0.13.0', base_source_sha256=BASE, shared_bytes=32)


@pytest.fixture(scope='module')
def guarded(tmp_path_factory):
    return build(tmp_path_factory.mktemp('guard-r2'))


class Guarded(BootMachine):
    def __init__(self, guarded, files, raw, key=KEY, **options):
        elf, self.code = guarded
        persisted = FileSystem({p:f for p,f in files.items() if p.startswith(('/usr/', '/cp/'))})
        if hasattr(files, 'capacity_origin'):
            persisted.capacity_origin = files.capacity_origin
        super().__init__(elf, None, persisted, raw, accelerate_crc=False,
                         sd_files={SD_LOG: OLD_LOG}, **options)
        self.key = key
        self.controller = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        _, start, code, _ = elf_code(elf)
        self.controller.mem_map(start, (len(code)+4095) & ~4095)
        self.controller.mem_write(start, code)
        self.controller.mem_map(STACK, 8192)
        self.shared = ctypes.create_string_buffer(8192)
        page = (ctypes.addressof(self.shared)+4095) & ~4095
        for cpu in (self.uc, self.controller):
            cpu.mem_map_ptr(CELL, 4096, UC_PROT_READ | UC_PROT_WRITE, page)
        self.uc.mem_write(CELL, struct.pack('<3I', *key))
        assert self.guard == Guard(*key, 0, 0, 0, 0, 0)

    @property
    def guard(self):
        return Guard(*struct.unpack('<6Iii', self.controller.mem_read(CELL, 32)))

    def control(self, operation, key=None):
        u = self.controller
        for i, word in enumerate(self.key if key is None else key):
            u.reg_write(UC_ARM64_REG_X0+i, word)
        u.reg_write(UC_ARM64_REG_X30, RETURN)
        u.reg_write(UC_ARM64_REG_SP, RETURN-16)
        before = len(self.events), self.sd_scans, self.virtual_ns
        name = 'a7cr_sync_entry' if operation == 'duplicate' else 'sd260_guard_'+operation
        u.emu_start(self.symbols[name], RETURN, count=1000)
        assert u.reg_read(UC_ARM64_REG_PC) == RETURN
        assert before == (len(self.events), self.sd_scans, self.virtual_ns)
        return u.reg_read(UC_ARM64_REG_X0)

    def cancel(self, decision):
        assert self.control('claim') == 0
        assert self.control('cancel') == self.control('cancel') == decision
        assert self.guard.decision == decision and self.control('claim') == 0

    def no_log(self):
        assert self.sd_files == {SD_LOG: OLD_LOG}
        assert not any(e['path'] == SD_LOG or e['op'] == 'sd_write' for e in self.events)
        assert all(e['flags'] == 1 for e in self.events if e['op'] == 'sd_open')

    def complete(self, status, *, claim=False, restored=True, expire_after_return=False):
        result = self.run_created_worker()
        assert not result['camera_io'] and not self.crc_calls and not self.accelerate_crc
        assert result['status'] == self.guard.status == status
        assert self.guard.started == self.guard.returned == self.worker_runs == len(self.created) == 1
        assert not self.sd_handles and not self.fds
        assert not any(lo <= self.heap <= hi for lo, hi, _ in self.uc.mem_regions()) or status == -160
        assert (self.usr_flags == self.initial_usr_flags) == restored
        self.no_log()
        log = diagnostics.parse(self.files[TMP].data)
        assert self.files[TMP].data == self.files['/tmp/jiritsu/a7cr.sd-diagnostic'].data
        assert log['transaction_ok'] == (status == 0) and log['final_status'] == status
        assert log['sd_io']['open_result'] == diagnostics.NOT_REACHED
        assert not log['native_candidate']['runtime_activation_verified']
        before = self.guard
        for i in range(3):
            other = list(self.key)
            other[i] += 1
            assert not self.control('cancel',other) and not self.control('claim',other)
        assert self.control('duplicate') == 1 and before == self.guard
        if expire_after_return:
            assert self.guard.decision == FINAL and not status and not claim
            assert self.control('cancel') == STOP_DELIVERY
        assert self.control('claim') == int(claim)
        assert self.control('claim') == 0
        if claim:
            assert self.guard.decision == CLAIMED and self.control('cancel') == CLAIMED
        return log

    def record(self, record_property, case, **extra):
        self.no_log()
        data = dict(case=case, guard=self.guard._asdict(), code=self.code, scans=self.sd_scans,
                    cp_sha256=sha(self.files[CP].data), requested_ms=self.virtual_ns//1_000_000,
                    bin_opens=sum(e['op']=='sd_open' for e in self.events),
                    bin_reads=sum(e['op']=='sd_read' for e in self.events),
                    bin_closes=sum(e['op']=='sd_close' for e in self.events),
                    cp_writes=sum(e['op']=='after_pwrite' for e in self.events),
                    mount_restored=self.usr_flags == self.initial_usr_flags,
                    sd_log_calls=0, camera_io=False, installable=False, hardware_acceptance=False,
                    sdk_cancellation_verified=False, physical_recovery_verified=False,
                    elapsed_time_bound=False, shared_memory_emulated=True, **extra)
        record_property('guard', json.dumps(data, sort_keys=True))

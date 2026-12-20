"""Test-only factory build. The two lab symbols have no platform equivalent."""
from pathlib import Path
import subprocess
import sys

from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_X0

from sd260_boot_support import BootMachine
from sd260_handoff import Frozen, records
from sd260_session import sha
from test_sd_native_transaction import durable
from tools.sd_lut.runtime.build import SOURCE, ENTRY, END, STARTUP_STATE
from tools.sd_lut.runtime.emulate import elf_code, FileSystem

ACQUIRE, CAPTURE, BUFFER = 0x6000000, 0x6000004, 0x61000000
REQUIRED = ('a7cr_sync_entry', 'a7cr_sync_start', 'colour_work', 'ho_run',
            'ho_publish', 'a7cr_languages', 'sync_crc')


def link(folder, compact):
    zig = [sys.executable, '-m', 'ziglang']
    assert subprocess.check_output(zig+['version'], text=True).strip() == '0.13.0'
    elf = folder / ('joined.elf' if compact else 'control.elf')
    flags = ['-fno-vectorize', '-fno-slp-vectorize'] if compact else []
    callback = Path(__file__).with_name('sd260_linked_callback.c')
    adapter = SOURCE.parents[1]/'native_recipe'/'colour_handoff.c'
    script = folder/'lab.ld'
    script.write_text((SOURCE/'link.ld').read_text()+f'\nlab_acquire = {ACQUIRE};\n'
                      f'lab_capture = {CAPTURE};\n')
    subprocess.run(zig+['cc', '-DA7CR_SD260=1', '-DCOLOUR_EMULATION=1', '-DHANDOFF_AP',
        '-target', 'aarch64-linux-gnu', '-Oz', '-g', '-fno-lto', *flags,
        '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin', '-fno-stack-protector',
        '-mno-outline-atomics', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
        '-nostdlib', '-static', '-Wl,--script='+str(script),
        '-Wl,--entry=a7cr_sync_entry', '-Wl,--no-undefined', '-Wl,--build-id=none',
        '-o', str(elf), str(callback), str(SOURCE/'sync_factory.c'),
        str(SOURCE/'languages.c'), str(adapter)], check=True)
    with elf.open('rb') as stream:
        e = ELFFile(stream)
        assert e.header['e_machine'] == 'EM_AARCH64'
        assert all(s.name=='.code' or not s['sh_flags'] & 2 or not s['sh_size']
                   for s in e.iter_sections())
        assert all(s['sh_type'] not in ('SHT_RELA','SHT_REL') or not s['sh_size']
                   for s in e.iter_sections())
    entry, start, code, symbols = elf_code(elf)
    assert entry == start == symbols['a7cr_sync_entry'] == ENTRY
    assert all(start <= symbols[k] < start+len(code) for k in REQUIRED)
    assert symbols['a7cr_once'] == symbols['a7cr_startup_state'] == STARTUP_STATE
    assert symbols['a7cr_languages'] + 68*42 <= start+len(code)
    if compact:
        assert 0 < len(code) <= END-ENTRY
    return elf, dict(bytes=len(code), sha256=sha(code), margin=END-ENTRY-len(code),
                     compiler='zig 0.13.0', extra_flags=flags, lab_only=True)


class Joined(BootMachine):
    """Run the callback directly, with host-provided identity and file service."""
    def __init__(self, elf, key, files, raw, expected, mode='ok', **options):
        persisted = FileSystem({p:f for p,f in files.items() if p.startswith(('/usr/','/cp/'))})
        if hasattr(files, 'capacity_origin'):
            persisted.capacity_origin = files.capacity_origin
        super().__init__(elf, None, persisted, raw, accelerate_crc=False, **options)
        self.key, self.mode, self.frozen = key, mode, None
        self.events_cpu = []
        self.uc.mem_map(ACQUIRE, 4096)
        self.uc.mem_write(ACQUIRE, bytes.fromhex('c0035fd6')*2)  # ret, ret
        self.uc.mem_map(BUFFER, 3*4096)
        self.uc.mem_write(BUFFER, key.packed())
        self.uc.mem_write(BUFFER+24, key.packed() if mode!='other-owner' else bytes(12))
        self.reference = Frozen.freeze(self, raw or b'', expected).manifest(key)
        self.uc.mem_write(BUFFER+3080, self.reference)
        self.hooks = []
        targets = ('a7cr_sync_entry', 'lab_acquire', 'ho_run', 'colour_work',
                   'lab_capture', 'ho_publish')
        for name in targets:
            pc = self.symbols[name]
            self.hooks.append(self.uc.hook_add(UC_HOOK_CODE, self.handle, name, begin=pc, end=pc))

    def handle(self, cpu, pc, width, name):
        self.events_cpu.append(name)
        if pc == ACQUIRE:
            cpu.reg_write(UC_ARM64_REG_X0, BUFFER if self.mode!='missing' else 0)
        if pc == CAPTURE:
            assert cpu.reg_read(UC_ARM64_REG_X0) == BUFFER
            assert self.state_words() == (1,1,0) and self.frozen is None
            self.frozen = Frozen.freeze(self, self.bin or b'', durable(self.files))
            if self.mode != 'no-snapshot':
                proof = records(self, self.frozen.manifest(self.key))
                cpu.mem_write(BUFFER+36, proof)
            cpu.reg_write(UC_ARM64_REG_X0, int(self.mode!='no-snapshot'))

    def state_words(self):
        import struct
        return struct.unpack('<3I', self.uc.mem_read(BUFFER+12, 12))

    def result(self):
        import struct
        record = bytes(self.uc.mem_read(BUFFER+5756, 2688))
        rc, = struct.unpack('<I', self.uc.mem_read(BUFFER+8444, 4))
        return rc, record if any(record) else None

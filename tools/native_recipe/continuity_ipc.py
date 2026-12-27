"""One Thumb laboratory image for the existing R2 transport, reader and coordinator.

There is no device placement. All symbols and bytes are for the CPU harness.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from elftools.elf.elffile import ELFFile

from .colour_handoff import TEST_BASE, Image


def build():
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output(zig + ['version'], text=True).strip() != '0.13.0':
        raise ValueError('The R2 coordinator replay requires Zig 0.13.0')
    target = 'thumb-freestanding-eabi'
    directory = Path(__file__).parent
    sources = [str(directory / name) for name in
               ('continuity_ipc.c', 'colour_transport.c', 'colour_handoff.c')]
    with tempfile.TemporaryDirectory() as temp:
        elf, script = Path(temp) / 'receiver.elf', Path(temp) / 'private.ld'
        script.write_text(f'SECTIONS {{ . = {TEST_BASE}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig + [
            'cc', '-target', target, '-mcpu=cortex_a9', '-mthumb', '-mfloat-abi=soft',
            '-mfpu=none', '-Oz', '-g', '-ffreestanding', '-std=c11', '-Wall', '-Wextra',
            '-Werror', '-fno-lto', '-fno-builtin', '-fno-pic', '-fno-pie',
            '-fno-stack-protector', '-fno-vectorize', '-fno-slp-vectorize',
            '-fno-unwind-tables', '-fno-asynchronous-unwind-tables', '-nostdlib',
            '-Wl,--script=' + str(script), '-Wl,--entry=ci_begin', '-Wl,--no-undefined',
            '-Wl,--build-id=none', '-o', str(elf), *sources], check=True)
        with elf.open('rb') as stream:
            obj = ELFFile(stream)
            section = obj.get_section_by_name('.code')
            code = section.data()
            if (obj.header['e_machine'] != 'EM_ARM' or not obj.little_endian or
                    section['sh_addr'] != TEST_BASE or not 0 < len(code) <= 4096):
                raise ValueError('Unexpected Thumb replay layout')
            for item in obj.iter_sections():
                if item['sh_size'] and (item['sh_type'] in ('SHT_REL', 'SHT_RELA') or
                                        (item['sh_flags'] & 2 and item.name != '.code')):
                    raise ValueError('Unexpected allocation or relocation')
            required = {'ci_begin', 'ci_tick', 'ci_stop', 'ci_receive', 'ci_sent',
                        'ci_claim', 'ci_loaded', 'ct_init', 'ct_tick', 'ct_stop', 'ct_in',
                        'ct_out', 'ct_take', 'ho_choose', 'ho_enter'}
            entries = {s.name: s['st_value'] for s in obj.get_section_by_name('.symtab').iter_symbols()
                       if s.name.startswith(('ci_', 'ct_', 'ho_')) and s['st_info']['type'] == 'STT_FUNC'}
            if (set(entries) != required or len(set(entries.values())) != len(required) or
                    any(pc & 1 != 1 or not TEST_BASE <= (pc & ~1) < TEST_BASE + len(code)
                        for pc in entries.values())):
                raise ValueError('Unexpected entry set')
            return Image(target, code, entries)

"""Build only the ordinary Thumb display module with a pinned local compiler.

No image is installed, signed or transmitted.  The desktop consumes the fixed
resource; end users do not need this optional development toolchain.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from .config import ABI_SHA256
from .layout import CONFIG_FILE, STATE_FILE, STATE_BYTES, LAYOUTS
SYMBOLS = {'dc_matrix_entry', 'dc_gamma_entry', 'dc_rgb_entry', 'dc_matrix', 'dc_gamma', 'dc_rgb', 'dc_restore'}


def build_runtime():
    from elftools.elf.elffile import ELFFile
    folder = Path(__file__).resolve().parent
    sources = [folder / 'consumer.c', folder / 'consumer_entries.S']
    source_hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in sources}
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output(zig + ['version'], text=True).strip() != '0.13.0':
        raise ValueError('Display consumer requires pinned Zig 0.13.0')
    flags = ['cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9', '-mthumb',
             '-mfloat-abi=soft', '-mfpu=none', '-fno-vectorize', '-fno-slp-vectorize',
             '-Oz', '-g', '-fno-lto', '-fno-pic', '-fno-pie', '-ffreestanding',
             '-fno-builtin', '-fno-stack-protector', '-fno-unwind-tables',
             '-fno-asynchronous-unwind-tables', '-nostdlib', '-Wl,--no-undefined',
             '-Wl,--build-id=none', '-Wl,--no-gc-sections', '-Wl,--entry=dc_matrix_entry']
    flags.append('-ffunction-sections')
    bundle = bytearray()
    variants = {}
    for version, layout in LAYOUTS.items():
        with tempfile.TemporaryDirectory(prefix='a7cr-display-consumer-') as directory:
            directory = Path(directory)
            linker, output = directory / 'display.ld', directory / 'display.elf'
            statements = [f'.{name} 0x{address:x} : {{ ' + ' '.join(inputs) + ' }'
                          for name, (address, capacity, inputs) in sorted(layout.items(), key=lambda item: item[1][0])]
            linker.write_text('SECTIONS { ' + ' '.join(statements) +
                              ' /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }', encoding='ascii')
            subprocess.run(zig + flags + ['-Wl,--script=' + str(linker), *map(str, sources), '-o', str(output)], check=True)
            with output.open('rb') as stream:
                elf = ELFFile(stream)
                if elf.header['e_machine'] != 'EM_ARM':
                    raise ValueError('Display module architecture differs')
                symbols = list(elf.get_section_by_name('.symtab').iter_symbols())
                entries = {symbol.name: symbol['st_value'] & ~1 for symbol in symbols if symbol.name in SYMBOLS}
                if entries.keys() != SYMBOLS:
                    raise ValueError('Display module entries differ')
                segments = []
                for name, (address, capacity, _) in layout.items():
                    section = elf.get_section_by_name('.' + name)
                    if section is None or section['sh_addr'] != address or not 0 < section['sh_size'] <= capacity:
                        raise ValueError('Display module section exceeds its ordinary-code allocation: ' + name)
                    code = section.data()
                    segments.append(dict(name=name, address=address, capacity=capacity,
                                         resource_offset=len(bundle), bytes=len(code), sha256=hashlib.sha256(code).hexdigest()))
                    bundle.extend(code)
                if any(section['sh_flags'] & 2 and section['sh_size'] and section.name not in {'.' + n for n in layout}
                       for section in elf.iter_sections()):
                    raise ValueError('Display module contains an unowned allocated section')
                if any(section['sh_type'] in ('SHT_REL', 'SHT_RELA') and section['sh_size'] for section in elf.iter_sections()):
                    raise ValueError('Display module contains unresolved relocations')
                variants[version] = dict(segments=segments, entries=entries)
    code = bytes(bundle)
    manifest = dict(schema='a7cr-display-consumer-resource/1', abi_sha256=ABI_SHA256,
                    resource_bytes=len(code), resource_sha256=hashlib.sha256(code).hexdigest(),
                    variants=variants, source_sha256=source_hashes,
                    compiler=dict(name='Zig', version='0.13.0', flags=flags),
                    storage=dict(config_file=CONFIG_FILE, state_file=STATE_FILE, state_bytes=STATE_BYTES),
                    memory_permissions_modified=False,
                    camera_io=False, firmware_deployed=False)
    return code, manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New resource directory')
    args = parser.parse_args(argv)
    code, manifest = build_runtime()
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / 'consumer-thumb-v1.bin').write_bytes(code)
    (args.output / 'consumer-thumb-v1.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps(dict(resource_bytes=len(code), resource_sha256=manifest['resource_sha256'], camera_io=False)))


if __name__ == '__main__':
    main()

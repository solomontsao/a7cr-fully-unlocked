"""Strict 2.53 AP worker replacement for a noninstallable offline component.

The original AP, candidate ELF, binary and build receipt must agree. Only the
already owned RX worker window and its two existing BL callers may change.
This helper does not emit a CP capability, sign/package a DAT, change the
firmware version, or certify the combined runtime.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import struct

from elftools.elf.elffile import ELFFile

from .build import ENTRY, END, STARTUP_STATE, STARTUP_STATE_SIZE
from .patch_ap import CALLS, STUB_START, external_branches
from .patch_ap_252 import (MARKER_RANGE, MEMSZ_OFFSET, RW_START, RW_OFFSET,
                           RW_FILE_SIZE, OLD_MEMORY_END, NEW_MEMORY_END, NEW_MEMSZ)

BASE_SHA = 'd2d721f76d49a7104482ede1b8af6067d95feecc8c77b7433c051a1f2ccff06f'
BASE_BYTES = 99960744
BASE_CODE_SHA = '9e43754279f774418b9dd1e94d4e32423d3e892001452c7433e85a43e82047a2'
BASE_CODE_SIZE = 25133
BASE_FACTORY = 0x3E9719C
BASE_LANGUAGES = 0x3E9B705
LANGUAGE_BYTES = 68 * 42
MARKER = b'A7C2H001A7CRIC07'
PATCH_RANGES = tuple(sorted(((ENTRY, END), *((a, a + 4) for a in CALLS))))
SYMBOL_NAMES = frozenset(('a7cr_sync_entry', 'a7cr_sync_start', 'a7cr_languages',
                          'a7cr_once', 'a7cr_startup_state'))
ABSOLUTE_SYMBOLS = {
    'a7cr_startup_state': STARTUP_STATE, 'a7cr_once': STARTUP_STATE,
    'a7cr_dlsym': 0x165E8F0, 'a7cr_sd_open': 0x367F67C,
    'a7cr_sd_close': 0x367F69C, 'a7cr_sd_read': 0x367F6B0,
    'a7cr_sd_write': 0x367F6EC,
}


def _require(condition, message):
    # These are input gates, including under python -O.
    if not condition:
        raise ValueError(message)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def memory_layout(ap):
    """Check the existing 2.52/2.53 ownership; do not extend it again."""
    elf = ELFFile(io.BytesIO(ap))
    _require(elf.elfclass == 64 and elf.little_endian
             and elf['e_type'] == 'ET_DYN' and elf['e_machine'] == 'EM_AARCH64',
             'AP ELF architecture/type differs')
    _require((elf['e_ehsize'], elf['e_phoff'], elf['e_phentsize'], elf['e_phnum'])
             == (64, 0x40, 56, 6), 'AP program headers differ')
    segments = list(elf.iter_segments())
    rw = segments[1]
    _require((rw['p_type'], rw['p_flags'], rw['p_offset'], rw['p_vaddr'],
              rw['p_filesz'], rw['p_memsz'], rw['p_align'])
             == ('PT_LOAD', 6, RW_OFFSET, RW_START, RW_FILE_SIZE, NEW_MEMSZ, 0x10000),
             'AP existing RW ownership differs')
    _require(MEMSZ_OFFSET == elf['e_phoff'] + elf['e_phentsize'] + 40
             and struct.unpack_from('<Q', ap, MEMSZ_OFFSET)[0] == NEW_MEMSZ,
             'AP existing RW p_memsz differs')
    _require(OLD_MEMORY_END <= STARTUP_STATE and STARTUP_STATE % 64 == 0
             and STARTUP_STATE + STARTUP_STATE_SIZE == NEW_MEMORY_END
             and STARTUP_STATE >= RW_START + RW_FILE_SIZE,
             'Startup state is outside existing zero-filled RW allocation')
    _require(all(i == 1 or s['p_type'] != 'PT_LOAD'
                 or s['p_vaddr'] + s['p_memsz'] <= STARTUP_STATE
                 or s['p_vaddr'] >= NEW_MEMORY_END for i, s in enumerate(segments)),
             'Another AP load segment overlaps startup state')
    _require(all(not s['sh_flags'] & 2 or not s['sh_size']
                 or s['sh_addr'] + s['sh_size'] <= OLD_MEMORY_END
                 for s in elf.iter_sections()), 'Original AP section owns startup state')
    _require(any(s['p_type'] == 'PT_LOAD' and s['p_flags'] == 5
                 and s['p_vaddr'] == s['p_offset'] and s['p_vaddr'] <= ENTRY
                 and END <= s['p_vaddr'] + s['p_filesz'] for s in segments),
             'Worker window is not entirely file-backed RX')
    return {'state_address': hex(STARTUP_STATE), 'state_bytes': STARTUP_STATE_SIZE,
            'zero_filled_rw_start': hex(RW_START + RW_FILE_SIZE),
            'existing_rw_end': hex(NEW_MEMORY_END), 'p_memsz': hex(NEW_MEMSZ),
            'loader_zero_initialized': True, 'additional_bytes': 0}


def _incoming(ap, factory):
    _require(external_branches(ap) == [(a, factory) for a in CALLS],
             'Worker incoming branch set differs from the original two callers')
    _require(external_branches(ap, 0x3E90310, STUB_START) == [],
             'Unexpected branch into the historical worker window')
    for address in CALLS:
        expected = 0x94000000 | (((factory - address) // 4) & 0x3FFFFFF)
        _require(struct.unpack_from('<I', ap, address)[0] == expected,
                 'Existing worker caller is not the exact expected BL')


def _candidate(code, build, worker_elf):
    _require(0 < len(code) <= END - ENTRY, 'Candidate worker exceeds the owned window')
    _require(build.get('compiler') == 'zig 0.13.0'
             and build.get('entry') == hex(ENTRY) and build.get('cave_end') == hex(END),
             'Candidate compiler/address receipt differs')
    _require(build.get('code_bytes') == len(code) and build.get('code_sha256') == _sha(code),
             'Candidate binary and build receipt differ')
    state = build.get('startup_state', {})
    _require(state.get('address') == hex(STARTUP_STATE)
             and state.get('bytes') == STARTUP_STATE_SIZE, 'Candidate startup state differs')
    elf = ELFFile(io.BytesIO(worker_elf))
    _require(elf.elfclass == 64 and elf.little_endian and elf['e_type'] == 'ET_EXEC'
             and elf['e_machine'] == 'EM_AARCH64' and elf['e_entry'] == ENTRY,
             'Candidate ELF architecture/type/entry differs')
    sections = list(elf.iter_sections())
    code_sections = [(i, s) for i, s in enumerate(sections) if s.name == '.code']
    _require(len(code_sections) == 1, 'Candidate requires exactly one .code section')
    index, section = code_sections[0]
    _require(section['sh_type'] == 'SHT_PROGBITS' and section['sh_addr'] == ENTRY
             and section['sh_flags'] & 7 == 6 and section.data() == code,
             'Candidate ELF .code permissions/address/bytes differ')
    loads = [s for s in elf.iter_segments() if s['p_type'] == 'PT_LOAD']
    header_end = elf['e_phoff'] + elf['e_phentsize'] * elf['e_phnum']
    _require(len(loads) == 2 and all(s['p_memsz'] == s['p_filesz']
                                   and not s['p_flags'] & 2 for s in loads),
             'Candidate load segment claims additional writable/zero-filled memory')
    _require(sum(s['p_flags'] == 5 and s['p_vaddr'] == ENTRY
                 and s['p_offset'] == section['sh_offset'] and s['p_filesz'] == len(code)
                 for s in loads) == 1
             and sum(s['p_flags'] == 4 and s['p_offset'] == 0
                     and s['p_filesz'] == header_end for s in loads) == 1,
             'Candidate load segments differ from the code and ELF headers')
    _require(all(i == index or not s['sh_flags'] & 2 or not s['sh_size']
                 for i, s in enumerate(sections)), 'Candidate has unowned allocated storage')
    _require(all(s['sh_type'] not in ('SHT_REL', 'SHT_RELA') or not s['sh_size']
                 for s in sections), 'Candidate has unresolved relocations')
    symbols = elf.get_section_by_name('.symtab')
    _require(symbols is not None, 'Candidate ELF requires its symbol table')
    table = list(symbols.iter_symbols())
    _require(all(not s.name or s['st_shndx'] != 'SHN_UNDEF' for s in table),
             'Candidate has undefined symbols')
    absolute = {s.name: s['st_value'] for s in table
                if s['st_shndx'] == 'SHN_ABS' and s['st_info']['type'] != 'STT_FILE'}
    _require(absolute == ABSOLUTE_SYMBOLS, 'Candidate absolute runtime ownership differs')
    selected = [s for s in table if s.name in SYMBOL_NAMES]
    _require(len(selected) == len(SYMBOL_NAMES), 'Candidate owned symbol set differs')
    values = {s.name: hex(s['st_value']) for s in selected}
    _require(build.get('symbols') == values, 'Candidate ELF and build symbols differ')
    for s in selected:
        if s.name in ('a7cr_once', 'a7cr_startup_state'):
            _require(s['st_shndx'] == 'SHN_ABS' and s['st_value'] == STARTUP_STATE,
                     'Candidate startup symbol ownership differs')
        else:
            _require(s['st_shndx'] == index and s['st_size'] > 0
                     and ENTRY <= s['st_value'] < s['st_value'] + s['st_size'] <= ENTRY + len(code),
                     'Candidate entry/data symbol is outside .code')
    by_name = {s.name: s for s in selected}
    for name in ('a7cr_sync_entry', 'a7cr_sync_start'):
        s = by_name[name]
        _require(s['st_info']['type'] == 'STT_FUNC' and s['st_value'] % 4 == 0,
                 'Candidate entry/factory is not an aligned function')
    language = by_name['a7cr_languages']
    _require(language['st_info']['type'] == 'STT_OBJECT' and language['st_size'] == LANGUAGE_BYTES
             and values['a7cr_sync_entry'] == hex(ENTRY), 'Candidate language/entry ABI differs')
    return int(values['a7cr_sync_start'], 16), language['st_value']


def _unchanged_outside(ap, out):
    _require(len(out) == len(ap), 'AP file length changed')
    previous = 0
    for start, end in PATCH_RANGES:
        _require(out[previous:start] == ap[previous:start], 'Bytes outside AP patch whitelist changed')
        previous = end
    _require(out[previous:] == ap[previous:], 'Bytes outside AP patch whitelist changed')


def patch(ap, code, build, *, worker_elf):
    """Return (AP bytes, receipt) without any device I/O or activation evidence."""
    _require(len(ap) == BASE_BYTES and _sha(ap) == BASE_SHA, 'Exact pinned 2.53 AP is required')
    layout = memory_layout(ap)
    _require(_sha(ap[ENTRY:ENTRY + BASE_CODE_SIZE]) == BASE_CODE_SHA,
             'Pinned 2.53 worker bytes differ')
    a, b = MARKER_RANGE
    _require(ap[a:b] == MARKER, 'Pinned 2.53 diagnostic marker differs')
    _incoming(ap, BASE_FACTORY)
    factory, language = _candidate(code, build, worker_elf)
    _require(code[language - ENTRY:language - ENTRY + LANGUAGE_BYTES]
             == ap[BASE_LANGUAGES:BASE_LANGUAGES + LANGUAGE_BYTES],
             'Candidate language table bytes differ')
    out = bytearray(ap)
    padded = code + bytes(-len(code) % 4)
    padded += bytes.fromhex('1f2003d5') * ((END - ENTRY - len(padded)) // 4)
    _require(len(padded) == END - ENTRY, 'Worker padding exceeds the owned window')
    out[ENTRY:END] = padded
    for address in CALLS:
        distance = factory - address
        _require(-(1 << 27) <= distance < (1 << 27) and distance % 4 == 0,
                 'Candidate factory is outside BL range')
        struct.pack_into('<I', out, address, 0x94000000 | ((distance // 4) & 0x3FFFFFF))
    _unchanged_outside(ap, out)
    _require(memory_layout(out) == layout and out[a:b] == MARKER,
             'AP layout/marker changed')
    _incoming(out, factory)
    output = bytes(out)
    return output, {
        'schema': 'a7cr-native-ap-component/1', 'base_appFw_sha256': BASE_SHA,
        'appFw_sha256': _sha(output), 'appFw_bytes': len(output),
        'worker_code_sha256': _sha(code), 'worker_code_bytes': len(code),
        'worker_elf_sha256': _sha(worker_elf),
        'candidate_build_report_sha256': _sha(json.dumps(build, sort_keys=True, separators=(',', ':')).encode()),
        'patched_ap_ranges': [[hex(start), hex(end)] for start, end in PATCH_RANGES],
        'actual_changed_bytes': sum(x != y for start, end in PATCH_RANGES
                                    for x, y in zip(ap[start:end], output[start:end])),
        'external_branches': [[hex(address), hex(factory)] for address in CALLS],
        'startup_memory': layout, 'elf_headers_unchanged': True,
        'outside_whitelist_unchanged': True, 'language_table_bytes_preserved': True,
        'diagnostic_marker_unchanged': True, 'firmware_version_changed': False,
        'component_only': True, 'installable': False, 'cp_capability_emitted': False,
        'combined_runtime_verified': False, 'hardware_acceptance': 'pending', 'camera_io': False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ap', type=Path, required=True)
    parser.add_argument('--worker-directory', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    _require(args.output.resolve() != args.report.resolve(), 'Output and report paths must differ')
    _require(not args.output.exists() and not args.report.exists(), 'Refusing to overwrite existing output/report')
    folder = args.worker_directory
    output, report = patch(args.ap.read_bytes(), (folder / 'sync-worker.bin').read_bytes(),
                           json.loads((folder / 'build.json').read_text(encoding='utf-8')),
                           worker_elf=(folder / 'sync-worker.elf').read_bytes())
    # Exclusive creation protects existing files even if a path appeared while
    # validation was running. No signer, image builder or device tool is called.
    with args.output.open('xb') as stream:
        stream.write(output)
    with args.report.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()

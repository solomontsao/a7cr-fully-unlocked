"""Strict 2.51 -> 2.52 AP patch, including explicitly owned startup memory.

The historical patch_ap.py keeps its 2.50 -> 2.51 contract. This patch does not
append file bytes or borrow Sony .bss: it extends the last RW PT_LOAD's declared
zero-filled tail by 304 bytes, within the same final 4 KiB mapping page.
"""
from __future__ import annotations

import hashlib
import io
import struct

from elftools.elf.elffile import ELFFile

from .build import ENTRY, END, STARTUP_STATE, STARTUP_STATE_SIZE
from .patch_ap import CALLS, STUB_START, STUB_END, external_branches

BASE_SHA = '69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b'
BASE_FACTORY = 0x3e96fc0
BASE_LANGUAGES = 0x3e9b134
BASE_CODE_SIZE = 23644
BASE_CODE_SHA = '05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902'
MEMSZ_OFFSET = 0xa0
RW_START = 0x51b7718
RW_OFFSET = 0x51a7718
RW_FILE_SIZE = 0xdac8a0
OLD_MEMSZ = 0x46ea7b8
NEW_MEMSZ = 0x46ea8e8
OLD_MEMORY_END = RW_START + OLD_MEMSZ
NEW_MEMORY_END = RW_START + NEW_MEMSZ
MARKER_RANGE = (0x3e902f8, 0x3e90308)
PATCH_RANGES = sorted([(MEMSZ_OFFSET, MEMSZ_OFFSET + 8), MARKER_RANGE,
                       (ENTRY, END)] + [(a, a + 4) for a in CALLS])


def memory_layout(ap, *, patched=False):
    """Fail closed unless the exact audited ELF memory ownership holds."""
    elf = ELFFile(io.BytesIO(ap))
    assert elf.elfclass == 64 and elf.little_endian
    assert elf['e_type'] == 'ET_DYN' and elf['e_machine'] == 'EM_AARCH64'
    assert elf['e_phoff'] == 0x40 and elf['e_phentsize'] == 56 and elf['e_phnum'] == 6
    segments = list(elf.iter_segments())
    rw = segments[1]
    assert rw['p_type'] == 'PT_LOAD' and rw['p_flags'] == 6
    assert (rw['p_offset'], rw['p_vaddr'], rw['p_filesz'], rw['p_align']) == (
        RW_OFFSET, RW_START, RW_FILE_SIZE, 0x10000)
    size = NEW_MEMSZ if patched else OLD_MEMSZ
    assert rw['p_memsz'] == size and struct.unpack_from('<Q', ap, MEMSZ_OFFSET)[0] == size
    assert MEMSZ_OFFSET == elf['e_phoff'] + elf['e_phentsize'] + 40
    assert OLD_MEMORY_END <= STARTUP_STATE and STARTUP_STATE % 64 == 0
    assert STARTUP_STATE + STARTUP_STATE_SIZE == NEW_MEMORY_END
    assert NEW_MEMSZ - OLD_MEMSZ == 304
    assert (OLD_MEMORY_END + 4095) // 4096 == (NEW_MEMORY_END + 4095) // 4096
    assert STARTUP_STATE >= RW_START + RW_FILE_SIZE
    for i, segment in enumerate(segments):
        if i != 1 and segment['p_type'] == 'PT_LOAD':
            assert segment['p_vaddr'] + segment['p_memsz'] <= STARTUP_STATE or segment['p_vaddr'] >= NEW_MEMORY_END
    # No original allocatable section owns any of the newly declared bytes.
    assert all(not s['sh_flags'] & 2 or not s['sh_size'] or
               s['sh_addr'] + s['sh_size'] <= OLD_MEMORY_END for s in elf.iter_sections())
    return {'state_address': hex(STARTUP_STATE), 'state_bytes': STARTUP_STATE_SIZE,
            'original_memory_end': hex(OLD_MEMORY_END), 'extended_memory_end': hex(NEW_MEMORY_END),
            'p_memsz_file_offset': hex(MEMSZ_OFFSET), 'p_memsz_before': hex(OLD_MEMSZ),
            'p_memsz_after': hex(NEW_MEMSZ), 'additional_bytes': NEW_MEMSZ - OLD_MEMSZ,
            'loader_zero_initialized': True, 'original_sections_unchanged': True,
            'same_final_4k_page': True, 'file_size_unchanged': True}


def patch(ap, code, build):
    assert hashlib.sha256(ap).hexdigest() == BASE_SHA, 'Wrong 2.51 AP base'
    layout = memory_layout(ap)
    assert build['entry'] == hex(ENTRY) and build['cave_end'] == hex(END)
    assert 0 < len(code) <= END - ENTRY and hashlib.sha256(code).hexdigest() == build['code_sha256']
    assert hashlib.sha256(ap[ENTRY:ENTRY + BASE_CODE_SIZE]).hexdigest() == BASE_CODE_SHA
    assert external_branches(ap) == [(a, BASE_FACTORY) for a in CALLS]
    assert external_branches(ap, 0x3e90310, STUB_START) == []
    assert any(s['p_type'] == 'PT_LOAD' and s['p_flags'] == 5 and
               s['p_vaddr'] <= ENTRY and END <= s['p_vaddr'] + s['p_filesz'] and
               s['p_vaddr'] == s['p_offset'] for s in ELFFile(io.BytesIO(ap)).iter_segments())
    factory = int(build['symbols']['a7cr_sync_start'], 16)
    language = int(build['symbols']['a7cr_languages'], 16)
    assert ENTRY <= factory < ENTRY + len(code) and factory % 4 == 0
    assert ENTRY <= language and language + 68 * 42 <= ENTRY + len(code)
    assert code[language - ENTRY:language - ENTRY + 68 * 42] == ap[BASE_LANGUAGES:BASE_LANGUAGES + 68 * 42]
    assert int(build['symbols']['a7cr_once'], 16) == STARTUP_STATE
    assert int(build['symbols']['a7cr_startup_state'], 16) == STARTUP_STATE
    assert build['startup_state']['address'] == hex(STARTUP_STATE) and build['startup_state']['bytes'] == STARTUP_STATE_SIZE
    out = bytearray(ap)
    a, b = MARKER_RANGE
    assert ap[a:b] == b'A7C2H001A7CRIC05'
    out[a:b] = b'A7C2H001A7CRIC06'
    struct.pack_into('<Q', out, MEMSZ_OFFSET, NEW_MEMSZ)
    padded = code + bytes(-len(code) % 4)
    padded += bytes.fromhex('1f2003d5') * ((END - ENTRY - len(padded)) // 4)
    assert len(padded) == END - ENTRY
    out[ENTRY:END] = padded
    for address in CALLS:
        expected = 0x94000000 | (((BASE_FACTORY - address) // 4) & 0x3ffffff)
        assert struct.unpack_from('<I', ap, address)[0] == expected
        relative = factory - address
        assert -(1 << 27) <= relative < (1 << 27) and relative % 4 == 0
        struct.pack_into('<I', out, address, 0x94000000 | ((relative // 4) & 0x3ffffff))
    previous = 0
    for a, b in PATCH_RANGES:
        assert out[previous:a] == ap[previous:a]
        previous = b
    assert out[previous:] == ap[previous:] and len(out) == len(ap)
    assert memory_layout(out, patched=True) == layout
    assert external_branches(out) == [(a, factory) for a in CALLS]
    assert external_branches(out, 0x3e90310, STUB_START) == []
    return bytes(out), {
        'patched_ap_ranges': [[hex(a), hex(b)] for a, b in PATCH_RANGES],
        'external_branches': [[hex(a), hex(factory)] for a in CALLS],
        'startup_memory': layout, 'thread_factory_abi_preserved': True,
        'language_table_bytes_preserved': True, 'legacy_250_worker_bytes_preserved': True,
        'base_appFw_sha256': BASE_SHA, 'appFw_sha256': hashlib.sha256(out).hexdigest(),
        'camera_io': False,
    }

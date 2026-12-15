"""Pinned AP component replacement: ownership and mismatch refusal, no device I/O."""
import copy
import hashlib
import io
import os
from pathlib import Path
import struct
import subprocess
import sys

from elftools.elf.elffile import ELFFile
import pytest

from tools.sd_lut.runtime import patch_ap_native as p
from tools.sd_lut.runtime.build import build


@pytest.fixture(scope='module')
def candidate(tmp_path_factory):
    folder = tmp_path_factory.mktemp('native-ap-worker')
    elf, _, receipt = build(folder)
    return (folder / 'sync-worker.bin').read_bytes(), receipt, elf.read_bytes()


@pytest.fixture(scope='module')
def ap():
    path = os.environ.get('A7CR_NATIVE_AP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_AP_SOURCE to the offline pinned 2.53 AP')
    raw = Path(path).read_bytes()
    assert len(raw) == p.BASE_BYTES and hashlib.sha256(raw).hexdigest() == p.BASE_SHA
    return raw


def test_actual_ap_replacement_keeps_headers_marker_languages_and_other_bytes(ap, candidate):
    code, build_report, elf = candidate
    output, report = p.patch(ap, code, build_report, worker_elf=elf)
    assert len(output) == len(ap)
    assert output[p.ENTRY:p.ENTRY + len(code)] == code
    assert report['startup_memory']['additional_bytes'] == 0
    assert report['installable'] is False and report['component_only'] is True
    assert report['combined_runtime_verified'] is False and report['cp_capability_emitted'] is False
    assert report['camera_io'] is False and report['firmware_version_changed'] is False
    assert report['appFw_sha256'] == hashlib.sha256(output).hexdigest()
    # Independent geometry: original two instructions and the 32 KiB worker
    # interval are the entire whitelist, including the original marker/header.
    ranges = ((0x3E958B8, 0x3E958BC), (0x3E959CC, 0x3E959D0), (0x3E96000, 0x3E9E000))
    previous = 0
    for start, end in ranges:
        assert output[previous:start] == ap[previous:start]
        previous = end
    assert output[previous:] == ap[previous:]
    assert output[0x3E902F8:0x3E90308] == b'A7C2H001A7CRIC07'
    language = int(build_report['symbols']['a7cr_languages'], 16)
    assert output[language:language + 2856] == ap[0x3E9B705:0x3E9B705 + 2856]
    for at in (0x3E958B8, 0x3E959CC):
        word = struct.unpack_from('<I', output, at)[0]
        immediate = word & 0x3FFFFFF
        if immediate & 0x2000000:
            immediate -= 0x4000000
        assert word >> 26 == 0x25  # BL, not B
        assert at + immediate * 4 == int(build_report['symbols']['a7cr_sync_start'], 16)
    assert p.memory_layout(output) == p.memory_layout(ap)


@pytest.mark.parametrize('mutation', ('short', 'marker', 'unrelated_byte'))
def test_wrong_base_rejected_before_candidate_parsing(ap, mutation):
    if mutation == 'short':
        bad = ap[:-1]
    else:
        bad = bytearray(ap)
        bad[0x3E902F8 if mutation == 'marker' else 0x20000] ^= 1
    with pytest.raises(ValueError, match='Exact pinned'):
        p.patch(bad, b'', {}, worker_elf=b'not an ELF')


@pytest.mark.parametrize('field', ('size', 'digest', 'entry', 'compiler', 'startup', 'symbol'))
def test_candidate_receipt_cannot_substitute_for_actual_elf(candidate, field):
    code, original, elf = candidate
    report = copy.deepcopy(original)
    if field == 'size': report['code_bytes'] -= 1
    elif field == 'digest': report['code_sha256'] = '0' * 64
    elif field == 'entry': report['entry'] = hex(p.ENTRY + 4)
    elif field == 'compiler': report['compiler'] = 'zig unpinned'
    elif field == 'startup': report['startup_state']['address'] = '0x98a1e00'
    else: report['symbols']['a7cr_sync_start'] = hex(p.ENTRY + 4)
    with pytest.raises(ValueError): p._candidate(code, report, elf)


@pytest.mark.parametrize('kind', ('architecture', 'write_code', 'extra_alloc', 'code_byte',
                                 'relocation', 'load_bss', 'load_write'))
def test_actual_elf_ownership_and_binary_must_agree(candidate, kind):
    code, report, original = candidate
    raw = bytearray(original)
    elf = ELFFile(io.BytesIO(original))
    sections = list(elf.iter_sections())
    index = next(i for i, s in enumerate(sections) if s.name == '.code')
    section = sections[index]
    if kind == 'architecture':
        struct.pack_into('<H', raw, 18, 40)  # EM_ARM instead of AArch64
    elif kind == 'write_code':
        at = elf['e_shoff'] + index * elf['e_shentsize'] + 8
        struct.pack_into('<Q', raw, at, section['sh_flags'] | 1)
    elif kind == 'extra_alloc':
        i = next(i for i, s in enumerate(sections) if s.name == '.debug_info')
        at = elf['e_shoff'] + i * elf['e_shentsize'] + 8
        struct.pack_into('<Q', raw, at, sections[i]['sh_flags'] | 2)
    elif kind == 'code_byte':
        raw[section['sh_offset']] ^= 1
    elif kind.startswith('load_'):
        i = next(i for i, s in enumerate(elf.iter_segments()) if s['p_type'] == 'PT_LOAD'
                 and s['p_flags'] == 5)
        at = elf['e_phoff'] + i * elf['e_phentsize']
        if kind == 'load_bss':
            struct.pack_into('<Q', raw, at + 40, len(code) + 256)
        else:
            struct.pack_into('<I', raw, at + 4, 7)
    else:
        i = next(i for i, s in enumerate(sections) if s.name == '.debug_info')
        at = elf['e_shoff'] + i * elf['e_shentsize']
        struct.pack_into('<I', raw, at + 4, 4)  # Structurally parseable SHT_RELA
        struct.pack_into('<Q', raw, at + 32, 24)
        struct.pack_into('<Q', raw, at + 56, 24)
    with pytest.raises(ValueError): p._candidate(code, report, raw)


def test_matching_elf_and_receipt_still_cannot_replace_language_bytes(ap, candidate):
    original_code, original_report, original_elf = candidate
    code, report, elf = bytearray(original_code), copy.deepcopy(original_report), bytearray(original_elf)
    language = int(report['symbols']['a7cr_languages'], 16) - p.ENTRY
    code[language] ^= 1
    section = ELFFile(io.BytesIO(original_elf)).get_section_by_name('.code')
    elf[section['sh_offset'] + language] ^= 1
    report['code_sha256'] = hashlib.sha256(code).hexdigest()
    with pytest.raises(ValueError, match='language table'):
        p.patch(ap, code, report, worker_elf=elf)


def test_unlisted_incoming_branch_is_rejected(ap):
    altered = bytearray(ap)
    at = 0x20000
    struct.pack_into('<I', altered, at, 0x94000000 | (((p.BASE_FACTORY - at) // 4) & 0x3FFFFFF))
    with pytest.raises(ValueError, match='incoming branch set'):
        p._incoming(altered, p.BASE_FACTORY)


def test_unchanged_marker_is_outside_write_whitelist(ap):
    altered = bytearray(ap)
    altered[0x3E90307] ^= 1
    with pytest.raises(ValueError, match='outside AP patch whitelist'):
        p._unchanged_outside(ap, altered)


def test_cli_never_overwrites_an_existing_output_even_without_valid_inputs(tmp_path):
    output = tmp_path / 'component.so'
    output.write_bytes(b'keep me')
    with pytest.raises(ValueError, match='Refusing to overwrite'):
        p.main(['--ap', str(tmp_path / 'missing.so'), '--worker-directory', str(tmp_path),
                '--output', str(output), '--report', str(tmp_path / 'report.json')])
    assert output.read_bytes() == b'keep me'
    assert not (tmp_path / 'report.json').exists()


def test_base_input_gate_survives_python_optimization():
    source = "from tools.sd_lut.runtime.patch_ap_native import patch; patch(b'',b'',{},worker_elf=b'')"
    result = subprocess.run([sys.executable, '-O', '-c', source], capture_output=True, text=True)
    assert result.returncode != 0 and 'ValueError: Exact pinned 2.53 AP is required' in result.stderr

"""Independent, read-only acceptance of the ordinary display CP candidate.

The exact CP/AP paths for each selected version must be explicitly provided.
Unselected versions are not loaded; missing selected inputs are errors. This module
does not install firmware or access a device.  The original bootstrap and MMU
instructions run with modeled lock, hardware-preparation and cache boundaries;
the resulting software descriptors are not physical MMU/lifetime acceptance.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import struct

import pytest

from tools.display_calibration.candidate import build_candidate, restore_candidate


ROOT = Path(__file__).resolve().parents[2]
CP_BASE = 0x108000
CALL_SITES = (0x5595A8, 0x5595B0, 0x5596F4, 0xBE176C, 0xBE181A, 0xBE1E72)
ORIGINAL_GETTERS = (0x5596E2, 0xBE175A, 0xBE1808, 0xBE1E60)
# Independent limits, not imported from the candidate builder/layout module.
CODE_LIMITS = {
    '2.53': ((0xC2F590, 0xC2FF00),),
    '2.70': ((0xC2FCEC, 0xC2FF00), (0x125D00, 0x125F00),
             (0xC2F3E0, 0xC2F490), (0x10D4A0, 0x10D500)),
}
CONFIG_RANGE = (0x10B000, 0x10C050)
STATE_RANGE = (0x10C800, 0x10C950)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture(scope='module')
def images_and_candidates():
    cache = {}
    def load(version):
        if version in cache:
            return cache[version]
        suffix = {'2.53': '253', '2.70': '270'}[version]
        names = ('A7CR_DISPLAY_CP' + suffix, 'A7CR_DISPLAY_AP' + suffix)
        if not all(os.environ.get(name) for name in names):
            raise RuntimeError('Consumer audit requires both exact CP/AP fixture paths for ' + version)
        cp, ap = (Path(os.environ[name]).read_bytes() for name in names)
        candidate = build_candidate(cp, ap, {
            'temperature_mired': 12.5, 'tint_duv': -.002,
            'rgb_gain': [.9, .93, .87], 'hue_degrees': 2,
            'saturation': .94, 'gamma_relative': 1.08, 'contrast': .1})
        cache[version] = cp, candidate
        return cache[version]
    return load


def _unchanged_outside(before, after, virtual_ranges):
    cursor = 0
    for low, high in sorted(virtual_ranges):
        low, high = low - CP_BASE, high - CP_BASE
        assert cursor <= low < high <= len(before)
        assert before[cursor:low] == after[cursor:low]
        cursor = high
    assert before[cursor:] == after[cursor:]


@pytest.mark.parametrize('version', ['2.53', '2.70'], ids=['253', '270'])
def test_candidate_only_changes_independently_allowed_ranges_and_exactly_restores(images_and_candidates, version):
    original, candidate = images_and_candidates(version)
    image = candidate['image']
    assert len(image) == len(original)
    allowed = (*CODE_LIMITS[version], CONFIG_RANGE, *((a, a + 4) for a in CALL_SITES))
    _unchanged_outside(original, image, allowed)
    for low, high in (*CODE_LIMITS[version], CONFIG_RANGE, STATE_RANGE):
        assert not any(original[low - CP_BASE:high - CP_BASE])
    assert image[STATE_RANGE[0] - CP_BASE:STATE_RANGE[1] - CP_BASE] == bytes(336)
    report = candidate['report']
    assert report['memory_permissions_modified'] is False
    assert report['camera_io'] is False
    assert report['hardware_acceptance'] == 'pending'
    assert report['physical_output_isolation_verified'] is False
    assert report['preview_equivalence_verified'] is False
    for address in ORIGINAL_GETTERS:
        offset = address - CP_BASE
        assert image[offset:offset + 4] == original[offset:offset + 4]
    assert restore_candidate(image, candidate['restoration']) == original
    # Exact full-image restoration must reject an unrelated corrupt byte, even
    # when the original code/data and all recorded fragments still match.
    changed = bytearray(image)
    changed[0x600] ^= 1
    with pytest.raises(ValueError):
        restore_candidate(bytes(changed), candidate['restoration'])
    record = copy.deepcopy(candidate['restoration'])
    record['candidate_cp_sha256'] = _sha(changed)
    record.pop('record_sha256')
    record['record_sha256'] = _sha(json.dumps(record, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode())
    with pytest.raises(ValueError, match='exact original'):
        restore_candidate(bytes(changed), record)


def test_every_existing_270_component_mapping_caller_and_state_fragment_is_preserved(images_and_candidates):
    source, candidate = images_and_candidates('2.70')
    image = candidate['image']
    report = json.loads((ROOT / 'research/sd-lut/2.70/cp_components.json').read_text())
    owner_bytes = (ROOT / 'tools/display_calibration/resources/existing-270-owners.json').read_bytes()
    owners = json.loads(owner_bytes)
    assert owners['source_cp_sha256'] == _sha(source)
    assert owners['code'] == report['code']
    assert owners['fragments'] == report['fragments']
    claimed = candidate['report']['existing_270_runtime_preservation']
    assert claimed['manifest_sha256'] == _sha(owner_bytes)
    assert claimed['code_components'] == 16
    assert claimed['fragments'] == len(report['fragments']) == 129
    assert claimed['all_bytes_preserved'] is True
    assert len(report['code']) == 16
    for component in report['code']:
        low = int(component['va'], 16) - CP_BASE
        high = low + component['bytes']
        assert _sha(source[low:high]) == component['sha256']
        assert image[low:high] == source[low:high]
    for fragment in report['fragments']:
        low = int(fragment['file'], 16)
        high = low + fragment['bytes']
        assert _sha(source[low:high]) == fragment['after_sha256']
        assert image[low:high] == source[low:high]


def _direct_bl_inventory(raw, targets):
    """Decode aligned Thumb BL encodings independently of candidate._branch."""
    inventory = {target: [] for target in targets}
    for offset in range(0, len(raw) - 3, 2):
        first = raw[offset] | raw[offset + 1] << 8
        if first & 0xF800 != 0xF000:
            continue
        second = raw[offset + 2] | raw[offset + 3] << 8
        if second & 0xD000 != 0xD000:
            continue
        sign, j1, j2 = first >> 10 & 1, second >> 13 & 1, second >> 11 & 1
        delta = ((sign << 24) | ((1 ^ j1 ^ sign) << 23) |
                 ((1 ^ j2 ^ sign) << 22) | ((first & 1023) << 12) | ((second & 2047) << 1))
        if sign:
            delta -= 1 << 25
        target = CP_BASE + offset + 4 + delta
        if target in inventory:
            inventory[target].append(CP_BASE + offset)
    return inventory


@pytest.mark.parametrize('version', ['2.53', '2.70'], ids=['253', '270'])
def test_original_direct_call_inventory_has_no_omitted_normal_upload_site(images_and_candidates, version):
    source, _ = images_and_candidates(version)
    expected = {0xBE6CB0: [0x5595A8], 0xBE7564: [0x5595B0],
                0xBCEA70: [0x5596E2, 0xBE175A, 0xBE1808, 0xBE1E60],
                0xBE7412: [0x5596F4, 0xBE176C, 0xBE181A, 0xBE1E72]}
    assert _direct_bl_inventory(source, expected) == expected
    # This inventories direct BL instructions.  It does not claim a proof of
    # every possible computed/indirect control-flow path or physical mode.


def _boot_and_main_mmu(original, image, guarded_ranges):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC,
                                   UC_ARM_REG_SP, UC_ARM_REG_R0)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    cpu.mem_map(0xC0000, 0x3100000 - 0xC0000)
    cpu.mem_map(0x3E40000, 0x10000)
    cpu.mem_write(CP_BASE, image)
    baseline = {(low, high): bytes(cpu.mem_read(low, high - low)) for low, high in guarded_ranges}
    native_main = struct.unpack_from('<I', original, 0x20000)[0]
    stop, stack = 0x3000000, 0x300F000
    stage, writes, instructions, boundaries = ['boot'], [], [0], set()
    modeled_calls = {0x61C150, 0x613DB4, 0x613740, 0x61CB8C}

    def trace(uc, address, size, _):
        instructions[0] += 1
        if (stage[0] == 'boot' and address == native_main) or address == stop:
            uc.emu_stop()
        elif stage[0] == 'boot' and address == 0x108728:
            boundaries.add(('cache', address))
            uc.reg_write(UC_ARM_REG_PC, address + 4)
        elif stage[0] == 'main' and address in modeled_calls:
            boundaries.add(('call', address))
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        elif stage[0] == 'main' and size == 4:
            word = struct.unpack('<I', uc.mem_read(address, 4))[0]
            if word & 0x0F000F10 == 0x0E000F10:
                boundaries.add(('cache', address))
                uc.reg_write(UC_ARM_REG_PC, address + 4)

    def write(_cpu, _access, address, size, _value, _data):
        if any(address < high and address + size > low for low, high in guarded_ranges):
            writes.append((address, size))

    cpu.hook_add(UC_HOOK_CODE, trace)
    cpu.hook_add(UC_HOOK_MEM_WRITE, write)
    cpu.reg_write(UC_ARM_REG_CPSR, 0xD3)
    cpu.reg_write(UC_ARM_REG_SP, stack)
    cpu.emu_start(0x108398, 0, count=2000000)
    assert cpu.reg_read(UC_ARM_REG_PC) == native_main
    stage[0] = 'main'
    cpu.reg_write(UC_ARM_REG_SP, stack)
    cpu.reg_write(UC_ARM_REG_LR, stop)
    cpu.emu_start(0x61113C, stop, count=3000000)
    assert cpu.reg_read(UC_ARM_REG_PC) == stop
    assert cpu.reg_read(UC_ARM_REG_SP) == stack
    assert not writes
    for (low, high), expected in baseline.items():
        assert bytes(cpu.mem_read(low, high - low)) == expected
    l1_base = struct.unpack('<I', cpu.mem_read(0x1A92AF4, 4))[0]

    def attributes(address):
        page = address & ~4095
        first = struct.unpack('<I', cpu.mem_read(l1_base + (page >> 20) * 4, 4))[0]
        assert first & 3 == 1
        second = struct.unpack('<I', cpu.mem_read((first & ~1023) + ((page >> 12) & 255) * 4, 4))[0]
        assert second & ~4095 == page and second & 2 == 2
        return {'ap': ((second >> 4) & 3) | ((second >> 7) & 4), 'xn': bool(second & 1),
                'shareable': bool(second & 0x400), 'tex': second >> 6 & 7,
                'cacheable': bool(second & 8), 'bufferable': bool(second & 4)}

    assert instructions[0] > 1000 and modeled_calls <= {a for kind, a in boundaries if kind == 'call'}
    return attributes


@pytest.mark.parametrize('version', ['2.53', '2.70'], ids=['253', '270'])
def test_original_boot_preserves_new_data_and_code_and_retains_native_page_permissions(images_and_candidates, version):
    original, candidate = images_and_candidates(version)
    ranges = (*CODE_LIMITS[version], CONFIG_RANGE, STATE_RANGE)
    attributes = _boot_and_main_mmu(original, candidate['image'], ranges)
    for low, high in (CONFIG_RANGE, STATE_RANGE):
        for page in range(low & ~4095, high, 4096):
            assert attributes(page) == dict(ap=1, xn=True, shareable=True, tex=0, cacheable=True, bufferable=True)
    for low, high in CODE_LIMITS[version]:
        for page in range(low & ~4095, high, 4096):
            assert attributes(page) == dict(ap=7, xn=False, shareable=True, tex=0, cacheable=True, bufferable=True)

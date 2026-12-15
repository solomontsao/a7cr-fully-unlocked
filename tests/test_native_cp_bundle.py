"""Common linkage must not collide with original payloads or advertise a DAT."""
import os
from pathlib import Path
import struct

import pytest

from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_memory import CAPABILITY_FILE, CAPABILITY_BYTES
from tools.native_recipe.cp_pack import CP_BASE


@pytest.fixture(scope='module')
def cp():
    source = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not source:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to the pinned 2.53 CP; no camera is read')
    return Path(source).read_bytes()


@pytest.fixture(scope='module')
def bundle(cp):
    return build_bundle(cp)


def test_common_linkage_preserves_fixed_payloads_and_no_capability(bundle):
    assert bundle.report['passed'] and not bundle.report['installable']
    assert not bundle.report['joint_runtime_accepted']
    assert not bundle.report['capability_descriptor_issued']
    assert set(bundle.images) == {'runtime', 'policy', 'absolute', 'gamma', 'lifecycle', 'commit', 'residual'}
    assert bundle.report['total_component_code_bytes'] <= bundle.report['reserved_code_bytes']
    for at, data in bundle.fragments.items():
        assert not (at < CAPABILITY_FILE+CAPABILITY_BYTES and at+len(data) > CAPABILITY_FILE)


def test_consumers_bind_the_actual_common_commit_callbacks(bundle):
    images = bundle.images
    assert images['commit'].policy_entry == images['policy'].entry
    assert images['policy'].validator == images['runtime'].entries['nr_validate_pack']
    assert images['commit'].lifecycle_entries == {name:images['lifecycle'].entries[name]
        for name in ('nl_pair_returned', 'nl_publish_banks')}


def test_publication_component_links_without_overwriting_residual_or_claiming_release(cp):
    linked = build_bundle(cp, publication=True)
    report, images = linked.report, linked.images
    assert report['publication_component_linked']
    assert 'publication' in images
    assert images['commit'].base+len(images['commit'].code) <= images['residual'].base == 0x127F00
    assert images['residual'].base+len(images['residual'].code) <= 0x128000
    assert report['passed'] and not report['installable']
    assert not report['all_reader_entries_covered']
    assert not report['capability_descriptor_issued']
    assert not report['joint_runtime_accepted']
    for at, raw in linked.fragments.items():
        assert not (at < CAPABILITY_FILE+CAPABILITY_BYTES and at+len(raw) > CAPABILITY_FILE)


def test_source_adapters_bind_and_fit_the_owned_gap(cp):
    linked = build_bundle(cp, schedule=True)
    report, images = linked.report, linked.images
    assert report['source_adapters_linked'] and report['publication_component_linked']
    assert images['runtime'].base+len(images['runtime'].code) <= images['source'].base == 0x1248D0
    assert images['policy'].base+len(images['policy'].code) <= images['recovery'].base == 0x124D70
    assert images['source'].base+len(images['source'].code) <= images['policy'].base == 0x124C00
    assert images['lifecycle'].source_guard
    assert images['source'].bindings['NC_BEGIN'] == images['commit'].entries['nc_begin']
    assert report['passed'] and not report['installable']
    assert not report['joint_runtime_accepted'] and not report['capability_descriptor_issued']
    assert 0x4D9C9E-CP_BASE in linked.fragments
    assert 0x4DCE08-CP_BASE in linked.fragments
    assert 0x4DDB24-CP_BASE in linked.fragments


@pytest.mark.parametrize('slot', range(6))
@pytest.mark.parametrize('domain', (0, 1))
def test_complete_linked_gamma_cannot_publish_without_real_admission(cp, bundle, slot, domain):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
        UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
        UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
        UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
    from tools.native_recipe.cp_commit import STATE_VA

    def run(linked):
        u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(0x100000, 0x3000000)
        u.mem_map(0x30000000, 0x20000)
        u.mem_write(CP_BASE, cp)
        if linked:
            for offset, data in bundle.fragments.items():
                u.mem_write(CP_BASE+offset, data)
        input_at, output, auxiliary = 0x30007000, 0x30008000, 0x3000A000
        stack, stop = 0x3001F000, 0x3001FFF0
        u.mem_write(input_at+12, struct.pack('<I', 249+slot))
        u.mem_write(input_at+6, b'\x01')
        u.mem_write(input_at+4, bytes([domain]))
        u.mem_write(input_at+40, struct.pack('<I', 3 if domain else 0))
        saved_regs = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                      UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)
        saved = [0x71620000+i*0x123 for i in range(8)]
        for reg, value in zip(saved_regs, saved): u.reg_write(reg, value)
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3),
                              (0, input_at, output, auxiliary)): u.reg_write(reg, value)
        u.reg_write(UC_ARM_REG_SP, stack)
        u.reg_write(UC_ARM_REG_LR, stop | 1)
        visited = set()
        def trace(cpu, address, size, unused):
            if address == 0xB443D8:
                raise AssertionError('Unexpected original Gamma log/assert path')
            if address in bundle.images['commit'].entries.values(): visited.add(address)
        u.hook_add(UC_HOOK_CODE, trace)
        u.emu_start(0x42BE41, stop, count=2000000)
        assert u.reg_read(UC_ARM_REG_PC) == stop
        assert u.reg_read(UC_ARM_REG_SP) == stack
        assert [u.reg_read(x) for x in saved_regs] == saved
        result = bytes(u.mem_read(output, 0x1000)), bytes(u.mem_read(auxiliary, 0x1000))
        if linked:
            assert bundle.images['commit'].entries['nc_gamma_builder'] in visited
            assert bundle.images['commit'].entries['nc_gamma_acquire'] in visited
            # No fabricated owner/epoch or RUNNING worker is supplied here.
            assert struct.unpack('<I', u.mem_read(STATE_VA+16, 4))[0] == 0
            u.reg_write(UC_ARM_REG_R0, 0)
            u.reg_write(UC_ARM_REG_LR, stop | 1)
            u.emu_start(bundle.images['commit'].entries['nc_collector_mask'] | 1, stop, count=100000)
            assert u.reg_read(UC_ARM_REG_PC) == stop
            assert u.reg_read(UC_ARM_REG_R0) == 12
        return result
    assert run(True) == run(False)

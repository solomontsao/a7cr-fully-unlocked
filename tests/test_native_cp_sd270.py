"""Strict 2.70 bytes, original producers, publication and complete recovery.

The full candidate image is loaded before any fixture initializer executes.
Explicit OS transport, calibration inputs and service storage remain offline
models. These tests never claim hardware ISP latching or camera acceptance.
"""
from dataclasses import replace
import hashlib
import struct
import zlib

import pytest

from tools.native_recipe.cp_absolute_profile_probe import compare_profile21, profile21_recovery
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_expanded_probe import authored_grids
from tools.native_recipe.cp_image_270 import build_image, verify_image
from tools.native_recipe.cp_joint_frames_probe import JointFrames
from tools.native_recipe.cp_joint_workers_probe import authored_recipe
from tools.native_recipe.cp_memory import RECEIPT_VA
from tools.native_recipe.cp_pack import PACK_BYTES, PROPOSED_VA, compile_pack, source_records
from tools.native_recipe.cp_policy import INVALID, NATIVE, RESET
from tools.native_recipe.cp_runtime import build_runtime
from tools.native_recipe.cp_runtime_probe import RuntimeMachine
from tools.native_recipe.schema import neutral_recipe
from tools.sd_lut.a7cr6 import VIEW_KEYS, fnv1a32
from tools.sd_lut.native_bin_v9 import NativeBIN9, build as build_bin


def package270(*, reset=False, zero_residual=False):
    """Distinct declared inputs; empty icon rasters are not display evidence."""
    grids = [bytes(1215)]*6 if reset or zero_residual else authored_grids()
    slots = [dict(name=f'Offline slot {i+1}', code=f'T{i+1}', table=grid,
                  **dict(zip(VIEW_KEYS, [bytes(n) for n in (5600, 5600, 3840, 3840)], strict=True)))
             for i, grid in enumerate(grids)]
    recipes = [None]*6 if reset else [authored_recipe(i, contract=4) for i in range(6)]
    return build_bin(slots, recipes)


@pytest.fixture(scope='module')
def image270(linked270):
    cp, bundle = linked270
    package = package270()
    candidate = build_image(cp, package, bundle=bundle)
    return linked270, dict(contract=4, sd_bin=package, cp_image=candidate)


def test_requires_exact_strict_immutable_frame_target():
    with pytest.raises(ValueError, match='immutable'):
        build_runtime(sd270=True)
    with pytest.raises(ValueError):
        build_runtime(immutable=True, sd260=True, sd270=True)
    with pytest.raises(ValueError, match='frames'):
        build_bundle(b'', schedule=True, sd270=True)


def test_image_binds_runtime_payload_initial_state_and_unchanged_source(image270):
    linked, inputs = image270
    cp, bundle = linked
    package, candidate = inputs['sd_bin'], inputs['cp_image']
    report = verify_image(cp, bundle, package, candidate)
    assert report['cp_sha256'] == hashlib.sha256(candidate.raw).hexdigest()
    assert report['cold_state']['successful_stage_receipts'] == 0
    assert report['capability']['paired_with_complete_runtime']
    assert len(report['component_code']) == 16 and len(candidate.raw) == len(cp)
    assert candidate.raw[0x1B300:0x1B308] == b'A7NRAP04'
    assert candidate.raw[0xA000:0xA008] == b'A7NRRUN4'
    assert candidate.raw[0x8000:0x8004] == b'A7L6'
    previous = 0
    for row in report['changed_spans']:
        at, count = row['file'], row['bytes']
        assert candidate.raw[previous:at] == cp[previous:at]
        previous = at+count
    assert candidate.raw[previous:] == cp[previous:]
    bad = bytearray(candidate.raw)
    bad[-1] ^= 1
    with pytest.raises(ValueError, match='provenance'):
        verify_image(cp, bundle, package, replace(candidate, raw=bytes(bad)))
    with pytest.raises(ValueError, match='provenance'):
        verify_image(cp, bundle, package, replace(candidate, report={**report, 'native_contract': 3}))
    with pytest.raises(ValueError, match='strict'):
        build_image(cp, package, bundle=replace(bundle, report={**bundle.report, 'sd_input': {}}))
    for offset in (0x4B6E10-0x108000, 0x9D80):
        missing = dict(bundle.fragments)
        del missing[offset]
        with pytest.raises(ValueError, match='hook/state fragment set'):
            build_image(cp, package, bundle=replace(bundle, fragments=missing))
        modified = dict(bundle.fragments)
        old = modified[offset]
        modified[offset] = bytes([old[0] ^ 1])+old[1:]
        with pytest.raises(ValueError, match='hook/state fragment bytes'):
            build_image(cp, package, bundle=replace(bundle, fragments=modified))


def test_six_slot_complete_image_and_original_recovery(image270):
    linked, inputs = image270
    j = JointFrames(*linked, **inputs)
    assert j.machine.loaded_cp_sha256 == inputs['cp_image'].report['cp_sha256']
    assert hashlib.sha256(j.machine.loaded_protocol_state).hexdigest() == inputs['cp_image'].report['cold_state']['sha256']
    rows = [j.generation(slot) for slot in range(6)]
    assert [row['published_epoch'] for row in rows] == [1, 2, 3, 4, 5, 6]
    assert all(row['mode'] == NATIVE and row['stages'] == [1, 1, 0, 1, 1] for row in rows)
    failed = j.generation(4, fault=True)
    assert failed['published_epoch'] == 6 and failed['original_apply_bits'] == 0
    recovered = j.generation(4, recover=True)
    assert recovered['published_epoch'] == 8 and recovered['stages'] == [6, 6, 0, 6, 6]
    again = j.generation(4, drain=True)
    assert again['published_epoch'] == 9 and again['expected_sha256'] == rows[4]['expected_sha256']
    assert again['expected_sha256'] != recovered['expected_sha256']


@pytest.mark.parametrize('slot', range(6))
def test_profile21_six_slots_match_original_target_data_oracle(image270, slot):
    linked, inputs = image270
    result = compare_profile21(*linked, slot, colour_first=bool(slot % 2), **inputs)
    assert result['consumer_output_matches_native_reference']
    assert result['parameter'] == 21 and result['domain'] == 1


@pytest.mark.parametrize('fault', ['matrix_selector', 'cc1_selector', 'matrix_data',
                                  'cc1_data', 'late_cc1', 'mixed_parameter', 'mixed_domain'])
def test_profile21_rejections_use_real_parent_and_complete_native_recovery(image270, fault):
    linked, inputs = image270
    result = profile21_recovery(*linked, fault, **inputs)
    assert not result['first_eligible'] and result['published_epoch'] == 2
    assert result['recovery_status'] == [6, 6, 0, 6, 6]


@pytest.mark.parametrize('profile21', [False, True])
def test_irq_parent_companions_collector_frame_and_upload(image270, profile21):
    from test_native_cp_irq_schedule import ComparatorMachine, replay_irq
    linked, inputs = image270
    j = JointFrames(*linked, machine_factory=ComparatorMachine, **inputs)
    replay_irq(*linked, j, profile21=profile21)


def test_restart_cannot_reset_live_generation_or_recovery(image270, monkeypatch):
    from test_native_cp_hot_init import exercise_worker_restarts
    linked, inputs = image270
    exercise_worker_restarts(JointFrames(*linked, **inputs), monkeypatch)


def test_alternate_frames_retain_retirement_until_original_final_free(image270):
    from test_native_cp_sd260 import exercise_alternate_retirement
    linked, inputs = image270
    exercise_alternate_retirement(linked, JointFrames(*linked, **inputs))


@pytest.mark.parametrize('reset', [False, True])
def test_zero_residual_is_native_when_recipe_present_or_full_reset(linked270, reset):
    cp, bundle = linked270
    package = package270(reset=reset, zero_residual=True)
    candidate = build_image(cp, package, bundle=bundle)
    j = JointFrames(cp, bundle, contract=4, sd_bin=package, cp_image=candidate)
    for slot in range(6):
        row = j.generation(slot)
        assert row['mode'] == (RESET if reset else NATIVE)
        assert row['stages'] == ([6, 6, 0, 6, 6] if reset else [1, 1, 0, 1, 1])


def test_rejects_foreign_revisions_and_residual_only_with_valid_checksums(linked270):
    cp, bundle = linked270
    templates, table, routes = source_records(cp)
    image = bundle.images['runtime']
    machine = RuntimeMachine(image, templates, table+routes)
    policy = bundle.images['policy']
    machine.u.mem_write(policy.base, policy.code)
    machine.image = replace(image, entries={**image.entries, 'nr_classify': policy.entry})
    grids = authored_grids()
    valid, _ = compile_pack(cp, [neutral_recipe(contract=4)]*6, grids, contract=4)
    machine.u.mem_write(PROPOSED_VA, valid)
    assert machine.call('nr_validate_full') == 1
    foreign = [bytes(PACK_BYTES)]
    foreign += [compile_pack(cp, [neutral_recipe(contract=n)]*6, grids, contract=n)[0]
                for n in (1, 2, 3)]
    malformed = bytearray(compile_pack(cp, [None]*6, [bytes(1215)]*6, contract=4)[0])
    malformed[0xF400] = 1
    # Recompute both checksums so the NATIVE/RESET semantic check is required.
    struct.pack_into('<I', malformed, 0x900+12, fnv1a32(malformed[0xF400:0xF400+1215]))
    malformed[64:68] = bytes(4)
    struct.pack_into('<I', malformed, 64, zlib.crc32(malformed))
    for raw in foreign:
        machine.u.mem_write(PROPOSED_VA, raw)
        for receipt in (bytes(8), struct.pack('<I', 0x3256524E)+raw[64:68]):
            machine.u.mem_write(RECEIPT_VA, receipt)
            assert not machine.call('nr_validate_full')
            assert not machine.call('nr_validate_pack')
            assert machine.call('nr_classify', machine.token, 0) == INVALID
    machine.u.mem_write(PROPOSED_VA, bytes(malformed))
    machine.u.mem_write(RECEIPT_VA, bytes(8))
    assert not machine.call('nr_validate_full') and not machine.call('nr_validate_pack')
    # Even an artificial cached receipt cannot expose residual-only through
    # policy. A real loaded image always starts with the receipt zeroed.
    machine.u.mem_write(RECEIPT_VA, struct.pack('<I', 0x3256524E)+malformed[64:68])
    assert machine.call('nr_classify', machine.token, 0) == INVALID
    assert NativeBIN9.parse(package270()).modes == ('native',)*6

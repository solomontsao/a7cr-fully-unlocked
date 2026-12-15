"""Flat v9 / revision-4 format and actual AArch64 transaction coverage.

Most fault cases use explicit synthetic capability preconditions. They verify
the AP transaction contract; actual CP consumption is a separate integration.
No test writes a camera or a physical SD card.
"""
import ctypes
import hashlib
import struct

import pytest

from tools.native_recipe import cp_pack
from tools.native_recipe.capability import decode_capability, require_package_contract
from tools.native_recipe.schema import (
    CONTRACTS, SD270_ABI_SHA256, encode_recipe, neutral_recipe, scale_recipe,
)
from tools.sd_lut import diagnostics
from tools.sd_lut.a7cr6 import A7CR6, FormatError, build as build_assets, fnv1a32
from tools.sd_lut.native_bin import NativeBIN, build as build_v8, parse_package
from tools.sd_lut import native_bin_v9 as v9
from tools.sd_lut.runtime.build import build, ENTRY, END
from tools.sd_lut.runtime.emulate import Machine, PowerCut, elf_languages
from tools.sd_lut.runtime.factory_emulate import FactoryMachine
from tools.sd_lut.runtime.oracle import Core, check_resources
from test_sd_native_contract import descriptor, package as old_package
from test_sd_native_pack import _compile
from test_sd_native_transaction import (
    BIN, BIN7, CP, CAPABILITY, JOURNAL, TEMPLATES, TABLE_ROUTES,
    capable_fixture, assert_clean, durable, transaction_events,
)
from test_sd_runtime import synthetic
from test_sd_260 import interrupted


def package(mask=63):
    assets = A7CR6.parse(BIN7).to_slots()
    recipes = []
    for slot in range(6):
        assets[slot]['name'] = 'Native ' + str(slot + 1)
        assets[slot]['code'] = 'N' + str(slot + 1)
        recipe = neutral_recipe(contract=4)
        recipe['matrix'][2][15][5] += slot + 1
        recipe['cc1'][2][4] += slot + 1
        for curve in recipe['gamma']:
            curve['y'] = [y * (10 + slot) // 10 for y in curve['y']]
        if mask & (1 << slot):
            recipes.append(recipe)
            assets[slot]['table'] = bytes(((i * 13 + slot * 7) % 127 - 63) & 255 for i in range(1215))
        else:
            recipes.append(None)
            assets[slot]['table'] = bytes(1215)
    return v9.build(assets, recipes)


def fixture(elf, contract=4):
    languages, files = capable_fixture(elf)
    cp = bytearray(files[CP].data)
    cp[CAPABILITY:CAPABILITY + 64] = descriptor(contract) if contract else bytes(64)
    files[CP].data = bytes(cp)
    return languages, files


def expected_cp(before, data):
    doc = v9.NativeBIN9.parse(data)
    pack, _ = cp_pack.compile_pack_records(TEMPLATES, TABLE_ROUTES, doc.native_recipes,
                                            doc.residuals, contract=4)
    out = bytearray(before)
    struct.pack_into('<6I', out, 0x8008, *(fnv1a32(x) for x in doc.residuals))
    out[0x8020:0x8000 + 7322] = b''.join(doc.residuals)
    out[0xA000:0x1B280] = pack
    return bytes(out)


def assert_log(machine, result):
    raw = machine.files['/tmp/a7cr.sd-diagnostic'].data
    log = diagnostics.parse(raw)
    assert log['firmware_version'] == '2.70' and log['schema_version'] == 3
    assert log['final_status'] == result['status']
    if 'A:/A7CRSYN.LOG' in machine.sd_files:
        card = diagnostics.parse(machine.sd_files['A:/A7CRSYN.LOG'])
        assert card['firmware_version'] == '2.70' and card['final_status'] == result['status']


@pytest.fixture(scope='module')
def strict270(tmp_path_factory):
    elf, library, report = build(tmp_path_factory.mktemp('sd270'), sd270=True)
    return elf, Core(library), report


@pytest.mark.parametrize('mask', [0, 1, 21, 63])
def test_v9_roundtrip_and_complete_compiler_agreement(strict270, mask):
    _, core, report = strict270
    data = package(mask)
    doc = v9.NativeBIN9.parse(data)
    assert len(data) == v9.FILE_SIZE == 190684 and data[:8] == b'A7CR270\0'
    assert doc.format_version == 9 and doc.native_contract == 4 and doc.active_mask == mask
    assert len(doc.icons) == 24 and len(doc.residuals) == 6
    # Historical tools must reject this new file, not silently discard its
    # native stages through a legacy union-reader fallback.
    with pytest.raises(FormatError):
        parse_package(data)
    with pytest.raises(FormatError):
        NativeBIN.parse(data)
    assert v9.build(doc.to_slots(), doc.native_recipes) == data
    assert core.lib.sync_validate(data, len(data)) == 0
    wanted, info = cp_pack.compile_pack_records(TEMPLATES, TABLE_ROUTES,
                                               doc.native_recipes, doc.residuals, contract=4)
    n, actual = _compile(core, data)
    assert n == cp_pack.PACK_BYTES and actual == wanted and actual[:8] == b'A7NRRUN4'
    assert info['native_contract'] == 4 and info['native_abi_sha256'] == SD270_ABI_SHA256
    assert report['sd270'] and report['native_transaction']['accepted_bin_versions'] == [9]
    assert report['native_transaction']['native_contracts'] == [4]
    assert 0 < report['code_bytes'] <= END - ENTRY
    for recipe in doc.native_recipes:
        if recipe is not None:
            assert scale_recipe(recipe, 1) == recipe and scale_recipe(recipe, 0) is None


@pytest.mark.parametrize('old', [BIN, BIN7, old_package(1), old_package(2), old_package(3)])
def test_v9_does_not_accept_old_containers_or_silently_wrap_them(strict270, old):
    _, core, _ = strict270
    with pytest.raises(FormatError):
        v9.NativeBIN9.parse(old)
    assert core.lib.sync_validate(old, len(old)) < 0
    n, pack = _compile(core, old)
    assert n < 0 and pack == bytes([0x55]) * cp_pack.PACK_BYTES
    with pytest.raises(ValueError):
        require_package_contract(descriptor(4), old)
    with pytest.raises(FormatError):
        build_v8(BIN7, [neutral_recipe(contract=4)] * 6, native_contract=4)


@pytest.mark.parametrize('contract', [0, 1, 2, 3, 4])
def test_v9_capability_requires_exact_revision_and_identity(strict270, contract):
    _, core, _ = strict270
    data = package()
    value = descriptor(contract) if contract else bytes(64)
    core.lib.sync_native_capability.argtypes = [ctypes.c_char_p, ctypes.c_uint]
    assert core.lib.sync_native_capability(value, 64) == contract
    if contract == 4:
        assert decode_capability(value).abi_sha256 == SD270_ABI_SHA256
        assert require_package_contract(value, data).contract == 4
    else:
        with pytest.raises(ValueError):
            require_package_contract(value, data)


def malformed(problem):
    raw = bytearray(package())
    if problem == 'truncated': return bytes(raw[:-1])
    if problem == 'trailing': return bytes(raw + b'\0')
    if problem == 'digest':
        raw[-1] ^= 1
        return bytes(raw)
    if problem == 'magic': raw[0] ^= 1
    elif problem == 'version': struct.pack_into('<I', raw, 8, 8)
    elif problem == 'firmware': struct.pack_into('<I', raw, 24, 0x260)
    elif problem == 'contract': struct.pack_into('<I', raw, 28, 3)
    elif problem == 'abi': raw[32] ^= 1
    elif problem == 'section': struct.pack_into('<I', raw, 104, 516)
    elif problem == 'slot_order': struct.pack_into('<I', raw, 128, 2)
    elif problem == 'mode': struct.pack_into('<I', raw, 132, 2)
    elif problem == 'alias': struct.pack_into('<I', raw, 128 + 64 + 48, v9.NATIVE_OFFSET)
    elif problem == 'reserved': raw[128 + 60] = 1
    elif problem == 'name': raw[128 + 8] = 0
    elif problem == 'code': raw[128 + 40] = ord('a')
    elif problem == 'wrong_record': raw[512:512 + 9216] = encode_recipe(neutral_recipe(contract=3))
    elif problem == 'gamma_endpoint': struct.pack_into('<I', raw, 512 + 832 + 128 * 4, 0x40000)
    elif problem == 'matrix_delta': struct.pack_into('<h', raw, 512 + 8056, -32768)
    elif problem == 'cc1_gain': struct.pack_into('<h', raw, 512 + 8632 + 8, 1024)
    elif problem == 'residual': raw[v9.RESIDUAL_OFFSET] = 64
    elif problem == 'reset_with_residual':
        struct.pack_into('<I', raw, 132, 0)
        raw[512:512 + 9216] = bytes(9216)
    elif problem == 'native_without_recipe': raw[512:512 + 9216] = bytes(9216)
    elif problem == 'padding': raw[63098] = 1
    elif problem == 'icon': raw[v9.ICONS_OFFSET] = 0
    else: raise ValueError(problem)
    raw[64:96] = v9._digest(raw)
    return bytes(raw)


@pytest.mark.parametrize('problem', [
    'truncated', 'trailing', 'digest', 'magic', 'version', 'firmware', 'contract',
    'abi', 'section', 'slot_order', 'mode', 'alias', 'reserved', 'name', 'code',
    'wrong_record', 'gamma_endpoint', 'matrix_delta', 'cc1_gain', 'residual',
    'reset_with_residual', 'native_without_recipe', 'padding', 'icon',
])
def test_rehashed_invalid_inputs_fail_both_parsers_without_compiler_writes(strict270, problem):
    _, core, _ = strict270
    data = malformed(problem)
    with pytest.raises(FormatError):
        v9.NativeBIN9.parse(data)
    assert core.lib.sync_validate(data, len(data)) < 0
    n, output = _compile(core, data)
    assert n < 0 and output == bytes([0x55]) * cp_pack.PACK_BYTES


def test_reset_rejects_residual_at_authoring_and_compile_boundaries():
    doc = v9.NativeBIN9.parse(package())
    with pytest.raises(FormatError, match='reset'):
        v9.build(doc.to_slots(), [None] * 6)
    with pytest.raises(cp_pack.CPContractError, match='reset'):
        cp_pack.compile_pack_records(TEMPLATES, TABLE_ROUTES, [None] * 6, doc.residuals, contract=4)
    with pytest.raises(FormatError):
        v9.build(doc.to_slots(), [neutral_recipe(contract=3)] * 6)


def test_revision4_descriptor_corruption_rejected_by_both_decoders(strict270):
    _, core, _ = strict270
    core.lib.sync_native_capability.argtypes = [ctypes.c_char_p, ctypes.c_uint]
    original = descriptor(4)
    for at in (0, 7, 8, 12, 16, 20, 24, 28, 32, 63):
        value = bytearray(original)
        value[at] ^= 1
        with pytest.raises(ValueError):
            decode_capability(value)
        assert core.lib.sync_native_capability(bytes(value), len(value)) < 0


@pytest.mark.parametrize('capability', [0, 1, 2, 3, 4])
def test_actual_worker_requires_descriptor_before_any_target_mutation(strict270, capability):
    elf, _, _ = strict270
    languages, files = fixture(elf, capability)
    before = durable(files)
    data = package()
    machine = Machine(elf, languages, files, data, accelerate_crc=False)
    result = machine.run()
    assert_log(machine, result)
    assert_clean(machine)
    if capability != 4:
        assert result['status'] == (-88 if capability == 0 else -90)
        assert durable(machine.files) == before and not transaction_events(machine)
    else:
        assert result['status'] == 0 and result['changed'] == 71
        after = durable(machine.files)
        assert after[CP] == expected_cp(before[CP], data)
        resources = build_assets(v9.NativeBIN9.parse(data).to_slots(), format_version=7)
        counts = check_resources({k:v for k,v in before.items() if k != CP}, after, resources)
        assert counts['exact_icons'] == 24 and counts['language_files'] == 68


def test_actual_worker_rejects_old_bin_without_overwriting_active_recipe(strict270):
    elf, _, _ = strict270
    languages, files = fixture(elf)
    data = package()
    files[CP].data = expected_cp(files[CP].data, data)
    for old in (BIN, BIN7, old_package(1), old_package(2), old_package(3)):
        before = durable(files)
        machine = Machine(elf, languages, files, old, accelerate_crc=False)
        result = machine.run()
        assert result['status'] == -90 and not transaction_events(machine)
        assert durable(machine.files) == before
        assert_log(machine, result)
        assert_clean(machine)


def test_actual_full_reset_restore_and_second_cold_start_are_byte_exact(strict270):
    elf, _, _ = strict270
    languages, files = fixture(elf)
    original = package()
    for data in (original, package(21), package(0), original):
        before = durable(files)
        machine = Machine(elf, languages, files, data, accelerate_crc=False, slide=0x200000)
        result = machine.run()
        assert result['status'] == 0
        assert machine.files[CP].data == expected_cp(before[CP], data)
        assert_log(machine, result)
        assert_clean(machine)
        repeated = Machine(elf, languages, machine.files, data, accelerate_crc=False)
        status = repeated.run()
        assert status['status'] == status['changed'] == 0 and not transaction_events(repeated)
        assert durable(repeated.files) == durable(machine.files)
        assert_log(repeated, status)
        files = repeated.files


@pytest.mark.parametrize('cut', ['first_rename', 'partial_cp', 'commit_record'])
def test_actual_v9_powercut_recovers_entire_snapshot_before_sd_scan(strict270, cut):
    elf, _, _ = strict270
    languages, files = fixture(elf)
    before = durable(files)
    data = package()
    first = next(iter(files))
    def fault(machine, event):
        if cut == 'partial_cp' and event['op'] == 'pwrite': return 40000
        if (cut == 'first_rename' and event['op'] == 'after_rename' and event.get('target') == first
            or cut == 'partial_cp' and event['op'] == 'after_pwrite'
            or cut == 'commit_record' and event['op'] == 'after_rename' and event['path'] == JOURNAL + '.commit'):
            raise PowerCut()
    machine = Machine(elf, languages, files, data, accelerate_crc=False, fault=fault)
    assert machine.run()['power_cut']
    resumed = Machine(elf, languages, machine.files, None, sd_present=False, accelerate_crc=False)
    result = resumed.run()
    assert result['status'] == -130
    after = durable(resumed.files)
    if cut != 'commit_record':
        assert after == before
    else:
        assert after[CP] == expected_cp(before[CP], data)
        check_resources({k:v for k,v in before.items() if k != CP}, after,
                        build_assets(v9.NativeBIN9.parse(data).to_slots(), format_version=7))
    reads = [i for i,e in enumerate(resumed.events) if e['op'] == 'sd_open']
    writes = [i for i,e in enumerate(resumed.events) if e in transaction_events(resumed)]
    assert reads and (not writes or max(writes) < min(reads))
    assert_clean(resumed)
    assert_log(resumed, result)


@pytest.mark.parametrize('capability', [0, 1, 2, 3])
@pytest.mark.parametrize('committed', [False, True])
def test_old_journal_recovery_precedes_old_bin_rejection(strict270, compiled, capability, committed):
    # Dropping old BIN admission must not strand a previously durable v2/v3
    # journal. No old recipe becomes eligible in the new CP consumer.
    elf = strict270[0]
    languages, files, expected = interrupted(compiled[0], capability, committed)
    machine = Machine(elf, languages, files, BIN7, accelerate_crc=False)
    result = machine.run()
    assert result['status'] == -90 and durable(machine.files) == expected
    retired = next(i for i,e in enumerate(machine.events)
                   if e['op'] == 'after_unlink' and e['path'] == JOURNAL)
    first_card = next(i for i,e in enumerate(machine.events) if e['op'] == 'sd_open')
    assert retired < first_card
    writes = {id(e) for e in transaction_events(machine)}
    assert not any(id(e) in writes for e in machine.events[first_card:])
    assert_clean(machine)
    assert_log(machine, result)


def test_v9_capacity_budget_rejects_shortfall_without_target_changes(strict270):
    elf = strict270[0]
    languages, files = fixture(elf)
    data = package()
    observed = Machine(elf, languages, files, data, accelerate_crc=False)
    result = observed.run()
    assert result['status'] == 0
    need = struct.unpack_from('<Q', observed.files['/tmp/a7cr.sd-diagnostic'].data, 88)[0]
    before = durable(files)
    denied = Machine(elf, languages, files, data, free_blocks=need - 1, accelerate_crc=False)
    status = denied.run()
    assert status['status'] == -190 and durable(denied.files) == before
    assert not transaction_events(denied)
    allowed = Machine(elf, languages, files, data, free_blocks=need, accelerate_crc=False)
    accepted = allowed.run()
    assert accepted['status'] == 0 and durable(allowed.files) == durable(observed.files)
    assert_log(denied, status)
    assert_log(allowed, accepted)
    assert_clean(denied)
    assert_clean(allowed)


@pytest.mark.parametrize('reset', [False, True])
def test_factory_and_worker_real_diagnostic_versions(strict270, reset):
    elf, _, _ = strict270
    languages, files = fixture(elf)
    machine = FactoryMachine(elf, languages, files, package(0 if reset else 63), accelerate_crc=False)
    machine.invoke_hook(0)
    start = machine.start_snapshot()
    assert start['thread_created'] and start['firmware_version'] == '2.70'
    result = machine.run_created_worker()
    assert result['status'] == 0
    assert_log(machine, result)

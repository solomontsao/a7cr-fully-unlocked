"""Execute the AArch64 transaction with synthetic CP capability authorization.

The descriptor in this fixture is a deliberate test precondition. No consumer
installation, executable BOOT permission, real CP activation or camera I/O is
claimed by these filesystem/worker fault tests.
"""
import copy
import json
from pathlib import Path
import struct
import zlib

import pytest

from tools.native_recipe import cp_pack
from tools.native_recipe.schema import ABI_SHA256, neutral_recipe
from tools.sd_lut.a7cr6 import A7CR6, fnv1a32
from tools.sd_lut import diagnostics
from tools.sd_lut.native_bin import NativeBIN, build, parse_package
from tools.sd_lut.runtime.emulate import File, Machine, PowerCut, elf_languages
from tools.sd_lut.runtime.oracle import check_resources
from test_sd_runtime import (BIN, BIN7, CP, JOURNAL, PREPARE, changed_bin,
                            legacy_journal, raw, synthetic)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = json.loads((ROOT/'tests/fixtures/native-source.json').read_text())
TEMPLATES = tuple(bytes.fromhex(x['raw_hex']) for x in SOURCE['templates'])
TABLE_ROUTES = bytes.fromhex(SOURCE['table_routes']['raw_hex'])
WINDOW = 0x8000
WINDOW_BYTES = 0x13280
CAPABILITY = 0x1B300
DESCRIPTOR = struct.pack('<8s6I32s', b'A7NRAP01', 1, WINDOW, WINDOW_BYTES,
                         0xA000, cp_pack.PACK_BYTES, 1, bytes.fromhex(ABI_SHA256))
CP_STAGE = '/usr/share/app/.a7cr-sync2-cp.stage'
CP_BACK = '/usr/share/app/.a7cr-sync2-cp.back'


def native_bin(mask=63, changed=False):
    recipe = neutral_recipe()
    if changed:
        recipe['matrix'][2][15][5] += 6
        recipe['cc1'][2][4] += 7
        for curve in recipe['gamma']:
            curve['y'] = [y*3//2 for y in curve['y']]
    return build(changed_bin(7) if changed else BIN7,
                 [recipe if mask & (1 << slot) else None for slot in range(6)])


def capable_fixture(elf):
    languages, files = synthetic(elf_languages(elf))
    cp = bytearray(cp_pack.CP_BYTES)
    cp[:len(files[CP].data)] = files[CP].data
    cp[CAPABILITY:CAPABILITY+64] = DESCRIPTOR
    for pointer, template in zip(cp_pack.TEMPLATE_POINTERS, TEMPLATES):
        at = pointer-cp_pack.CP_BASE
        cp[at:at+len(template)] = template
    at = cp_pack.NATIVE_TABLE_VA-cp_pack.CP_BASE
    cp[at:at+len(TABLE_ROUTES)] = TABLE_ROUTES
    files[CP].data = bytes(cp)
    return languages, files


def expected_cp(before, package):
    doc = parse_package(package)
    legacy = doc.legacy if isinstance(doc, NativeBIN) else doc
    recipes = doc.native_recipes if isinstance(doc, NativeBIN) else [None]*6
    grids = [x[0] for x in legacy.tables]
    pack, _ = cp_pack.compile_pack_records(TEMPLATES, TABLE_ROUTES, recipes, grids)
    cp = bytearray(before)
    struct.pack_into('<6I', cp, WINDOW+8, *(fnv1a32(x) for x in grids))
    cp[WINDOW+32:WINDOW+7322] = b''.join(grids)
    cp[0xA000:0xA000+len(pack)] = pack
    return bytes(cp)


def assert_installed(before, after, package):
    doc = parse_package(package)
    legacy = doc.legacy.raw if isinstance(doc, NativeBIN) else package
    check_resources({p: b for p, b in before.items() if p != CP}, after, legacy)
    assert after[CP] == expected_cp(before[CP], package)
    assert after[CP][CAPABILITY:CAPABILITY+64] == DESCRIPTOR


def transaction_events(machine):
    return [e for e in machine.events if e['op'] in
            ('write', 'pwrite', 'rename', 'unlink', 'link') and
            e['path'].startswith(('/usr/', '/cp/'))]


def assert_clean(machine):
    assert not [p for p in machine.files if '.a7s2-' in p or '.a7cr-sync2' in p]
    assert machine.usr_flags == machine.initial_usr_flags


def durable(files):
    return raw(files, [p for p in files if p.startswith(('/usr/', '/cp/'))])


@pytest.mark.parametrize('slide', [0, 0x200000])
def test_v8_all_stages_changed_switch_reset_and_two_cold_starts(compiled, slide):
    elf, _, report = compiled
    assert report['code_bytes'] <= 32768
    languages, files = capable_fixture(elf)
    targets = tuple(files)
    for package in (native_bin(), native_bin(21, True), BIN7, native_bin(1), BIN):
        before = raw(files, targets)
        m = Machine(elf, languages, files, package, slide=slide)
        result = m.run()
        assert result['status'] == 0 and result['changed'] > 0
        assert_installed(before, raw(m.files, before), package)
        assert_clean(m)
        commits = [e for e in m.events if e['op'] in ('after_rename', 'after_pwrite')
                   and not e['path'].startswith(JOURNAL)]
        assert commits[-1]['op'] == 'after_pwrite' and commits[-1]['path'] == CP
        files = m.files
        for _ in range(2):
            again = Machine(elf, languages, files, package, slide=slide)
            repeated = again.run()
            assert repeated['status'] == 0 and repeated['changed'] == 0
            assert not transaction_events(again)
            assert_clean(again)
            files = again.files


@pytest.mark.parametrize('problem', ['legacy', 'descriptor_missing', 'descriptor_magic',
    'descriptor_version', 'descriptor_offset', 'descriptor_length', 'descriptor_flags',
    'descriptor_abi', 'template0', 'template1', 'template2', 'routes', 'table', 'bin'])
def test_unproven_or_inconsistent_native_contract_has_no_writes(compiled, problem):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf)
    package = native_bin()
    cp = bytearray(files[CP].data)
    if problem == 'legacy':
        languages, files = synthetic(elf_languages(elf))
    else:
        if problem == 'descriptor_missing':
            cp[CAPABILITY:CAPABILITY+64] = bytes(64)
        elif problem.startswith('descriptor_'):
            offset = dict(magic=0, version=8, offset=12, length=16, flags=28, abi=32)
            cp[CAPABILITY+offset[problem.split('_')[1]]] ^= 1
        elif problem.startswith('template'):
            cp[cp_pack.TEMPLATE_POINTERS[int(problem[-1])]-cp_pack.CP_BASE] ^= 1
        elif problem in ('table', 'routes'):
            pointer = cp_pack.NATIVE_TABLE_VA if problem == 'table' else cp_pack.NATIVE_ROUTES_VA
            cp[pointer-cp_pack.CP_BASE] ^= 1
        elif problem == 'bin':
            package = package[:-1] + bytes([package[-1] ^ 1])
        files[CP].data = bytes(cp)
    before = raw(files, files)
    m = Machine(elf, languages, files, package)
    assert m.run()['status'] < 0
    assert raw(m.files, before) == before and not transaction_events(m)
    assert_clean(m)


@pytest.mark.parametrize('package', [BIN, BIN7])
@pytest.mark.parametrize('header_lost', [False, True])
def test_lost_descriptor_with_native_pack_cannot_report_legacy_success(compiled, package, header_lost):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf)
    cp = bytearray(expected_cp(files[CP].data, native_bin()))
    cp[CAPABILITY:CAPABILITY+64] = bytes(64)
    if header_lost:
        cp[0xA000:0xA100] = bytes(256)
    files[CP].data = bytes(cp)
    before = raw(files, files)
    m = Machine(elf, languages, files, package)
    assert m.run()['status'] == -88
    assert raw(m.files, before) == before and not transaction_events(m)


def test_native_only_change_and_legacy_reset_do_not_skip_equal_luts(compiled):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf)
    first = Machine(elf, languages, files, native_bin())
    assert first.run()['status'] == 0
    targets = tuple(files)
    files = first.files
    for package in (native_bin(21), BIN7):
        before = raw(files, targets)
        m = Machine(elf, languages, files, package)
        result = m.run()
        assert result['status'] == 0 and result['changed'] == 1
        assert_installed(before, raw(m.files, targets), package)
        assert all(m.files[p].data == before[p] for p in targets if p != CP)
        assert m.files[CP].data[WINDOW:WINDOW+7322] == before[CP][WINDOW:WINDOW+7322]
        assert_clean(m)
        files = m.files


@pytest.mark.parametrize('cut', ['prepare_partial', 'cp_backup', 'cp_stage', 'first_rename',
    'cp_lut_partial', 'cp_header_partial', 'cp_record_partial', 'cp_complete',
    'commit_rename', 'cleanup'])
def test_expanded_window_power_cut_restores_or_finishes_without_card(compiled, cut):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf)
    before = raw(files, files)
    package = native_bin(21, True)
    first = next(iter(files))
    def fault(m, e):
        if cut == 'prepare_partial' and e['op'] == 'write' and e['path'] == PREPARE:
            return 9  # Interrupted immediately after new journal-version byte.
        if e['op'] == 'pwrite' and cut.startswith('cp_'):
            partial = dict(cp_lut_partial=100, cp_header_partial=8200, cp_record_partial=40000)
            if cut in partial:
                return partial[cut]
        match = (
            cut == 'prepare_partial' and e['op'] == 'after_write' and e['path'] == PREPARE or
            cut == 'cp_backup' and e['op'] == 'after_write' and e['path'] == CP_BACK or
            cut == 'cp_stage' and e['op'] == 'after_write' and e['path'] == CP_STAGE or
            cut == 'first_rename' and e['op'] == 'after_rename' and e.get('target') == first or
            cut in ('cp_lut_partial', 'cp_header_partial', 'cp_record_partial', 'cp_complete')
                and e['op'] == 'after_pwrite' or
            cut == 'commit_rename' and e['op'] == 'after_rename' and e['path'] == JOURNAL+'.commit' or
            cut == 'cleanup' and e['op'] == 'after_unlink' and e['path'].endswith('-back'))
        if match:
            raise PowerCut()
    m = Machine(elf, languages, files, package, fault=fault)
    assert m.run()['power_cut']
    if JOURNAL in m.files:
        journal = m.files[JOURNAL].data
        assert struct.unpack_from('<I', journal, 8)[0] == 3
        assert struct.unpack_from('<I', journal, 28+70*16)[0] == WINDOW_BYTES
        assert struct.unpack_from('<I', journal, 36+70*16)[0] == WINDOW_BYTES
    resumed = Machine(elf, languages, m.files, None, sd_present=False)
    result = resumed.run()
    assert result['status'] == -130
    if cut in ('commit_rename', 'cleanup'):
        assert_installed(before, raw(resumed.files, before), package)
    else:
        assert raw(resumed.files, before) == before
    assert_clean(resumed)
    second = Machine(elf, languages, resumed.files, None, sd_present=False)
    assert second.run()['status'] == -130
    assert not transaction_events(second)
    assert raw(second.files, before) == raw(resumed.files, before)


@pytest.mark.parametrize('problem', ['cp_short_error', 'cp_stage_fsync', 'resource_rename'])
def test_native_synchronous_failure_rolls_back_the_whole_set(compiled, problem):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf)
    before = raw(files, files)
    fired = 0
    def fault(m, e):
        nonlocal fired
        if problem == 'cp_short_error' and e['op'] == 'pwrite' and fired < 2:
            fired += 1
            return 40000 if fired == 1 else -5
        if not fired and (problem == 'cp_stage_fsync' and e['op'] == 'fsync' and e['path'] == CP_STAGE or
                          problem == 'resource_rename' and e['op'] == 'rename' and 'image_00' in e['path']):
            fired += 1
            return -5
    m = Machine(elf, languages, files, native_bin(21, True), fault=fault)
    assert m.run()['status'] < 0 and fired
    assert raw(m.files, before) == before
    assert_clean(m)


def interrupted_native_transaction(elf):
    languages, files = capable_fixture(elf)
    def cut(m, e):
        if e['op'] == 'pwrite':
            return 40000
        if e['op'] == 'after_pwrite':
            raise PowerCut()
    m = Machine(elf, languages, files, native_bin(21, True), fault=cut)
    assert m.run()['power_cut']
    return languages, files, m.files


@pytest.mark.parametrize('problem', ['old_extent', 'new_extent', 'descriptor', 'backup'])
def test_unsafe_native_recovery_preserves_evidence_and_every_target(compiled, problem):
    elf, _, _ = compiled
    languages, _, dirty = interrupted_native_transaction(elf)
    if problem in ('old_extent', 'new_extent'):
        journal = bytearray(dirty[JOURNAL].data)
        struct.pack_into('<I', journal, 28+70*16+(8 if problem == 'new_extent' else 0), 7322)
        struct.pack_into('<I', journal, len(journal)-4, zlib.crc32(journal[:-4]))
        dirty[JOURNAL].data = bytes(journal)
    else:
        path, offset = (CP, CAPABILITY) if problem == 'descriptor' else (CP_BACK, 9000)
        data = bytearray(dirty[path].data)
        data[offset] ^= 1
        dirty[path].data = bytes(data)
    before = durable(dirty)
    m = Machine(elf, languages, dirty, None, sd_present=False)
    assert m.run()['status'] < 0
    assert raw(m.files, before) == before and not transaction_events(m)
    assert JOURNAL in m.files and CP_BACK in m.files
    assert m.usr_flags == m.initial_usr_flags


@pytest.mark.parametrize('state', [0, 1])
def test_native_worker_recovers_v2_at_original_extent_before_bin(compiled, state):
    elf, core, _ = compiled
    languages, files = capable_fixture(elf)
    files[CP].data = expected_cp(files[CP].data, native_bin())
    journal, before, after = legacy_journal(files, core, changed_bin(7), state)
    dirty = copy.deepcopy(files)
    for path in files:
        dirty[path].data = after[path]
    if not state:
        for path, data in before.items():
            backup = CP_BACK if path == CP else '/usr/share/app/.'+Path(path).name+'.a7s2-back'
            dirty[backup] = File(data[WINDOW:WINDOW+7322] if path == CP else data, 9000+len(dirty))
    dirty[JOURNAL] = File(journal, 9999)
    m = Machine(elf, languages, dirty, None, sd_present=False)
    assert m.run()['status'] == -130
    assert raw(m.files, files) == (after if state else before)
    assert m.files[CP].data[0xA000:] == files[CP].data[0xA000:]
    assert_clean(m)


def test_published_old_worker_explicitly_rejects_native_journal(compiled):
    elf, _, _ = compiled
    languages, _, dirty = interrupted_native_transaction(elf)
    previous = ROOT/'research/sd-lut/2.53/fixtures/legacy-252-worker.elf'
    assert elf_languages(previous) == languages
    before = durable(dirty)
    m = Machine(previous, languages, dirty, None, sd_present=False)
    assert m.run()['status'] == -120
    assert raw(m.files, before) == before and not transaction_events(m)
    assert JOURNAL in m.files and CP_BACK in m.files


def test_native_capacity_counts_full_backup_and_stage_at_exact_boundary(compiled):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf)
    before = raw(files, files)
    package = native_bin()
    observed = Machine(elf, languages, files, package)
    assert observed.run()['status'] == 0
    diagnostic = observed.files['/tmp/a7cr.sd-diagnostic'].data
    need = struct.unpack_from('<Q', diagnostic, 88)[0]
    for available, expected in ((need-1, -190), (need, 0)):
        m = Machine(elf, languages, files, package, free_blocks=available)
        result = m.run()
        assert result['status'] == expected
        assert result['peak_extra_blocks'] < need
        if expected:
            assert raw(m.files, before) == before and not transaction_events(m)
        else:
            assert_installed(before, raw(m.files, before), package)
        assert_clean(m)
    cp_stages = [e for e in observed.events if e['op'] == 'after_write' and e['path'] in (CP_BACK, CP_STAGE)]
    assert {e['path'] for e in cp_stages} == {CP_BACK, CP_STAGE}
    assert all(e['bytes'] == WINDOW_BYTES for e in cp_stages)


@pytest.mark.parametrize('capable', [False, True])
def test_native_diagnostics_report_persistence_without_runtime_activation(compiled, tmp_path, capable):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf) if capable else synthetic(elf_languages(elf))
    package = native_bin()
    m = Machine(elf, languages, files, package)
    assert m.run()['status'] == (0 if capable else -88)
    record = m.files['/tmp/a7cr.sd-diagnostic'].data
    doc = diagnostics.parse(record)
    assert doc['schema_version'] == 3 and doc['firmware_version'] == '2.53'
    assert doc['bin']['format_version'] == 8 and doc['bin']['size'] == len(package)
    assert doc['native_candidate']['persistence_reported_ok'] is capable
    assert doc['native_candidate']['runtime_activation_verified'] is False
    assert doc['native_candidate']['consumer_and_device_acceptance'] == 'pending'
    assert doc['lifecycle']['state'] == 'finished'
    log_path, bin_path = tmp_path/'candidate.log', tmp_path/'A7CR6.BIN'
    log_path.write_bytes(record)
    bin_path.write_bytes(package)
    compared = diagnostics.inspect(log_path, bin_path=bin_path)
    assert compared['bin_comparison']['matches']
    assert not compared['native_candidate']['runtime_activation_verified']
    old_schema = bytearray(record)
    struct.pack_into('<I', old_schema, 8, 2)
    struct.pack_into('<I', old_schema, 252, zlib.crc32(old_schema[:252]))
    with pytest.raises(diagnostics.DiagnosticError, match='version and size'):
        diagnostics.parse(bytes(old_schema))


def test_interrupted_native_diagnostic_is_running_not_persisted(compiled):
    elf, _, _ = compiled
    _, _, dirty = interrupted_native_transaction(elf)
    doc = diagnostics.parse(dirty['/tmp/a7cr.sd-diagnostic'].data)
    assert doc['schema_version'] == 3 and doc['lifecycle']['state'] == 'running'
    assert not doc['transaction_ok']
    assert not doc['native_candidate']['persistence_reported_ok']
    assert not doc['native_candidate']['runtime_activation_verified']

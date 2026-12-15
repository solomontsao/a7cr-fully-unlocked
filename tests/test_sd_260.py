"""AArch64 2.60 revision-2 admission and historical recovery.

The existing synthetic descriptor is only an in-memory test precondition.
These tests do not issue capabilities, connect a device or build a DAT.
"""
import ctypes
import hashlib
import os
from pathlib import Path
import struct

import pytest

from tools.native_recipe import cp_pack
from tools.sd_lut import diagnostics
from tools.sd_lut.native_bin import NativeBIN, NATIVE_OFFSET, _digest
from tools.sd_lut.runtime import patch_ap_native
from tools.sd_lut.runtime.build import build, END, ENTRY
from tools.sd_lut.runtime.emulate import Machine, PowerCut, elf_code, elf_languages
from tools.sd_lut.runtime.factory_emulate import FactoryMachine
from tools.sd_lut.runtime.oracle import Core, check_resources
from test_sd_diagnostics_252 import vector
from test_sd_diagnostics_format import patched, record
from test_sd_native_contract import descriptor, package, expected_cp
from test_sd_native_pack import _compile
from test_sd_native_transaction import (
    BIN, BIN7, CP, CP_BACK, CAPABILITY, JOURNAL, WINDOW, WINDOW_BYTES, TEMPLATES,
    TABLE_ROUTES, assert_clean, capable_fixture, durable, transaction_events,
)
from test_sd_runtime import synthetic


@pytest.fixture(scope='module')
def strict(tmp_path_factory):
    elf, library, info = build(tmp_path_factory.mktemp('sd260'), sd260=True)
    return elf, Core(library), info


def fixture(elf, capability):
    languages, files = capable_fixture(elf)
    cp = bytearray(files[CP].data)
    cp[CAPABILITY:CAPABILITY+64] = descriptor(capability) if capability else bytes(64)
    files[CP].data = bytes(cp)
    return languages, files


def run(elf, languages, files, data, **kwargs):
    # Execute the worker's own CRC as well as its BIN validator and writer.
    machine = Machine(elf, languages, files, data, accelerate_crc=False, **kwargs)
    result = machine.run()
    if not result.get('power_cut'):
        assert not result['crc_accelerated'] and not result['crc_calls']
        assert result['usr_flags'] == result['initial_usr_flags']
        assert not result['camera_io']
    return machine, result


def refused(elf, languages, files, data, status=None, *, planned=0, **kwargs):
    before = durable(files)
    machine, result = run(elf, languages, files, data, **kwargs)
    # "changed" counts prospective targets during the read-only planning
    # pass. No write is inferred from this field in either direction.
    assert result['status'] < 0 and result['changed'] == planned
    if status is not None:
        assert result['status'] == status
    assert durable(machine.files) == before and not transaction_events(machine)
    assert not any(e['op'] == 'mount' for e in machine.events)
    assert_clean(machine)
    log = diagnostics.parse(machine.files['/tmp/a7cr.sd-diagnostic'].data)
    assert (log['firmware_version'], log['schema_version']) == ('2.60', 3)
    assert not log['transaction_ok'] and log['final_status'] == result['status']


def test_strict_worker_policy_and_elf_match(strict, compiled):
    elf, _, report = strict
    generic, _, old = compiled
    assert elf_languages(elf) == elf_languages(generic)
    assert old['native_transaction']['native_contracts'] == [1, 2, 3]
    assert old['native_transaction']['accepted_v8_revisions_by_capability']['3'] == [2, 3]
    assert report['sd260'] and report['code_sha256'] != old['code_sha256']
    assert report['diagnostics'] == {'firmware_version': '2.60', 'firmware_bcd': '0x00000260',
                                     'startup_schema': 1, 'sd_schema': 3}
    policy = report['native_transaction']
    assert policy['native_contracts'] == [2] and policy['accepted_bin_versions'] == [8]
    assert policy['accepted_v8_revisions_by_capability'] == {'1': [], '2': [2], '3': []}
    assert policy['capability_package_contract_must_match'] and not policy['exact_match_exceptions']
    assert not policy['absolute_capability_legacy_input_clears_entire_pack']
    assert policy['recovery_precedes_new_admission'] and policy['recovery_journal_versions'] == [2, 3]
    assert not policy['runtime_activation_verified'] and not report['camera_io']
    code = elf.with_suffix('.bin').read_bytes()
    assert 0 < len(code) == report['code_bytes'] <= END - ENTRY
    assert hashlib.sha256(code).hexdigest() == report['code_sha256']
    patch_ap_native._candidate(code, report, elf.read_bytes())
    with pytest.raises(TypeError):
        build(elf.parent, sd260='false')


@pytest.mark.parametrize('new,legacy,schema,status', [
    (True, False, 3, 0), (True, True, 3, -90),
    (False, False, 3, 0), (False, True, 2, 0),
])
def test_startup_and_worker_diagnostic_identity(strict, compiled, new, legacy, schema, status):
    elf = (strict if new else compiled)[0]
    version, bcd = ('2.60', '0x00000260') if new else ('2.53', '0x00000253')
    languages, files = synthetic(elf_languages(elf)) if legacy else fixture(elf, 2)
    machine = FactoryMachine(elf, languages, files, BIN7 if legacy else package(2),
                             accelerate_crc=False)
    machine.invoke_hook(0, 'create')
    failed = machine.start_snapshot()
    assert failed['retryable']
    machine.invoke_hook(1)
    started = machine.start_snapshot()
    assert started['thread_created']
    for startup in (failed, started):
        assert (startup['firmware_version'], startup['firmware_bcd'], startup['schema_version']) == (version, bcd, 1)
    result = machine.run_created_worker()
    assert result['status'] == status and not result['camera_io']
    for raw in (machine.sd_files['A:/A7CRSYN.LOG'], machine.files['/tmp/a7cr.sd-diagnostic'].data):
        log = diagnostics.parse(raw)
        assert (log['firmware_version'], log['firmware_bcd'], log['schema_version']) == (version, bcd, schema)
        assert log['final_status'] == status and log['transaction_ok'] == (status == 0)


@pytest.mark.parametrize('legacy', [record, vector])
def test_260_identity_rejects_older_sd_schemas_even_with_valid_crc(legacy):
    with pytest.raises(diagnostics.DiagnosticError, match='firmware BCD'):
        diagnostics.parse(patched(legacy(), (16, 'I', 0x260)))


def test_strict_worker_passes_existing_253_component_checks(strict):
    source = os.getenv('A7CR_NATIVE_AP_SOURCE')
    if not source:
        pytest.skip('Set A7CR_NATIVE_AP_SOURCE for the pinned 2.53 component check')
    elf, _, info = strict
    code = elf.with_suffix('.bin').read_bytes()
    original = Path(source).read_bytes()
    patched, receipt = patch_ap_native.patch(original, code, info, worker_elf=elf.read_bytes())
    assert patched[ENTRY:ENTRY+len(code)] == code and len(patched) == len(original)
    assert not receipt['cp_capability_emitted'] and not receipt['installable']
    assert not receipt['combined_runtime_verified'] and not receipt['camera_io']


@pytest.mark.parametrize('capability', [0, 1, 2, 3])
@pytest.mark.parametrize('revision', [6, 7, 1, 2, 3])
def test_new_transaction_matrix(strict, capability, revision):
    elf, _, _ = strict
    languages, files = fixture(elf, capability)
    data = BIN if revision == 6 else BIN7 if revision == 7 else package(revision)
    if revision != 2 or capability != 2:
        refused(elf, languages, files, data, -88 if revision == 2 and not capability else -90)
        return
    before = durable(files)
    m, result = run(elf, languages, files, data, slide=0x200000)
    assert result['status'] == 0 and result['changed'] == 71
    assert_clean(m)
    after = durable(m.files)
    assert after[CP] == expected_cp(before[CP], data)
    counts = check_resources({k: v for k, v in before.items() if k != CP},
                             after, NativeBIN.parse(data).legacy.raw)
    assert counts['language_files'] == 68 and counts['exact_icons'] == 24
    assert after[CP][CAPABILITY:CAPABILITY+64] == before[CP][CAPABILITY:CAPABILITY+64]
    assert diagnostics.parse(m.files['/tmp/a7cr.sd-diagnostic'].data)['transaction_ok']


def test_active_partial_and_reset_are_explicit_and_idempotent(strict):
    elf, _, _ = strict
    languages, files = fixture(elf, 2)
    for mask in (63, 21, 0, 63):
        data = package(2, mask)
        m, result = run(elf, languages, files, data)
        assert result['status'] == 0 and result['changed'] > 0
        assert m.files[CP].data == expected_cp(files[CP].data, data)
        assert_clean(m)
        files = m.files
        again, status = run(elf, languages, files, data)
        assert status['status'] == status['changed'] == 0
        assert durable(again.files) == durable(files) and not transaction_events(again)
        assert_clean(again)
    # Legacy and empty mismatched revisions must not implicitly clear an active pack.
    for invalid in (BIN, BIN7, package(1, 0), package(3, 0)):
        refused(elf, languages, files, invalid, -90)


@pytest.mark.parametrize('problem', [
    'truncated', 'trailing', 'digest', 'record', 'mask', 'nested_icon', 'wrong_abi',
    'legacy_cp', 'header', 'template', 'table', 'route',
    'cap_magic', 'cap_revision', 'cap_layout', 'cap_flags', 'cap_abi',
])
def test_incomplete_or_inconsistent_inputs_cannot_write(strict, problem):
    elf, _, _ = strict
    languages, files = fixture(elf, 2)
    data = bytearray(package(2, 63))
    if problem == 'truncated':
        data.pop()
    elif problem == 'trailing':
        data.append(0)
    elif problem == 'digest':
        data[-1] ^= 1
    elif problem in ('record', 'mask', 'nested_icon', 'wrong_abi'):
        if problem == 'record':
            # A structurally valid last record with a different revision.
            data[-9216:] = package(3)[-9216:]
        elif problem == 'mask':
            data[52] ^= 32
        elif problem == 'nested_icon':
            data[128+len(BIN7)-5] ^= 1
        else:
            data[NATIVE_OFFSET+32] ^= 1
        data[64:96] = _digest(data)
    elif problem == 'legacy_cp':
        languages, files = synthetic(elf_languages(elf))
    else:
        offset = {
            'header': WINDOW, 'template': cp_pack.TEMPLATE_POINTERS[2]-cp_pack.CP_BASE,
            'table': cp_pack.NATIVE_TABLE_VA-cp_pack.CP_BASE,
            'route': cp_pack.NATIVE_ROUTES_VA-cp_pack.CP_BASE,
            'cap_magic': CAPABILITY, 'cap_revision': CAPABILITY+8,
            'cap_layout': CAPABILITY+12, 'cap_flags': CAPABILITY+28, 'cap_abi': CAPABILITY+63,
        }[problem]
        cp = bytearray(files[CP].data)
        cp[offset] ^= 1
        files[CP].data = bytes(cp)
    planned = 70 if problem in ('header', 'template', 'table', 'route') else 0
    refused(elf, languages, files, bytes(data), planned=planned)


def test_legacy_readers_remain_but_partial_and_integer_writers_are_disabled(strict):
    elf, core, _ = strict
    lib = core.lib
    ptr, uint, blob = ctypes.c_void_p, ctypes.c_uint, ctypes.c_char_p
    lib.sync_native_capability.argtypes = [blob, uint]
    lib.sync_cp_window.argtypes = [ptr, uint, blob]
    args = [ptr, uint, blob, uint, blob, uint, blob, uint]
    lib.sync_cp_native_window.argtypes = args
    lib.sync_cp_native_window_contract.argtypes = [*args, uint]
    for rev in (1, 2, 3):
        assert lib.sync_native_capability(descriptor(rev), 64) == rev
    assert lib.sync_native_capability(bytes(64), 64) == 0
    for data in (BIN, BIN7, package(1), package(3), package(1, 0), package(3, 0)):
        assert lib.sync_validate(data, len(data)) == 0
        result, pack = _compile(core, data)
        assert result == -90 and pack == bytes([0x55])*cp_pack.PACK_BYTES
    _, files = fixture(elf, 2)
    cp = files[CP].data[:WINDOW+WINDOW_BYTES]
    buf = ctypes.create_string_buffer(cp, len(cp))
    window = ctypes.byref(buf, WINDOW)
    for data in (BIN, BIN7, package(1), package(2), package(3)):
        params = (window, WINDOW_BYTES, data, len(data), b''.join(TEMPLATES), 1728,
                  TABLE_ROUTES, len(TABLE_ROUTES))
        assert lib.sync_cp(buf, len(cp), data) == -90
        assert lib.sync_cp_window(window, 7322, data) == -90
        assert lib.sync_names(buf, len(cp), len(cp), data) == -90
        assert lib.sync_bank(buf, len(cp), len(cp), data, 0) == -90
        assert lib.sync_cp_native_window(*params) == -90
        for constant in (0, 1, 2, 3, 0xffffffff):
            assert lib.sync_cp_native_window_contract(*params, constant) == -90
        assert buf.raw == cp
    # Pure pack compilation remains available, without authorizing any write.
    valid = package(2, 21)
    n, pack = _compile(core, valid)
    assert n == cp_pack.PACK_BYTES and pack == expected_cp(cp, valid)[0xA000:]


def test_ap_literal_contract_cannot_replace_descriptor(strict):
    """Call the exported AArch64 compatibility functions without the worker."""
    from unicorn.arm64_const import (
        UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0, UC_ARM64_REG_X30,
    )
    elf = strict[0]
    symbols = elf_code(elf)[3]
    languages, files = fixture(elf, 0)
    m = Machine(elf, languages, files, None, accelerate_crc=False)
    cpu = m.uc
    cp, data, templates, routes = (m.heap+offset for offset in (0, 0x20000, 0x50000, 0x51000))
    original = files[CP].data[:WINDOW+WINDOW_BYTES]
    valid = package(2)
    cpu.mem_write(cp, original)
    cpu.mem_write(data, valid)
    cpu.mem_write(templates, b''.join(TEMPLATES))
    cpu.mem_write(routes, TABLE_ROUTES)
    stack = cpu.reg_read(UC_ARM64_REG_SP)
    stop = cpu.reg_read(UC_ARM64_REG_X30)

    def reject(symbol, *args):
        for index, value in enumerate(args[:8]):
            cpu.reg_write(UC_ARM64_REG_X0+index, value)
        if len(args) == 9:
            cpu.mem_write(stack, struct.pack('<Q', args[-1]))
        cpu.reg_write(UC_ARM64_REG_X30, stop)
        cpu.emu_start(symbols[symbol], stop, count=1000)
        assert cpu.reg_read(UC_ARM64_REG_PC) == stop
        assert ctypes.c_int32(cpu.reg_read(UC_ARM64_REG_X0)).value == -90
        assert cpu.reg_read(UC_ARM64_REG_SP) == stack
        assert cpu.mem_read(cp, len(original)) == original

    params = (cp+WINDOW, WINDOW_BYTES, data, len(valid), templates, 1728, routes, len(TABLE_ROUTES))
    for literal in (0, 1, 2, 3, 0xffffffff):
        reject('sync_cp_native_window_contract', *params, literal)
    reject('sync_cp_native_window', *params)
    cpu.mem_write(data, BIN7)
    reject('sync_cp_window', cp+WINDOW, 7322, data)
    reject('sync_cp', cp, len(original), data)
    reject('sync_bank', cp, len(original), len(original), data, 0)
    reject('sync_names', cp, len(original), len(original), data)
    assert not transaction_events(m)


def interrupted(elf, capability, committed):
    if capability:
        languages, files = fixture(elf, capability)
        data = package(capability, 21)
    else:
        languages, files = synthetic(elf_languages(elf))
        data = BIN7
    before = durable(files)

    def cut(machine, event):
        if committed:
            if event['op'] == 'after_rename' and event['path'] == JOURNAL+'.commit':
                raise PowerCut()
        elif event['path'] == CP:
            if event['op'] == 'pwrite':
                return 40000 if capability else 100
            if event['op'] == 'after_pwrite':
                raise PowerCut()

    m, result = run(elf, languages, files, data, fault=cut)
    assert result['power_cut']
    journal = m.files[JOURNAL].data
    assert struct.unpack_from('<I', journal, 8)[0] == (3 if capability else 2)
    assert struct.unpack_from('<I', journal, 24)[0] == int(committed)
    assert len(m.files[CP_BACK].data) == (WINDOW_BYTES if capability else 7322)
    current = {p: m.files[p].data for p in before}
    assert current != before
    return languages, m.files, current if committed else before


@pytest.mark.parametrize('capability', [0, 1, 2, 3])
@pytest.mark.parametrize('committed', [False, True])
def test_previous_journal_recovers_before_rejecting_card(strict, compiled, capability, committed):
    elf, _, _ = strict
    old_elf = compiled[0]
    languages, dirty, expected = interrupted(old_elf, capability, committed)
    resumed, result = run(elf, languages, dirty, BIN7)
    assert result['status'] == -90
    assert durable(resumed.files) == expected
    assert_clean(resumed)
    events = resumed.events
    retired = next(i for i, e in enumerate(events)
                   if e['op'] == 'after_unlink' and e['path'] == JOURNAL)
    first_card = next(i for i, e in enumerate(events) if e['op'] == 'sd_open')
    assert retired < first_card
    writes = {id(e) for e in transaction_events(resumed)}
    assert not any(id(e) in writes for e in events[first_card:])
    assert diagnostics.parse(resumed.files['/tmp/a7cr.sd-diagnostic'].data)['initial_recovery_status'] == 0
    refused(elf, languages, resumed.files, BIN7, -90)


@pytest.mark.parametrize('committed', [False, True])
def test_strict_worker_replays_its_own_journal_without_card(strict, committed):
    elf = strict[0]
    languages, dirty, expected = interrupted(elf, 2, committed)
    resumed, result = run(elf, languages, dirty, None, sd_present=False)
    assert result['status'] == -130 and durable(resumed.files) == expected
    log = diagnostics.parse(resumed.files['/tmp/a7cr.sd-diagnostic'].data)
    assert (log['firmware_version'], log['schema_version'], log['final_status']) == ('2.60', 3, -130)
    assert_clean(resumed)
    assert all(e['usr_flags'] == resumed.initial_usr_flags for e in resumed.events if e['op'] == 'sleep')


@pytest.mark.parametrize('invalid', ['journal', 'descriptor', 'backup'])
def test_unrecoverable_history_preempts_new_work_and_preserves_evidence(strict, compiled, invalid):
    elf = strict[0]
    languages, dirty, _ = interrupted(compiled[0], 2, False)
    target, offset = {
        'journal': (JOURNAL, -1), 'descriptor': (CP, CAPABILITY+63), 'backup': (CP_BACK, 9000)
    }[invalid]
    damaged = bytearray(dirty[target].data)
    damaged[offset] ^= 1
    dirty[target].data = bytes(damaged)
    original = durable(dirty)
    m, result = run(elf, languages, dirty, package(2, 63))
    assert result['status'] in (-120, -124)
    assert durable(m.files) == original and not transaction_events(m)
    # A final diagnostic may open the fixed card filename without reading it.
    assert not any(e['op'] == 'sd_read' for e in m.events)
    assert JOURNAL in m.files and CP_BACK in m.files


def test_required_capacity_includes_both_cp_snapshots(strict):
    elf = strict[0]
    languages, files = fixture(elf, 2)
    data = package(2, 63)
    observed, status = run(elf, languages, files, data)
    assert status['status'] == 0
    need = struct.unpack_from('<Q', observed.files['/tmp/a7cr.sd-diagnostic'].data, 88)[0]
    assert need > status['peak_extra_blocks']
    refused(elf, languages, files, data, -190, planned=71, free_blocks=need-1)
    accepted, status = run(elf, languages, files, data, free_blocks=need)
    assert status['status'] == 0 and durable(accepted.files) == durable(observed.files)
    assert_clean(accepted)

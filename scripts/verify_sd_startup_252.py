"""Execute both actual AP hooks, factory retry/concurrency and worker handoff.

The release verifier binds the hook bytes to the final DAT AP and all 71 source
resources to published 2.51. pthread/Linux/Sony interfaces remain modeled.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests'), str(ROOT / 'scripts')]
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import elf_code, elf_languages
from tools.sd_lut.runtime.factory_emulate import FactoryMachine, FUNCTIONS, OLD_ONCE, TRACE
from tools.sd_lut.runtime.oracle import check_resources
from verify_sd_runtime_fixtures import read_fixture
from test_sd_runtime import changed_bin

SCHEMA = 'a7cr-sd-factory-startup-validation-v1'
SOURCE_AP = '69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b'
SLIDES = (0, 0x40000000)
FAILURES = ('missing_symbol', 'attr_init', 'detach', 'stack', 'create')
CASE_NAMES = frozenset(
    {f'hook_{hook}_slide_{slide:x}_worker_handoff' for hook in (0, 1) for slide in SLIDES}
    | {f'{failure}_retry_slide_{slide:x}' for failure in FAILURES for slide in SLIDES}
    | {'missing_' + symbol + '_retry' for symbol in FUNCTIONS}
    | {f'concurrent_{point}_slide_{slide:x}' for point in ('trace_write', 'pthread_create') for slide in SLIDES}
    | {f'old_once_{value:x}_ignored' for value in (1, 0x12345678, 0xffffffff)}
    | {'destroy_after_created', 'destroy_keeps_primary_error', 'repeated_create_failure_then_success'}
    | {'trace_' + operation + '_failure_nonfatal' for operation in ('open', 'write', 'close')}
    | {'trace_eintr_bounded', 'trace_short_write_bounded'})


def exercise(elf, files, *, ap=None, accelerate_crc=False):
    languages = elf_languages(elf)
    data = changed_bin(7)
    before = {p: f.data for p, f in files.items()}
    assert len(before) == 71
    rows = []

    def machine(**kwargs):
        return FactoryMachine(elf, languages, files, data, ap=ap,
                              accelerate_crc=accelerate_crc, **kwargs)

    def record(name, m, *, handoff=False):
        detail = {'name': name, 'ok': True, 'state': m.state(),
                  'created_threads': len(m.created), 'registers_preserved': True,
                  'actual_hook_instructions': True, 'worker_handoff': handoff}
        assert len(m.created) == 1 and m.state()['gate'] == 1
        if handoff:
            result = m.run_created_worker()
            assert result['status'] == 0 and result['changed'] == 71 and result['usr_flags'] == 0xc11
            after = {p: m.files[p].data for p in files}
            checks = check_resources(before, after, data)
            assert checks['names'] == 408 and checks['exact_icons'] == 24 and checks['cp_tables'] == 6
            assert m.worker_runs == 1
            detail.update(result=result, all_71_transformed=True, checks=checks)
        assert not m.fds and not m.sd_handles
        rows.append(detail)

    for hook in (0, 1):
        for slide in SLIDES:
            m = machine(slide=slide)
            assert m.invoke_hook(hook) == {'gate': 1, 'attempts': 1}
            snapshot, events = m.files[TRACE].data, len(m.events)
            assert m.invoke_hook(1 - hook) == {'gate': 1, 'attempts': 1}
            assert m.files[TRACE].data == snapshot and len(m.events) == events
            assert m.start_snapshot()['thread_created']
            record(f'hook_{hook}_slide_{slide:x}_worker_handoff', m, handoff=True)
    for failure in FAILURES:
        for slide in SLIDES:
            m = machine(slide=slide)
            assert m.invoke_hook(0, failure) == {'gate': 0, 'attempts': 1} and not m.created
            assert m.start_snapshot()['retryable']
            assert m.invoke_hook(1) == {'gate': 1, 'attempts': 2}
            assert m.start_snapshot()['attempt'] == 2 and m.start_snapshot()['thread_created']
            record(f'{failure}_retry_slide_{slide:x}', m,
                   handoff=failure == 'create' and slide == 0)
    for symbol in FUNCTIONS:
        m = machine()
        assert m.invoke_hook(0, 'missing_symbol:' + symbol) == {'gate': 0, 'attempts': 1}
        assert m.start_snapshot()['missing_symbols'] == [symbol] and not m.created
        m.invoke_hook(1)
        record('missing_' + symbol + '_retry', m)
    for point in ('trace_write', 'pthread_create'):
        for slide in SLIDES:
            m = machine(slide=slide)
            assert m.begin_paused_hook(0, point) == {'gate': 1, 'attempts': 1}
            snapshot, events, actions = m.files[TRACE].data, len(m.events), list(m.actions)
            assert m.invoke_hook(1) == {'gate': 1, 'attempts': 1}
            assert len(m.events) == events and m.actions == actions and m.files[TRACE].data == snapshot
            assert m.resume_hook() == {'gate': 1, 'attempts': 1}
            record(f'concurrent_{point}_slide_{slide:x}', m,
                   handoff=point == 'pthread_create' and slide == 0)
    for value in (1, 0x12345678, 0xffffffff):
        m = machine()
        assert m.invoke_hook(0, old_once=value) == {'gate': 1, 'attempts': 1}
        assert struct.unpack('<I', m.uc.mem_read(OLD_ONCE, 4))[0] == value
        assert m.once == 0x98a1f00 and bytes(m.uc.mem_read(m.once + 8, 248)) == bytes(248)
        record(f'old_once_{value:x}_ignored', m)
    m = machine()
    m.invoke_hook(0, 'destroy')
    trace = m.start_snapshot()
    assert trace['thread_created'] and trace['result'] == 0 and trace['destroy_result'] == 11
    m.invoke_hook(1)
    record('destroy_after_created', m)
    m = machine()
    m.invoke_hook(0, ('stack', 'destroy'))
    trace = m.start_snapshot()
    assert trace['failure_stage'] == 'stack' and trace['result'] == trace['destroy_result'] == 11
    assert not m.created and m.state()['gate'] == 0
    m.invoke_hook(1)
    record('destroy_keeps_primary_error', m)
    for operation in ('open', 'write', 'close'):
        def fault(m, event):
            if event['op'] == operation and event['path'] == TRACE: return -5
        m = machine(fault=fault)
        m.invoke_hook(0)
        record('trace_' + operation + '_failure_nonfatal', m)
    for name, error in [('trace_eintr_bounded', -4), ('trace_short_write_bounded', 1)]:
        def fault(m, event):
            if event['op'] == 'write' and event['path'] == TRACE: return error
        m = machine(fault=fault)
        m.invoke_hook(0)
        assert len([e for e in m.events if e['op'] == 'write' and e['path'] == TRACE]) == 32
        record(name, m)
    m = machine()
    assert m.invoke_hook(0, 'create') == {'gate': 0, 'attempts': 1}
    assert m.invoke_hook(1, 'create') == {'gate': 0, 'attempts': 2}
    assert m.invoke_hook(0) == {'gate': 1, 'attempts': 3}
    record('repeated_create_failure_then_success', m)
    assert len(rows) == len(CASE_NAMES) == 34 and {r['name'] for r in rows} == CASE_NAMES
    return rows


def verify(fixtures, output, *, target_fixtures, worker=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    elf, _, compiled = build(output / 'build')
    if worker is not None:
        assert elf_code(worker)[2] == elf_code(elf)[2], 'Executed worker differs'
    files, _, _, source_sha = read_fixture(fixtures)
    target, _, ap, target_sha = read_fixture(target_fixtures)
    assert source_sha == SOURCE_AP
    assert {p: f.data for p, f in target.items()} == {p: f.data for p, f in files.items()}
    published = json.loads((ROOT / 'research/sd-lut/2.50/runtime-validation.json').read_text())['output_files']
    assert {p: {'bytes': len(f.data), 'sha256': hashlib.sha256(f.data).hexdigest()}
            for p, f in files.items()} == published
    rows = exercise(elf, files, ap=ap, accelerate_crc=False)
    result = {'schema': SCHEMA, 'ok': True, 'code_sha256': compiled['code_sha256'],
              'source_appFw_sha256': source_sha, 'target_appFw_sha256': target_sha,
              'actual_hook_bytes_match_target': True, 'hook_count': 2, 'slides': list(SLIDES),
              'case_count': len(rows), 'cases': rows, 'camera_io': False,
              'crc_acceleration': False, 'hardware_acceptance': 'pending',
              'limits': ['Actual native branches, hook stubs, atomic factory and worker instructions.',
                         'pthread and Linux/Sony calls are modeled; interleavings are deterministic.',
                         'This does not establish hook reachability on a physical boot, SDK timing or camera behavior.']}
    (output / 'startup-validation.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--fixtures', type=Path, required=True)
    p.add_argument('--target-fixtures', type=Path, required=True)
    p.add_argument('--worker', type=Path)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(verify(a.fixtures, a.output, target_fixtures=a.target_fixtures, worker=a.worker), indent=2))

"""Independent observation of the original finite Wait and terminal release.

Run against the pinned local CP and ordinary-parameter archive. The existing
explicit offline timer slice supplies scheduling; this observer never writes
candidate state, event bits, task results, heap entries or output banks.
"""
import argparse
from collections import Counter
import gc
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT / 'tests'), str(ROOT)]
from review_route1_pending import Trace, sha, EXAMPLE, EXAMPLE_SHA
from sd260_route1_support import (Route1Session, parent, workers, alternate,
    collect, recovery, collect_native_timeout, COMMIT, LIFE, PUB)
from sd260_route1_profile import PROFILE_SHA, profile
from unicorn import UC_HOOK_CODE

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, default=HERE / 'review-route1-terminal.json')
args = parser.parse_args()
if not __debug__:
    raise RuntimeError('Assertions must be enabled')
EXPECTED = {
    'tools/native_recipe/cp_route1.py': 'bd8459b5cdb34edd4833b322ca5fd10023c62ec72e5357ce9e7f5f92be4d3331',
    'tools/native_recipe/cp_route1.c': 'af74d5fbb8e0066f2bce4135102ecb9f30ea189c00c92d2d0c70876eb3ad6e01',
    'tests/sd260_route1_support.py': '78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16',
    'tests/sd260_route1_profile.py': '308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2',
    'docs/validation/sd260-routing/review_route1_pending.py': '657046b1ec5b8c67c5109fc951e97cb79623ebefb39aea206ed2630812aae8e7',
}
paths = [ROOT / name for name in EXPECTED]
paths += list((ROOT / 'tools/native_recipe').glob('*.py'))
paths += list((ROOT / 'tools/native_recipe').glob('*.c'))
paths += [ROOT / name for name in ('tests/sd260_session.py', 'tests/test_sd_native_contract.py',
    'tools/sd_lut/a7cr6.py', 'tools/sd_lut/native_bin.py', 'tools/video_lut/clang_thumb.py')]
before = {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in paths}
assert all(before[name] == digest for name, digest in EXPECTED.items())
report = dict(schema='sd260-route1-independent-terminal-review/1', passed=False,
    scope='One parameter-21 route-one double-unavailable Gamma generation and original timed terminal main',
    source_sha256=before, review_script_sha256=sha(Path(__file__).read_bytes()),
    hardware_completion=False, camera_io=False, full_cold_boot=False,
    native_service_contract_verified=False, all_notification_resources_returned=False,
    physical_clock_verified=False, installable=False, independent_cases=1,
    added_to_main_pytest_count=False)
j = m = trace = None
hook = None
try:
    cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
    raw = EXAMPLE.read_bytes()
    assert sha(raw) == EXAMPLE_SHA
    profile()
    session = Route1Session(cp)
    j = session.start(session.expected(raw), raw, route=1)
    m = j.machine
    trace = Trace(j)
    report.update(cp_sha256=sha(cp), bin_sha256=sha(raw), parameter_bk4_sha256=PROFILE_SHA,
        components=session.bundle.report['code'], route1_bundle=session.bundle.report['route1'])
    m.set_inner_producer_input(0, 0)
    _, jobs = parent(j, slot=4, parameter=21)
    epoch = m.state()['epoch']
    assert workers(j, jobs) == [1,1,0,0,1]
    alternate(j)
    assert collect(j)['actual_apply_return_bits'] == 0
    replacement_jobs = recovery(j, 0x4250, handle=10)
    assert workers(j, replacement_jobs) == [6,6,0,0,6]
    replacement = m.state()['epoch']
    assert replacement == epoch + 1
    assert recovery(j, 0x4251, handle=10) == []
    assert m.state()['epoch'] == 0 and m.state()['source_phase'] == 5
    assert m.state()['recovery_pending'] == 1 and m.read32(PUB+52) == 0
    lease = m.state()['source_lease']
    assert lease
    mark = trace.mark()
    alternate(j)
    assert m.state()['source_lease'] == lease
    trace.assert_rejected_body(mark)
    report.update(first_epoch=epoch, replacement_epoch=replacement,
        first_stages=[1,1,0,0,1], replacement_stages=[6,6,0,0,6],
        rejected_terminal_alternate_source_complete=False,
        rejected_terminal_alternate_lease_retained=True)
    print('Reached the actual terminal source lease after both unavailable attempts', flush=True)

    k, u, a = m.kernel, m.u, m.a
    task = m.read32(k.base)
    event = m.read32(0x1B2FDA4+57*4)
    event_flags_before = m.read32(event+12)
    event_flags_expected = event_flags_before | 0x1000100
    event_flags_final = event_flags_expected | 0x1800
    assert not event_flags_expected & 0x200
    points = Counter()
    observed = []
    targets = {0x5F0498,0x5F063C,0x5F0950,0x5F1858,0x5F462C,
        0x5E8F10,0x5F5928,0x5EA744,0x5E9A4C,0x4DCE5C,0x4DD37E,0xB443D8,0x4DCE72,
        j.images['source'].entries['ns_collector_return']}
    fixture_mark = len(k.fixture_writes)
    assert m.read32(k.base+0x38) == 0

    def observe(cpu, pc, width, unused):
        if pc not in targets:
            return
        if pc == 0x5E9A4C and cpu.reg_read(a.UC_ARM_REG_R0) != 0x3A:
            return
        points[hex(pc)] += 1
        row = dict(pc=hex(pc), source_lease=m.state()['source_lease'],
            collectors=m.read32(PUB+60), writer=m.read32(PUB+12),
            published_epoch=m.read32(PUB+52), actual_apply_bits=m.read32(COMMIT+228),
            irq_nesting=m.read32(k.base+0x40), cpsr=hex(cpu.reg_read(a.UC_ARM_REG_CPSR)),
            event_flags=hex(m.read32(event+12)), task_status=bytes(cpu.mem_read(task+12,1))[0],
            task_wait_return=hex(m.read32(task+36)), scheduled=m.read32(k.base+4))
        assert row['source_lease'] == lease
        assert not m.read32(event+12) & 0x200
        if pc == 0x5F0498:
            assert k.task_context_initialized and k.event_count == 90
            assert row['irq_nesting'] == 0 and m.read32(k.base+0x38) == 0
        if pc == 0x5E9A4C:
            row.update(set_flag_mask=hex(cpu.reg_read(a.UC_ARM_REG_R1)),
                set_flag_return_address=hex(cpu.reg_read(a.UC_ARM_REG_LR)))
            if points['0x5e9a4c'] == 1:
                assert row['set_flag_mask'] == '0x1000100'
                assert cpu.reg_read(a.UC_ARM_REG_LR) == k.return_pc | 1
                assert m.read32(event+12) == event_flags_before
            else:
                if points['0x5e9a4c'] == 2:
                    assert row['set_flag_mask'] == '0x800'
                    assert row['set_flag_return_address'] == '0x4dd3c7'
                    assert m.read32(event+12) == event_flags_expected
                    assert row['actual_apply_bits'] == 0
                else:
                    assert points['0x5e9a4c'] == 3
                    assert row['set_flag_mask'] == '0x1000'
                    assert row['set_flag_return_address'] == '0x4dd4bb'
                    assert m.read32(event+12) == event_flags_expected | 0x800
        if pc == 0x5EA744:
            row.update(wait_mask=hex(cpu.reg_read(a.UC_ARM_REG_R1)),
                wait_mode=cpu.reg_read(a.UC_ARM_REG_R2),
                wait_timeout=m.read32(cpu.reg_read(a.UC_ARM_REG_SP)))
            assert points['0x5ea744'] in (1,2)
            assert row['wait_mask'] == ('0x1000200' if points['0x5ea744'] == 1 else '0x100')
            assert row['wait_mode'] == 2 and row['wait_timeout'] == 4
            assert row['irq_nesting'] == 0 and not cpu.reg_read(a.UC_ARM_REG_CPSR) & 0x80
        if pc == 0x5F063C:
            assert cpu.reg_read(a.UC_ARM_REG_R0) == 0x1B2F2F4
            assert cpu.reg_read(a.UC_ARM_REG_R1) == task+0x28
            assert cpu.reg_read(a.UC_ARM_REG_R2) == 5
        if pc == 0x5F0950:
            assert row['irq_nesting'] == 1
            assert not cpu.reg_read(a.UC_ARM_REG_CPSR) & 0x80
            assert m.read32(event+12) == event_flags_expected
            assert row['source_lease'] == lease and row['collectors'] == 1
            assert row['published_epoch'] == row['actual_apply_bits'] == 0
        if pc == 0x5F462C:
            assert cpu.reg_read(a.UC_ARM_REG_R0) == task
        if pc == 0x5F5928:
            row['switch_observation'] = points['0x5f5928']
            if points['0x5f5928'] == 1:
                assert row['scheduled'] == 0 and row['task_status'] == 0x2A
            else:
                assert points['0x5f5928'] == 2
                assert row['scheduled'] == task and row['task_status'] == 1
                assert row['task_wait_return'] == '0xffffffce' and row['irq_nesting'] == 0
        if pc == 0x4DCE5C:
            row['original_wait_return'] = hex(cpu.reg_read(a.UC_ARM_REG_R0))
            assert cpu.reg_read(a.UC_ARM_REG_R0) == 0xFFFFFFCE
            assert row['irq_nesting'] == 0 and row['source_lease'] == lease
        if pc == 0x4DD37E:
            row['original_wait_return'] = hex(cpu.reg_read(a.UC_ARM_REG_R0))
            assert cpu.reg_read(a.UC_ARM_REG_R0) == 0
            assert m.read32(event+12) == event_flags_expected
        observed.append(row)

    hook = u.hook_add(UC_HOOK_CODE, observe)
    terminal = collect_native_timeout(j)
    u.hook_del(hook)
    hook = None
    assert terminal['original_collector_returned'] and terminal['error'] is None
    assert terminal['actual_apply_return_bits'] == terminal['publication_words'][13] == 0
    assert m.state()['source_lease'] == 0
    assert points['0x5f0498'] == points['0x5f063c'] == 1
    assert points['0x5f0950'] == 5
    assert points['0x5f1858'] == points['0x5f462c'] == points['0x5e8f10'] == 1
    assert points['0x5f5928'] == 2
    assert points['0x5e9a4c'] == 3 and points['0x5ea744'] == 2
    assert points['0x4dce5c'] == points['0x4dd37e'] == points['0xb443d8'] == points['0x4dce72'] == 1
    assert points[hex(j.images['source'].entries['ns_collector_return'])] == 1
    authored = k.fixture_writes[fixture_mark:]
    assert authored == [dict(address=hex(k.base+0x40), value=hex(v)) for v in (1,0)]
    assert m.read32(k.base+0x40) == 0
    assert m.read32(event) == m.read32(event+4) == event
    assert m.read32(event+12) == event_flags_final
    report.update(terminal=terminal, observed_native_calls=dict(points), observations=observed,
        explicit_fixture_writes=authored, extra_event_200_authored=False,
        event_flags_before_external_input=hex(event_flags_before),
        external_set_flag_input='0x1000100',
        wait_period_event_flags_after_native_or=hex(event_flags_expected),
        original_body_set_flag_masks=['0x800','0x1000'], final_event_flags=hex(event_flags_final),
        original_800_is_independent_isp_completion=False,
        apply_bits_when_original_800_is_emitted=0,
        task_waiter_heap_or_result_authored=False, actual_wait_return_signed=-50,
        terminal_source_complete_count=1, terminal_source_lease_returned=True,
        timer_unit='unverified native tick unit',
        irq_context='one explicitly authored offline nesting slice; saved I-clear context',
        diagnostic_ring_consumers_executed=False)
    assert {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in paths} == before
    report['source_unchanged_during_execution'] = True
    report['passed'] = True
    print('Observed the original initializer, five ticks, expiry, diagnostic and full main return', flush=True)
except Exception as error:
    report['error'] = dict(type=type(error).__name__, message=str(error))
    raise
finally:
    if hook is not None:
        m.u.hook_del(hook)
    if trace is not None:
        report['observation'] = trace.report()
        trace.close()
    report['source_sha256_after'] = {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in paths}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    del j, m, trace
    gc.collect()
print(json.dumps(dict(passed=report['passed'], independent_cases=1)))

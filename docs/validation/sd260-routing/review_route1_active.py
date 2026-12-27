"""Offline half-result ownership review, with no authored success receipts."""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, default=HERE / 'review-route1-active.json')
args = parser.parse_args()
if not __debug__:
    raise RuntimeError('Assertions must be enabled')
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT),
               str(ROOT / 'docs/validation/sd260-routing')]
from review_route1_pending import (Trace, snapshot as selected_snapshot, snapshot_digest, sha,
                                  EXAMPLE, EXAMPLE_SHA, SIZE, DST, OWNER, MODE)
from sd260_route1_support import (Route1Session, parent, workers, recovery,
                                 COMMIT, LIFE, PUB, SAVED, busy)
from sd260_route1_profile import PROFILE_SHA, profile
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle
from tools.native_recipe.cp_joint_workers_probe import INNER_BANK, INNER_BYTES
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from unicorn import UC_HOOK_CODE

EXPECTED = {
    'tools/native_recipe/cp_route1.py': 'bd8459b5cdb34edd4833b322ca5fd10023c62ec72e5357ce9e7f5f92be4d3331',
    'tools/native_recipe/cp_route1.c': 'af74d5fbb8e0066f2bce4135102ecb9f30ea189c00c92d2d0c70876eb3ad6e01',
    'tests/sd260_route1_support.py': '78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16',
    'tests/sd260_route1_profile.py': '308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2',
    'docs/validation/sd260-routing/review_route1_pending.py': '657046b1ec5b8c67c5109fc951e97cb79623ebefb39aea206ed2630812aae8e7',
}
source_paths = [ROOT / name for name in EXPECTED]
source_paths += sorted((*((ROOT / 'tools/native_recipe').glob('*.py')),
                        *((ROOT / 'tools/native_recipe').glob('*.c'))))
source_paths += [ROOT / name for name in ('tests/sd260_session.py',
    'tests/test_sd_native_contract.py', 'tools/sd_lut/a7cr6.py',
    'tools/sd_lut/native_bin.py', 'tools/video_lut/clang_thumb.py')]
before = {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in source_paths}
assert all(before[name] == digest for name, digest in EXPECTED.items())
report = dict(schema='sd260-route1-independent-active-review/1', passed=False,
              scope='One parameter-21 route-one cancellation after the actual Gamma getter, before its observer',
              source_sha256=before, review_script_sha256=sha(Path(__file__).read_bytes()),
              cp_sha256=None, hardware_completion=False, camera_io=False,
              full_cold_boot=False, native_service_contract_verified=False,
              all_notification_resources_returned=False, installable=False)
j = m = trace = None

def snapshot(joint):
    machine = joint.machine
    result = selected_snapshot(joint)
    result.update(all_colour_banks=machine.bank(0)+machine.bank(1),
        all_outer_gamma_banks=machine.gamma_bank(0)+machine.gamma_bank(1),
        all_inner_gamma_banks=bytes(machine.u.mem_read(INNER_BANK-INNER_BYTES,2*INNER_BYTES)),
        all_sealed_banks=bytes(machine.u.mem_read(SNAPSHOT_VA,2*SIZE)))
    return result

def another_task(entry, *arguments):
    a, cpu = m.a, m.u
    stack = 0x300AC010
    for index, value in enumerate(arguments):
        cpu.reg_write(getattr(a, 'UC_ARM_REG_R' + str(index)), value)
    cpu.reg_write(a.UC_ARM_REG_SP, stack)
    cpu.reg_write(a.UC_ARM_REG_LR, 0x300FF001)
    cpu.emu_start(entry | 1, 0x300FF000, count=5000000)
    assert cpu.reg_read(a.UC_ARM_REG_PC) == 0x300FF000
    assert cpu.reg_read(a.UC_ARM_REG_SP) == stack
    return cpu.reg_read(a.UC_ARM_REG_R0)

try:
    cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
    raw = EXAMPLE.read_bytes()
    assert sha(raw) == EXAMPLE_SHA
    profile()
    session = Route1Session(cp)
    print('Built the pinned route-one components', flush=True)
    report.update(cp_sha256=sha(cp), bin_sha256=sha(raw), parameter_bk4_sha256=PROFILE_SHA,
                  components=session.bundle.report['code'], route1_bundle=session.bundle.report['route1'])
    j = session.start(session.expected(raw), raw, route=1)
    m = j.machine
    trace = Trace(j)
    trace.points.update({0xB4307E: 'native_notice', 0xB0A466: 'native_event_clear',
                         0xB0A46E: 'native_event_set'})
    result, jobs = parent(j, slot=4, parameter=21)
    assert result['complete_parent_returned'] and workers(j, jobs) == [1, 1, 0, 1, 1]
    print('Returned from the actual parent and both workers', flush=True)
    epoch, lease = m.state()['epoch'], m.state()['source_lease']
    assert epoch and lease
    initial_returns = m.read32(PUB + 40)
    request = m.read32(m.read32(OWNER + 4))
    native_return = j.images['route1'].entries['n1_return']
    a, cpu = m.a, m.u
    stopped = []
    selectors_before = [m.selector(), m.gamma_selector()]

    def pause(machine, pc, width, unused):
        if pc == native_return and machine.reg_read(a.UC_ARM_REG_R0) == 1:
            stopped.append(dict(pc=hex(pc), component=1,
                actual_getter_value=hex(machine.reg_read(a.UC_ARM_REG_R1)),
                observer_entry_sp=hex(machine.reg_read(a.UC_ARM_REG_R2))))
            machine.emu_stop()

    hook = cpu.hook_add(UC_HOOK_CODE, pause, begin=native_return, end=native_return)
    cpu.reg_write(a.UC_ARM_REG_R0, request)
    cpu.reg_write(a.UC_ARM_REG_SP, 0x300FE000)
    cpu.reg_write(a.UC_ARM_REG_LR, 0x300FF001)
    cpu.emu_start(0x4DDB25, 0x300FF000, count=5000000)
    assert len(stopped) == 1
    owner_context = cpu.context_save()
    cpu.hook_del(hook)
    assert m.read32(COMMIT + 232) == epoch and m.read32(COMMIT + 244) == 0x300FE000
    assert m.read32(COMMIT + 236) == m.read32(COMMIT + 240) == 0
    assert m.read32(PUB + 60) == 1 and m.read32(PUB + 12) == epoch
    assert trace.counts['gamma_get'] == 1
    assert trace.counts['gamma_process'] == trace.counts['gamma_merge'] == trace.counts['gamma_relay'] == 0
    paused_selectors = [m.selector(), m.gamma_selector()]
    # The joint claim may already have selected both banks. The original
    # getter reads its actual selected bank; do not invent a per-bank order.
    assert int(stopped[0]['actual_getter_value'], 16) == 0x203F2D8 + m.read32(LIFE + 32) * 0x920
    report.update(epoch=epoch, source_lease=lease, runtime_parameter=21, slot_code='NC',
                  route_precondition=m.route_precondition, pause=stopped[0],
                  selectors_before_getter=selectors_before, selectors_at_pause=paused_selectors,
                  owner_stack='0x300fe000', other_stack='0x300ac010', rejected_entries=[])
    for entry, argument, name in ((0x4DDB24, request, 'same-request-alternate'),
                                  (0x4DCE08, request, 'same-request-main'),
                                  (0x4DDB24, request ^ 1, 'foreign-alternate')):
        state, mark = snapshot(j), trace.mark()
        another_task(entry, argument)
        assert snapshot(j) == state
        trace.assert_rejected_body(mark)
        report['rejected_entries'].append(dict(name=name, entry=hex(entry), request=hex(argument),
            state_and_output_unchanged=True, original_body_executed=False,
            source_completion_supplied=False, events_emitted=False, snapshot=snapshot_digest(state)))
    queued = len(m.records)
    another_task(0x4D6CB4, 0x2450)
    assert len(m.records) == queued
    assert another_task(m.image.entries['nl_cancel'], epoch) == 1
    assert m.state()['source_lease'] == lease and m.state()['epoch'] == epoch
    assert m.read32(PUB + 12) == epoch and m.read32(PUB + 60) == 1
    assert m.read32(COMMIT + 232) == epoch and m.read32(COMMIT + 244) == 0x300FE000
    assert not trace.source_returns
    another_task(0x4D6CB4, 0x2451)
    assert len(m.records) == queued
    assert m.read32(PUB + 12) == epoch and m.read32(PUB + 60) == 1
    report['cancel_before_real_body_return'] = dict(source_lease_retained=True,
        writer_retained=True, active_entry_retained=True, recovery_enqueued=False,
        source_completion_supplied=False)
    print('Rejected foreign stacks and retained the cancelled active body', flush=True)

    cpu.context_restore(owner_context)
    cpu.emu_start(native_return | 1, 0x300FF000, count=5000000)
    assert cpu.reg_read(a.UC_ARM_REG_PC) == 0x300FF000
    assert cpu.reg_read(a.UC_ARM_REG_SP) == 0x300FE000
    assert m.read32(PUB + 60) == m.read32(PUB + 12) == 0
    assert m.read32(COMMIT + 232) == m.read32(COMMIT + 244) == 0
    assert m.read32(COMMIT + 16) == 1 and m.read32(COMMIT + 20) == 42
    assert m.read32(COMMIT + 236) == m.read32(COMMIT + 240) == m.read32(PUB + 52) == 0
    assert [m.selector(), m.gamma_selector()] == paused_selectors
    assert m.state()['source_lease'] == lease and m.state()['epoch'] == epoch
    assert trace.counts['gamma_process'] == trace.counts['gamma_merge'] == trace.counts['gamma_relay'] == 0
    assert trace.counts['source_return'] == 1
    report['after_actual_body_return'] = dict(first_failure=42,
        source_lease_retained=True, writer_revoked=True, active_entry_clear=True,
        skipped_remaining_gamma_stages=True, selectors_preserved=paused_selectors,
        real_source_return_count=1, publication_epoch=0)

    replacements = recovery(j, 0x2452, handle=10)
    replacement = m.state()['epoch']
    assert replacement == epoch + 1 and m.state()['native_only'] == 1
    assert m.state()['source_lease'] == lease
    assert [item[0] for item in replacements] == [1, 2]
    assert workers(j, replacements, reverse=True) == [6, 6, 0, 6, 6]
    print('Returned from both actual native-only replacement workers', flush=True)
    assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
    assert recovery(j, 0x2453, handle=12) == []
    assert m.read32(PUB + 52) == replacement and m.read32(COMMIT + 228) == 3
    assert m.read32(PUB + 40) == initial_returns + 1
    assert m.state()['epoch'] == m.state()['source_lease'] == m.state()['recovery_pending'] == 0
    assert all(m.read32(PUB + 4 * i) == 0 for i in (2, 3, 4, 6, 14, 15, 16))
    assert m.read32(COMMIT + 232) == m.read32(COMMIT + 244) == 0
    assert busy(m) == [0] * 13 and m.read32(SAVED) == 0
    assert trace.counts['alternate_body'] == 2 and trace.counts['main_body'] == 1
    assert trace.counts['source_return'] == 3
    assert trace.counts['gamma_process'] == trace.counts['gamma_merge'] == trace.counts['gamma_relay'] == 1
    expected = compact_expansion_oracle(j.cp, j.native)
    assert expected != compact_expansion_oracle(j.cp, j.grids[4])
    frame = j.first_frame
    m.kernel.call(0x749C94, frame + DST, OWNER, MODE, 0)
    assert j.pool.call('nf_frame_epoch', frame + DST) == replacement
    assert j.pool.payload(frame) == expected
    report['recovery'] = dict(original_receiver_used=True, replacement_epoch=replacement,
        native_only_stages=[6, 6, 0, 6, 6], original_worker_order=[2, 1],
        published_epoch=replacement, successful_writer_returns_delta=1,
        source_lease_returned=True, original_copy='0x749c94', actual_frame_payload_bytes=SIZE,
        actual_frame_payload_sha256=sha(j.pool.payload(frame)), expected_payload_sha256=sha(expected),
        old_custom_publication_rejected=True, old_selectors_not_rolled_back=True)
    assert {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in source_paths} == before
    report['source_unchanged_during_execution'] = True
    report['passed'] = True
except Exception as error:
    report['error'] = dict(type=type(error).__name__, message=str(error))
    raise
finally:
    if trace is not None:
        report['observation'] = trace.report()
        trace.close()
    report['source_sha256_after'] = {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in source_paths}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    del j, m, trace
    gc.collect()
print(json.dumps(dict(passed=report['passed'], independent_cases=1,
                     published_epoch=report['recovery']['published_epoch']), sort_keys=True))

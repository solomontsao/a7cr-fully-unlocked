"""Independent failed-main to native-replacement reader isolation replay.

Only external frame flags and real cancellation/configuration/route inputs
are supplied. Failed publication reservation, bank selectors and successful
receipts are never written. Isolated in-memory negative controls deliberately
replace only the generic reader gate and must fail before any consumer runs.
Device and notification consumers remain out of scope.
"""
from collections import Counter
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT)]

from sd260_route1_support import Route1Session, parent, workers, alternate, collect, recovery, COMMIT, LIFE, PUB, ROUTE
from review_route1_pending import Trace, snapshot, snapshot_digest
from sd260_route1_profile import PROFILE_SHA, profile
from tools.native_recipe.cp_sd260_activation_probe import EXAMPLE, EXAMPLE_SHA
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle, SIZE, DST, OWNER, MODE
from tools.native_recipe.cp_publication_mutex import READERS, PAIRS, STATE as MUTEX
from tools.native_recipe.cp_publication_frame_probe import alternate_readers
from tools.native_recipe.cp_workers_probe import COLOUR_BANK, COLOUR_BYTES

PINS = {
    'tools/native_recipe/cp_route1.c': 'af74d5fbb8e0066f2bce4135102ecb9f30ea189c00c92d2d0c70876eb3ad6e01',
    'tools/native_recipe/cp_route1.py': 'bd8459b5cdb34edd4833b322ca5fd10023c62ec72e5357ce9e7f5f92be4d3331',
    'tests/sd260_route1_support.py': '78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16',
    'tests/sd260_route1_profile.py': '308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2',
}
SOURCES = (*PINS, 'tools/native_recipe/cp_publication.c', 'tools/native_recipe/cp_publication.py',
    'tools/native_recipe/cp_publication_mutex.py', 'tools/native_recipe/cp_publication_frame_probe.py',
    'tools/native_recipe/cp_workers_recovery_probe.py', 'tools/native_recipe/cp_joint_frames_probe.py',
    'docs/validation/sd260-routing/review_route1_pending.py',
    'docs/validation/sd260-routing/review_route1_recovery_readers.py')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(condition, explanation):
    if not condition:
        raise AssertionError(explanation)


def sources():
    return {name: sha((ROOT / name).read_bytes()) for name in SOURCES}


def status(m):
    return dict(epoch=m.state()['epoch'], source_lease=m.state()['source_lease'],
        native_only=m.state()['native_only'], phase=m.read32(COMMIT + 16),
        failure=m.read32(COMMIT + 20), selectors=[m.gamma_selector(), m.selector()],
        writer_epoch=m.read32(PUB + 12), writer_ticket=m.read32(PUB + 16),
        pending_epoch=m.read32(PUB + 24), published_epoch=m.read32(PUB + 52),
        failed_reservation=m.read32(PUB + 76), readers=m.read32(PUB + 8),
        collectors=m.read32(PUB + 60), frame_copies=m.read32(PUB + 64),
        writer_returns=m.read32(PUB + 40))


def frame_inputs(m, frame, *, enabled):
    # Same authored readiness inputs as the existing owned-frame reader
    # fixture. These are not publication/epoch/return fields.
    m.u.mem_write(0x1A52758 + 5, b'\1')
    m.u.mem_write(frame + 0x14AF, b'\1' + bytes(72))
    m.u.mem_write(frame + 0x1089, bytes([int(enabled)]) * 3)


def positive_reader(joint, frame, epoch):
    m, p = joint.machine, joint.publication
    check(m.call(p['np_read_try']) == 1, 'Generic reader did not reopen')
    check(m.call(p['np_read_end']) == 1, 'Generic reader did not return')
    check(m.call(p['np_frame_ready'], frame + 0x14AF) == 1, 'Current sealed frame was not readable')
    check(m.call(p['np_read_end']) == 1, 'Frame reader did not return')
    frame_inputs(m, frame, enabled=False)
    returned = m.read32(PUB + 36)
    check(m.call(0xB2BF54, frame, count=1000000) == 0, 'Original preparation reader did not return')
    check(m.read32(PUB + 36) == returned + 1 and m.read32(PUB + 8) == 0,
          'Original preparation reader did not acquire and return exactly once')
    check(m.u.mem_read(frame + 0x14F7, 1) == b'\0', 'Original preparation marked a current frame refused')
    check(joint.pool.call('nf_frame_epoch', frame + DST) == epoch, 'Positive control changed frame epoch')
    return dict(epoch=epoch, np_read_try=True, np_frame_ready=True,
        original_preparation='0xb2bf54', reader_returns_delta=1,
        native_optional_helpers_selected=False)


class DeniedConsumers:
    """Observe actual reader gates and reject any current-bank read/body."""
    def __init__(self, joint):
        from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ
        self.m = joint.machine
        self.counts = Counter()
        self.bank_reads = []
        self.points = {joint.publication['np_read_try']: 'np_read_try',
            joint.publication['np_read_end']: 'np_read_end',
            joint.publication['np_frame_ready']: 'np_frame_ready', 0xB2724E: 'native_readiness'}
        self.forbidden = {0x4E2628, 0x4E2718, 0x4E28E4, 0x4E27E0, 0x8C9A5A, 0x74C408,
                          *[address for values in PAIRS.values() for address in values[:2]]}
        self.hooks = [self.m.u.hook_add(UC_HOOK_CODE, self.code)]
        self.regions = [('colour', COLOUR_BANK, 2 * COLOUR_BYTES),
                        ('outer_gamma', 0x203F2D8, 2 * 0x920),
                        ('inner_gamma', 0x206E198, 0x3F90)]
        for name, address, size in self.regions:
            self.hooks.append(self.m.u.hook_add(UC_HOOK_MEM_READ, self.read, name,
                begin=address, end=address + size - 1))

    def code(self, cpu, pc, width, unused):
        check(pc not in self.forbidden, 'Denied reader entered a native consumer at ' + hex(pc))
        if pc in self.points:
            self.counts[self.points[pc]] += 1

    def read(self, cpu, access, address, size, value, name):
        self.bank_reads.append(dict(region=name, address=hex(address), bytes=size))
        raise AssertionError('Denied reader accessed a current ' + name + ' bank')

    def close(self):
        for hook in self.hooks:
            self.m.u.hook_del(hook)


def refused_readers(joint, frame, epoch, expected, label, *, quarantined=True):
    m, p = joint.machine, joint.publication
    before = status(m)
    if quarantined:
        check(before['writer_epoch'] or before['failed_reservation'], 'No writer or failed reservation protects this window')
        check(m.call(p['np_read_try']) == 0, 'Generic reader crossed a failed or active publication')
    check(m.call(p['np_frame_ready'], frame + 0x14AF) == 0, 'Old frame passed publication readiness in the rejected window')
    guard = DeniedConsumers(joint)
    rows = []
    try:
        for entry in READERS:
            frame_inputs(m, frame, enabled=True)
            tries, returns = m.read32(PUB + 28), m.read32(PUB + 36)
            counts = guard.counts.copy()
            m.call(entry, frame, 6, count=1000000)
            check(guard.counts['native_readiness'] == counts['native_readiness'] + 1,
                  'Main reader did not reach original readiness')
            check(guard.counts['np_read_try'] == counts['np_read_try'] + 1,
                  'Main reader refusal did not exercise publication admission')
            check(m.u.mem_read(frame + 0x14F7, 1) == b'\1', 'Main reader did not take its original refusal path')
            check(m.read32(PUB + 28) - tries == int(quarantined), 'Unexpected main reader deny accounting')
            check(m.read32(PUB + 36) - returns == int(not quarantined), 'Unexpected main reader return accounting')
            check(m.read32(PUB + 8) == m.read32(PUB + 48) == 0, 'Main reader leaked ownership or reported an error')
            check(m.read32(MUTEX + 12) == m.read32(MUTEX + 24) == 0, 'Main reader left the private mutex active')
            rows.append(dict(entry=hex(entry), original_readiness_reached=True,
                publication_admission_reached=True, original_refusal=True))
        # Five real patched call sites run their original mutex and frame
        # admission; none may reach its original builder/upload pair.
        before_tries, before_returns = m.read32(PUB + 28), m.read32(PUB + 36)
        pairs = alternate_readers(joint.pool, [(frame, epoch, expected)] * len(PAIRS), denied=True)
        check(m.read32(PUB + 28) - before_tries == len(PAIRS) * int(quarantined),
              'Alternate reader refusal did not use the expected publication gate')
        check(m.read32(PUB + 36) - before_returns == len(PAIRS) * int(not quarantined),
              'Alternate reader did not balance the stale-frame read')
        check(not guard.bank_reads, 'A rejected consumer read a current bank')
        check(joint.pool.payload(frame) == expected, 'Retained old private payload changed')
        check(joint.pool.call('nf_frame_epoch', frame + DST) == epoch, 'Retained old frame stamp changed')
        joint.verify_retained()
        after = status(m)
        check(after == before, 'Reader refusal changed publication/lifecycle/selector ownership')
        row = dict(label=label, state=after, generic_read_denied=quarantined,
            frame_read_denied=True, old_frame_epoch=epoch, old_payload_sha256=sha(expected),
            main_readers=rows, alternate_pairs=pairs, observed_gate_calls=dict(guard.counts),
            current_bank_read_regions=[dict(name=n, address=hex(a), bytes=s) for n, a, s in guard.regions],
            current_bank_reads=[], consumer_bodies_executed=False)
    finally:
        guard.close()
    print(json.dumps(dict(checkpoint=label, writer=after['writer_epoch'],
        failed_reservation=after['failed_reservation'], published=after['published_epoch'],
        covered_consumers=len(READERS) + len(PAIRS), passed=True)), flush=True)
    return row


def copied_frame(joint, frame, epoch, expected):
    m = joint.machine
    m.kernel.call(0x749C94, frame + DST, OWNER, MODE, 0)
    check(joint.pool.call('nf_frame_epoch', frame + DST) == epoch, 'Real frame copy has a different epoch')
    check(joint.pool.payload(frame) == expected, 'Actual frame differs from the independent expansion oracle')
    joint.frames.append((frame, epoch, expected, m.read32(frame + 0x33F4)))
    joint.verify_retained()


def negative_admission(joint, frame, epoch, expected, label):
    """Prove the review catches an open gate, without editing owner state."""
    m = joint.machine
    address = joint.publication['np_read_try']
    original = bytes(m.u.mem_read(address, 4))
    before = status(m)
    detected = None
    try:
        # Thumb MOVS r0,#1; BX lr. This is an isolated test mutant in the
        # private emulator, never emitted by the builder or saved as CP.
        m.u.mem_write(address, bytes.fromhex('01207047'))
        m.u.ctl_remove_cache(address, address + 4)
        try:
            refused_readers(joint, frame, epoch, expected, label)
        except AssertionError as error:
            detected = str(error)
        check(detected == 'Generic reader crossed a failed or active publication',
              'Open-reader negative control did not trip the independent assertion')
    finally:
        m.u.mem_write(address, original)
        m.u.ctl_remove_cache(address, address + 4)
    check(bytes(m.u.mem_read(address, 4)) == original, 'Negative control did not restore gate bytes')
    check(status(m) == before, 'Negative control changed candidate owner state')
    check(joint.pool.payload(frame) == expected, 'Negative control changed retained private payload')
    return dict(label=label, detected=True, assertion=detected,
        isolated_emulator_mutation=True, entry=hex(address),
        original_bytes_sha256=sha(original), candidate_bytes_restored=True,
        writer_reservation_or_success_fields_authored=False, native_consumer_executed=False)


def other_stack(m, entry, *arguments):
    a, u = m.a, m.u
    stack = 0x300AC000
    for index, value in enumerate(arguments):
        u.reg_write(getattr(a, 'UC_ARM_REG_R' + str(index)), value)
    u.reg_write(a.UC_ARM_REG_SP, stack)
    u.reg_write(a.UC_ARM_REG_LR, 0x300FF001)
    u.emu_start(entry | 1, 0x300FF000, count=5000000)
    check(u.reg_read(a.UC_ARM_REG_PC) == 0x300FF000, 'Other-stack callback did not return')
    check(u.reg_read(a.UC_ARM_REG_SP) == stack, 'Other-stack callback changed its entry stack')
    return u.reg_read(a.UC_ARM_REG_R0)


def owner_scope(session, raw, report):
    """Pause a real owner; matching epoch/request on another SP cannot borrow it."""
    from unicorn import UC_HOOK_CODE
    joint = session.start(session.expected(raw), raw, route=1)
    m = joint.machine
    trace = Trace(joint)
    guard = None
    hook = None
    try:
        _, jobs = parent(joint, slot=4, parameter=21)
        check(workers(joint, jobs) == [1, 1, 0, 1, 1], 'Owner-scope real workers failed')
        request = m.read32(m.read32(OWNER + 4))
        epoch, lease = m.state()['epoch'], m.state()['source_lease']
        native = joint.publication['np_alternate_native']
        stopped = []
        def pause(cpu, pc, width, unused):
            stopped.append(pc)
            cpu.emu_stop()
        hook = m.u.hook_add(UC_HOOK_CODE, pause, begin=native, end=native)
        a, u = m.a, m.u
        u.reg_write(a.UC_ARM_REG_R0, request)
        u.reg_write(a.UC_ARM_REG_SP, 0x300FE000)
        u.reg_write(a.UC_ARM_REG_LR, 0x300FF001)
        u.emu_start(0x4DDB25, 0x300FF000, count=5000000)
        check(stopped == [native], 'Real alternate did not pause before its original body')
        check(m.read32(COMMIT + 232) == epoch and m.read32(COMMIT + 244) == 0x300FE000,
              'Paused alternate does not own its actual entry stack')
        check(m.read32(PUB + 60) == 1 and m.read32(PUB + 12) == epoch,
              'Paused alternate does not own its collector and writer')
        owner = u.context_save()
        u.hook_del(hook)
        hook = None
        report.update(epoch=epoch, source_lease=lease, owner_stack='0x300fe000',
            other_stack='0x300ac000', same_epoch_and_request=True,
            hardware_task_identity_authored=False, rejected_entries=[],
            route_precondition=m.route_precondition)
        guard = DeniedConsumers(joint)
        for address, value, label in ((0x4DCE08, request ^ 1, 'wrong-main'),
                (0x4DCE08, request, 'same-request-other-stack-main'),
                (0x4DDB24, request, 'same-request-other-stack-alternate')):
            before, mark = snapshot(joint), trace.mark()
            other_stack(m, address, value)
            check(snapshot(joint) == before, label + ' changed the real owner state or bank')
            trace.assert_rejected_body(mark)
            report['rejected_entries'].append(dict(name=label, entry=hex(address),
                request=hex(value), state_sha256=snapshot_digest(before),
                original_body_executed=False, source_return_supplied=False,
                writer_or_source_released=False, current_bank_reads=[]))
        before, queued, mark = snapshot(joint), len(m.records), trace.mark()
        other_stack(m, 0x4D6CB4, 0x1358)
        after = snapshot(joint)
        expected_life = list(struct.unpack('<32I', before['lifecycle']))
        # nl_source_try records exactly the deferred external tick, pending
        # bit and refusal count even while another real body is active.
        # These native refusal records confer no source/epoch ownership.
        expected_life[20], expected_life[21] = 0x1358, 1
        expected_life[26] += 1
        check(after['lifecycle'] == struct.pack('<32I', *expected_life),
              'Other-stack IRQ changed more than its native deferred-input/refusal record')
        check(len(m.records) == queued
            and {key: value for key, value in after.items() if key != 'lifecycle'}
                == {key: value for key, value in before.items() if key != 'lifecycle'},
              'Other-stack IRQ drained the still-running real owner')
        trace.assert_rejected_body(mark)
        report['other_stack_irq_refusal'] = dict(tick='0x1358',
            native_lifecycle_changes=dict(source_pending_tick='0x1358', source_pending=1,
                source_denied=expected_life[26]), all_owner_fields_unchanged=True,
            queued=False, original_body_executed=False, source_return_supplied=False)
        check(not guard.bank_reads, 'Rejected other-stack callback read a current bank')
        guard.close()
        guard = None
        u.context_restore(owner)
        u.emu_start(native | 1, 0x300FF000, count=5000000)
        check(u.reg_read(a.UC_ARM_REG_PC) == 0x300FF000
            and u.reg_read(a.UC_ARM_REG_SP) == 0x300FE000, 'Actual owner did not return')
        check(m.read32(PUB + 60) == m.read32(COMMIT + 232) == m.read32(COMMIT + 244) == 0,
              'Actual alternate did not return its entry/collector reference')
        check(m.read32(PUB + 12) == epoch and m.state()['source_lease'] == lease,
              'Actual alternate prematurely returned joint writer or source')
        check(collect(joint)['publication_words'][13] == epoch, 'Actual main did not publish')
        check(trace.counts['alternate_body'] == trace.counts['main_body'] == 1,
              'Original body executed more than once during owner-scope review')
        check(trace.counts['source_return'] == 2, 'Only the two complete owners may return source observations')
        check(m.state()['source_lease'] == m.state()['epoch'] == 0,
              'Complete original main did not release its source')
        report.update(passed=True, other_stack_irq_queued=False, final_state=status(m),
            complete_owner_body_returns=2, source_return_observations=2)
    finally:
        if hook is not None:
            m.u.hook_del(hook)
        if guard is not None:
            guard.close()
        report['observation'] = trace.report()
        trace.close()
        del trace, m, joint
        gc.collect()


def replay(session, raw, report, fault):
    joint = session.start(session.expected(raw), raw, route=1)
    m = joint.machine
    trace = Trace(joint)
    report['route_precondition'] = m.route_precondition
    checkpoints = report['checkpoints'] = []
    controls = report['negative_controls'] = []
    try:
        _, jobs = parent(joint, slot=4, parameter=21)
        check(workers(joint, jobs) == [1, 1, 0, 1, 1], 'Initial custom workers failed')
        alternate(joint)
        check(collect(joint)['publication_words'][13] == 1, 'Initial custom generation did not publish')
        old, old_epoch = joint.first_frame, m.read32(PUB + 52)
        old_payload = compact_expansion_oracle(joint.cp, joint.grids[4])
        copied_frame(joint, old, old_epoch, old_payload)
        report['initial_reader_positive_control'] = positive_reader(joint, old, old_epoch)

        _, jobs = parent(joint, slot=1, parameter=21)
        failed_epoch = m.state()['epoch']
        check(failed_epoch == old_epoch + 1, 'Second parent did not start the next epoch')
        check(workers(joint, jobs) == [1, 1, 0, 1, 1], 'Second custom workers failed')
        alternate(joint)
        selectors = [m.gamma_selector(), m.selector()]
        checkpoints.append(refused_readers(joint, old, old_epoch, old_payload, 'alternate-returned-writer-held'))
        controls.append(negative_admission(joint, old, old_epoch, old_payload,
            'writer-held-open-gate-mutant'))
        if fault == 'cancel':
            check(m.call('nl_cancel', failed_epoch) == 1, 'Real cancellation was refused')
        elif fault == 'configuration':
            m.u.mem_write(0x1AD2E99, b'\x80')
        elif fault == 'route':
            m.write32(ROUTE, 3)
        else:
            raise ValueError('Unknown real qualification fault')
        report['injected_fault'] = dict(kind=fault, after_actual_alternate_return=True,
            writer_or_reservation_authored=False, completion_flag_authored=False)
        calls = trace.counts.copy()
        check(m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0, 'External collector event failed')
        check(recovery(joint, 0x1358, handle=12) == [], 'Failed main unexpectedly queued workers')
        for name in ('gamma_get', 'colour_get', 'colour_apply', 'gamma_apply'):
            check(trace.counts[name] == calls[name], 'Failed main executed original ' + name)
        check([m.gamma_selector(), m.selector()] == selectors, 'Failed main changed the actual pre-failure selectors')
        check(m.read32(PUB + 12) == m.read32(PUB + 16) == 0, 'Failed main retained its writer')
        check(m.read32(PUB + 76) == failed_epoch and m.read32(PUB + 52) == old_epoch,
              'Failed main did not reserve the failed epoch without publication')
        checkpoints.append(refused_readers(joint, old, old_epoch, old_payload, 'failed-main-returned-writer-clear'))
        controls.append(negative_admission(joint, old, old_epoch, old_payload,
            'writer-clear-reserved-open-gate-mutant'))
        if fault == 'configuration':
            m.u.mem_write(0x1AD2E99, b'\x00')
        if fault == 'route':
            m.write32(ROUTE, 1)

        replacement = recovery(joint, 0x1359, handle=10)
        new_epoch = m.state()['epoch']
        check(new_epoch == failed_epoch + 1 and m.state()['native_only'] == 1,
              'Original recovery parent did not create a distinct native epoch')
        check([record[0] for record in replacement] == [1, 2], 'Original parent did not queue both native workers')
        checkpoints.append(refused_readers(joint, old, old_epoch, old_payload, 'replacement-queued-before-workers'))
        check(not m.receive(replacement[0]), 'First real replacement worker did not return')
        checkpoints.append(refused_readers(joint, old, old_epoch, old_payload, 'replacement-first-worker-returned'))
        check(not m.receive(replacement[1]), 'Second real replacement worker did not return')
        from sd260_route1_support import stages
        check(stages(m) == [6, 6, 0, 6, 6], 'Native replacement did not complete every required stage')
        checkpoints.append(refused_readers(joint, old, old_epoch, old_payload, 'replacement-both-workers-returned'))
        alternate(joint)
        check(m.read32(PUB + 12) == new_epoch, 'Native alternate did not acquire its own writer')
        checkpoints.append(refused_readers(joint, old, old_epoch, old_payload, 'replacement-alternate-returned'))
        check(m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0, 'External collector event failed')
        check(recovery(joint, 0x135A, handle=12) == [], 'Successful main unexpectedly queued workers')
        check(m.read32(PUB + 52) == new_epoch and m.read32(COMMIT + 228) == 3,
              'Native replacement did not publish both actual apply returns')
        check(m.read32(PUB + 76) == m.read32(PUB + 12) == m.read32(PUB + 16) == 0,
              'Successful native publication did not clear reservation and writer')
        check(m.state()['epoch'] == m.state()['source_lease'] == m.state()['recovery_pending'] == 0,
              'Native replacement did not return its source lifecycle')
        checkpoints.append(refused_readers(joint, old, old_epoch, old_payload,
            'replacement-published-old-frame-stale', quarantined=False))
        expected = compact_expansion_oracle(joint.cp, joint.native)
        check(expected != old_payload and expected != compact_expansion_oracle(joint.cp, joint.grids[1]),
              'Independent native replacement is not distinguishable from both custom generations')
        fresh = joint.pool.factory()
        check(fresh and fresh != old, 'No distinct native frame allocation')
        copied_frame(joint, fresh, new_epoch, expected)
        report['final_reader_positive_control'] = positive_reader(joint, fresh, new_epoch)
        report.update(first_epoch=old_epoch, failed_epoch=failed_epoch, native_epoch=new_epoch,
            actual_selectors_after_alternate=selectors, final_state=status(m),
            old_frame_payload_sha256=sha(old_payload), native_frame_payload_sha256=sha(expected),
            failed_reservation_authored=False, selectors_authored_or_rolled_back=False,
            complete_actual_parent_and_workers=True, actual_irq_handles=[12, 10, 12],
            old_frame_payload_retained=True, current_native_frame_readable=True,
            failed_main_native_getters_and_apply_executed=False, passed=True)
    finally:
        report['retained_notifications'] = [dict(pointer=hex(pointer), bytes=len(data),
            sha256=sha(data), state=m.allocations[pointer]['state'],
            consumer_executed=False, freed=False) for pointer, data in getattr(m, 'route1_messages', [])]
        report['observation'] = trace.report()
        trace.close()
        del trace, m, joint
        gc.collect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--fault', choices=('all', 'cancel', 'configuration', 'route'), default='all')
    parser.add_argument('--skip-owner-scope', action='store_true')
    parser.add_argument('--only-owner-scope', action='store_true')
    args = parser.parse_args()
    check(__debug__, 'Instruction replay requires Python assertions')
    check(not (args.only_owner_scope and args.skip_owner_scope), 'Owner-scope options conflict')
    before = sources()
    check(all(before[name] == value for name, value in PINS.items()), 'Candidate differs from the agreed source freeze')
    report = dict(schema='sd260-route1-independent-recovery-readers/2', passed=False,
        source_sha256=before, route=1, runtime_parameter=21, cases=[],
        hardware_completion=False, camera_io=False, installable=False, full_cold_boot=False,
        all_reader_coverage=False, platform_ipc=False, all_notification_resources_returned=False)
    try:
        cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
        raw = EXAMPLE.read_bytes()
        check(sha(raw) == EXAMPLE_SHA, 'R2 input fixture differs')
        profile()
        session = Route1Session(cp)
        report.update(cp_sha256=sha(cp), bin_sha256=sha(raw), parameter_bk4_sha256=PROFILE_SHA,
            route1_bundle=session.bundle.report['route1'], components=session.bundle.report['code'])
        faults = () if args.only_owner_scope else (
            ('cancel', 'configuration', 'route') if args.fault == 'all' else (args.fault,))
        for fault in faults:
            row = dict(name=fault, passed=False)
            report['cases'].append(row)
            replay(session, raw, row, fault)
        if not args.skip_owner_scope:
            report['owner_scope'] = dict(passed=False)
            owner_scope(session, raw, report['owner_scope'])
        check(sources() == before, 'Bound source changed during execution')
        report.update(passed=True, source_unchanged_during_execution=True)
    except Exception as error:
        report['error'] = dict(type=type(error).__name__, message=str(error))
        raise
    finally:
        report['source_sha256_after'] = sources()
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(dict(passed=True, cases=len(report['cases']),
        checkpoints=sum(len(row['checkpoints']) for row in report['cases']),
        report_sha256=sha(args.output.read_bytes())), sort_keys=True))


if __name__ == '__main__':
    main()

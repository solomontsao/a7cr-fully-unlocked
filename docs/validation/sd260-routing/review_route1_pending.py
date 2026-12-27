"""Independent offline review of route-one collector entry ownership.

Run with the pinned local CP and ordinary-parameter archive environment.
This script observes real callback/queue instructions; it never writes a
candidate receipt, writer, phase, selector, completion flag or output bank.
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

from sd260_route1_support import Route1Session, parent, workers, alternate, COMMIT, LIFE, PUB, SAVED, busy
from sd260_route1_profile import PROFILE_SHA, profile
from tools.native_recipe.cp_sd260_activation_probe import EXAMPLE, EXAMPLE_SHA
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle, SIZE, DST, OWNER, MODE
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from tools.native_recipe.cp_joint_workers_probe import INNER_BANK, INNER_BYTES

SOURCES = (
    'tools/native_recipe/cp_route1.c',
    'tools/native_recipe/cp_route1.py',
    'tests/sd260_route1_support.py',
    'tests/sd260_route1_profile.py',
    'tools/native_recipe/cp_workers_recovery_probe.py',
    'tools/native_recipe/cp_joint_frames_probe.py',
    'tools/native_recipe/cp_frame_pool_probe.py',
    'docs/validation/sd260-routing/review_route1_pending.py',
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    return {name: sha((ROOT / name).read_bytes()) for name in SOURCES}


def check(condition, explanation):
    if not condition:
        raise AssertionError(explanation)


class Trace:
    """Read-only observations, including the full-body source-return ABI."""
    def __init__(self, joint):
        from unicorn import UC_HOOK_CODE
        self.m = joint.machine
        self.counts = Counter()
        self.source_returns = []
        self.flags = []
        self.points = {
            0x4DCE08: 'main_public', 0x4DCE0C: 'main_body',
            0x4DDB24: 'alternate_public', 0x4DDB28: 'alternate_body',
            0x8C9A5A: 'gamma_get', 0x8C9A6A: 'gamma_process',
            0x8C9A6E: 'gamma_merge', 0x8C9A72: 'gamma_relay',
            0x74C408: 'colour_get', 0x74C830: 'colour_apply',
            0xADB18C: 'gamma_apply', 0x510240: 'scheduler_receiver',
            joint.images['source'].entries['ns_collector_return']: 'source_return',
        }
        self.hook = self.m.u.hook_add(UC_HOOK_CODE, self.observe)

    def observe(self, cpu, pc, width, unused):
        m = self.m
        if pc in self.points:
            label = self.points[pc]
            self.counts[label] += 1
            if label == 'source_return':
                self.source_returns.append(dict(
                    epoch=m.state()['epoch'], source_lease=m.state()['source_lease'],
                    writer_epoch=m.read32(PUB + 12), collectors=m.read32(PUB + 60)))
        if pc == 0x5E9A4C and cpu.reg_read(m.a.UC_ARM_REG_R0) == 0x3A:
            self.flags.append(dict(mask=hex(cpu.reg_read(m.a.UC_ARM_REG_R1)),
                epoch=m.state()['epoch'], writer_epoch=m.read32(PUB + 12)))

    def mark(self):
        return dict(self.counts), len(self.source_returns), len(self.flags)

    def assert_rejected_body(self, before):
        counts, returned, flags = before
        for key in set(counts) | set(self.counts):
            if key not in ('main_public', 'alternate_public'):
                check(self.counts[key] == counts.get(key, 0), 'Rejected entry executed ' + key)
        check(len(self.source_returns) == returned, 'Rejected entry supplied a source return')
        check(len(self.flags) == flags, 'Rejected entry emitted an event')

    def report(self):
        messages = []
        for pointer, raw in getattr(self.m, 'route1_messages', []):
            check(self.m.allocations[pointer] == dict(
                identity=0x807A0020, length=20, result=0, state='queued'),
                'Notification ownership changed in the host queue model')
            check(bytes(self.m.u.mem_read(pointer, 20)) == raw, 'Queued notification changed')
            messages.append(dict(pointer=hex(pointer), bytes=20, sha256=sha(raw),
                state='queued', consumer_executed=False, freed=False,
                host_provided_transport_return=0, native_service_completion=False))
        return dict(calls=dict(self.counts), source_returns=self.source_returns,
            event_set_flags=self.flags, retained_notifications=messages)

    def close(self):
        self.m.u.hook_del(self.hook)


def snapshot(joint):
    m = joint.machine
    index = m.read32(LIFE + 36)
    inner = INNER_BANK - INNER_BYTES + (m.read32(COMMIT + 76) ^ 1) * INNER_BYTES
    return dict(commit=bytes(m.u.mem_read(COMMIT, 256)),
        publication=bytes(m.u.mem_read(PUB, 80)), lifecycle=bytes(m.u.mem_read(LIFE, 128)),
        saved=bytes(m.u.mem_read(SAVED, 4)), busy=tuple(busy(m)),
        selectors=(m.selector(), m.gamma_selector()), colour=m.bank(index),
        gamma=bytes(m.u.mem_read(inner, INNER_BYTES)),
        sealed=bytes(m.u.mem_read(SNAPSHOT_VA + index * SIZE, SIZE)))


def snapshot_digest(values):
    return {key: sha(value) if isinstance(value, bytes) else value for key, value in values.items()}


def reject(joint, trace, address, request, name):
    before, observed = snapshot(joint), trace.mark()
    joint.machine.call(address, request, count=5000000)
    check(snapshot(joint) == before, name + ' changed state or output')
    trace.assert_rejected_body(observed)
    return dict(name=name, entry=hex(address), request=hex(request),
        state_and_outputs_unchanged=True, original_body_executed=False,
        source_return_supplied=False, events_emitted=False, state=snapshot_digest(before))


def real_irq_collect(joint, epoch):
    m = joint.machine
    # Only the established external 0x1000100 scheduler input is supplied.
    # Route one's additional 0x200 must come from the actual alternate body.
    check(m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0, 'External SetFlag failed')
    before = len(m.records)
    m.call(0x4D6CB4, 0x1358, count=400000)
    check(len(m.records) == before + 1, 'IRQ did not enqueue exactly one task')
    record = m.records[-1]
    check(record[0] == 12 and len(record[1]) == 28, 'IRQ did not enqueue the original collector task')
    words = struct.unpack('<7I', record[1])
    check(words[5] == epoch, 'Collector queue descriptor has a different epoch')
    receive_scheduler(m, record, 0x1A694F8)
    check(len(m.records) == before + 1, 'Collector unexpectedly enqueued another source worker')
    return dict(handle=12, descriptor_bytes=28, descriptor_sha256=sha(record[1]),
        descriptor_words=[hex(value) for value in words], irq='0x4d6cb4',
        receiver='0x510240', queue='0x1a694f8', fabricated_queue_record=False)


def finish(joint, trace, epoch, initial_returns):
    m = joint.machine
    check(m.read32(PUB + 52) == epoch and m.read32(COMMIT + 228) == 3,
          'Actual main did not publish both real apply returns')
    check(m.read32(PUB + 40) == initial_returns + 1, 'Writer was not returned exactly once')
    check(m.state()['epoch'] == m.state()['source_lease'] == m.state()['recovery_pending'] == 0,
          'Epoch or source lease remains active')
    check(all(m.read32(PUB + 4 * index) == 0 for index in (2, 3, 4, 6, 14, 15, 16)),
          'Publication ownership remains active')
    check(m.read32(COMMIT + 232) == m.read32(COMMIT + 244) == 0,
          'Collector entry ownership remains active')
    check(busy(m) == [0] * 13 and m.read32(SAVED) == 0, 'Native worker busy state remains')
    check(trace.counts['alternate_body'] == trace.counts['main_body'] == 1,
          'Original bodies did not each execute exactly once')
    check(trace.counts['source_return'] == 2, 'Full original bodies did not each return their own source observation')
    check(any(int(event['mask'], 16) & 0x200 for event in trace.flags),
          'No actual alternate notification supplied route-one event bit 0x200')
    expected = compact_expansion_oracle(joint.cp, joint.grids[4])
    frame = joint.first_frame
    m.kernel.call(0x749C94, frame + DST, OWNER, MODE, 0)
    check(joint.pool.call('nf_frame_epoch', frame + DST) == epoch, 'Copied frame has a different epoch')
    check(joint.pool.payload(frame) == expected, 'Real frame payload differs from the independent expansion oracle')
    return dict(published_epoch=epoch, writer_returns_delta=1, source_lease_returned=True,
        publication_ownership_clear=True, original_copy='0x749c94',
        actual_frame_payload_bytes=SIZE, actual_frame_payload_sha256=sha(joint.pool.payload(frame)),
        expected_payload_sha256=sha(expected), native_notification_consumers_executed=False)


def scenario(session, raw, name, row):
    joint = session.start(session.expected(raw), raw, route=1)
    m = joint.machine
    trace = Trace(joint)
    try:
        report, jobs = parent(joint, slot=4, parameter=21)
        check(report['complete_parent_returned'], 'Original source parent did not return')
        check(workers(joint, jobs) == [1, 1, 0, 1, 1], 'Real workers did not complete')
        epoch, lease = m.state()['epoch'], m.state()['source_lease']
        check(epoch and lease, 'Parent did not own an epoch and source lease')
        request = m.read32(m.read32(OWNER + 4))
        initial_returns = m.read32(PUB + 40)
        row.update(runtime_parameter=21, slot_code='NC', epoch=epoch, source_lease=lease,
            route_precondition=m.route_precondition, rejected_entries=[])
        if name == 'main-before-alternate':
            check(m.read32(COMMIT + 16) == 1 and m.read32(PUB + 12) == 0,
                  'The main-before-alternate case is not BUILDING without a writer')
            row['rejected_entries'].append(reject(joint, trace, 0x4DCE08, request, 'early-correct-main'))
        else:
            check(alternate(joint) == 0, 'Actual alternate did not return')
            check(m.read32(COMMIT + 16) == 2 and m.read32(COMMIT + 236) == 15
                and m.read32(COMMIT + 240) == epoch and m.read32(PUB + 12) == epoch,
                'Actual alternate did not retain the matching writer for main')
            check(m.read32(PUB + 16) != 0 and m.read32(PUB + 60) == 0
                and m.read32(COMMIT + 232) == m.read32(COMMIT + 244) == 0,
                'Waiting-main ownership is inconsistent')
            for entry, value, label in ((0x4DCE08, request ^ 1, 'wrong-main'),
                    (0x4DDB24, request, 'repeated-alternate'),
                    (0x4DDB24, request ^ 1, 'foreign-alternate')):
                row['rejected_entries'].append(reject(joint, trace, entry, value, label))
            check(m.call(joint.publication['np_read_try']) == 0, 'A fresh reader bypassed the waiting writer')
        row['queue'] = real_irq_collect(joint, epoch)
        row['completion'] = finish(joint, trace, epoch, initial_returns)
        row['passed'] = True
    finally:
        row['observation'] = trace.report()
        trace.close()
        del trace, m, joint
        gc.collect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('Instruction replay requires Python assertions')
    before = sources()
    report = dict(schema='sd260-route1-independent-pending-review/1', passed=False,
        source_sha256=before, cases=[], hardware_completion=False, camera_io=False,
        installable=False, full_cold_boot=False, platform_ipc=False,
        scope='Two parameter-21 route-one entry-ownership cases; not a rerun of the main suite or AP/CP link',
        native_service_contract_verified=False, all_notification_resources_returned=False)
    try:
        cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
        raw = EXAMPLE.read_bytes()
        check(sha(raw) == EXAMPLE_SHA, 'R2 input fixture differs')
        profile()
        session = Route1Session(cp)
        report.update(cp_sha256=sha(cp), bin_sha256=sha(raw), parameter_bk4_sha256=PROFILE_SHA,
            route1_bundle=session.bundle.report['route1'], components=session.bundle.report['code'])
        for name in ('main-before-alternate', 'waiting-main-rejected-entries'):
            row = dict(name=name, passed=False)
            report['cases'].append(row)
            scenario(session, raw, name, row)
        check(sources() == before, 'Source changed during independent execution')
        report['source_unchanged_during_execution'] = True
        report['passed'] = True
    except Exception as error:
        report['error'] = dict(type=type(error).__name__, message=str(error))
        raise
    finally:
        report['source_sha256_after'] = sources()
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(dict(passed=report['passed'], cases=len(report['cases']),
        report_sha256=sha(args.output.read_bytes())), sort_keys=True))


if __name__ == '__main__':
    main()

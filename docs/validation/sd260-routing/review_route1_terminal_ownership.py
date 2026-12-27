"""Independent real-timeout retirement and source ownership observation.

The declared timer slice comes from the source-pinned route-one fixture.
This review separately observes original instructions, expiry writes, the
actual body return, source release and retained native diagnostic-ring nodes.
No camera, hardware timeout duration or notification consumption is claimed.
"""
from collections import Counter
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT)]

from sd260_route1_support import (Route1Session, parent, workers, alternate,
    collect, collect_native_timeout, recovery, COMMIT, LIFE, PUB)
from sd260_route1_profile import PROFILE_SHA, profile
from review_route1_pending import Trace, snapshot
from review_route1_recovery_readers import (check, sha, status, DeniedConsumers,
    copied_frame, positive_reader, refused_readers)
from tools.native_recipe.cp_sd260_activation_probe import EXAMPLE, EXAMPLE_SHA
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle, SIZE

PINS = {
    'tools/native_recipe/cp_route1.c': 'af74d5fbb8e0066f2bce4135102ecb9f30ea189c00c92d2d0c70876eb3ad6e01',
    'tools/native_recipe/cp_route1.py': 'bd8459b5cdb34edd4833b322ca5fd10023c62ec72e5357ce9e7f5f92be4d3331',
    'tests/sd260_route1_support.py': '78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16',
    'tests/sd260_route1_profile.py': '308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2',
}
SOURCES = (*PINS,
    'tools/native_recipe/cp_kernel_probe.py',
    'tools/native_recipe/cp_commit_collector_probe.py',
    'tools/native_recipe/cp_workers_recovery_probe.py',
    'tools/native_recipe/cp_gamma_worker_probe.py',
    'tools/native_recipe/cp_workers_probe.py',
    'tools/native_recipe/cp_joint_frames_probe.py',
    'docs/validation/sd260-routing/review_route1_pending.py',
    'docs/validation/sd260-routing/review_route1_recovery_readers.py',
    'docs/validation/sd260-routing/review_route1_terminal_ownership.py')


def sources():
    return {name: sha((ROOT / name).read_bytes()) for name in SOURCES}


def resources(m):
    return status(m) | dict(source_serial=m.read32(PUB + 56),
        source_phase=m.state()['source_phase'], recovery_pending=m.state()['recovery_pending'])


class TerminalTrace:
    """Read-only instruction/memory observations independent of driver.report."""
    def __init__(self, joint, lease):
        from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
        self.j, self.m, self.lease = joint, joint.machine, lease
        self.counts = Counter()
        self.boundaries, self.release_writes, self.expiry_writes = [], [], []
        self.waits, self.flags, self.submits, self.allocations = [], [], [], []
        self.pending_alloc, self.pending_submit = None, None
        self.native_return_target = None
        self.body_returned = False
        self.task = self.m.read32(self.m.kernel.base)
        self.event = self.m.read32(0x1B2FDA4 + 57 * 4)
        self.event_flags_before = self.m.read32(self.event + 12)
        self.points = {
            0x5F0498: 'time_initializer', 0x5EA744: 'wait_entry',
            0x5F5928: 'native_switch', 0x5F0950: 'native_tick',
            0x5F462C: 'native_expiry', 0x5E8F10: 'native_ready_insert',
            0x5F597C: 'native_switch_restore', 0x5F59D4: 'native_switch_return',
            0x4DCE5C: 'wait_actual_return', 0xB443D8: 'diagnostic_entry',
            0x4DD37E: 'secondary_wait_actual_return',
            0x4DCE72: 'diagnostic_actual_return', 0x4DD55A: 'body_epilogue',
            joint.images['source'].entries['ns_collector_return']: 'source_complete_return',
            joint.images['publication'].entries['np_source_end']: 'publication_source_end',
            joint.images['lifecycle'].entries['nl_source_rejected_end']: 'lifecycle_source_end',
        }
        self.hooks = [self.m.u.hook_add(UC_HOOK_CODE, self.code),
            self.m.u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=LIFE + 72, end=LIFE + 75),
            self.m.u.hook_add(UC_HOOK_MEM_WRITE, self.write, begin=PUB + 56, end=PUB + 63),
            self.m.u.hook_add(UC_HOOK_MEM_WRITE, self.expiry_write,
                begin=self.task + 36, end=self.task + 39)]

    def boundary(self, label, cpu):
        m, k = self.m, self.m.kernel
        heap = m.read32(k.base + 0x38)
        row = dict(label=label, pc=hex(cpu.reg_read(self.m.a.UC_ARM_REG_PC)),
            body_returned=self.body_returned, resources=resources(self.m),
            event_flags=hex(self.m.read32(self.event + 12)),
            task_status=bytes(cpu.mem_read(self.task + 12, 1))[0],
            task_wait_return=hex(m.read32(self.task + 36)),
            current_task=hex(m.read32(k.base)), scheduled_task=hex(m.read32(k.base + 4)),
            irq_nesting=m.read32(k.base + 0x40),
            cpsr=hex(cpu.reg_read(m.a.UC_ARM_REG_CPSR)),
            heap_pointer=hex(heap), clock=m.read32(heap + 8) if heap else None,
            heap_count=m.read32(heap + 12) if heap else None)
        self.boundaries.append(row)
        return row

    def code(self, cpu, pc, width, unused):
        m, a = self.m, self.m.a
        if self.native_return_target is not None and pc == self.native_return_target:
            check(not self.body_returned, 'Original body returned more than once')
            self.body_returned = True
            self.boundary('actual-original-body-return', cpu)
        if pc in self.points:
            label = self.points[pc]
            self.counts[label] += 1
            row = self.boundary(label, cpu)
            if label == 'wait_entry':
                self.waits.append(dict(event=cpu.reg_read(a.UC_ARM_REG_R0),
                    mask=hex(cpu.reg_read(a.UC_ARM_REG_R1)),
                    mode=cpu.reg_read(a.UC_ARM_REG_R2),
                    timeout=m.read32(cpu.reg_read(a.UC_ARM_REG_SP))))
                row['event_flags_after_external_input'] = hex(m.read32(self.event + 12))
            if label in ('wait_actual_return', 'secondary_wait_actual_return'):
                self.waits[-1]['actual_return'] = hex(cpu.reg_read(a.UC_ARM_REG_R0))
            if label == 'body_epilogue':
                self.native_return_target = m.read32(cpu.reg_read(a.UC_ARM_REG_SP) + 16) & ~1
                row['actual_return_target'] = hex(self.native_return_target)
            if not self.body_returned:
                check(row['resources']['source_lease'] == self.lease,
                      'An original timeout/diagnostic boundary lost its source before body return')
                if label != 'time_initializer':
                    check(row['resources']['collectors'] == 1,
                          'The terminal main lost its collector before body return')
        if pc == 0x5E9A4C and cpu.reg_read(a.UC_ARM_REG_R0) == 0x3A:
            self.flags.append(dict(input=hex(cpu.reg_read(a.UC_ARM_REG_R1)),
                before=hex(m.read32(self.event + 12)),
                caller=hex(cpu.reg_read(a.UC_ARM_REG_LR)),
                external=cpu.reg_read(a.UC_ARM_REG_LR) == m.kernel.return_pc | 1))
        if pc == 0x56541C and cpu.reg_read(a.UC_ARM_REG_R0) == 0x8F013A:
            check(self.pending_alloc is None, 'Overlapping diagnostic allocations')
            self.pending_alloc = dict(identity='0x8f013a',
                output=cpu.reg_read(a.UC_ARM_REG_R1), bytes=cpu.reg_read(a.UC_ARM_REG_R2),
                return_pc=cpu.reg_read(a.UC_ARM_REG_LR) & ~1)
        if self.pending_alloc is not None and pc == self.pending_alloc['return_pc']:
            row = self.pending_alloc
            self.pending_alloc = None
            check(cpu.reg_read(a.UC_ARM_REG_R0) == 0, 'Native diagnostic allocation failed')
            row.update(pointer=m.read32(row.pop('output')), result=0)
            self.allocations.append(row)
        if pc == 0x564D50 and cpu.reg_read(a.UC_ARM_REG_R0) == 0x8F013A:
            check(self.pending_submit is None, 'Overlapping diagnostic ring submissions')
            pointer = cpu.reg_read(a.UC_ARM_REG_R1)
            matches = [row for row in self.allocations if row['pointer'] == pointer]
            check(len(matches) == 1, 'Native diagnostic ring submission is not its own allocation')
            self.pending_submit = dict(pointer=pointer, bytes=matches[0]['bytes'],
                return_pc=cpu.reg_read(a.UC_ARM_REG_LR) & ~1)
        if pc == 0x564DE0 and self.pending_submit is not None:
            self.pending_submit['descriptor'] = cpu.reg_read(a.UC_ARM_REG_R0)
        if self.pending_submit is not None and pc == self.pending_submit['return_pc']:
            row = self.pending_submit
            self.pending_submit = None
            check(cpu.reg_read(a.UC_ARM_REG_R0) == 0, 'Original diagnostic ring did not accept its buffer')
            check(row.get('descriptor'), 'Original ring descriptor lookup was not observed')
            row.update(result=0, payload=bytes(cpu.mem_read(row['pointer'], row['bytes'])))
            self.submits.append(row)

    def write(self, cpu, access, address, size, value, unused):
        for target, label in ((LIFE + 72, 'source_lease'), (PUB + 56, 'publication_source'),
                (PUB + 60, 'collector')):
            if address <= target and target + 4 <= address + size:
                word = (value >> (8 * (target - address))) & 0xFFFFFFFF
                if word == 0:
                    check(self.body_returned, label + ' was released before actual original body return')
                    self.release_writes.append(dict(field=label,
                        pc=hex(cpu.reg_read(self.m.a.UC_ARM_REG_PC)), value=0,
                        actual_body_return_already_observed=True))

    def expiry_write(self, cpu, access, address, size, value, unused):
        if address == self.task + 36 and size == 4 and value & 0xFFFFFFFF == 0xFFFFFFCE:
            pc = cpu.reg_read(self.m.a.UC_ARM_REG_PC)
            check(pc == 0x5F46A8, 'The timeout result was not written by original expiry code')
            self.expiry_writes.append(dict(pc=hex(pc), field=hex(address), value='0xffffffce'))

    def ring_report(self):
        m = self.m
        check(len(self.allocations) == len(self.submits) == 2,
              'Expected exactly two real diagnostic-ring buffers')
        check(self.pending_alloc is self.pending_submit is None, 'Diagnostic native operation did not return')
        descriptors = {row['descriptor'] for row in self.submits}
        check(len(descriptors) == 1, 'Diagnostic submissions used different native queue descriptors')
        descriptor = next(iter(descriptors))
        node, seen, members = m.read32(descriptor + 8), set(), []
        while node:
            check(node not in seen and len(seen) < 128, 'Native diagnostic ring is corrupt or unexpectedly large')
            seen.add(node)
            members.append(node)
            node = m.read32(node)
        rows = []
        for row in self.submits:
            pointer, payload = row['pointer'], row['payload']
            check(pointer - 0x18 in seen, 'Accepted diagnostic buffer is absent from its actual native ring')
            check(bytes(m.u.mem_read(pointer, len(payload))) == payload, 'Queued diagnostic payload changed')
            check(m.allocations[pointer]['state'] == 'allocated',
                  'Diagnostic buffer was freed or changed by a modeled external consumer')
            rows.append(dict(pointer=hex(pointer), bytes=len(payload), sha256=sha(payload),
                state='queued', host_tracker_state='allocated',
                original_native_submit='0x564d50', native_submit_result=0,
                native_ring_descriptor=hex(descriptor), actual_linked_node=hex(pointer - 0x18),
                verified_in_native_ring=True, consumer_executed=False, freed=False))
        return dict(buffers=rows, linked_nodes=[hex(value) for value in members],
            queued=2, consumer_executed=False, all_freed=False)

    def report(self):
        check(self.waits == [dict(event=0x3A, mask='0x1000200', mode=2,
            timeout=4, actual_return='0xffffffce'), dict(event=0x3A, mask='0x100', mode=2,
            timeout=4, actual_return='0x0')], 'Independent Wait ABI/actual timeout observation differs')
        for label, count in dict(time_initializer=1, native_tick=5, native_expiry=1,
                native_ready_insert=1, native_switch=2, native_switch_restore=1,
                wait_entry=2, wait_actual_return=1, secondary_wait_actual_return=1,
                diagnostic_entry=1, diagnostic_actual_return=1,
                body_epilogue=1, source_complete_return=1,
                publication_source_end=1, lifecycle_source_end=1).items():
            check(self.counts[label] == count, 'Independent boundary count differs: ' + label)
        check(self.body_returned and len(self.expiry_writes) == 1,
              'No actual original body return or native expiry write')
        switches = [row for row in self.boundaries if row['label'] == 'native_switch']
        check((switches[0]['task_status'], switches[0]['scheduled_task'],
                switches[0]['heap_count'], switches[0]['clock']) == (0x2A, '0x0', 1, 1),
              'The original Wait did not really leave a blocked waiter in its native time heap')
        check((switches[1]['task_status'], switches[1]['scheduled_task'],
                switches[1]['task_wait_return'], switches[1]['heap_count']) ==
                (1, hex(self.task), '0xffffffce', 0),
              'The real expiry did not ready the original blocked task before switch resumption')
        ticks = [row for row in self.boundaries if row['label'] == 'native_tick']
        check([row['clock'] for row in ticks] == [1, 2, 3, 4, 5]
            and all(row['task_status'] == 0x2A and row['heap_count'] == 1 for row in ticks),
            'The native clock did not advance while retaining the real unavailable waiter')
        check({row['field'] for row in self.release_writes} ==
            {'source_lease', 'publication_source', 'collector'}, 'Missing actual source/collector release writes')
        external = [row for row in self.flags if row['external']]
        check(len(external) == 1 and external[0]['input'] == '0x1000100'
            and int(external[0]['before'], 16) == self.event_flags_before,
            'The terminal Wait did not preserve its existing flags before the one declared external input')
        expected_flags = self.event_flags_before | 0x1000100
        for row in self.boundaries:
            if row['label'] in ('wait_entry', 'native_switch', 'native_tick', 'native_expiry',
                    'native_ready_insert', 'native_switch_restore', 'wait_actual_return',
                    'secondary_wait_actual_return'):
                check(int(row['event_flags'], 16) == expected_flags,
                      'Native timed Wait or tick changed retained event flags')
            if row['label'] == 'native_tick':
                check(row['irq_nesting'] == 1 and not int(row['cpsr'], 16) & 0x80,
                      'Native tick did not enter the declared I-clear timer IRQ fixture')
        check(not any(int(row['input'], 16) & 0x200 for row in self.flags),
              'Route-one completion event 0x200 was supplied during terminal cleanup')
        native_flags = [row for row in self.flags if not row['external']]
        check(native_flags == [dict(input='0x800', before=hex(expected_flags),
                caller='0x4dd3c7', external=False),
            dict(input='0x1000', before=hex(expected_flags | 0x800),
                caller='0x4dd4bb', external=False)],
            'The complete original body did not retain its actual native event setters')
        check(self.m.read32(self.event + 12) == expected_flags | 0x1800,
              'The final native event flags do not preserve the original OR semantics')
        return dict(passed=True, actual_waits=self.waits, native_calls=dict(self.counts),
            boundaries=self.boundaries, actual_timeout_writes=self.expiry_writes,
            release_writes=self.release_writes, event_set_calls=self.flags,
            external_event_input=dict(before=hex(self.event_flags_before), input='0x1000100',
                after=hex(expected_flags), preserves_existing_bits=True),
            native_final_event_flags=hex(expected_flags | 0x1800),
            native_800_is_isp_or_publication_completion=False,
            switch_entry_observations='blocked yield then resume at the same original entry',
            original_switch_restore_executions=1, wall_clock_timeout_verified=False,
            camera_timer_irq_binding_verified=False,
            actual_original_body_return=True, premature_owner_release=False,
            diagnostic_ring=self.ring_report(), successful_wait_or_200_authored=False)

    def close(self):
        for hook in self.hooks:
            self.m.u.hook_del(hook)


def replay(session, raw, report):
    joint = session.start(session.expected(raw), raw, route=1)
    m, trace, terminal_trace, guard = joint.machine, Trace(joint), None, None
    ring_observer = None
    report['route_precondition'] = m.route_precondition
    try:
        m.set_inner_producer_input(0, 0)
        _, jobs = parent(joint, slot=4, parameter=21)
        first_epoch, lease = m.state()['epoch'], m.state()['source_lease']
        check(workers(joint, jobs) == [1, 1, 0, 0, 1], 'First unavailable Gamma stages differ')
        alternate(joint)
        check(collect(joint)['actual_apply_return_bits'] == 0, 'Unavailable custom generation applied')
        retry = recovery(joint, 0x1358, handle=10)
        check(workers(joint, retry) == [6, 6, 0, 0, 6], 'Native retry did not fail the actual Gamma stage')
        replacement = m.state()['epoch']
        check(replacement == first_epoch + 1, 'Original recovery did not create a distinct native epoch')
        check(recovery(joint, 0x1359, handle=10) == [], 'Unavailable native retry queued another worker')
        check(m.state()['epoch'] == 0 and m.state()['source_phase'] == 5
            and m.state()['recovery_pending'] == 1 and m.state()['source_lease'] == lease,
            'Unavailable retry did not retire while retaining the actual source lease')
        before, mark = snapshot(joint), trace.mark()
        alternate(joint)
        check(snapshot(joint) == before, 'Rejected terminal alternate changed source/writer/state')
        trace.assert_rejected_body(mark)
        report['rejected_alternate_negative_control'] = dict(passed=True,
            source_lease_retained=lease, original_body_executed=False,
            source_return_supplied=False, original_200_emitted=False)
        terminal_trace = TerminalTrace(joint, lease)
        guard = DeniedConsumers(joint)
        terminal = collect_native_timeout(joint)
        check(terminal['original_collector_returned'] and terminal['error'] is None,
              'Real terminal collector did not return after its actual timeout')
        check(not guard.bank_reads, 'Terminal main accessed unfinished current banks')
        guard.close()
        guard = None
        report['independent_terminal_observation'] = terminal_trace.report()
        terminal_trace.close()
        ring_observer = terminal_trace
        terminal_trace = None
        report['declared_native_timer_fixture'] = terminal['native_wait_timeout']
        check(m.state()['epoch'] == m.state()['source_lease'] == 0,
              'Full terminal body did not return the retired source')
        check(m.state()['recovery_pending'] == 1, 'Unavailable input lost its fresh-source retry requirement')
        check(m.read32(PUB + 52) == m.read32(COMMIT + 228) == 0, 'Terminal cleanup falsely published')
        check(all(m.read32(PUB + 4 * i) == 0 for i in (2, 3, 4, 6, 14, 15, 16)),
              'Terminal original body leaked publication/source ownership')
        report['terminal_state'] = resources(m)
        m.set_inner_producer_input(0, 1)
        _, fresh = parent(joint, slot=4, parameter=21)
        check(workers(joint, fresh) == [6, 6, 0, 6, 6], 'Fresh available source did not regenerate both native workers')
        alternate(joint)
        result = collect(joint)
        epoch = replacement + 1
        check(result['publication_words'][13] == epoch and result['actual_apply_return_bits'] == 3,
              'Fresh available source did not actually publish Gamma and Colour')
        expected = compact_expansion_oracle(joint.cp, joint.native)
        copied_frame(joint, joint.first_frame, epoch, expected)
        report['fresh_native_frame'] = dict(epoch=epoch, bytes=SIZE,
            sha256=sha(joint.pool.payload(joint.first_frame)), independent_oracle_sha256=sha(expected),
            actual_copy='0x749c94', positive_control=positive_reader(joint, joint.first_frame, epoch))
        report['after_native_success'] = resources(m)
        check(m.state()['epoch'] == m.state()['source_lease'] == m.state()['recovery_pending'] == 0,
              'Fresh native success did not clear its active recovery/source state')
        # native_only records the last admitted generation until the next
        # original nl_admit. Do not clear that latch or policy by hand.
        _, custom = parent(joint, slot=1, parameter=21)
        custom_epoch = m.state()['epoch']
        check(custom_epoch == epoch + 1 and m.state()['native_only'] == 0,
              'The next actual parent did not return to custom policy')
        check(workers(joint, custom) == [1, 1, 0, 1, 1],
              'The next actual workers did not apply a fresh custom generation')
        alternate(joint)
        custom_result = collect(joint)
        check(custom_result['publication_words'][13] == custom_epoch
            and custom_result['actual_apply_return_bits'] == 3,
            'The next custom generation did not publish its actual applies')
        custom_expected = compact_expansion_oracle(joint.cp, joint.grids[1])
        check(custom_expected != expected, 'The custom oracle is not distinguishable from the native fallback')
        custom_frame = joint.pool.factory()
        check(custom_frame and custom_frame != joint.first_frame,
              'No independent custom frame was allocated after fallback recovery')
        copied_frame(joint, custom_frame, custom_epoch, custom_expected)
        report['old_native_stale_frame'] = refused_readers(joint, joint.first_frame,
            epoch, expected, 'native-frame-stale-after-custom-recovery', quarantined=False)
        report['next_custom_frame'] = dict(epoch=custom_epoch, slot_code='5207',
            native_only=m.state()['native_only'], stages=[1, 1, 0, 1, 1], bytes=SIZE,
            sha256=sha(joint.pool.payload(custom_frame)), independent_oracle_sha256=sha(custom_expected),
            actual_copy='0x749c94', old_native_private_frame_retained=True,
            positive_control=positive_reader(joint, custom_frame, custom_epoch))
        joint.verify_retained()
        report['diagnostic_ring_after_custom_success'] = ring_observer.ring_report()
        report.update(first_epoch=first_epoch, native_retry_epoch=replacement,
            replacement_attempts=1, fresh_native_epoch=epoch, next_custom_epoch=custom_epoch,
            final_state=resources(m), passed=True,
            frame_or_success_receipt_authored=False, hardware_completion=False)
    finally:
        if guard is not None:
            guard.close()
        if terminal_trace is not None:
            report['incomplete_terminal_boundaries'] = terminal_trace.boundaries
            terminal_trace.close()
        report['full_observation'] = trace.report()
        trace.close()
        del trace, m, joint
        gc.collect()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    check(__debug__, 'Instruction replay requires assertions')
    before = sources()
    check(all(before[name] == value for name, value in PINS.items()), 'Terminal review source freeze differs')
    report = dict(schema='sd260-route1-independent-terminal-ownership/1', passed=False,
        source_sha256=before, route=1, runtime_parameter=21, camera_io=False,
        hardware_completion=False, installable=False, full_cold_boot=False,
        platform_ipc=False, native_service_consumers_executed=False,
        all_notification_resources_returned=False, all_reader_coverage=False)
    try:
        cp, raw = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes(), EXAMPLE.read_bytes()
        check(sha(raw) == EXAMPLE_SHA, 'R2 fixture differs')
        profile()
        session = Route1Session(cp)
        report.update(cp_sha256=sha(cp), bin_sha256=sha(raw), parameter_bk4_sha256=PROFILE_SHA,
            route1_bundle=session.bundle.report['route1'], components=session.bundle.report['code'])
        replay(session, raw, report)
        check(sources() == before, 'Source changed during terminal review')
        report['source_unchanged_during_execution'] = True
    except Exception as error:
        report.update(passed=False, error=dict(type=type(error).__name__, message=str(error)))
        raise
    finally:
        report['source_sha256_after'] = sources()
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(dict(passed=True, report_sha256=sha(args.output.read_bytes())), sort_keys=True))


if __name__ == '__main__':
    main()

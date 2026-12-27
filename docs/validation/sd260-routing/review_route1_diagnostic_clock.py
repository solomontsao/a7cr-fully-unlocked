"""Compare two terminal replays and observe their queued diagnostic timestamps.

Read-only observers use the same pinned native colour test as the ownership
review. They neither supply a counter value nor change any queue or receipt.
Only digest and field comparisons are exported, never the raw diagnostic data.
"""
import argparse
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import review_route1_terminal_ownership as owner


def observe(session, raw):
    snapshots = []
    base = owner.TerminalTrace

    class Observer(base):
        def __init__(self, *args, **kwargs):
            self.active_record = None
            self.stores = []
            super().__init__(*args, **kwargs)

        def code(self, cpu, pc, width, unused):
            super().code(cpu, pc, width, unused)
            a = self.m.a
            if pc == 0xB42EE6 and self.allocations:
                assert self.active_record is None
                pointer = cpu.reg_read(a.UC_ARM_REG_R4)
                assert pointer == self.allocations[-1]['pointer']
                self.active_record = dict(pointer=pointer)
            elif self.active_record is not None:
                if pc == 0x605D54:  # after the original 64-bit counter read
                    assert 'counter' not in self.active_record
                    self.active_record['counter'] = (cpu.reg_read(a.UC_ARM_REG_R3) << 32
                                                     | cpu.reg_read(a.UC_ARM_REG_R2))
                elif pc == 0xB42EEA:  # paired store at offset 16
                    value = cpu.reg_read(a.UC_ARM_REG_R1) << 32 | cpu.reg_read(a.UC_ARM_REG_R0)
                    assert self.active_record['pointer'] == cpu.reg_read(a.UC_ARM_REG_R4)
                    assert value == self.active_record['counter'] >> 1
                    self.active_record['field'] = value
                elif pc == 0xB42EEE:
                    row = self.active_record
                    assert int.from_bytes(cpu.mem_read(row['pointer'] + 16, 8), 'little') == row['field']
                    self.stores.append(row)
                    self.active_record = None

        def ring_report(self):
            response = super().ring_report()
            assert self.active_record is None and len(self.stores) == len(self.submits) == 2
            payloads = []
            for submit, store in zip(self.submits, self.stores, strict=True):
                body = submit['payload']
                assert len(body) == 62 and submit['pointer'] == store['pointer']
                assert int.from_bytes(body[16:24], 'little') == store['field']
                payloads.append(body)
            snapshots.append(payloads)
            return response

    details = {}
    owner.TerminalTrace = Observer
    try:
        owner.replay(session, raw, details)
    finally:
        owner.TerminalTrace = base
    assert details['passed'] and not details['hardware_completion']
    assert len(snapshots) == 2 and snapshots[0] == snapshots[1]
    return snapshots[0], details


def main():
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    sources = owner.sources()
    assert all(sources[k] == value for k, value in owner.PINS.items())
    cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
    raw = owner.EXAMPLE.read_bytes()
    assert owner.sha(raw) == owner.EXAMPLE_SHA
    owner.profile()
    session = owner.Route1Session(cp)
    metadata = json.loads((HERE / 'route1-metadata.json').read_bytes())
    assert owner.sha(cp) == metadata['route1_source_cp_sha256']
    assert session.bundle.report['code'] == metadata['route1_bundle']['code']
    left, first = observe(session, raw)
    right, second = observe(session, raw)
    assert owner.sources() == sources
    for key in ('fresh_native_frame', 'next_custom_frame', 'terminal_state', 'final_state'):
        assert first[key] == second[key], key
    rows = []
    for index, (one, two) in enumerate(zip(left, right, strict=True)):
        different = [i for i, (a, b) in enumerate(zip(one, two, strict=True)) if a != b]
        assert set(different) <= set(range(16, 24))
        assert one[:16] + one[24:] == two[:16] + two[24:]
        rows.append(dict(buffer=index, length=len(one), different_offsets=different,
                         first_sha256=owner.sha(one), second_sha256=owner.sha(two),
                         equal_54_bytes_sha256=owner.sha(one[:16] + one[24:])))
    result = dict(schema='sd260-route1-diagnostic-counter/1',
                  script_sha256=owner.sha(Path(__file__).read_bytes()),
                  sources_sha256=sources, cp_sha256=owner.sha(cp), bin_sha256=owner.sha(raw),
                  parameter_bk4_sha256=owner.PROFILE_SHA, component_records_matched=24,
                  complete_terminal_replays=2, extra_pytest_cases=0, buffers=rows,
                  counter_field_offset=16, counter_field_length=8,
                  counter_read_then_shift_matches_paired_store_and_queued_value=True,
                  paired_stores_verified=4, retained_unchanged_within_each_run=True,
                  source_unchanged=True, frame_payloads_and_recovery_states_equal=True,
                  counter_field_varied_in_both_buffers=all(bool(row['different_offsets']) for row in rows),
                  scope='Two additional observed runs. The original archived hashes do not identify individual bytes.',
                  original_raw_diagnostic_payloads_available=False,
                  camera_io=False, wall_clock_duration_known=False,
                  consumer_executed=False, hardware_completion=False, installable=False)
    with args.output.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write('\n')
    print(json.dumps(dict(counter_stores_verified=4, buffers=rows, camera_io=False)))


if __name__ == '__main__':
    main()

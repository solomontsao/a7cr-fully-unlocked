"""Check all six slots against the unmodified algorithms on two synthetic inputs."""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_workers_probe import probe_slot
from tools.native_recipe.cp_pack import CP_SHA256


def describe(row):
    gamma, colour = row['gamma_oracle'], row['colour_oracle']
    assert row['statuses'] == [1,1,0,1,1] and row['failure'] == 0
    assert row['domain'] == 0 and not gamma['custom_consumers_installed']
    assert gamma['exact_after_row_relocation'] and colour['exact_after_pointer_relocation']
    assert colour['both_grid_payloads_exact']
    result = dict(slot=row['slot'], input_mode=row['mode'], observed_domain=row['domain'],
        stages=row['statuses'], gamma_bytes=gamma['compared_bytes'],
        gamma_sha256=gamma['candidate_sha256'], colour_bytes=colour['compared_bytes'],
        colour_sha256=colour['candidate_sha256'], compact_bytes_per_grid=1215,
        row=gamma['custom_row'], relocated_row_offsets=gamma['relocated_row_offsets'],
        relocated_pointer_offset=colour['relocated_pointer_offset'])
    audit = row['shared_writes']
    if audit is not None:
        # Keep non-bank differences explicit. Reading the real time counter
        # produces different low bytes across runs, so omit its raw value.
        actual = {}
        for diff in audit['differences']:
            start = int(diff['start'], 16)
            candidate = bytes.fromhex(diff['candidate_hex'])
            reference = bytes.fromhex(diff['oracle_hex'])
            for i, vals in enumerate(zip(candidate, reference, strict=True)):
                actual[start+i] = vals
        selectors = (0x1ACC337,0x1AD32CD)
        metadata = (0x20086AB,0x2013553,0x201BD76)
        timer = set(range(0x1C35EE8,0x1C35EF0))
        assert all(actual.get(at) == (0,1) for at in selectors)
        assert all(actual.get(at) == (gamma['custom_row'],gamma['native_row']) for at in metadata)
        assert not (set(actual) - set(selectors) - set(metadata) - timer)
        result['outside_output_banks'] = dict(compared_bytes=audit['compared_bytes'],
            different_bytes=audit['differing_bytes'], deferred_selectors=len(selectors),
            gamma_row_bytes=len(metadata), counter_bytes=len(set(actual) & timer),
            unclassified_differences=0, reader_isolation_proven=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise ValueError('Run with assertions enabled')
    cp = args.cp.read_bytes()
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Expected the pinned 2.53 component')
    bundle = build_bundle(cp, publication=True)
    rows = []
    for mode in (0x307,0x302):
        for slot in range(6):
            rows.append(describe(probe_slot(cp, bundle, slot, mode=mode, observe_writes=slot == 0)))
            gc.collect()
    result = dict(schema='a7cr-six-slot-worker-control/1', cp_sha256=CP_SHA256,
        component_code_sha256={r['name']:r['sha256'] for r in bundle.report['code']},
        scope='Paired worker outputs before collection. Both synthetic inputs select domain 0.',
        shared_write_control_slots=[1], full_frame_storage_linked=False, camera_io=False,
        installable=False, real_colour_accuracy_measured=False, cases=rows)
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2)
        f.write('\n')


if __name__ == '__main__':
    main()

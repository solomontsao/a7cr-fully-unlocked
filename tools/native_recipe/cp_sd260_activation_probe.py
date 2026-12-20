"""Offline, opt-in 2.60 activation tests on RC3 v8 revision 2 exports.

The file still specifies parameter zero. The candidate's separate consumer
policy may apply those same targets on a verified parameter-21 route. No
file migration, capability publication, camera IO, or hardware ISP receipt.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct
from types import SimpleNamespace

from .cp_absolute_profile_probe import (
    install_profile21, profile_inputs,
)
from .cp_commit import STATE_VA as COMMIT
from .cp_joint_frames_probe import (
    DST, MASTER, MODE, OWNER, JointFrames, compact_expansion_oracle,
)
from .cp_pack import ABSOLUTE_MAGIC, PROPOSED_VA
from .cp_publication import STATE_VA as PUB
from .cp_workers_parent_probe import ParentMachine, run_parent
from .cp_workers_probe import SNAPSHOT
from .cp_workers_recovery_probe import receive_scheduler
from .schema import ABSOLUTE_ABI_SHA256
from tools.sd_lut.native_bin import NativeBIN

EXAMPLE = Path(__file__).resolve().parents[2] / 'docs/examples/sd260/A7CR6.BIN'
EXAMPLE_SHA = 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def scheduled_slot(cp, bundle, slot, *, sd_bin, ap_window, parameter=21, colour_first=False,
                   joint=None):
    """Drive actual parent, receiver tasks, collector and frame with target input.

    The existing fixture supplies memory and an external event, and isolates
    six unrelated queues. The IRQ test separately interleaves those queues.
    No worker parameter number, result, return value or status bit is supplied.
    """
    if parameter not in (0, 21) or not 0 <= slot < 6:
        raise ValueError('Expected a tested parameter context and slot')
    doc = NativeBIN.parse(sd_bin)
    if not (doc.native_contract == 2 and bundle.images['commit'].sd260_profile21):
        raise ValueError('Explicit 2.60 policy and an R2 file required')
    if joint is None:
        j = JointFrames(cp, bundle, machine_factory=ParentMachine, sd_bin=sd_bin, ap_window=ap_window)
    else:
        from .cp_pack import compile_pack
        expected_pack, _ = compile_pack(cp, doc.native_recipes,
                                        [row[0] for row in doc.legacy.tables], contract=2)
        if not (joint.cp == cp and joint.images is bundle.images and
                joint.pack == ap_window[0x2000:] == expected_pack and
                isinstance(joint.machine, ParentMachine)):
            raise ValueError('Preloaded frame context does not match the supplied R2 inputs')
        j = joint
    m = j.machine
    assert j.pack[:8] == ABSOLUTE_MAGIC and struct.unpack_from('<I', j.pack, 8)[0] == 2
    assert j.pack[32:64].hex() == ABSOLUTE_ABI_SHA256
    if parameter == 21:
        install_profile21(m)
        profile_inputs(m, SNAPSHOT, MASTER)
    m.fixture['slot'] = slot
    for offset in (0x14, 0x18):
        m.write32(0x1A694F8+offset, 12)
    report = run_parent(m, SimpleNamespace(**j.images), {}, isolate_recipe=True, domain_match=True)
    assert report['complete_parent_returned'] and not report['error']
    jobs = [job for job in m.records[-report['queue_records']:] if job[0] in (1, 2)]
    assert [job[0] for job in jobs] == [1, 2]
    if colour_first:
        jobs.reverse()
    assert not m.receive(jobs[0])
    assert not m.call(j.commit['nc_generation_ready'], 1, 0)
    assert m.read32(PUB+52) == m.selector() == m.gamma_selector() == 0
    assert not m.receive(jobs[1])
    active = doc.native_recipes[slot] is not None
    reset = not active and not any(j.grids[slot])
    expected = [1, 1, 0, 1, 1] if active else [6, 6, 0, 6, 6 if reset else 1]
    stages = list(struct.unpack('<5I', m.u.mem_read(COMMIT+92, 20)))
    assert stages == expected and m.read32(COMMIT+20) == 0
    assert m.parameters[-16:] == [parameter]*16
    assert m.read32(COMMIT+60) == (parameter + 1 if active else 0)
    assert m.read32(COMMIT+68) == int(parameter == 21)
    assert m.read32(COMMIT+28) == slot
    assert m.call(j.commit['nc_generation_ready'], 1, 0) == 1
    assert m.read32(PUB+52) == m.selector() == m.gamma_selector() == 0
    assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
    m.call(0x4D6CB4, 0x1359, count=400000)
    assert m.records[-1][0] == 12
    receive_scheduler(m, m.records[-1], 0x1A694F8)
    assert not m.state()['epoch'] and not m.state()['source_lease']
    assert m.read32(COMMIT+228) == 3 and m.selector() == m.gamma_selector() == 1
    m.kernel.call(0x749C94, j.first_frame+DST, OWNER, MODE, 0)
    epoch = j.pool.call('nf_frame_epoch', j.first_frame+DST)
    assert m.read32(PUB+52) == epoch == 1
    payload = j.pool.payload(j.first_frame)
    assert payload == compact_expansion_oracle(cp, j.native if reset else j.grids[slot])
    assert m.u.mem_read(PROPOSED_VA, len(j.pack)) == j.pack == ap_window[0x2000:]
    return dict(slot=slot+1, parameter=parameter, native_matrix_parameters=m.parameters[-16:],
                gamma_domain=m.read32(COMMIT+68), input_revision=doc.native_contract,
                authored_parameter=0 if active else None, active=active, full_reset=reset,
                jobs=[job[0] for job in jobs], published_epoch=epoch, apply_mask=3,
                stages=stages, first_error=0, frame_sha256=sha(payload), pack_sha256=sha(j.pack),
                source_bin_sha256=sha(sd_bin), isolated_queues=6, hardware_acceptance=False)


def _batch(cp, bundle, raw, window, cases):
    """Each case gets fresh emulated memory, queues and frame storage."""
    from .cp_absolute_profile_probe import compare_profile21, profile21_recovery
    import gc
    result = []
    for kind, arg in cases:
        inputs = dict(sd_bin=raw, ap_window=window)
        if kind == 'oracle':
            item = compare_profile21(cp, bundle, arg, colour_first=bool(arg % 2), **inputs)
        elif kind == 'reject':
            item = profile21_recovery(cp, bundle, arg, **inputs)
        elif kind in ('0', '21'):
            item = scheduled_slot(cp, bundle, arg, parameter=int(kind),
                                  colour_first=bool(arg % 2), **inputs)
        else:
            raise ValueError('Unknown activation probe')
        result.append((kind, arg, item))
        del item
        gc.collect()
    return result


def review(cp, raw, working, *, jobs=1):
    from concurrent.futures import ProcessPoolExecutor
    import sys
    from .cp_absolute_probe import probe_absolute
    from .cp_absolute_profile_probe import REFERENCE, SD260_REJECTIONS
    from .cp_bundle import build_bundle
    from .cp_pack import CP_SHA256
    from tools.sd_lut.runtime.build import build as build_ap
    # Reuse the AP fixtures of the CI suite. The synthetic descriptor is
    # limited to that fixture. The CP never receives a capability fragment.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tests'))
    from test_native_cp_joint_frames import replay_ap_inputs
    if not __debug__ or type(jobs) is not int or not 1 <= jobs <= 4:
        raise ValueError('Enable assertions and choose one to four workers')
    if sha(cp) != CP_SHA256 or sha(raw) != EXAMPLE_SHA:
        raise ValueError('Use the pinned 2.53 source CP and RC3 six-slot R2 file')
    doc = NativeBIN.parse(raw)
    assert doc.native_contract == 2 and doc.active_mask == 63
    assert all(recipe['parameter'] == 0 for recipe in doc.native_recipes)
    bundle = build_bundle(cp, frames=True, sd260=True, sd260_profile21=True)
    elf, _, ap = build_ap(working, sd260=True)
    assert ap['native_transaction']['accepted_bin_versions'] == [8]
    assert ap['native_transaction']['native_contracts'] == [2]
    assert not bundle.report['capability_descriptor_issued'] and not bundle.report['installable']
    window = replay_ap_inputs((cp, bundle), elf, 2, [raw])
    assert window[0x2000:0x2008] == ABSOLUTE_MAGIC and window[0x2020:0x2040].hex() == ABSOLUTE_ABI_SHA256
    cases = [(k, i) for k in ('0', '21', 'oracle') for i in range(6)]
    cases.extend(('reject', fault) for fault in SD260_REJECTIONS)
    print('Running', len(cases), 'independent consumer controls', flush=True)
    if jobs == 1:
        items = _batch(cp, bundle, raw, window, cases)
    else:
        with ProcessPoolExecutor(max_workers=jobs) as executor:
            futures = [executor.submit(_batch, cp, bundle, raw, window, cases[i::jobs])
                       for i in range(jobs)]
            items = [item for future in futures for item in future.result()]
    by_id = {(kind, arg): item for kind, arg, item in items}
    assert len(by_id) == len(items) == len(cases) and set(by_id) == set(cases)
    stages = {}
    for parameter in ('0', '21'):
        rows = [by_id[parameter, i] for i in range(6)]
        assert all(row['published_epoch'] == 1 and row['stages'] == [1, 1, 0, 1, 1]
                   and row['active'] and row['authored_parameter'] == 0 for row in rows)
        stages[parameter] = rows
    oracle = [by_id['oracle', i] for i in range(6)]
    for i, row in enumerate(oracle):
        assert row['consumer_output_matches_native_reference']
        assert row['expanded_sha256'] == stages['0'][i]['frame_sha256'] == stages['21'][i]['frame_sha256']
    negative = [by_id['reject', fault] for fault in SD260_REJECTIONS]
    assert all(row['revision'] == 2 and not row['first_eligible'] and row['published_epoch'] == 2
               and row['recovery_status'] == [6, 6, 0, 6, 6] for row in negative)
    arithmetic = probe_absolute(cp, profile21=True, sd260_bundle=bundle)
    assert arithmetic['case_count'] == 402 and arithmetic['contract'] == 2
    return dict(schema='a7cr-sd260-explicit-colour-policy/1', passed=True,
                cp_sha256=sha(cp), bin_sha256=sha(raw), pack_sha256=sha(window[0x2000:]),
                ap_worker_sha256=ap['code_sha256'], input_abi_sha256=ABSOLUTE_ABI_SHA256,
                profile21_reference_sha256=sha(REFERENCE.read_bytes()),
                input=bundle.report['sd_input'], activation=bundle.report['runtime_policy'],
                component_code_sha256={r['name']: r['sha256'] for r in bundle.report['code']},
                scheduled=stages, native_oracle=oracle, rejected=negative, arithmetic=arithmetic,
                boundaries=dict(offline=True, synthetic_ap_capability=True,
                                supplied_bank_and_source_inputs=True,
                                isolated_unrelated_parent_queues=6, authored_scheduling_events=True,
                                rendered_colour_verified=False, camera_mode_mapping_known=False,
                                hardware_latch_verified=False, camera_io=False, dat_built=False,
                                installable=False))


def main():
    import argparse
    import json
    import tempfile
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--bin', type=Path, default=EXAMPLE)
    parser.add_argument('--jobs', type=int, default=1, choices=(1, 2, 3, 4))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink() or args.output.suffix != '.json':
        parser.error('Choose a new JSON output path')
    with tempfile.TemporaryDirectory() as tmp:
        result = review(args.cp.read_bytes(), args.bin.read_bytes(), Path(tmp), jobs=args.jobs)
    with args.output.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(result, handle, sort_keys=True, indent=2)
        handle.write('\n')
    print('Review SHA-256', sha(args.output.read_bytes()), flush=True)


if __name__ == '__main__':
    main()

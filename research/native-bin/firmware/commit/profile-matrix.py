"""Offline source-profile controls. Never interprets a model input as a camera mode."""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_frames_probe import (
    DST, MASTER, MODE, OWNER, JointFrames, compact_expansion_oracle,
)
from tools.native_recipe.cp_joint_workers_probe import COMMIT_STATE, SNAPSHOT
from tools.native_recipe.cp_pack import CP_SHA256
from tools.native_recipe.cp_publication import STATE_VA as PUB
from tools.native_recipe.cp_workers_parent_probe import ParentMachine, run_parent
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler


def profile_case(cp, bundle, slot, field_3c, field_a8, field_b4):
    j = JointFrames(cp, bundle, machine_factory=ParentMachine)
    m, images = j.machine, SimpleNamespace(**j.images)
    m.fixture['slot'] = slot
    for offset in (0x14, 0x18):
        m.write32(0x1A694F8 + offset, 12)
    # Supply three source values before parent entry. The original code
    # computes the native parameter selector and Gamma domain independently.
    # No worker output, admission status, or decoder result is supplied.
    for origin in (SNAPSHOT, MASTER):
        for offset, value in ((0x3C, field_3c), (0xA8, field_a8), (0xB4, field_b4)):
            m.write32(origin + 0xE18 + offset, value)
    report = run_parent(m, images, {}, isolate_recipe=True, domain_match=True)
    assert report['complete_parent_returned'] and not report['error'], report['error']
    jobs = [r for r in m.records[-report['queue_records']:] if r[0] in (1,2)]
    assert [r[0] for r in jobs] == [1,2]
    def deliver(pair):
        for job in pair:
            assert not m.receive(job)
        assert len(set(m.parameters[-16:])) == 1
        return dict(epoch=m.state()['epoch'], parameter=m.parameters[-1],
                    domain=m.read32(COMMIT_STATE+68), failure=m.read32(COMMIT_STATE+20),
                    stages=list(struct.unpack('<5I', m.u.mem_read(COMMIT_STATE+92, 20))))
    initial = deliver(jobs)
    assert m.read32(PUB+52) == 0 and m.selector() == m.gamma_selector() == 0
    assert initial['epoch'] == 1
    retry = None
    if initial['failure']:
        m.call(0x4D6CB4, 0x1358, count=400000)
        assert m.records[-1][0] == 10
        receive_scheduler(m, m.records[-1], 0x1A69478)
        assert [r[0] for r in m.records[-2:]] == [1, 2]
        assert m.state()['native_only'] == 1 and not m.read32(PUB+52)
        retry = deliver(m.records[-2:])
        assert retry['epoch'] == 2 and retry['stages'] == [6,6,0,6,6] and not retry['failure']
        assert m.selector() == m.gamma_selector() == 0
    assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
    m.call(0x4D6CB4, 0x1359, count=400000)
    assert m.records[-1][0] == 12
    receive_scheduler(m, m.records[-1], 0x1A694F8)
    assert m.read32(COMMIT_STATE+228) == 3 and m.selector() == m.gamma_selector() == 1
    assert not m.state()['epoch'] and not m.state()['source_lease']
    m.kernel.call(0x749C94, j.first_frame+DST, OWNER, MODE, 0)
    epoch = m.read32(PUB+52)
    assert epoch == j.pool.call('nf_frame_epoch', j.first_frame+DST) == (2 if retry else 1)
    payload = j.pool.payload(j.first_frame)
    native = compact_expansion_oracle(cp, j.native)
    custom = compact_expansion_oracle(cp, j.grids[slot])
    assert native != custom
    assert payload == (native if retry or slot == 4 else custom)
    assert (initial['domain'],initial['parameter']) == ((1,21) if not field_3c else (0,0))
    if slot in (0,1,2,5):
        if field_3c == 0:
            assert initial['domain'] == 1 and initial['parameter'] == 21
            assert initial['failure'] == 14 and initial['stages'] == [0,0,0,1,0]
            assert retry and retry['parameter'] == 21 and retry['domain'] == 1
        elif field_3c == 1:
            assert initial['domain'] == initial['parameter'] == 0
            assert not retry and initial['stages'] == [1,1,0,1,1]
    else:
        assert not retry and not initial['failure']
        assert initial['stages'] == [6,6,0,6,1 if slot == 3 else 6]
    return dict(slot=slot+1, field_3c=field_3c, field_a8=field_a8, field_b4=field_b4,
                candidate=initial, native_rebuild=retry, published_epoch=epoch,
                frame_payload='native' if payload == native else 'authored',
                frame_bytes=len(payload), frame_sha256=hashlib.sha256(payload).hexdigest())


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
    bundle = build_bundle(cp, frames=True)
    rows = []
    for slot in range(6):
        for field_3c in (1,0):
            case = profile_case(cp, bundle, slot, field_3c, 2, 0)
            print(case['slot'], field_3c, case['candidate'], case['frame_payload'], flush=True)
            rows.append(case)
            gc.collect()
    result = dict(schema='a7cr-native-source-profiles/1', cp_sha256=CP_SHA256,
        component_code_sha256={r['name']:r['sha256'] for r in bundle.report['code']},
        scope='Authored parent inputs at +0xE18. Slots 1/2/3/6 carry records, 4 residual only, 5 reset.',
        unrelated_transports_rejected=6, initial_scheduling_boundary='4D71B2',
        event_input='0x1000100', camera_mode_mapping_verified=False, hardware_acceptance=False,
        camera_io=False, installable=False, cases=rows)
    with args.output.open('x', encoding='utf-8') as h:
        json.dump(result, h, indent=2)
        h.write('\n')


if __name__ == '__main__':
    main()

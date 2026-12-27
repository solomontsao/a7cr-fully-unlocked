"""One R2 worker per input, one reader, native messages and a held frame.

Ordinary camera application instructions in isolated desktop interpreters.
The kernel timing, routing choice and peripherals are controlled inputs.
"""
import gc
import json
import os

import pytest

from sd260_continuity_joint import (components, schedule, video_cycle, check_outputs,
                                    recover_native, sha, transport, busy, stages, PUB)
from sd260_continuity_start import baseline, inputs, make_case
from tools.native_recipe.continuity_boot import BRIDGE, validate_ipc_calls, validate_wire
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle
from tools.native_recipe.cp_publication_ack_probe import ACK

ACKS = ('delivered', 'lost', 'late')
CONDITIONS = ('absent', 'reset', 'loss', 'every-loss', 'stable', 'stable')


@pytest.fixture(scope='module')
def build_once(tmp_path_factory):
    if not os.getenv('A7CR_NATIVE_CP_SOURCE'):
        pytest.skip('A pinned CP fixture is required')
    return components(tmp_path_factory.mktemp('continuity-flow'))


@pytest.fixture(scope='module')
def session(build_once):
    return build_once[0]


def start(build_once, baseline, inputs, route, slot, parameter, ack, cancel=False):
    s, bundle = build_once
    m, ap = make_case(s, baseline, inputs, bundle, 'activate', sdk=True)
    j, report = schedule(s, m, route=route, slot=slot, parameter=parameter,
                         final_ack=ack, cancel=cancel)
    cp = j.machine
    packet = m.publish_result()[1]
    assert len(packet) == 2688 and sha(packet) == ap['offer_sha256']
    assert cp.u.mem_read(transport.OUT, len(packet)) == packet
    assert cp.u.mem_read(transport.CHOSEN, len(packet)-12) == packet[8:-4]
    assert report['ack'] == BRIDGE['ack'] and report['cp_isp_controller'] == BRIDGE['ispcode']
    assert report['ap_output'] == ap['cp_sha256'] and report['source'] == ap['input_sha256']
    assert report['readback_sha256'] == sha(packet[8:-4])
    assert report['first_epoch'] == 1 and not cp.read32(PUB+52)
    assert report['guard_steps'] == 6 and not any(busy(cp))
    assert report['task99_received'] == (route == 1)
    assert report['native_parent_notices'] == 4 + (route == 1)
    # link_loader also attempts a late load, claim and begin. Every one
    # is rejected by the same receiver after it spent its single entry.
    assert report['calls'][-4:] == ['ci_loaded','ci_claim','ci_tick','ci_begin']
    validate_ipc_calls(report['calls'][:-4])
    validate_wire(report['transport'], ack)
    report.update(ap_record=ap, full_packet_exact=True, start_manifest_exact=True)
    return j, report


def finish(s, j, log, condition, epoch, parked):
    result = video_cycle(j, s, log, condition=condition, epoch=epoch, parked=parked)
    m = j.machine
    assert result['frame_sha256'] == sha(j.frames[-1][2])
    assert not m.read32(ACK+52) and not any(busy(m))
    assert m.state()['epoch'] == m.state()['source_lease'] == 0
    assert m.state()['source_committed'] == 1
    assert result['session_control'] == sha(m.u.mem_read(transport.STATE, transport.STATE_SIZE))
    assert m.u.mem_read(transport.STATE+transport.STATE_SIZE, 5) == b'guard'
    assert len(m.contexts) == len(m.control) == result['ready_receivers']
    assert len(m.sent) == len(m.taken) == len(m.task_runs)
    assert (result['external_pending'], result['external_bytes']) == (
        len(m.notices), sum(len(n[4]) for n in m.notices))
    assert bool(result['hardware_latch']) is False
    result.update(receiver_after=True, actual_consumption=False, release_ready=False,
                  kernel_input='host schedule', native_only=bool(m.state()['native_only']))
    return result


@pytest.mark.parametrize('route', (1, 3))
@pytest.mark.parametrize('slot', (4, 0, 1, 2, 3, 5))
def test_work_and_delivery(build_once, baseline, inputs, slot, route, record_property):
    parameter = 21 if slot in (0, 2, 4) else 0
    ack = ACKS[slot % 3]
    j, report = start(build_once, baseline, inputs, route, slot, parameter, ack)
    try:
        assert report['initial_stages'] == [1,1,0,1,1]
        ref = check_outputs(j, report, inputs[0])
        received = finish(build_once[0], j, report, CONDITIONS[slot], 1, slot % 2 == 0)
        assert received['application_sends'] == 16 + (route == 1)
        assert received['frame_sha256'] == ref['expanded_sha256']
        assert received['native_only'] is False
        assert ref['matrix_and_cc1_in_full_colour_bank']
        assert [ref[k+'_bytes'] for k in ('gamma','colour','expanded','sealed')] == [2708,6652,1620,1620]
        record_property('continuity_job', json.dumps(received, sort_keys=True))
    finally:
        del j
        gc.collect()


@pytest.mark.parametrize('route', (1, 3))
def test_revoke_and_replace(build_once, baseline, inputs, route, record_property):
    j, report = start(build_once, baseline, inputs, route, 4, 21, 'lost', cancel=True)
    try:
        recover_native(j, report)
        assert stages(j.machine) == [6,6,0,6,6]
        received = finish(build_once[0], j, report, 'stable', 2, True)
        assert received['native_retry_epoch'] == 2 and received['stale_callbacks'] == 2
        assert received['native_only'] is True
        assert j.frames[-1][2] == compact_expansion_oracle(j.cp, j.native)
        assert j.frames[-1][2] != compact_expansion_oracle(j.cp, j.grids[4])
        record_property('continuity_job', json.dumps(received, sort_keys=True))
    finally:
        del j
        gc.collect()

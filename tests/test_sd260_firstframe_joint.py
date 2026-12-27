"""Controlled application scheduling. No device or actual storage I/O."""
import gc
import json
import os

import pytest

from sd260_firstframe_flow import workspace, launch
from sd260_firstframe_joint import schedule
from sd260_firstframe_post import CLOSED, UNCERTAIN, SOFTWARE
from sd260_session import sha
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle

pytestmark = pytest.mark.skipif(
    not all(os.getenv(s) for s in ('A7CR_TEST_PROGRAMS', 'A7CR_NATIVE_CP_SOURCE',
                                   'A7CR_NATIVE_AP_SOURCE', 'A7CR_CONTROL_270_AP',
                                   'A7CR_NATIVE_N15_SOURCE','A7CR_NATIVE_N8_SOURCE',
                                   'A7CR_ROUTE1_PARAMETER_ARCHIVE')),
    reason='Requires the private offline application inputs')
CONDITIONS = ('absent', 'reset', 'loss', 'every-loss', 'stable',
              'missed-completion', 'stale-drain', 'late-loss')


@pytest.fixture(scope='module')
def prepared(tmp_path_factory):
    return workspace(tmp_path_factory.mktemp('firstframe'), progress=True)


def paired(prepared, route, slot, parameter, record_property, *,
           case='activate', condition='absent', cancel=False):
    volume = 'A' if (slot+parameter) % 2 == 0 else 'B'
    sender, packet, meta = launch(prepared, case, volume=volume)
    assert meta['sdk'][0] == meta['sdk'][-1] == 1
    assert meta['host_callback'] and meta['media_is_fixture'] and not meta['device_storage']
    assert meta['changed_files'] == int(case != 'retain')
    assert sha(packet) == meta['offer_sha256'] and len(packet) == 2688
    j, d = schedule(prepared, sender, route=route, slot=slot, parameter=parameter,
                    condition=condition, cancel=cancel)
    try:
        r = d['exchange']
        assert r['loaded_before_any_handshake'] and r['osal_kernel_simulated']
        assert not r['hardware_completion'] and not r['platform_ipc']
        assert r['mailbox_transfers'] == [2688, 12]
        assert r['offer_sha256'] == sha(packet)
        assert r['loaded_sha256'] == meta['cp_frozen'] == d['ap_output']
        assert r['confirmed_selector'] == 249+slot and r['start_steps'] == 6
        assert d['marker'] == [0, 249+slot, 249+slot]
        assert d['source'] == meta['raw_sha256']
        assert not d['continuous_reset'] and d['scheduler'] == 'controlled'
        assert not d['installable'] and not d['camera_io'] and not d['physical_completion']
        assert not any(d['busy']) and not d['hardware_latch']
        assert d['post_returned'] and d['consumer_count'] == 10 and not d['source_lease']
        assert d['policy'] == (2 if case == 'neutralize' else 4)
        assert j.machine.state()['source_committed'] == 1
        assert not j.machine.state()['epoch'] and not j.machine.state()['source_lease']
        assert d['frame_sha256'] == sha(j.frames[-1][2])
        if cancel:
            assert d['native_retry_epoch'] == d['epoch'] == 2 and d['stale_callbacks'] == 2
            assert r['software_return'] is False and 'note_sha256' not in r
            assert r['ap_steps'][-1][-1] == UNCERTAIN and r['cp_steps'][-1][-1] == CLOSED
            assert j.machine.state()['native_only'] == 1
        else:
            assert r['software_return'] is True and r['published'] == r['consumed'] == 1
            assert r['note_bytes'] == 40 and r['ready_bytes'] == 40
            assert r['ap_steps'][-1][-1] == r['cp_steps'][-1][-1] == SOFTWARE
            assert d['application_sends'] == 16 + (route == 1)
            assert len(d['firstframe_colour']['path']) == 10
            assert d['isp_model'] == condition
            if d['policy'] == 4:
                assert d['frame_sha256'] == d['oracle']['expanded_sha256']
                assert d['initial_stages'] == [1, 1, 0, 1, 1]
            else:
                assert d['initial_stages'] == [6, 6, 0, 6, 6]
        if case == 'neutralize' or cancel:
            assert j.frames[-1][2] == compact_expansion_oracle(j.cp, j.native)
        j.verify_retained()
        d.update(launch_result=meta, cancelled=cancel)
        record_property('firstframe_controlled', json.dumps(d, sort_keys=True))
    finally:
        del j, sender
        gc.collect()


@pytest.mark.parametrize('route', (1,3))
@pytest.mark.parametrize('slot', (0,4,1,2,3,5))
@pytest.mark.parametrize('parameter', (21,0))
def test_active(prepared, route, slot, parameter, record_property):
    case = CONDITIONS[(slot + (route-1) + (4 if parameter == 0 else 0)) % 8]
    paired(prepared, route, slot, parameter, record_property, condition=case)


@pytest.mark.parametrize('route', (1,3))
@pytest.mark.parametrize('slot', range(6))
def test_six_native_reset(prepared, route, slot, record_property):
    paired(prepared, route, slot, 21 if slot%2 == 0 else 0, record_property, case='neutralize')


@pytest.mark.parametrize('route', (1,3))
@pytest.mark.parametrize('slot', (0,4,5))
def test_revoke_whole_generation(prepared, route, slot, record_property):
    paired(prepared, route, slot, 21, record_property, cancel=True)


@pytest.mark.parametrize('route', (1,3))
@pytest.mark.parametrize('parameter', (0,21))
def test_unchanged_new_session(prepared, route, parameter, record_property):
    paired(prepared, route, 4, parameter, record_property, case='retain')


@pytest.mark.parametrize('case', ('no-drive','empty'))
@pytest.mark.parametrize('volume', ('A','B'))
def test_no_offer(prepared, case, volume, record_property):
    m, packet, d = launch(prepared, case, volume=volume)
    try:
        assert not packet and not d['offer_sha256'] and not d['raw_sha256']
        assert not d['changed_files'] and d['cp_start'] == d['cp_frozen']
        assert d['sdk'] == ([0,0,0] if case == 'no-drive' else [3,0,0])
        assert d['sdk_status'] == (-204 if case == 'no-drive' else -206)
        assert m.virtual_ns == (0 if case == 'no-drive' else 2_000_000_000)
        assert d['media_is_fixture'] and not d['device_storage'] and d['host_callback']
        record_property('firstframe_declined', json.dumps(d, sort_keys=True))
    finally:
        del m
        gc.collect()

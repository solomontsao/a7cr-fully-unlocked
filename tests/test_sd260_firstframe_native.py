"""A7CR colour selector compatibility tests, using local application objects."""
import json
import os
from struct import pack

import pytest

from sd260_firstframe_native import ColourMode, cp_input, standalone
from sd260_firstframe_osal import ColourApp, Osal, SELECTION, inputs, sha

REQUIRED = ('A7CR_TEST_PROGRAMS', 'A7CR_NATIVE_CP_SOURCE', 'A7CR_NATIVE_AP_SOURCE',
            'A7CR_CONTROL_270_AP', 'A7CR_CONTROL_270_CP')
pytestmark = pytest.mark.skipif(any(not os.getenv(k) for k in REQUIRED),
                                reason='Requires three local application pairs')


@pytest.mark.parametrize('version', ['211', '253', '270'])
def test_native_selectors(version, record_property):
    lib, apps = inputs()
    body = cp_input(version)
    u = standalone(body)
    cp = ColourMode(u)
    ap = ColourApp(lib)
    app = apps[version].read_bytes()
    ap.load_app(app)
    custom = []
    for mode in range(17):
        for index, normal in enumerate(SELECTION):
            serial = 1000 + len(ap.sent)
            packet = ap.colour(index, mode, serial)
            expected = 255 if mode == 16 else normal
            if 10 <= mode <= 15 and index == 0:
                if version != '211':
                    expected = 249 + mode - 10
                custom.append(expected)
            assert packet == pack('<III', 0x402F0005, serial, expected)
            assert cp.dispatch(packet) == expected
            ap.received_prefix(packet)
    assert len(ap.sent) == len(cp.history) == 204
    assert all(v == 204 for v in ap.counts.values())
    assert all(e[3] == 1 for e in ap.events if e[0] == 'valloc_msg_wait')
    assert all(e[3] == 0xFFFFFFFF for e in ap.events if e[0] == 'rcv_msg_tmo')
    assert custom == ([0]*6 if version == '211' else list(range(249, 255)))
    cp.close()
    ap.close()
    record_property('native_colours', json.dumps(dict(
        version=version, app=sha(app), cp=sha(body), library=sha(lib), count=len(ap.sent),
        controls=list(SELECTION), custom=custom, stream=sha(b''.join(ap.sent)), bytes_each=12,
        cp_dispatches=len(cp.history), kernel_model=True, host_forward=True, echo_only=True,
        platform_ipc=False, isp_ack=False, camera_io=False), sort_keys=True))


@pytest.mark.parametrize('size', [12, 40, 256, 2688, 4096])
def test_only_modeled_capacity(size):
    lib, _ = inputs()
    api = Osal(lib)
    api.echo(bytes((i + 23) % 251 for i in range(size)))
    assert [e[0] for e in api.events] == ['valloc_msg_wait', 'snd_msg', 'rcv_msg_tmo', 'free_msg']
    assert {e[2] for e in api.events} == {size}
    assert all(e[3] == 0 for e in api.events)
    assert not api.owned

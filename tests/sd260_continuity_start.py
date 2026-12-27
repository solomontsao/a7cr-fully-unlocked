"""Run the bounded R2 AP worker before a separate CP reset experiment.

Only volatile filesystem objects are used. A CP application image is returned
to the interpreter as bytes and is never exported. An AP rejection means NO
offer. A separate reset experiment on the surviving file is a counterfactual
about the existing on-disk contents, not permission to launch that file.
"""
from copy import deepcopy
from pathlib import Path
import os

from sd260_boot_support import baseline
from sd260_handoff import DECLINED, SUCCESS
from sd260_route1_support import Route1Session
from sd260_session import sha, window
from sd260_size_support import Compact, build
from test_sd260_integrated import inputs
from test_sd_native_transaction import CP, durable


def make_case(s, files, pair, built, case, *, sdk=False):
    active, neutral = pair
    start, target, present = {
        'activate': (neutral, active, True),
        'neutralize': (active, neutral, True),
        'empty-card': (neutral, None, True),
        'retained': (active, None, True),
        'absent': (active, None, False),
    }[case]
    fs = deepcopy(files)
    fs[CP].data = s.expected(start)
    expected = durable(fs)
    expected[CP] = s.expected(target or start)
    if sdk:
        from test_sd260_continuity_sdk import BlockingWorker
        application = BlockingWorker(built, fs, target, expected, sd_present=present)
    else:
        application = Compact(built, fs, target, expected, sd_present=present)
    rc = 0 if target else -130
    application.boot(rc)
    status, packet = application.publish_result()
    application.no_log()
    writes = [e for e in application.events if e['op'] == 'after_pwrite']
    assert application.usr_ro and not application.fds and not application.sd_handles
    assert durable(application.files) == expected and all(e['path'] == CP for e in writes)
    if sdk:
        assert application.code['code_bytes'] == 31912
        assert application.code['sha256'] == 'eeeaf96b29fe5da916a952abf1b4b266d8070da774ecb1a74953f720479cfd78'
        assert application.stamp & 3 == 0
    else:
        assert application.code['code_bytes'] == 32344
        assert application.code['sha256'] == 'b200b3677ce524e787912432439ce8ab62088848fee6be51aac20b9640321d34'

    attempts = sum(e['op'] == 'sd_open' for e in application.events)
    if target:
        assert status == SUCCESS and packet is not None and len(packet) == 2688 and writes
        assert application.frozen.files == expected
    else:
        assert status == DECLINED and packet is None and not writes, (status, packet)
        assert attempts == 806 and application.virtual_ns == 30_000_000_000
    data = bytes(application.files[CP].data)
    s.verify(data, target or start)
    return application, dict(
        case=case, sd_present=present, input_sha256=sha(target) if target else None,
        initial_sha256=sha(fs[CP].data), cp_sha256=sha(data),
        cp_window_sha256=sha(window(data)), ap_sha256=application.code['sha256'],
        ap_status=rc, offer_sha256=sha(packet) if packet else None,
        scans=application.sd_scans, open_attempts=attempts,
        virtual_wait_ms=application.virtual_ns // 1_000_000,
        writes=len(writes), returned=True, volume_ro=True, sdk_provider='emulated',
        synthetic_capability=True, camera_io=False, platform_ipc=False,
        installed=False, hardware_acceptance='pending')


def fixture(folder: Path, case: str):
    """For offline harnesses with the pinned ordinary application fixtures."""
    assert __debug__
    cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
    s = Route1Session(cp)
    pair = inputs.__wrapped__()
    fs = baseline.__wrapped__(s, pair, lambda *_: None)
    app, report = make_case(s, fs, pair, build(folder), case)
    return bytes(app.files[CP].data), report

"""Additional independent checks of local admission and SDK ownership.

Run in the repository test environment with Zig 0.13.0 and Unicorn. No camera,
user image, network or SD card is needed. Scheduler winners may vary by run.
The cases are separate from the primary JUnit collection.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Barrier, Event

if not __debug__:
    raise RuntimeError('These tests require enabled assertions')

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT)]

from test_sd260_continuity_ipc_faults import (
    Endpoint, KEY, OTHER, ORIGIN, PARTS, advance, TX, ACK_LEASE, RESET, DRAINING,
    EXPIRED, SEND_FAILED, PROTOCOL, FOREIGN, CLOSED, FREE, SPENT,
)
from tools.sd_lut.runtime.continuity_sdk_provider import (
    InterruptibleCall, IO_OPEN, IO_READ, IO_CLOSE,
)


def admission():
    pairs = set()
    assert PARTS == 12
    causes = ('reset', 'expiry', 'duplicate', 'refused')
    for i in range(PARTS):
        for cause in causes:
            c = Endpoint(KEY)
            try:
                manifest, frames = advance(c, i)
                frame, ack = frames[i]
                now = ORIGIN + i
                assert c.receive(frame, now) == TX and c.ack == ack
                if cause == 'refused':
                    assert c.sent(i, now, accepted=0) == CLOSED
                    reason = SEND_FAILED
                else:
                    if cause == 'reset':
                        assert c.stop(now) == DRAINING
                        reason = RESET
                    elif cause == 'expiry':
                        assert c.tick(ORIGIN + 60) == DRAINING
                        reason = EXPIRED
                    else:
                        assert c.receive(frame, now) == DRAINING
                        reason = PROTOCOL
                    assert c.state() == (DRAINING, ACK_LEASE, reason, i)
                    for wrong in ((i+1) % PARTS, (i-1) % PARTS):
                        assert c.sent(wrong, now) == FOREIGN
                    assert c.claim(manifest, now) == SPENT and c.ack == ack
                    assert c.sent(i, ORIGIN+100, key=OTHER) == FOREIGN and c.ack == ack
                    assert c.sent(i, ORIGIN+100) == CLOSED
                assert c.state() == (CLOSED, FREE, reason, i)
                assert c.sent(i, ORIGIN+101) == SPENT
                assert all(n not in c.calls for n in ('ct_take', 'ho_choose', 'ho_enter'))
                pairs.add((i, cause))
            finally:
                c.close()
    assert len(pairs) == 48
    return dict(cases=len(pairs), ordinals=list(range(PARTS)), causes=causes,
                premature_releases=0, unexpected_entries=0, synthetic_manifest=True)


def one_race(pool, i, kind):
    stopped = Event()
    key, stamp = (11, 2, i), (i << 2) | kind
    op = InterruptibleCall(key, stamp, stopped.is_set)
    barrier = Barrier(2, timeout=5)
    worker = pool.submit(op.wait)

    def cancel():
        barrier.wait()
        return op.interrupt(key, stamp)

    def ready():
        barrier.wait()
        return op.complete()

    try:
        assert op.armed.wait(5)
        assert not op.interrupt(key, stamp)
        stopped.set()
        assert not op.interrupt((11, 2, i+1), stamp)
        assert not op.interrupt(key, stamp+4)
        if i % 2:
            rejection = pool.submit(cancel)
            accepted = pool.submit(ready)
        else:
            accepted = pool.submit(ready)
            rejection = pool.submit(cancel)
        cancelled, completed = rejection.result(timeout=8), accepted.result(timeout=8)
        assert cancelled != completed and worker.result(timeout=8) == cancelled
        assert op.writer is None and op.done.is_set()
        assert not op.interrupt(key, stamp) and not op.complete()
        if kind == IO_CLOSE:
            assert completed
        return 'cancel' if cancelled else 'complete'
    finally:
        if not worker.done():
            barrier.abort()
            op.complete()


def sdk():
    seen = Counter()
    with ThreadPoolExecutor(3) as pool:
        for i in range(1, 129):
            for name, kind in (('open', IO_OPEN), ('read', IO_READ), ('close', IO_CLOSE)):
                seen[name + '_' + one_race(pool, i, kind)] += 1
    assert seen['close_complete'] == 128 and sum(seen.values()) == 384
    return dict(cases=sum(seen.values()), host_pipe=True, winners=seen,
                invalid_wakes=0, double_wakes=0, blocked_after_return=0)


if __name__ == '__main__':
    inputs = (
        'tools/native_recipe/continuity_ipc.c',
        'tools/native_recipe/continuity_ipc.h',
        'tools/native_recipe/colour_transport.c',
        'tools/native_recipe/colour_handoff.c',
        'tests/sd260_continuity_ipc.py',
        'tests/test_sd260_continuity_ipc_faults.py',
        'tools/sd_lut/runtime/continuity_sdk_provider.py',
        'docs/validation/sd260-continuity/isp-cross-check.py',
    )
    hashes = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in inputs}
    result = dict(admission=admission(), sdk=sdk(), source_sha256=hashes,
                  hardware=False, camera_io=False, device_enabled=False,
                  physical_isp_ack=False, physical_platform_ipc=False,
                  physical_sdk_interrupt=False, primary_junit=False)
    assert all(sha256((ROOT / name).read_bytes()).hexdigest() == digest
               for name, digest in hashes.items())
    print(json.dumps(result, sort_keys=True, indent=2))

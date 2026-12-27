"""Independent last-ACK orderings for the AP transport and Thumb receiver.

Only the application transport runs. The manifest is inert and no approved
task can be dispatched. Each local clock starts independently.
"""
from itertools import product
import json
from pathlib import Path
import struct
import sys
from zlib import crc32

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
import sd260_continuity_ipc as cp
import sd260_transport as ap
from test_sd260_continuity_ipc_faults import KEY, OTHER, vector


def finish_local(rx, start, mode, manifest, ack):
    # Reject stale local events without advancing this session's clock.
    assert rx.sent(11, start+61, key=OTHER) == cp.FOREIGN
    assert rx.sent(10, start+61) == cp.FOREIGN and rx.ack == ack
    if mode in ('stop', 'expiry'):
        end = rx.stop(start+59) if mode == 'stop' else rx.tick(start+60)
        assert end == cp.DRAINING and rx.claim(manifest, start+60) == cp.SPENT
        assert rx.sent(11, start+70, key=OTHER) == cp.FOREIGN and rx.ack == ack
    early = mode == 'release'
    rc = rx.sent(11, start+(59 if early else 60))
    assert rx.sent(11, start+60) == (cp.FOREIGN if early else cp.SPENT)
    if early:
        assert rc == cp.READY and rx.calls.count('ct_take') == 1
        assert rx.claim(manifest, start+60) == cp.CLOSED
    else:
        assert rc == cp.CLOSED and 'ct_take' not in rx.calls
    assert rx.state()[:3] == (cp.CLOSED, cp.FREE, cp.RESET if mode == 'stop' else cp.EXPIRED)
    assert 'ho_choose' not in rx.calls and 'ho_enter' not in rx.calls


def finish_ap(tx, start, arrival, ack):
    assert tx.feed(ack, start+arrival) == (ap.SENT if arrival < 60 else ap.TIMEOUT)
    assert tx.feed(ack, start+70) == ap.SPENT
    assert tx.state() == ((ap.SENT, 12) if arrival < 60 else (ap.TIMEOUT, 11))


def review():
    image = ap.build('AP')
    manifest, frames = vector()
    packet = struct.pack('<II', 0x324f4843, 2688) + manifest
    packet += struct.pack('<I', crc32(packet))
    counts = {59: 0, 60: 0, 61: 0}
    modes = ('stop', 'expiry', 'callback_expiry', 'release')
    for origin, arrival, cp_first, mode in product((100, 0xfffffff8), counts, (False, True), modes):
        tx = ap.Transport(image, KEY)
        rx = cp.Endpoint(KEY)
        try:
            assert tx.init(origin, 60) == ap.BIND and tx.bind(packet, origin) == ap.SEND
            assert rx.begin(origin, 60) == cp.RX
            for i, (frame, ack) in enumerate(frames):
                now = origin+i+1
                assert tx.emit(now) == (ap.WAIT, frame)
                assert rx.receive(frame, now) == cp.TX and rx.ack == ack
                if i != 11:
                    assert rx.sent(i, now) == cp.RX and tx.feed(ack, now) == ap.SEND
            if cp_first:
                finish_local(rx, origin, mode, manifest, ack)
            finish_ap(tx, origin, arrival, ack)
            if not cp_first:
                finish_local(rx, origin, mode, manifest, ack)
            counts[arrival] += 1
        finally:
            rx.close()
    assert counts == {59: 16, 60: 16, 61: 16}
    return dict(orderings=sum(counts.values()), arrival=counts, local_closed_free=48,
                ap_all_acks=16, ap_timed_out=32, dispatches=0, device_io=False)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Enabled assertions required')
    print(json.dumps(review(), sort_keys=True))

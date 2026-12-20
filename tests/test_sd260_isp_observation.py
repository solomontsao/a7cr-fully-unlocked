"""An independent software sink. No camera MMIO, latch or timing claim."""
from copy import deepcopy
import json
import struct

import pytest

from test_native_cp_publication_ack import Receiver
from test_native_cp_sd260 import pair
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from tools.native_recipe.cp_publication_ack_probe import TARGETS
from tools.native_recipe.cp_upload_receipt_probe import UploadTrace, check_trace
from tools.native_recipe.isp_observation import FORMAT, compare, read

# Fixed reference layout, deliberately not imported from the CPU trace checker.
SEGMENTS = ((0xD000,75), (0xD200,60), (0xD300,60), (0xD400,48),
            (0xD500,50), (0xD600,40), (0xD700,40), (0xD800,32))
WINDOW = tuple(base + 4*i for base,count in SEGMENTS for i in range(count))


class Sink:
    """Observe bus writes only. Active storage advances on a separate clock."""

    def __init__(self, u, target):
        from unicorn import UC_HOOK_MEM_WRITE
        self.u, self.target = u, target
        self.active = self.pending = None
        self.gates = []
        self.staging = {}
        self.drop = None
        self.sequence = 0
        self.hook = u.hook_add(UC_HOOK_MEM_WRITE, self.write,
                               begin=target+0xAD40, end=target+0xD87F)
        u.ctl_flush_tb()

    def write(self, u, kind, addr, size, value, data):
        offset = addr - self.target
        if offset == self.drop:
            return
        if offset == 0xAD40:
            assert size == 4
            self.gates.append(value)
            if self.gates == [0,1]:
                self.staging.clear()
            if self.gates == [0,1,0]:
                self.pending = None
                if tuple(self.staging) == WINDOW:
                    self.pending = struct.pack('<405I', *self.staging.values())
                self.gates.clear()
        elif self.gates == [0,1]:
            assert size == 4 and offset not in self.staging
            self.staging[offset] = value

    def advance(self):
        if self.pending is not None:
            self.active, self.pending = self.pending, None
            self.sequence += 1

    def close(self):
        self.u.hook_del(self.hook)


@pytest.mark.parametrize('channel', range(4))
def test_cpu_success_does_not_imply_active_lut(pair, channel, record_property):
    r = Receiver(pair[0])
    target = TARGETS[channel]
    r.k.put(r.handle+0x184, target)
    trace = UploadTrace(r.u)
    sink = Sink(r.u, target)
    count = 0
    accepted = dict(format=FORMAT, source='peripheral_model', requests=[], samples=[])

    def sample(valid):
        # Synthetic ordering only. Identity is assigned by the harness,
        # active bytes and sequence come from the separate software sink.
        ctx = dict(boot='model', channel=channel, epoch=r.epoch, generation=0,
                   frame=count, ticket=r.observer.transfers[-1]['ticket'])
        req = dict(ctx, closed=count*10, consume=count*10+2, expected_hex=r.pattern.hex())
        seen = dict(ctx, sequence=sink.sequence, latched=count*10+1, sampled=count*10+2,
                    active_hex=sink.active.hex() if sink.active else '')
        if valid:
            accepted['requests'].append(req)
            accepted['samples'].append(seen)
            assert compare(accepted)['transfers'] == sink.sequence
        else:
            with pytest.raises(ValueError):
                compare(dict(accepted, requests=[*accepted['requests'], req],
                             samples=[*accepted['samples'], seen]))

    def upload():
        nonlocal count
        trace.clear()
        r.transfer()
        issued = r.observer.assert_success(r.pattern, target)
        count += 1
        assert issued['ticket'] == count and r.receipt(channel)[0] == r.epoch
        assert check_trace(trace, epoch=r.epoch, source=SNAPSHOT_VA, ticket=count,
                           payload=r.pattern, target=target)['cpu_stores_match']

    try:
        upload()
        assert sink.active is None and sink.pending == r.pattern
        sample(False)
        sink.advance()
        sample(True)
        assert sink.active == r.pattern and sink.sequence == 1
        # Each fault is invisible to the CPU. Neither a previously complete
        # bank nor a partially updated transfer may be credited to this use.
        for offset in [base for base,_ in SEGMENTS] + [0xAD40]:
            sink.active = bytes(1620)
            sink.drop = offset
            previous = sink.sequence
            upload()
            sink.advance()
            assert sink.sequence == previous and sink.active != r.pattern
            sample(False)
            sink.drop = None
            upload()
            assert sink.active != r.pattern
            sink.advance()
            assert sink.active == r.pattern and sink.sequence == previous+1
            sample(True)
        # Silent loss after the last successful latch, with no notification.
        sink.active = None
        assert r.receipt(channel)[0] and sink.active is None
        upload()
        assert sink.active is None
        sample(False)
        sink.advance()
        sample(True)
        assert sink.active == r.pattern and count == 20 and sink.sequence == 11
        record_property('modeled_isp', json.dumps(dict(channel=channel, issued=count,
                        active_transitions=sink.sequence, dropped_uploads=9, last_loss_recovered=True,
                        matched_bytes=compare(accepted)['bytes_compared'],
                        hardware_latch_confirmed=False), sort_keys=True))
    finally:
        sink.close()
        trace.close()


def document():
    out = dict(format=FORMAT, source='peripheral_model', requests=[], samples=[])
    for n in (1,2):
        context = dict(boot='B1', channel=2, epoch=4, ticket=n, generation=3, frame=n+10)
        out['requests'].append(dict(context, closed=n*10, consume=n*10+2,
                                    expected_hex='ab'*1620))
        out['samples'].append(dict(context, sequence=n, latched=n*10+1,
                                   sampled=n*10+2, active_hex='ab'*1620))
    return out


@pytest.mark.parametrize('change', [
    dict(sequence=1), dict(boot='B0'), dict(generation=4), dict(epoch=3),
    dict(ticket=1), dict(frame=11), dict(channel=1), dict(latched=20),
    dict(latched=23), dict(sampled=21), dict(sampled=23), dict(sequence=True),
    dict(active_hex='ab'*1619+'aa'), dict(active_hex='ab'*1619), dict(active_hex='AB'*1620),
    dict(staging_hex='ab'*1620),
])
def test_delayed_replayed_or_incomplete_observation_is_rejected(change):
    data = document()
    data['samples'][1].update(change)
    with pytest.raises(ValueError):
        compare(data)


def test_single_boot_capture_has_no_hardware_authority(tmp_path):
    path = tmp_path/'capture.json'
    for source in ('peripheral_model','external_unverified'):
        data = document() | dict(source=source)
        path.write_text(json.dumps(data))
        report = read(path)
        assert report['consistent'] and report['bytes_compared'] == 3240
        assert not report['hardware_latch_confirmed'] and not report['provenance_verified']
        assert not report['camera_io'] and not report['installable']
    path.write_text('{"format":"wrong",'+json.dumps(data)[1:])
    with pytest.raises(ValueError,match='duplicate'):
        read(path)


def test_capture_rejects_unpaired_rows_and_replayed_pairs():
    data = document()
    for wrong in [data | {'samples':rows} for rows in ([], data['samples'][:1], data['samples']*2)] + [
        data | dict(source='cpu'), data | dict(format='v7'), data | dict(requests=[],samples=[])]:
        with pytest.raises(ValueError):
            compare(wrong)
    for change in [dict(boot='B2'),dict(ticket=1),dict(frame=9),dict(generation=2),
                   dict(ticket=0xffffffff),dict(epoch=0),dict(epoch=3),dict(epoch=0xffffffff),dict(channel=4)]:
        bad = deepcopy(data)
        for rows in ('requests','samples'):
            bad[rows][1].update(change)
        with pytest.raises(ValueError):
            compare(bad)
    for channel in (1,2):
        bad = deepcopy(data)
        bad['requests'][1].update(channel=channel, expected_hex='ff'*1620)
        bad['samples'][1].update(channel=channel, active_hex='ff'*1620)
        with pytest.raises(ValueError, match='immutable'):
            compare(bad)
        bad['requests'][1]['epoch'] = bad['samples'][1]['epoch'] = 5
        assert compare(bad)['consistent']
    for generation in [3,4]:
        bad = deepcopy(data)
        bad['requests'][0].update(consume=20)
        bad['samples'][0].update(sampled=20)
        for rows in ('requests','samples'):
            bad[rows][1].update(generation=generation,channel=2 if generation==3 else 1)
        with pytest.raises(ValueError):
            compare(bad)

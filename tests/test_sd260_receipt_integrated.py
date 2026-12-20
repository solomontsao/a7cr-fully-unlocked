"""End-to-end R2 residual CPU stores after the linked AP and parameter-21 tasks.

The resource service, event, peer responses and register windows are simulated.
The output of the AP transaction is consumed as-is, without a camera or a DAT.
"""
import gc
import json
from types import SimpleNamespace

import pytest

from test_sd260_integrated import session, inputs, worker, cycle
from sd260_session import sha, window
from test_sd_native_transaction import CP
from tools.native_recipe.cp_joint_frames_probe import DST
from tools.native_recipe.cp_publication_ack_probe import (
    ACK, CHUNKS, CONDITIONAL, DIRECT, HANDLE, PREPARE, PRIMARY, TARGETS,
    TransferObserver, configure, direct_calls, queue_callbacks, _dispatch,
)
from tools.native_recipe.cp_sd260_activation_probe import scheduled_slot
from tools.native_recipe.cp_upload_receipt_probe import UploadTrace, check_trace
from tools.sd_lut.native_bin import NativeBIN


@pytest.mark.parametrize('slot', (4, 0, 1, 2, 3, 5))
def test_parameter21_ap_to_video_receiver(session, inputs, cycle, slot, record_property):
    raw = inputs[0]
    code = NativeBIN.parse(raw).legacy.short_codes[slot]
    assert (code == 'NC') == (slot == 4)
    actual = cycle[0][CP].data
    j = session.start(actual, raw)
    j.pool.call(0xADB6A2)
    m = j.machine
    row = scheduled_slot(session.cp, session.bundle, slot, sd_bin=raw,
                         ap_window=window(actual), parameter=21, colour_first=bool(slot % 2),
                         joint=j)
    assert row['active'] and row['native_matrix_parameters'] == [21]*16
    assert row['input_revision'] == 2 and row['apply_mask'] == 3
    frame = j.first_frame
    epoch = j.pool.call('nf_frame_epoch', frame+DST)
    payload = j.pool.payload(frame)
    assert epoch == row['published_epoch'] == 1
    assert sha(payload) == row['frame_sha256']
    j.frames.append((frame, epoch, payload, m.read32(frame+0x33F4)))
    j.verify_retained()
    _, _, _, snapshot = configure(j)
    observer = TransferObserver(m.kernel, session.bundle.images['ack'])
    trace = UploadTrace(m.u)
    receipts = []
    try:
        for i, target in enumerate(TARGETS):
            m.write32(HANDLE+0x184, target)
            trace.clear()
            m.kernel.call(PRIMARY, frame, 6)
            receipt = observer.assert_success(payload, target)
            assert len(observer.transfers) == i+1 and not observer.pending
            assert receipt['payload'] == snapshot and m.read32(ACK+12*i) == epoch
            item = check_trace(trace, target=target, source=snapshot, epoch=epoch,
                               ticket=receipt['ticket'], payload=payload)
            assert item['payload_sha256'] == row['frame_sha256']
            assert item['cpu_lut_words'] == 405 and item['cpu_lut_segments'] == len(CHUNKS)
            assert not item['hardware_latch_confirmed'] and not item['emulated_window_reads']
            receipts.append(item)
        assert [r['ticket'] for r in receipts] == [1, 2, 3, 4]
        per_upload = len(trace.writes)
        trace.clear()
        before = len(observer.consumers)
        callbacks = queue_callbacks(j, frame)
        _dispatch(j, callbacks)
        direct_calls(j, frame)
        assert len(callbacks) == 10 and len(DIRECT)+len(PREPARE)+len(CONDITIONAL) == 15
        assert len(observer.consumers)-before == len(callbacks)+len(DIRECT)
        refreshes = len(callbacks) + len(DIRECT)
        assert len(observer.transfers) == 4 + refreshes and not observer.pending
        assert len(trace.writes) == per_upload * refreshes
        for i in range(refreshes):
            refresh = observer.assert_success(payload, TARGETS[-1], index=i+4)
            assert refresh['ticket'] == i+5
            segment = SimpleNamespace(writes=trace.writes[i*per_upload:(i+1)*per_upload], reads=[])
            check_trace(segment, target=TARGETS[-1], source=snapshot, epoch=epoch,
                        ticket=refresh['ticket'], payload=payload)
        assert not trace.reads and all(m.read32(ACK+12*i) == epoch for i in range(4))
        j.verify_retained()
        record_property('r2_video', json.dumps(dict(
            slot=slot+1, code=code, parameter=21, source_bin_sha256=sha(raw),
            ap_output_sha256=sha(actual), queue_callbacks=len(callbacks),
            direct_sites=len(DIRECT)+len(PREPARE)+len(CONDITIONAL),
            subsequent_receivers=len(observer.consumers)-before, receipts=receipts,
            subsequent_uploads=refreshes, cpu_words_refreshed=refreshes*405,
            last_ticket=observer.transfers[-1]['ticket'], reuse=False,
            camera_io=False, hardware_latch_confirmed=False), sort_keys=True))
    finally:
        trace.close()
    del j, m, trace, observer
    gc.collect()

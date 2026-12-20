"""CPU receipt identity and timing checks for offline R2 colour processing."""
from types import SimpleNamespace

import pytest

from test_native_cp_publication_ack import Receiver
from test_native_cp_sd260 import pair, studio
from tools.native_recipe.cp_publication_ack_probe import (
    ACK, CHUNKS, HANDLE, PRIMARY, TARGETS, TransferObserver, configure,
)
from tools.native_recipe.cp_joint_frames_probe import JointFrames
from tools.native_recipe.cp_upload_receipt_probe import UploadTrace, check_trace

PEER_ABORT = 0x1A9D2A4


def test_strict_empty_boot_cannot_reuse_pointer_credit(pair):
    # Even before first admission do not delegate reuse to the bank bit.
    # An entirely empty internal area has no managed transfer ticket.
    r = Receiver(pair[0], legacy=True)
    for count in [1,2]:
        r.transfer()
        assert not r.observer.assert_success(r.pattern, r.target)['ticket']
        assert len(r.observer.transfers) == count
        assert not any(r.u.mem_read(ACK, 68))


def test_exact_stores_for_six_r2_slots_and_four_channels(studio):
    linked, inputs = studio
    j = JointFrames(*linked, **inputs)
    j.pool.call(0xADB6A2)
    m = j.machine
    observer = TransferObserver(m.kernel, linked[1].images['ack'])
    trace = UploadTrace(m.u)
    tickets = []
    try:
        for slot in range(6):
            j.generation(slot, drain=slot == 0)
            frame, epoch, expected, snapshot = configure(j)
            for i, target in enumerate(TARGETS):
                m.write32(HANDLE+0x184, target)
                trace.clear()
                m.kernel.call(PRIMARY, frame, 6)
                row = observer.assert_success(expected, target)
                record = check_trace(trace, target=target, source=snapshot,
                                     epoch=epoch, ticket=row['ticket'], payload=expected)
                assert record['cpu_lut_words'] == 405 and record['cpu_lut_segments'] == 8
                assert record['emulated_window_reads'] == 0
                assert not record['hardware_latch_confirmed'] and not record['camera_io']
                assert m.read32(ACK+12*i) == epoch
                tickets.append(record['ticket'])
                trace.clear()
                m.kernel.call(PRIMARY, frame, 6)
                again = observer.assert_success(expected, target)
                assert again['ticket'] == record['ticket']+1
                check_trace(trace, target=target, source=snapshot, epoch=epoch,
                            ticket=again['ticket'], payload=expected)
                tickets.append(again['ticket'])
        assert len(tickets) == len(observer.transfers) == 48
        assert tickets == sorted(set(tickets))
        j.verify_retained()
    finally:
        trace.close()


def test_store_verifier_rejects_incomplete_or_mixed_transfers(pair):
    r = Receiver(pair[0])
    trace = UploadTrace(r.u)
    try:
        r.transfer()
        r.assert_credited()
        row = r.observer.transfers[-1]
        expected = dict(target=r.target, source=row['payload'], epoch=r.epoch,
                        ticket=row['ticket'], payload=r.pattern)
        assert check_trace(trace, **expected)['cpu_stores_match']
        w = trace.writes
        for wrong in (w[1:], w[:-1], w[:12]+w[13:], w[:12]+w[11:],
                      w[:12]+[w[13],w[12]]+w[14:],
                      w[:-6]+[w[-2]]+w[-6:-2]+w[-1:]):
            with pytest.raises(ValueError):
                check_trace(SimpleNamespace(writes=wrong, reads=[]), **expected)
        for wrong in (dict(epoch=14), dict(epoch=0xffffffff), dict(target=TARGETS[1]), dict(target=r.target+4),
                      dict(ticket=0), dict(ticket=row['ticket']+1), dict(payload=bytes(1620))):
            with pytest.raises(ValueError):
                check_trace(trace, **(expected | wrong))
    finally:
        trace.close()


@pytest.mark.parametrize('piece', range(8))
def test_late_peer_abort_after_lock_withholds_credit_and_allows_retry(pair, piece):
    r = Receiver(pair[0])
    def interrupt(obs, pc, row):
        if pc == 0x61E824 and len(row['copies']) == piece+1:
            r.k.put(PEER_ABORT, 1)
    r.observer.extra = interrupt
    r.transfer()
    row = r.observer.assert_success(r.pattern, r.target)
    assert row['ticket'] and not r.receipt()[0] and not r.k.read32(ACK+52)
    r.observer.extra = None
    r.k.put(PEER_ABORT, 0)
    r.transfer()
    r.assert_credited()
    assert r.observer.transfers[-1]['ticket'] > row['ticket']


def test_peer_abort_between_frames_clears_all_channels(pair):
    r = Receiver(pair[0])
    for i, target in enumerate(TARGETS):
        r.k.put(r.handle+0x184, target)
        r.transfer()
        assert r.receipt(i)[0] == r.epoch
    previous = r.k.read32(ACK+48)
    r.k.put(PEER_ABORT, 1)
    r.transfer()
    assert all(not r.receipt(i)[0] for i in range(4))
    assert not r.k.read32(ACK+52)
    assert not r.observer.transfers[-1]['ticket']
    r.k.put(PEER_ABORT, 0)
    r.k.put(r.handle+0x184, r.target)
    r.transfer()
    r.assert_credited()
    assert r.k.read32(ACK+48) > previous


def test_shifted_overlapping_target_cannot_reuse_exact_channel(pair):
    r = Receiver(pair[0])
    r.transfer()
    r.assert_credited()
    r.k.put(r.handle+0x184, r.target+4)
    for _ in range(2):
        r.transfer()
        assert not r.observer.transfers[-1]['ticket']
        assert not r.receipt()[0]
    assert len(r.observer.transfers) == 3
    r.k.put(r.handle+0x184, r.target)
    r.transfer()
    r.assert_credited()
    assert len(r.observer.transfers) == 4


def test_same_receiver_refreshes_after_unobserved_loss_and_explicit_invalidation(pair):
    r = Receiver(pair[0])
    r.transfer()
    r.assert_credited()
    previous = r.k.read32(ACK+48)
    # An external, unreported reset of the destination cannot be detected
    # by CPU-only accounting. A completion event from the ISP is absent.
    for offset, n in CHUNKS:
        r.u.mem_write(r.target+offset, bytes(n))
    r.transfer()
    assert len(r.observer.transfers) == 2
    assert r.observer.assert_success(r.pattern, r.target)['ticket'] == previous+1
    r.m.call(r.entry['na_invalidate'])
    assert not r.receipt()[0] and r.k.read32(ACK+48) == previous+1
    r.transfer()
    r.assert_credited()
    assert len(r.observer.transfers) == 3
    r.observer.assert_success(r.pattern, r.target)


def test_late_failed_return_cannot_cancel_successor(pair):
    r = Receiver(pair[0])
    r.transfer()
    old = r.k.read32(ACK+48)
    r.m.call(r.entry['na_invalidate'])
    new = r.pause_at(0x78ACE4)
    assert new > old
    state = r.u.context_save()
    r.m.stack -= 0x2000
    try:
        assert not r.m.call(r.entry['na_finish'], old, r.handle+0x180, r.packet, (-41)&0xFFFFFFFF)
        assert r.k.read32(ACK+52) == new
    finally:
        r.m.stack += 0x2000
        r.u.context_restore(state)
    r.resume()
    r.assert_credited()


def test_close_reopen_rejects_old_frame_and_requires_new_upload(studio):
    from test_sd260_frame_validity import read_lease, reopen
    linked, inputs = studio
    j = JointFrames(*linked, **inputs)
    j.pool.call(0xADB6A2)
    m = j.machine
    observer = TransferObserver(m.kernel, linked[1].images['ack'])
    j.generation(4)
    old, epoch, expected, snapshot = configure(j)
    m.write32(HANDLE+0x184, TARGETS[0])
    m.kernel.call(PRIMARY, old, 6)
    first = observer.assert_success(expected, TARGETS[0])['ticket']
    assert first and m.read32(ACK) == epoch
    j.pool.call(0x23D314, 0, m.native_output_descriptor)
    for phase in ('closed', 'reopened'):
        if phase == 'reopened':
            reopen(j)
        assert not read_lease(j, old)
        assert not m.read32(ACK+52) and not m.read32(ACK)
        assert m.read32(ACK+48) == first
        m.u.mem_write(old+0x14F7, b'\0')
        m.kernel.call(PRIMARY, old, 6)
        assert len(observer.transfers) == len(observer.consumers) == 1
    j.generation(4)
    frame, new_epoch, new_expected, _ = configure(j)
    assert epoch < new_epoch and new_expected == expected
    assert not read_lease(j, old) and read_lease(j, frame)
    m.kernel.call(PRIMARY, frame, 6)
    new = observer.assert_success(new_expected, TARGETS[0])['ticket']
    assert new > first and len(observer.transfers) == 2
    assert m.read32(ACK) == new_epoch
    j.verify_retained()


def test_unannounced_loss_between_distinct_frames_forces_fresh_stores(studio):
    """No notification or expiry between two valid frames of the same epoch."""
    from tools.native_recipe.cp_joint_frames_probe import DST, MODE, OWNER
    linked, inputs = studio
    j = JointFrames(*linked, **inputs)
    j.pool.call(0xADB6A2)
    m = j.machine
    observer = TransferObserver(m.kernel, linked[1].images['ack'])
    j.generation(4)
    first, epoch, expected, _ = configure(j)
    target = TARGETS[0]
    m.write32(HANDLE+0x184, target)
    m.kernel.call(PRIMARY, first, 6)
    original = observer.assert_success(expected, target)['ticket']
    assert original and m.read32(ACK) == epoch
    second = j.pool.factory()
    assert second and second != first
    m.kernel.call(0x749C94, second+DST, OWNER, MODE, 0)
    j.frames.append((second, epoch, expected, m.read32(second+0x33F4)))
    configure(j)
    j.verify_retained()
    for offset, n in CHUNKS:
        m.u.mem_write(target+offset, bytes(n))
    m.kernel.call(PRIMARY, second, 6)
    assert len(observer.consumers) == len(observer.transfers) == 2
    assert observer.assert_success(expected, target)['ticket'] == original+1
    assert m.read32(ACK) == epoch
    m.call(linked[1].images['ack'].entries['na_invalidate'])
    assert not m.read32(ACK) and m.read32(ACK+48) == original+1
    m.u.mem_write(second+0x14F7, b'\0')
    m.kernel.call(PRIMARY, second, 6)
    assert len(observer.transfers) == 3
    assert observer.assert_success(expected, target)['ticket'] == original+2

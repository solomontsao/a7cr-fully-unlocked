"""Regression for a retained frame across colour service revocation and reuse."""
from tools.native_recipe.cp_joint_frames_probe import JointFrames, DST
from tools.native_recipe.cp_workers_services import BUFFER_VIRTUAL
from tools.native_recipe.cp_publication import STATE_VA as PUBLICATION
from test_native_cp_sd260 import pair, studio


def read_lease(j, frame):
    m = j.machine
    reader_count = m.read32(PUBLICATION+8)
    ok = m.call(j.publication['np_frame_ready'], frame+0x14AF)
    if ok:
        assert m.read32(PUBLICATION+8) == reader_count+1
        m.call(j.publication['np_read_end'])
    assert m.read32(PUBLICATION+8) == reader_count
    return bool(ok)


def reopen(j):
    j.service.enabled = True
    try:
        assert j.pool.call(0x23D208, 0, j.machine.native_output_descriptor) == BUFFER_VIRTUAL
    finally:
        j.service.enabled = False
    assert j.pool.call('nf_admission_ready') == 1


def observe(j):
    j.generation(4)
    frame, epoch, expected, pointer = j.frames[-1]
    before = read_lease(j,frame)
    j.pool.call(0x23D314, 0, j.machine.native_output_descriptor)
    assert not j.pool.call('nf_expanded_ready')
    assert j.pool.call('nf_frame_epoch', frame+DST) == epoch
    closed = read_lease(j,frame)
    j.verify_retained()
    reopen(j)
    assert j.pool.state()[11:13] == [0,0]
    rebind = read_lease(j,frame)
    j.verify_retained()
    return before, closed, rebind


def test_retained_storage_is_not_a_live_service_lease(studio):
    linked, inputs = studio
    j = JointFrames(*linked, **inputs)
    assert observe(j) == (True, False, False)
    j.generation(4)
    assert not read_lease(j,j.frames[0][0])
    assert read_lease(j,j.frames[-1][0])
    j.verify_retained()


def test_named_video_readers_recheck_service_at_use(studio):
    """Queue before shutdown, then attempt the same dispatch after address reuse."""
    from tools.native_recipe.cp_publication_ack_probe import (
        DIRECT, PREPARE, CONDITIONAL, HANDLE, TARGETS, TransferObserver, _dispatch,
        configure, direct_calls, queue_callbacks,
    )
    linked, inputs = studio
    j = JointFrames(*linked, **inputs)
    m = j.machine
    j.pool.call(0xADB6A2)
    observer = TransferObserver(m.kernel, j.images['ack'])
    j.generation(4, drain=True)
    frame, _, expected, _ = configure(j)
    m.write32(HANDLE+0x184, TARGETS[0])
    callbacks = queue_callbacks(j, frame)
    assert len(callbacks) == 10 and len(DIRECT+PREPARE+CONDITIONAL) == 15
    _dispatch(j, callbacks)
    direct_calls(j, frame)
    assert len(observer.consumers) == len(callbacks) + len(DIRECT)
    observer.assert_success(expected, TARGETS[0])

    def reject_old():
        before = (len(observer.consumers), len(observer.transfers))
        _dispatch(j, callbacks, refuse=True)
        direct_calls(j, frame, refuse=True)
        assert (len(observer.consumers), len(observer.transfers)) == before
        assert not observer.pending
        j.verify_retained()

    j.pool.call(0x23D314, 0, m.native_output_descriptor)
    reject_old()
    reopen(j)
    reject_old()
    j.generation(4)
    newer, _, new_expected, _ = configure(j)
    reject_old()
    before = len(observer.transfers)
    direct_calls(j, newer)
    assert len(observer.transfers) == before+len(DIRECT)
    observer.assert_success(new_expected, TARGETS[0])
    j.verify_retained()

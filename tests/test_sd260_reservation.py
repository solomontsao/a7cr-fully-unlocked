"""Isolated software receiver. No physical retention or bandwidth assertion."""
import json
import struct

import pytest

from sd260_reservation_support import ActiveBanks, BOX, reservation
from sd260_session import sha
from test_native_cp_publication_ack import Receiver
from test_sd260_isp_observation import SEGMENTS
from tools.native_recipe.cp_publication_ack_probe import ACK, TARGETS
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from tools.native_recipe.cp_upload_receipt_probe import UploadTrace, check_trace


def send(r,sink,ch=0,*,full=True,check=True):
    target=TARGETS[ch]
    r.k.put(r.handle+0x184,target)
    before=len(r.observer.transfers)
    words=sink.writes
    old=r.receipt(ch)
    trace=UploadTrace(r.u)
    try:
        r.transfer()
        assert len(r.observer.transfers)==before+int(full)
        assert sink.writes==words+405*int(full)
        assert not r.k.read32(ACK+52) and not r.observer.pending
        assert not r.k.read32(target+0xAD40) and not trace.reads
        if full:
            event=r.observer.transfers[-1]
            assert event['status']==event['lock_result']==0 and not event['copies']
            assert event['ticket']==before+1 and event['gate_clear_before_finish']
            assert check_trace(trace,target=target,source=SNAPSHOT_VA,epoch=r.epoch,
                               ticket=before+1,payload=r.pattern)['cpu_stores_match']
        else:
            assert r.receipt(ch)==old
            assert all(a==target+0xAD40 and size==4 and v==0 for a,size,v in trace.writes)
        assert r.receipt(ch)==(r.epoch,SNAPSHOT_VA,target)
        actual=sink.consume(ch,uploaded=full,expected=r.pattern)
        if check:
            assert actual==r.pattern
        return actual
    finally:
        trace.close()


def test_model_reservation_sanity(reservation,record_property):
    r=Receiver((reservation.cp,reservation.bundle))
    sink=ActiveBanks(r.u,reservation)
    try:
        for ch in range(4):
            send(r,sink,ch)
        for ch in range(4):
            send(r,sink,ch,full=False)
        sink.clear_bank(2)
        send(r,sink,2)
        send(r,sink,2,full=False)
        sink.reset_all()
        for ch in range(4):
            send(r,sink,ch)
        assert sink.loads==9 and sink.writes==3645 and len(sink.frozen)==5
        assert [n for _,n,_ in sink.accepted]==list(range(1,15))
        record_property('reservation_probe',json.dumps(dict(
            code_sha256=sha(reservation.test_code),client_bytes=len(reservation.test_code),
            full=sink.loads,held=len(sink.frozen),uses=len(sink.records),
            reset_count=1,isolated_loss=1,hardware=False,camera_io=False),sort_keys=True))
    finally:
        sink.close()


@pytest.mark.parametrize('fault',['boot','reset','use','epoch','channel','bank','held','stale',
                                  'timeout','contract_change','race'])
def test_reject_uncertain_reservation(reservation,fault):
    r=Receiver((reservation.cp,reservation.bundle))
    sink=ActiveBanks(r.u,reservation)
    try:
        send(r,sink)
        send(r,sink,full=False)
        sink.fault=fault
        result=send(r,sink,check=fault!='race')
        assert len(sink.frozen)==1 and sink.writes==810
        if fault=='race':
            assert result is None and not sink.active
        if fault=='contract_change':
            r.k.put(BOX+8,2)
        sink.fault=None
        send(r,sink,full=(fault=='race'))
        assert len(sink.accepted)==4-(fault=='race')
    finally:
        sink.close()


@pytest.mark.parametrize('ch',range(4))
def test_reset_after_reservation_before_use(reservation,ch):
    r=Receiver((reservation.cp,reservation.bundle))
    sink=ActiveBanks(r.u,reservation)
    try:
        send(r,sink,ch)
        r.transfer()
        assert sink.held and len(r.observer.transfers)==1
        sink.reset_all()
        assert sink.consume(ch,uploaded=False,expected=r.pattern) is None
        assert len(sink.accepted)==1
        send(r,sink,ch)
        send(r,sink,ch,full=False)
        assert sink.writes==810 and sink.readback_bytes==3240
    finally:
        sink.close()


@pytest.mark.parametrize('failure',['drop','damage'])
@pytest.mark.parametrize('segment',range(8))
def test_partial_or_different_lut_never_arms(reservation,failure,segment):
    r=Receiver((reservation.cp,reservation.bundle))
    sink=ActiveBanks(r.u,reservation)
    try:
        off,n=SEGMENTS[segment]
        sink.fault=(failure,off+4*(n-1))
        assert send(r,sink,check=False) is None
        assert not sink.verified and not sink.active
        assert sink.readback_bytes==(1620 if failure=='damage' else 0)
        sink.fault=None
        send(r,sink)
        send(r,sink,full=False)
        assert len(sink.accepted)==2 and sink.writes==810
    finally:
        sink.close()


@pytest.mark.parametrize('word,value',[(0,0),(4,7),(8,1),(8,3),(12,0),(16,0),(20,0xfffffffe)])
def test_absent_or_unfit_receiver_never_avoids_transfer(reservation,word,value):
    r=Receiver((reservation.cp,reservation.bundle))
    sink=ActiveBanks(r.u,reservation)
    try:
        send(r,sink)
        r.k.put(BOX+word,value)
        for _ in range(2):
            assert send(r,sink,check=False) is None
        assert sink.writes==1215 and len(sink.records)==1 and not sink.frozen
        assert not sink.verified
    finally:
        sink.close()


@pytest.mark.parametrize('fault',['timeout','stale','boot','reset','use','epoch','channel','bank','held'])
def test_old_load_cannot_be_marked_as_current_on_lock_error(reservation,fault):
    r=Receiver((reservation.cp,reservation.bundle))
    sink=ActiveBanks(r.u,reservation)
    try:
        send(r,sink)
        sink.fault=fault
        r.observer.mode='reject_lock'
        for i in range(2):
            gates,transfers=len(sink.gates),len(r.observer.transfers)
            r.transfer()
            assert len(r.observer.transfers)==transfers+1
            assert r.observer.transfers[-1]['status']==0xffffffe7 and not r.receipt()[0]
            assert not r.k.read32(ACK+52) and sink.writes==405
            assert sink.offered==([] if fault=='timeout' else [2])
            assert sink.gates[gates:]==[(0,0),(0,1),(0,0)] and sink.held is None
            assert not sink.verified and not sink.active
            assert sink.consume(0,uploaded=True,expected=r.pattern) is None
            assert sink.held is None and sink.pending is None and len(sink.accepted)==1
            assert len(sink.frozen)==0
        r.observer.mode='success'
        sink.fault=None
        send(r,sink)
        send(r,sink,full=False)
    finally:
        sink.close()


def test_immutable_hold_is_one_use_even_if_active_bank_disappears(reservation):
    r=Receiver((reservation.cp,reservation.bundle))
    sink=ActiveBanks(r.u,reservation)
    try:
        send(r,sink)
        sink.fault='after_hold'
        send(r,sink,full=False)
        assert not sink.active and not sink.held and sink.frozen==[2]
        sink.fault=None
        send(r,sink)
        assert sink.frozen==[2]
    finally:
        sink.close()


def test_same_key_does_not_grant_for_a_different_bank_object(reservation):
    r=Receiver((reservation.cp,reservation.bundle))
    sink=ActiveBanks(r.u,reservation)
    try:
        send(r,sink)
        key,payload,stamp=sink.active[0]
        sink.active[0]=(key,bytes([payload[0]^1])+payload[1:],stamp)
        send(r,sink)
        send(r,sink,full=False)
        assert sink.frozen==[3] and sink.readback_bytes==3240
    finally:
        sink.close()

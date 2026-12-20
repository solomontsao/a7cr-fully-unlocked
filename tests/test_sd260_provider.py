"""Target-compiled optional colour receipts, supplied by a software sink."""
import json
import struct
import pytest
from sd260_proof_support import proven, STATE, PORT
from sd260_receipt_provider import Provider
from test_native_cp_publication_ack import Receiver
from tools.native_recipe.cp_publication_ack_probe import TARGETS, ACK

def step(r,p,ch=0,*,expect=True):
    r.k.put(r.handle+0x184,TARGETS[ch])
    n=len(r.observer.transfers)
    r.transfer()
    uploaded=len(r.observer.transfers)!=n
    actual=p.consume(ch,r.pattern,uploaded)
    assert not r.k.read32(ACK+52)
    if expect:assert actual==r.pattern
    return uploaded

@pytest.mark.parametrize('mode',[0,1,2,3])
def test_modes(proven,mode,record_property):
    r=Receiver((proven.cp,proven.bundle))
    p=Provider(r.u,proven,mode)
    try:
        calls=[0,1,2,3]+[3]*13
        writes=[step(r,p,ch) for ch in calls]
        record_property('receiver',json.dumps(dict(mode=mode,uses=len(calls),uploads=sum(writes),
            queries=len(p.queries),completions=len(p.completions),reads=len(p.samples),
            written=p.written,protocol_and_readback=p.cost,total=p.written+p.cost,
            hardware=False,device_enabled=False,lab=proven.lab),sort_keys=True))
        assert sum(writes)=={0:17,1:17,2:4,3:5}[mode]
        assert len(p.consumed)==17
    finally:p.close()



@pytest.mark.parametrize('case',['stable','every-loss','cpu-stale','reset'])
def test_adaptive_limits_extra_readback(proven,case,record_property):
    r=Receiver((proven.cp,proven.bundle))
    p=Provider(r.u,proven,3)
    try:
        writes=[]
        for i in range(17):
            if case=='every-loss':p.drop(0)
            if case=='cpu-stale':r.k.put(ACK,0)
            if case=='reset' and i==8:p.reset_all()
            writes.append(step(r,p))
        assert len(p.samples)==(2 if case in ('every-loss','cpu-stale','reset') else 1)
        assert len(p.queries)==(2 if case in ('every-loss','cpu-stale') else 16 if case=='stable' else 15)
        assert sum(writes)==(17 if case in ('every-loss','cpu-stale') else 2 if case=='stable' else 4)
        record_property('receiver_adaptive',json.dumps(dict(case=case,uses=17,
            uploads=sum(writes),query_count=len(p.queries),readbacks=len(p.samples),
            written=p.written,protocol_and_readback=p.cost,total=p.written+p.cost,
            hardware=False),sort_keys=True))
    finally:p.close()


@pytest.mark.parametrize('fault',['reply-stale','reply-wrong','timeout','no-completion',
    'completion-stale','completion-wrong','counter-stale','completion-changed','reset-during-read',
    ('drop',0xD000),('drop',0xD87C),('corrupt',0xD000),('corrupt',0xD87C)])
def test_bad_receipt_forces_all_subsequent_uploads(proven,fault,record_property):
    r=Receiver((proven.cp,proven.bundle))
    p=Provider(r.u,proven,2)
    try:
        assert step(r,p)
        assert not step(r,p)
        p.drop(0)
        p.fault=fault
        assert step(r,p,expect=False)
        assert p.retired()==1
        before=len(p.queries)
        p.fault=None
        assert step(r,p) and step(r,p)
        assert len(p.queries)==before
        record_property('receiver_failure',json.dumps(dict(fault=fault,retired=True,
            forced_after=2,hardware=False),sort_keys=True))
    finally:p.close()


@pytest.mark.parametrize('ticket',[0,1,0xfffffffe])
def test_unrelated_completion_ignores_null_pointers(proven,ticket):
    r=Receiver((proven.cp,proven.bundle))
    p=Provider(r.u,proven,2)
    try:
        assert step(r,p)
        before=bytes(r.u.mem_read(STATE,144))
        assert r.m.call(r.entry['na_finish'],ticket,0,0,0)==0
        assert bytes(r.u.mem_read(STATE,144))==before
        assert not step(r,p)
    finally:p.close()


def test_old_completion_preserves_new_pending_receiver(proven):
    r=Receiver((proven.cp,proven.bundle))
    p=Provider(r.u,proven,2)
    try:
        assert step(r,p)
        expired=r.k.read32(ACK+48)
        p.drop(0)
        current=r.pause_at(0x78ACE4)
        assert current!=expired
        saved=r.u.context_save()
        before=bytes(r.u.mem_read(STATE,144))
        r.m.stack-=0x2000
        try:
            assert r.m.call(r.entry['na_finish'],expired,0,0,0)==0
            assert bytes(r.u.mem_read(STATE,144))==before
            assert r.k.read32(ACK+52)==current
        finally:
            r.m.stack+=0x2000
            r.u.context_restore(saved)
        r.resume()
        assert p.consume(0,r.pattern,True)==r.pattern and not p.retired()
        assert not step(r,p)
    finally:p.close()


@pytest.mark.parametrize('failure',['error','aborted'])
def test_current_failed_completion_ignores_null_pointers(proven,failure):
    from test_sd260_receipt import PEER_ABORT
    r=Receiver((proven.cp,proven.bundle))
    p=Provider(r.u,proven,2)
    try:
        assert step(r,p)
        p.drop(0)
        # Enter the original completion boundary only after its gate clear.
        # The cancelled call may then arrive without a packet or handle.
        current=r.pause_at(r.entry['na_finish'])
        queries=len(p.queries)
        completed=len(p.completions)
        saved=r.u.context_save()
        r.m.stack-=0x2000
        try:
            if failure=='aborted':r.k.put(PEER_ABORT,1)
            assert r.m.call(r.entry['na_finish'],current,0,0,14 if failure=='error' else 0)==0
            assert not r.k.read32(ACK+52) and not any(r.receipt(i)[0] for i in range(4))
            assert p.retired() and len(p.completions)==completed
        finally:
            r.k.put(PEER_ABORT,0)
            r.m.stack+=0x2000
            r.u.context_restore(saved)
        r.resume()
        assert p.consume(0,r.pattern,True)==r.pattern
        assert step(r,p) and step(r,p)
        assert len(p.queries)==queries
    finally:p.close()


def test_hold_does_not_claim_success_after_reset(proven,record_property):
    r=Receiver((proven.cp,proven.bundle))
    p=Provider(r.u,proven,2)
    try:
        assert step(r,p)
        transfers=len(r.observer.transfers)
        r.transfer()
        assert len(r.observer.transfers)==transfers and p.hold is not None
        p.reset_all()
        assert p.hold is None and not p.banks
        assert step(r,p) and not step(r,p)
        record_property('reset_after_hold',json.dumps(dict(current_consumption=False,
            next_upload=True,hardware=False),sort_keys=True))
    finally:p.close()


@pytest.mark.parametrize('mode',[0,1,3])
def test_changed_mode_stays_disabled(proven,mode):
    r=Receiver((proven.cp,proven.bundle))
    p=Provider(r.u,proven,2)
    try:
        assert step(r,p)
        r.u.mem_write(PORT+4,struct.pack('<I',mode))
        assert step(r,p) and p.retired()
        r.u.mem_write(PORT+4,struct.pack('<I',2))
        before=len(p.queries)
        assert step(r,p) and len(p.queries)==before
    finally:p.close()


@pytest.mark.parametrize('service',['request','completion','read'])
def test_reentrant_callback_closes_session(proven,service):
    from sd260_proof_support import ASK,END,READ
    from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
    r=Receiver((proven.cp,proven.bundle))
    p=Provider(r.u,proven,2)
    target={'request':ASK,'completion':END,'read':READ}[service]
    called=[]
    def attempt(pc):
        if pc!=target:return
        p.on_service=None
        called.append(pc)
        saved=r.u.context_save()
        r.m.stack-=0x2000
        try:
            assert not r.m.call(proven.client_entries['lab_choose'],r.epoch,SNAPSHOT_VA,TARGETS[0])
            assert p.retired()
        finally:
            r.m.stack+=0x2000
            r.u.context_restore(saved)
    p.on_service=attempt
    try:
        assert step(r,p)
        assert called==[target] and p.retired()
        count=len(p.queries)
        assert step(r,p) and len(p.queries)==count
    finally:p.close()

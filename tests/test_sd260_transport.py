"""R2 offer across two independent processes and CPU endpoints."""
import json
from dataclasses import replace
import socket
import struct
from zlib import crc32
import pytest

from sd260_transport import (transport_once, Transport, build, ms, send, receive,
    BIND, SEND, WAIT, READY, SENT, TAKEN, REJECTED, TIMEOUT, RESET, SPENT, SIZE, PARTS)
from sd260_handoff import Id
from sd260_session import sha
from test_sd260_preload import pair, baseline, reservation, inputs, session


def mark(record_property,**observation):
    record_property('transport',json.dumps(dict(
        camera_io=False,platform_ipc=False,full_os_boot=False,hardware_ack=False,
        installable=False,**observation),sort_keys=True))


@pytest.fixture(scope='module')
def delivery(pair,baseline,reservation,inputs):
    return transport_once(pair,baseline,reservation,inputs)


def test_joined_preload_to_post(delivery,record_property):
    assert delivery['preload']['post']['upload_at']==list(range(1,11))
    mark(record_property,case='joined-preload-post',**delivery)


@pytest.fixture(scope='module')
def sample(pair,baseline,reservation,inputs):
    """Independent vector for fault injection, checked against actual delivery."""
    from types import SimpleNamespace
    from tools.sd_lut.runtime.emulate import elf_languages
    from test_sd_native_transaction import CP,durable
    from sd260_handoff import Frozen
    data=durable(baseline)|{CP:reservation.expected(inputs[0])}
    key=Id(boot=53,owner=6,generation=31)
    frozen=Frozen.freeze(SimpleNamespace(languages=elf_languages(pair[0])),inputs[0],data)
    inner=frozen.manifest(key)
    record=struct.pack('<II',0x324f4843,SIZE)+inner
    return key,record+struct.pack('<I',crc32(record))


@pytest.fixture(scope='module')
def images():
    return build('AP'),build('CP')


def test_independent_record_matches_ap(sample,delivery,record_property):
    assert len(sample[1])==SIZE and sha(sample[1])==delivery['packet_sha256']
    mark(record_property,case='same-offer',packet_sha256=sha(sample[1]))


def endpoints(images,sample,start=100,budget=60):
    key,offer=sample
    tx,rx=(Transport(image,key) for image in images)
    assert tx.init(start,budget)==BIND and rx.init(start,budget)==WAIT
    assert tx.bind(offer,start)==SEND
    return tx,rx


def guide(record_property,case,tx,rx,**kwargs):
    mark(record_property,case=case,tx_phase=tx.state()[0],tx_count=tx.state()[1],
         rx_phase=rx.state()[0],rx_count=rx.state()[1],**kwargs)


def observe(frame,key,offer,index,sender):
    tag=0x32445443 if sender else 0x32415443
    assert frame[:28]==struct.pack('<I',tag)+key.packed()+struct.pack('<II',index,0xc00e0)+offer[-4:]
    assert frame[28:32]==struct.pack('<I',crc32(frame[:28]+frame[32:]))
    assert frame[32:]==(offer[224*index:224*(index+1)] if sender else b'')


def round_trip(tx,rx,sample,index,now):
    status,frame=tx.emit(now)
    assert status==WAIT
    observe(frame,*sample,index,True)
    assert rx.feed(frame,now)==SEND
    result,ack=rx.emit(now)
    assert result==(READY if index==PARTS-1 else WAIT)
    observe(ack,*sample,index,False)
    assert tx.feed(ack,now)==(SENT if index==PARTS-1 else SEND)
    return frame,ack


def changed(frame,at,*,recount=True):
    raw=bytearray(frame)
    raw[at]^=1
    if recount:
        struct.pack_into('<I',raw,28,crc32(raw[:28]+raw[32:]))
    return bytes(raw)


@pytest.mark.parametrize('kind',['short','oversize','empty','damaged','tag','boot','owner',
                                 'generation','seq','shape','crc-id','repeat'])
@pytest.mark.parametrize('path',['data','ack'])
def test_bad_datagram_is_terminal(images,sample,kind,path,record_property):
    tx,rx=endpoints(images,sample)
    first,reply=round_trip(tx,rx,sample,0,101)
    status,second=tx.emit(102)
    assert status==WAIT
    if path=='ack':
        assert rx.feed(second,102)==SEND
        result,second=rx.emit(102)
        assert result==WAIT
        first=reply
    active=tx if path=='ack' else rx
    bad={'short':second[:-1],'oversize':second+bytes(513),'empty':b'',
         'damaged':changed(second,28,recount=False),'repeat':first}
    for i,name in enumerate(('tag','boot','owner','generation','seq','shape','crc-id')):
        bad[name]=changed(second,4*i)
    # Exercise true host message boundaries, including truncation and zero length.
    left,right=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
    with left,right:
        deadline=ms()+2000
        assert send(left,bad[kind],deadline)
        received=receive(right,len(second),deadline)
        assert received==bad[kind][:len(second)+1]
        assert active.feed(received,103)==REJECTED
    assert active.feed(second,104)==SPENT and active.emit(105)==(SPENT,None)
    if path=='data':
        assert rx.take(106)==(SPENT,None)
    guide(record_property,'invalid-'+path,tx,rx,violation=kind,wire_bytes=len(received),
          independent_processes=False,host_datagram=True)


@pytest.mark.parametrize('step',[0,1,6,11])
def test_early_consumer_never_reopens(images,sample,step,record_property):
    tx,rx=endpoints(images,sample)
    for i in range(step):
        round_trip(tx,rx,sample,i,100+i)
    assert rx.take(113)==(REJECTED,None)
    assert rx.feed(tx.emit(114)[1],114)==SPENT
    assert rx.init(115)==SPENT and rx.take(116)==(SPENT,None)
    assert tx.call('tick',160)==TIMEOUT
    guide(record_property,'early-consumer',tx,rx,arrived=step)


@pytest.mark.parametrize('step',[0,1,6,11])
def test_reset_requires_new_state_and_generation(images,sample,step,record_property):
    tx,rx=endpoints(images,sample)
    old=tx.emit(100)[1]
    if step:
        assert rx.feed(old,100)==SEND and tx.feed(rx.emit(100)[1],100)==SEND
        for i in range(1,step):
            round_trip(tx,rx,sample,i,100+i)
    for m in (tx,rx):
        assert m.call('stop')==RESET and m.init(120)==SPENT
    assert rx.feed(old,121)==SPENT and rx.take(121)==(SPENT,None)
    key=replace(sample[0],boot=54,generation=32)
    new=Transport(images[1],key)
    assert new.init(122)==WAIT and new.feed(old,123)==REJECTED
    assert new.take(124)==(SPENT,None)
    data=bytearray(sample[1])
    data[8:20]=key.packed()
    data[-4:]=struct.pack('<I',crc32(data[:-4]))
    next_sample=key,bytes(data)
    tx2,rx2=endpoints(images,next_sample)
    for i in range(PARTS):
        round_trip(tx2,rx2,next_sample,i,101+i)
    assert rx2.take(114)==(TAKEN,next_sample[1])
    guide(record_property,'reset',tx,rx,arrived=step,old_boot_refused=True,new_boot_take=True)


@pytest.mark.parametrize('fault',['lost','late'])
def test_final_receipt_uncertainty(pair,baseline,reservation,inputs,fault,record_property):
    result=transport_once(pair,baseline,reservation,inputs,final_ack=fault)
    assert result['tx_status']==TIMEOUT and result['rx_status']==TAKEN
    assert result['tx_elapsed_ms']>=result['budget_ms']
    assert result['receipts']==11 and result['ack_delivered']==(11 if fault=='lost' else 12)
    assert result['preload']['post']['upload_at']==list(range(1,11))
    mark(record_property,case='final-'+fault,**result)


@pytest.mark.parametrize('now',[160,161,99,115])
def test_one_deadline_not_renewed_by_progress(images,sample,now,record_property):
    tx,rx=endpoints(images,sample)
    for i in range(PARTS-1):
        round_trip(tx,rx,sample,i,105+i*5)
    data=tx.emit(156)[1]
    assert rx.feed(data,now)==TIMEOUT
    assert rx.feed(data,157)==SPENT and rx.take(158)==(SPENT,None)
    assert tx.call('tick',160)==TIMEOUT
    guide(record_property,'absolute-deadline',tx,rx,now=now)


def test_wrap_and_ack_limited_to_delivery(images,sample,record_property):
    start=(1<<32)-8
    tx,rx=endpoints(images,sample,start,20)
    for i in range(PARTS):
        round_trip(tx,rx,sample,i,start+i)
    assert tx.state()==(SENT,12) and rx.state()==(READY,12)
    # All frame receipts arrived but the reader missed its local deadline.
    assert rx.take(start+20)==(TIMEOUT,None)
    assert rx.take(start+21)==(SPENT,None)
    assert tx.init(start+21)==SPENT and tx.state()==(SENT,12)
    guide(record_property,'sent-without-decision',tx,rx,custom_entry=False)


@pytest.mark.parametrize('offset',[0,5,11])
def test_frame_checks_do_not_replace_envelope_check(images,sample,offset,record_property):
    tx,rx=endpoints(images,sample)
    for i in range(PARTS):
        status,frame=tx.emit(101+i)
        assert status==WAIT
        if i==offset:
            frame=changed(frame,100)
        status=rx.feed(frame,101+i)
        if i==PARTS-1:
            assert status==REJECTED
            break
        assert status==SEND and tx.feed(rx.emit(101+i)[1],101+i)==SEND
    assert rx.emit(114)==(SPENT,None) and rx.take(114)==(SPENT,None)
    assert tx.call('tick',160)==TIMEOUT
    guide(record_property,'tampered-content',tx,rx,altered_frame=offset)


@pytest.mark.parametrize('case',['v6','v7','v8r1','v8r3','size','tag','count','owner',
                                  'mask','crc','short','long'])
def test_r2_only_at_publisher(images,sample,case,record_property):
    key,record=sample
    blob=bytearray(record)
    fields={'v6':(8+16+8,6),'v7':(8+16+8,7),'v8r1':(8+16+48,1),
            'v8r3':(8+16+48,3),'size':(4,2684),'tag':(0,7),'count':(8+12,70),
            'owner':(8+4,99),'mask':(8+16+52,64)}
    if case in fields:
        struct.pack_into('<I',blob,*fields[case])
        blob[-4:]=struct.pack('<I',crc32(blob[:-4]))
    elif case=='short':
        blob.pop()
    elif case=='long':
        blob.append(0)
    else:
        blob[-1]^=1
    tx=Transport(images[0],key)
    assert tx.init(100)==BIND and tx.bind(bytes(blob),101)==REJECTED
    assert tx.bind(record,102)==SPENT and tx.emit(103)==(SPENT,None)
    mark(record_property,case='reject-envelope',reason=case,phase=tx.state()[0])


@pytest.mark.parametrize('side',[0,1])
def test_owner_budget_and_order(images,sample,side,record_property):
    image=images[side]
    key,packet=sample
    for invalid in (replace(key,boot=0),replace(key,owner=0),replace(key,generation=0)):
        m=Transport(image,invalid)
        assert m.init(0)==REJECTED and m.init(1)==SPENT
    for bad in (0,1<<31,0xffffffff):
        m=Transport(image,key)
        assert m.init(0,bad)==REJECTED and m.init(1)==SPENT
    early=Transport(image,key)
    assert early.call('stop')==RESET and early.init(1)==SPENT
    empty=Transport(image,key)
    assert empty.emit(1)==(REJECTED,None) and empty.init(2)==SPENT
    m=Transport(image,key)
    assert m.init(1)==(WAIT if side else BIND)
    assert m.emit(2)==(REJECTED,None)
    assert m.init(3)==SPENT and m.call('stop')==SPENT
    mark(record_property,case='invalid-lifecycle',side=side,checks=9)

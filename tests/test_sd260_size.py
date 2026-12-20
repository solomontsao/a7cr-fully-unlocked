"""Complete bounded AP ELF: frozen transaction tests and protocol faults.

Every protocol scenario calls ct_* from the already executed worker ELF on
that same AP CPU. Fresh caller-owned states isolate the scenarios; a state
is never reset or revived. The publisher's actual buffer remains immutable.
The CP peer is the frozen original transport implementation.
"""
from dataclasses import replace
import json
import struct
from zlib import crc32

import pytest

from sd260_size_support import build, size_pair, Compact, BoundTransport, paths, LINK_STORAGE, ENTRIES
from sd260_boot_support import baseline
from sd260_handoff import adapters, Adapter, SUCCESS
from sd260_linked import BUFFER
from sd260_session import sha
from sd260_transport import (Transport, build as peer_build, BIND, SEND, WAIT, READY,
    SENT, TAKEN, REJECTED, TIMEOUT, RESET, SPENT, SIZE, PARTS)
from test_sd_native_transaction import CP, durable
from test_sd260_boot_recovery import changed
from test_sd260_integrated import inputs, session, worker
from test_sd260_transport import round_trip, changed as damage
# These functions and their assertions remain unchanged. Their compact_pair
# fixture below now supplies the complete size-qualified application ELF.
from test_sd260_compact import (all_changed, interrupted, repeat,
    test_paths_and_budget,
    test_complete_callback_publishes_exact_frozen_set,
    test_deadline_never_publishes_after_revocation,
    test_claimed_guard_does_not_override_snapshot_validation,
    test_missing_delivery_context_still_recovers_prior_journal)


@pytest.fixture(scope='module')
def compact_pair(size_pair):
    return size_pair


def record(record_property, case, m, **extra):
    record_property('size', json.dumps(dict(case=case,code=m.code,
        same_cpu=True,same_elf=True,copy_of_ap_code_mapped=False,
        context_bytes=8448,guard_bytes=32,transport_state_bytes=2724,
        static_data_in_code=True,bss_bytes=0,camera_io=False,platform_ipc=False,
        platform_clock=False,platform_snapshot=False,installable=False,**extra),sort_keys=True))


def test_all_retained_entries_and_allocations_fit(size_pair, tmp_path, record_property):
    complete,baseline=size_pair
    assert complete[1]['code_bytes']==32344 and complete[1]['margin']==424
    assert baseline[1]['code_bytes']==33504 and baseline[1]['margin']==-736
    assert complete[1]['sha256']=='b200b3677ce524e787912432439ce8ab62088848fee6be51aac20b9640321d34'
    assert complete[1]['retained_entries']==list(ENTRIES)
    sections=complete[1]['allocated_sections']
    assert len(sections)==1 and sections[0]['name']=='.code' and sections[0]['bytes']==32344
    assert complete[1]['extra_allocated_bytes']==complete[1]['bss_bytes']==0
    assert complete[1]['static_objects'] and sum(complete[1]['static_objects'].values())<32344
    frames=complete[1]['static_stack_frames']
    assert frames and max(f['bytes'] for f in frames)==9872
    assert sum(f['bytes'] for f in frames)<0x40000
    lto=build(tmp_path,lto=True)
    assert lto[1]['code_bytes']==32636 and lto[1]['margin']==132
    assert paths(lto[0])==paths(complete[0])
    record_property('size_inventory',json.dumps(dict(complete=complete[1],baseline=baseline[1],
        lto=lto[1],saving_bytes=33504-32344,
        stack_frame_sum=sum(f['bytes'] for f in frames),
        stack_sum_is_not_a_platform_stack_bound=True),sort_keys=True))


@pytest.fixture(scope='module')
def published(size_pair, baseline, inputs, session):
    expected=durable(baseline)|{CP:session.expected(inputs[0])}
    m=Compact(size_pair[0],baseline,inputs[0],expected)
    m.uc.mem_write(0x24000000,b'\xa5'*0x40000)
    m.boot(0)
    assert m.publish_result()[0]==SUCCESS and m.frozen.files==expected
    stack=bytes(m.uc.mem_read(0x24000000,0x40000))
    first=next(i for i,b in enumerate(stack) if b!=0xa5)
    m.observed_stack_bytes=len(stack)-first
    m.size_offer=m.publish_result()[1]
    return m


@pytest.fixture(scope='module')
def cp_image():
    return peer_build('CP')


@pytest.fixture
def tx(published):
    # Distinct mapped state per scenario; no protocol operation can reset it.
    link=BoundTransport(published)
    before=bytes(published.uc.mem_read(BUFFER,8448))
    yield link
    assert bytes(published.uc.mem_read(BUFFER,8448))==before
    assert published.publish_result()==(SUCCESS,published.size_offer)
    published.uc.mem_unmap(LINK_STORAGE,65536)


def endpoints(tx,cp_image,m,now=100,budget=60):
    rx=Transport(cp_image,m.identity)
    assert tx.u is m.uc and tx.init(now,budget)==BIND and rx.init(now,budget)==WAIT
    assert tx.call('bind',BUFFER+5756,SIZE,now)==SEND
    return rx


def test_all_transport_entries_in_the_size_qualified_elf(tx,cp_image,published,adapters,record_property):
    m=published
    rx=endpoints(tx,cp_image,m)
    for i in range(PARTS):
        round_trip(tx,rx,(m.identity,m.size_offer),i,101+i)
    assert tx.state()==(SENT,12) and rx.take(114)==(TAKEN,m.size_offer)
    assert tx.call('tick',115)==SPENT and tx.call('stop')==SPENT
    assert tx.init(116)==SPENT and tx.emit(117)==(SPENT,None)
    assert set(tx.calls)==set(tx.image.entries)
    reader=Adapter(adapters[1],m.identity)
    assert reader.choose(m.identity,m.size_offer,m.reference)==SUCCESS
    assert 0<m.observed_stack_bytes<0x40000
    allocation=[e['length'] for e in m.events if e['op']=='mmap']
    assert allocation==[33812912]
    assert [e['length'] for e in m.events if e['op']=='munmap']==allocation
    record(record_property,'complete-transport',m,entries=sorted(set(tx.calls)),
        frame_count=12,receipt_count=12,offer_bytes=2688,
        transaction_mapping_bytes=allocation[0],transaction_context_bytes=258480,
        observed_worker_stack_written_bytes=m.observed_stack_bytes,
        configured_worker_stack_bytes=0x40000,platform_stack_bound=None)


@pytest.mark.parametrize('kind',['short','oversize','empty','damaged','tag','boot','owner',
                                 'generation','seq','shape','crc-id','repeat'])
@pytest.mark.parametrize('path',['data','ack'])
def test_bad_frame_is_terminal_in_complete_elf(tx,cp_image,published,kind,path,record_property):
    m=published
    rx=endpoints(tx,cp_image,m)
    first,reply=round_trip(tx,rx,(m.identity,m.size_offer),0,101)
    status,second=tx.emit(102)
    assert status==WAIT
    if path=='ack':
        assert rx.feed(second,102)==SEND
        result,second=rx.emit(102)
        assert result==WAIT
        first=reply
    active=tx if path=='ack' else rx
    bad={'short':second[:-1],'oversize':second+b'\0','empty':b'',
         'damaged':damage(second,28,recount=False),'repeat':first}
    for i,name in enumerate(('tag','boot','owner','generation','seq','shape','crc-id')):
        bad[name]=damage(second,4*i)
    assert active.feed(bad[kind],103)==REJECTED
    assert active.feed(second,104)==SPENT and active.emit(105)==(SPENT,None)
    if path=='data':
        assert rx.take(106)==(SPENT,None)
        assert tx.call('tick',160)==TIMEOUT
    else:
        assert tx.call('tick',160)==SPENT
    record(record_property,'bad-frame',m,path=path,reason=kind,
           ap_entries=sorted(set(tx.calls)),ap_phase=tx.state()[0])


@pytest.mark.parametrize('case',['v6','v7','v8r1','v8r3','size','tag','count','owner',
                               'mask','reserved14','reserved15','crc','short','long'])
def test_r2_envelope_checks_remain_terminal(tx,published,case,record_property):
    m=published
    blob=bytearray(m.size_offer)
    fields={'v6':(32,6),'v7':(32,7),'v8r1':(72,1),'v8r3':(72,3),
            'size':(4,2684),'tag':(0,7),'count':(20,70),'owner':(12,99),
            'mask':(76,64),'reserved14':(80,1),'reserved15':(84,1)}
    if case in fields:
        struct.pack_into('<I',blob,*fields[case])
        blob[-4:]=struct.pack('<I',crc32(blob[:-4]))
    elif case=='short':
        blob.pop()
    elif case=='long':
        blob.append(0)
    else:
        blob[-1]^=1
    assert tx.init(100)==BIND and tx.bind(bytes(blob),101)==REJECTED
    assert tx.bind(m.size_offer,102)==SPENT and tx.emit(103)==(SPENT,None)
    record(record_property,'bad-envelope',m,reason=case)


@pytest.mark.parametrize('at',[0,1,6,11])
def test_cancel_and_early_consumer_never_revive(tx,cp_image,published,at,record_property):
    m=published
    rx=endpoints(tx,cp_image,m)
    for i in range(at):
        round_trip(tx,rx,(m.identity,m.size_offer),i,100+i)
    assert rx.take(113)==(REJECTED,None)
    old=tx.emit(114)[1]
    assert old is not None and rx.feed(old,114)==SPENT and rx.init(114)==SPENT
    assert tx.call('stop')==RESET and tx.init(114)==SPENT
    assert tx.call('stop')==SPENT and tx.emit(115)==(SPENT,None)
    assert tx.call('tick',160)==SPENT
    record(record_property,'cancel',m,arrived=at)


@pytest.mark.parametrize('now',[160,161,99,115])
def test_deadline_never_renews_after_progress(tx,cp_image,published,now,record_property):
    m=published
    rx=endpoints(tx,cp_image,m)
    for i in range(PARTS-1):
        round_trip(tx,rx,(m.identity,m.size_offer),i,105+i*5)
    assert tx.call('tick',now)==TIMEOUT
    assert tx.call('tick',159)==SPENT and tx.emit(159)==(SPENT,None)
    assert tx.init(200)==SPENT and tx.call('stop')==SPENT
    record(record_property,'deadline',m,now=now)


def test_wrapping_clock_and_lost_final_ack(tx,cp_image,published,record_property):
    m=published
    start=(1<<32)-8
    rx=endpoints(tx,cp_image,m,start,20)
    for i in range(PARTS-1):
        round_trip(tx,rx,(m.identity,m.size_offer),i,start+i)
    status,last=tx.emit(start+11)
    assert status==WAIT and rx.feed(last,start+11)==SEND
    status,ack=rx.emit(start+11)
    assert status==READY and rx.take(start+12)==(TAKEN,m.size_offer)
    assert tx.call('tick',start+20)==TIMEOUT
    assert tx.feed(ack,start+21)==SPENT and tx.state()==(TIMEOUT,11)
    record(record_property,'lost-final-ack',m,received=12,confirmed=11)


def test_frame_receipts_do_not_guarantee_consumer_deadline(tx,cp_image,published,record_property):
    m=published
    start=(1<<32)-8
    rx=endpoints(tx,cp_image,m,start,20)
    for i in range(PARTS):
        round_trip(tx,rx,(m.identity,m.size_offer),i,start+i)
    assert tx.state()==(SENT,12) and rx.state()==(READY,12)
    assert rx.take(start+20)==(TIMEOUT,None) and rx.take(start+21)==(SPENT,None)
    assert tx.init(start+21)==SPENT and tx.state()==(SENT,12)
    record(record_property,'sent-before-consumer-timeout',m,confirmed=12,consumer_entered=False)


@pytest.mark.parametrize('at',[0,5,11])
def test_frame_crc_does_not_replace_complete_offer_validation(tx,cp_image,published,at,record_property):
    m=published
    rx=endpoints(tx,cp_image,m)
    for i in range(PARTS):
        status,frame=tx.emit(101+i)
        assert status==WAIT
        if i==at:
            frame=damage(frame,100)
        result=rx.feed(frame,101+i)
        if i==PARTS-1:
            assert result==REJECTED
        else:
            assert result==SEND and tx.feed(rx.emit(101+i)[1],101+i)==SEND
    assert rx.emit(114)==(SPENT,None) and rx.take(114)==(SPENT,None)
    assert tx.call('tick',160)==TIMEOUT
    record(record_property,'complete-offer-refused',m,altered_frame=at)


@pytest.mark.parametrize('at',[0,1,6,11])
def test_new_generation_requires_fresh_worker_and_protocol_state(
        tx,cp_image,published,size_pair,baseline,inputs,session,at,record_property):
    m=published
    rx=endpoints(tx,cp_image,m)
    first=tx.emit(100)[1]
    if at:
        assert rx.feed(first,100)==SEND and tx.feed(rx.emit(100)[1],100)==SEND
        for i in range(1,at):
            round_trip(tx,rx,(m.identity,m.size_offer),i,100+i)
    for endpoint in (tx,rx):
        assert endpoint.call('stop')==RESET and endpoint.init(120)==SPENT
    assert rx.feed(first,121)==SPENT and rx.take(121)==(SPENT,None)
    key=replace(m.identity,boot=m.identity.boot+1,generation=m.identity.generation+1)
    stale=Transport(cp_image,key)
    assert stale.init(122)==WAIT and stale.feed(first,123)==REJECTED
    assert stale.take(124)==(SPENT,None)
    expected=durable(baseline)|{CP:session.expected(inputs[0])}
    next_machine=Compact(size_pair[0],baseline,inputs[0],expected,
                         key=(key.boot,key.owner,key.generation))
    next_machine.boot(0)
    assert next_machine.publish_result()[0]==SUCCESS
    next_machine.size_offer=next_machine.publish_result()[1]
    fresh=BoundTransport(next_machine)
    next_peer=endpoints(fresh,cp_image,next_machine)
    for i in range(PARTS):
        round_trip(fresh,next_peer,(key,next_machine.size_offer),i,101+i)
    assert next_peer.take(114)==(TAKEN,next_machine.size_offer)
    record(record_property,'new-generation',next_machine,prior_arrived=at,old_frame_refused=True)


@pytest.mark.parametrize('bad',['boot','owner','generation','zero-budget','half-budget',
                               'max-budget','stop-empty','out-empty','out-before-bind','null-id'])
def test_identity_budget_and_order_checks(tx,published,bad,record_property):
    key=published.identity
    if bad in ('boot','owner','generation'):
        tx.u.mem_write(LINK_STORAGE+8192,replace(key,**{bad:0}).packed())
        status=tx.init(0)
    elif bad.endswith('budget'):
        status=tx.init(0,{'zero-budget':0,'half-budget':1<<31,'max-budget':0xffffffff}[bad])
    elif bad=='null-id':
        status=tx.call('init',0,0,60)
    elif bad=='stop-empty':
        status=tx.call('stop')
        assert status==RESET
    elif bad=='out-empty':
        status=tx.emit(0)[0]
    else:
        assert tx.init(0)==BIND
        status=tx.emit(0)[0]
    assert status==(RESET if bad=='stop-empty' else REJECTED)
    assert tx.init(1)==SPENT
    record(record_property,'identity-order',published,violation=bad)


@pytest.mark.parametrize('offset',[0,1,2,3,7])
def test_unaligned_input_output_buffers_remain_exact(tx,cp_image,published,offset,record_property):
    m=published
    rx=endpoints(tx,cp_image,m)
    pointer=LINK_STORAGE+0x7000+offset
    for i in range(PARTS):
        tx.u.mem_write(pointer-1,b'\xa5'*258)
        assert tx.call('out',pointer,256,101+i)==WAIT
        frame=bytes(tx.u.mem_read(pointer,256))
        assert tx.u.mem_read(pointer-1,1)==tx.u.mem_read(pointer+256,1)==b'\xa5'
        assert rx.feed(frame,101+i)==SEND
        status,ack=rx.emit(101+i)
        assert status==(READY if i==11 else WAIT)
        tx.u.mem_write(pointer-1,b'\xa5'+ack+b'\xa5')
        before=bytes(tx.u.mem_read(pointer-1,34))
        assert tx.call('in',pointer,32,101+i)==(SENT if i==11 else SEND)
        assert bytes(tx.u.mem_read(pointer-1,34))==before
    assert rx.take(114)==(TAKEN,m.size_offer) and tx.state()==(SENT,12)
    record(record_property,'unaligned',m,offset=offset,frame_count=12)

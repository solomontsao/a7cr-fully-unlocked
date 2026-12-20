"""Exact path compression and one callback for recovery, guard and handoff."""
import json
from unittest.mock import patch

import pytest
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_X30, UC_ARM64_REG_SP, UC_ARM64_REG_PC

from sd260_boot_support import baseline
from sd260_compact_support import compact_pair, paths, Compact, BoundTransport, transport_variants
from sd260_guard_support import EXPIRED, STOP_NEW, STOP_STAGING, STOP_DELIVERY, CLAIMED
from sd260_handoff import Adapter, adapters, consume, SUCCESS, DECLINED
from sd260_session import sha
from sd260_transport import Transport,build as transport_build,BIND,SEND,WAIT,SENT,TAKEN,SPENT,SIZE
from sd260_linked import BUFFER
from test_sd260_boot_recovery import changed, recovered_before_card
from test_sd260_integrated import inputs, session, worker
from test_sd260_restart import interrupted_commit, assert_targets
from test_sd_native_transaction import CP, CP_STAGE, JOURNAL, durable, transaction_events
from test_sd260_transport import round_trip
from tools.sd_lut.runtime import sd260_compact


def repeat(m):
    before=len(m.events)
    old=m.publish_result()
    cpu=m.uc
    cpu.reg_write(UC_ARM64_REG_X0,0)
    cpu.reg_write(UC_ARM64_REG_X30,0x30000000)
    cpu.reg_write(UC_ARM64_REG_SP,0x24040000-16)
    cpu.emu_start(m.created[0],0x30000000,count=10000)
    assert cpu.reg_read(UC_ARM64_REG_PC)==0x30000000
    assert len(m.events)==before and m.publish_result()==old
    assert m.trace.count('guard_worker')==1


def test_paths_and_budget(compact_pair,record_property):
    packed,flat=compact_pair
    compact=paths(packed[0])
    original=paths(flat[0])
    names,_=sd260_compact.language_names()
    expected=[]
    for i,name in enumerate((*names,'image_00_32_IPSX.uxc','image_01_32_IPSX.uxc','cpapp-b.bin')):
        for kind in range(3):
            if i==70 and kind:
                value='/usr/share/app/.a7cr-sync2-cp.'+('stage' if kind==1 else 'back')
            else:
                value=('/cp/' if i==70 else '/usr/share/app/')+('.' if kind else '')+name
                if kind:
                    value+='.a7s2-'+('stage' if kind==1 else 'back')
            expected.append(value.encode('ascii')+b'\0')
    assert compact==original==expected and len(set(compact))==213
    assert flat[1]['margin']<0<packed[1]['margin']
    assert 0<packed[1]['code_bytes']<flat[1]['code_bytes']
    record_property('compact_paths',json.dumps(dict(compact=packed[1],flat=flat[1],
        count=len(compact),paths_sha256=sha(b''.join(compact)),
        saved_bytes=flat[1]['code_bytes']-packed[1]['code_bytes'],
        bounded_buffer=180,reference_page_unmapped=True,hardware=False),sort_keys=True))


@pytest.mark.parametrize('problem',['duplicate','missing','wrong-type'])
def test_unique_source_composition(problem):
    if problem=='wrong-type':
        with pytest.raises(TypeError):
            sd260_compact.worker_source(compact=1)
        return
    source=sd260_compact.guarded_source()
    needle='extern __attribute__((visibility("hidden"))) const char a7cr_languages[68][42];'
    assert source.count(needle)==1
    source=source.replace(needle,needle*2 if problem=='duplicate' else '')
    with patch.object(sd260_compact,'guarded_source',return_value=source):
        with pytest.raises(ValueError):
            sd260_compact.worker_source()


@pytest.fixture(scope='module')
def all_changed(worker,baseline,changed):
    return durable(worker(baseline,changed,changes=71))


@pytest.fixture(scope='module')
def interrupted(compact_pair,baseline,changed):
    def factory(files,raw,**options):
        return Compact(compact_pair[0],files,raw,durable(baseline),**options)
    return {n:interrupted_commit(factory,baseline,changed,n) for n in (False,True)}


@pytest.mark.parametrize('case',['unchanged','clear','all','rollback','marked'])
def test_complete_callback_publishes_exact_frozen_set(
        compact_pair,baseline,inputs,session,changed,all_changed,interrupted,adapters,
        case,record_property):
    raw=changed if case in ('all','marked') else inputs[int(case=='clear')]
    expected=all_changed if raw==changed else durable(baseline)|{CP:session.expected(raw)}
    initial=interrupted[case=='marked'] if case in ('rollback','marked') else baseline
    m=Compact(compact_pair[0],initial,raw,expected)
    log=m.boot(0,retry=case=='rollback')
    assert durable(m.files)==m.frozen.files==expected
    assert m.guard.returned==1 and m.guard.status==0 and m.guard.decision==CLAIMED
    assert m.publish_result()[0]==SUCCESS
    packet=m.publish_result()[1]
    assert packet[8:-4]==m.frozen.manifest(m.identity)==m.reference
    assert m.trace==['a7cr_sync_entry','lab_acquire','ho_run','guarded_callback',
                     'guard_worker','lab_capture','sd260_guard_claim','ho_publish']
    assert not m.control('claim') and m.control('cancel')==CLAIMED
    assert JOURNAL not in m.files and m.usr_ro
    assert log['changed_targets']=={'unchanged':0,'clear':1,'all':71,'rollback':0,'marked':0}[case]
    if case in ('rollback','marked'):
        recovered_before_card(m)
        assert bool([e for e in m.events if e['op']=='after_pwrite'])==(case=='rollback')
    if raw==changed:
        assert_targets(m,baseline,raw,session)
    c=Adapter(adapters[1],m.identity)
    assert c.choose(m.identity,packet,m.reference)==SUCCESS
    repeat(m)
    frame={}
    if case in ('all','rollback'):
        frame=consume(session,adapters,m.identity,packet,m.frozen)
        assert frame['bin_sha256']==sha(raw) and not frame['full_reset']
    m.record_compact(record_property,'complete-'+case,changed=log['changed_targets'],
                     cp_choice=True,repeat_ignored=True,frame=frame)


@pytest.mark.parametrize('at',['before','read','stage','live','capture'])
def test_deadline_never_publishes_after_revocation(
        compact_pair,baseline,inputs,session,at,record_property):
    seen=[]
    expected=durable(baseline)
    if at=='capture':
        expected[CP]=session.expected(inputs[1])
    def fault(m,e):
        if seen:
            return
        match=(at=='read' and e['op']=='sd_read' and e['offset']==0 or
               at=='stage' and e['op']=='after_write' and e['path']==CP_STAGE or
               at=='live' and e['op']=='after_pwrite' and e['path']==CP)
        if match:
            decision=STOP_NEW if at=='read' else STOP_STAGING
            assert m.control('cancel')==decision and not m.guard.returned
            seen.append(decision)
    m=Compact(compact_pair[0],baseline,inputs[1],expected,fault=fault,capture_cancel=at=='capture')
    if at=='before':
        assert m.control('cancel')==STOP_NEW
    log=m.boot(0 if at=='capture' else EXPIRED)
    assert m.guard.returned==1 and m.guard.decision=={
        'before':STOP_NEW,'read':STOP_NEW,'stage':STOP_STAGING,'live':STOP_STAGING,'capture':STOP_DELIVERY}[at]
    assert durable(m.files)==expected==m.frozen.files and m.frozen.manifest(m.identity)==m.reference
    assert m.publish_result()==(DECLINED,None) and 'ho_publish' not in m.trace
    assert m.trace.count('lab_capture')==m.trace.count('guard_worker')==1
    assert not m.control('claim') and JOURNAL not in m.files
    if at in ('read','stage','live'):
        assert len(seen)==1
    if at in ('before','read'):
        assert not transaction_events(m)
    if at=='live':
        assert len([e for e in m.events if e['op']=='after_pwrite'])==2
    repeat(m)
    m.record_compact(record_property,'cancel-'+at,returned_status=log['final_status'],
                     reference_matches=True,repeat_ignored=True)


@pytest.mark.parametrize('problem',['no-snapshot','bad-record','wrong-ref'])
def test_claimed_guard_does_not_override_snapshot_validation(
        compact_pair,baseline,inputs,session,problem,record_property):
    actual=durable(baseline)|{CP:session.expected(inputs[1])}
    reference=dict(actual)
    if problem=='wrong-ref':
        reference[CP]=bytes([reference[CP][0]^1])+reference[CP][1:]
    m=Compact(compact_pair[0],baseline,inputs[1],reference,mode=problem)
    m.boot(0)
    assert durable(m.files)==actual and m.guard.decision==CLAIMED
    assert m.publish_result()==(DECLINED,None) and m.trace[-1]=='ho_publish'
    assert m.trace.count('guard_worker')==m.trace.count('lab_capture')==1
    assert not m.control('claim')
    repeat(m)
    m.record_compact(record_property,'reject-'+problem,snapshot_refused=True,repeat_ignored=True)


@pytest.mark.parametrize('mode',['missing','wrong-owner'])
@pytest.mark.parametrize('marked',[False,True])
def test_missing_delivery_context_still_recovers_prior_journal(
        compact_pair,baseline,inputs,interrupted,all_changed,mode,marked,record_property):
    expected=all_changed if marked else durable(baseline)
    m=Compact(compact_pair[0],interrupted[marked],inputs[1],expected,mode=mode)
    log=m.boot(EXPIRED)
    assert log['initial_recovery_status']==0 and not log['changed_targets']
    assert durable(m.files)==expected and JOURNAL not in m.files
    assert m.guard.returned and m.guard.decision==STOP_NEW and not m.control('claim')
    assert not m.sd_scans and not any(e['op'].startswith('sd_') for e in m.events)
    assert m.frozen is None and m.publish_result()[1] is None
    assert m.trace==['a7cr_sync_entry','lab_acquire','guarded_callback','guard_worker']
    repeat(m)
    m.record_compact(record_property,'no-context-'+mode+'-'+str(marked),
                     prior_committed=marked,no_sdk=True,recovered=True,repeat_ignored=True)


@pytest.mark.parametrize('lto',[False,True])
def test_transport_entries_in_same_elf_replay_exact_published_offer(
        transport_variants,baseline,inputs,session,adapters,lto,record_property):
    built=transport_variants[int(lto)]
    expected=durable(baseline)|{CP:session.expected(inputs[0])}
    m=Compact(built,baseline,inputs[0],expected)
    log=m.boot(0)
    assert log['changed_targets']==0 and m.publish_result()[0]==SUCCESS
    packet=m.publish_result()[1]
    assert m.guard.decision==CLAIMED and m.frozen.files==expected
    tx=BoundTransport(m)
    rx=Transport(transport_build('CP'),m.identity)
    assert tx.u is m.uc and tx.init(100,60)==BIND and rx.init(100,60)==WAIT
    # Bind the actual publisher buffer; Python never copies an offer into AP.
    assert tx.call('bind',BUFFER+5756,SIZE,100)==SEND
    for i in range(12):
        round_trip(tx,rx,(m.identity,packet),i,101+i)
    assert tx.state()==(SENT,12) and rx.take(114)==(TAKEN,packet)
    assert tx.call('tick',115)==SPENT and tx.call('stop')==SPENT
    assert tx.init(116)==SPENT and tx.emit(117)==(SPENT,None)
    assert set(tx.calls)==set(tx.image.entries)
    assert m.guard.decision==CLAIMED and m.publish_result()==(SUCCESS,packet)
    c=Adapter(adapters[1],m.identity)
    assert c.choose(m.identity,packet,m.reference)==SUCCESS
    repeat(m)
    assert paths(built[0])==paths(transport_variants[int(not lto)][0])
    m.record_compact(record_property,'transport-lto-'+str(lto),cp_choice=True,
                     all_transport_entries_executed=sorted(set(tx.calls)),
                     frame_count=12,receipt_count=12,data_bytes=3072,ack_bytes=384,
                     same_elf=True,code_budget_fits=built[1]['margin']>=0,
                     host_transport_storage_bytes=2724)

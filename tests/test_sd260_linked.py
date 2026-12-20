"""One factory callback includes AP work and the post-return decision."""
import json

import pytest
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_X30, UC_ARM64_REG_SP, UC_ARM64_REG_PC

from sd260_boot_support import baseline, SD_LOG
from sd260_handoff import Adapter, Id, consume, SUCCESS, DECLINED, SPENT
from sd260_linked import Joined, link
from sd260_session import sha
from test_sd260_boot_recovery import changed, recovered_before_card
from test_sd260_integrated import inputs, session, worker
from test_sd260_restart import assert_targets, interrupted_commit
from test_sd_native_contract import package
from test_sd_native_transaction import BIN, BIN7, CP, JOURNAL, durable
from tools.native_recipe.colour_handoff import build

FLOW = ['a7cr_sync_entry','lab_acquire','ho_run','colour_work','lab_capture','ho_publish']


@pytest.fixture(scope='module')
def pair(tmp_path_factory):
    folder = tmp_path_factory.mktemp('joined')
    _, control = link(folder, False)
    elf, info = link(folder, True)
    return elf, control, info, (None,build('CP'))


def mark(record_property, pair, **fields):
    record_property('linked', json.dumps(dict(control=pair[1], joined=pair[2],
        synthetic_cp_descriptor=True, camera_io=False, platform_ipc=False, hardware_ack=False,
        host_service_bytes=8448, installable=False, **fields), sort_keys=True))


def test_combined_budget(pair, record_property):
    assert pair[1]['margin'] < 0 < pair[2]['margin']
    mark(record_property, pair, ceiling=32768)


def again(m):
    """Replay the exact queued callback on the same CPU."""
    m.uc.reg_write(UC_ARM64_REG_X0,0)
    m.uc.reg_write(UC_ARM64_REG_SP,0x24040000-16)
    m.uc.reg_write(UC_ARM64_REG_X30,0x30000000)
    m.uc.emu_start(m.created[0],0x30000000,count=10000)
    assert m.uc.reg_read(UC_ARM64_REG_PC)==0x30000000


@pytest.mark.parametrize('route',['steady','before','after','change','clear'])
def test_queued_decision_and_cp(pair, baseline, inputs, session, changed, worker, route, record_property):
    elf, _, _, cp = pair
    key = Id(boot=30, generation=7)
    initial = baseline
    if route in ('before','after'):
        def factory(files, raw, **opts):
            return Joined(elf, Id(boot=29, generation=6), files, raw, durable(baseline), **opts)
        initial = interrupted_commit(factory, baseline, changed, route=='after')
    raw = changed if route in ('after','change') else inputs[int(route=='clear')]
    expected = (durable(worker(baseline,changed,changes=71)) if raw==changed
                else durable(baseline) | {CP:session.expected(raw)})
    m = Joined(elf, key, initial, raw, expected)
    log = m.boot(0,retry=route=='before')
    assert m.events_cpu==FLOW and m.state_words()==(1,1,1)
    status, packet = m.result()
    assert status==SUCCESS and packet[8:-4]==m.reference and m.frozen.files==expected
    assert JOURNAL not in m.files
    if route in ('before','after'):
        recovered_before_card(m)
        writes = [e for e in m.events if e['op']=='after_pwrite']
        assert bool(writes)==(route=='before') and not log['changed_targets']
        assert all(e['path']==CP for e in writes)
    if raw==changed:
        assert_targets(m,baseline,changed,session)
    old = len(m.events)
    again(m)
    assert len(m.events)==old and m.events_cpu==FLOW+FLOW[:3] and m.result()==(status,packet)
    row = consume(session,cp,key,packet,m.frozen,parameter=0 if route=='clear' else 21)
    assert row['full_reset']==(route=='clear') and row['manifest_sha256']==sha(m.reference)
    mark(record_property,pair,route=route,flow=m.events_cpu,changed=log['changed_targets'],
         packet_bytes=len(packet),**row)


@pytest.mark.parametrize('mode,status', [
    ('v6',-90),('v7',-90),('v8r1',-90),('v8r3',-90),('absent',-130),
    ('no-snapshot',0),('wrong-ref',0),('restore',-184)])
def test_worker_result_or_capture_refused(pair, baseline, inputs, session, mode, status, record_property):
    key = Id()
    raw = {'v6':BIN, 'v7':BIN7, 'absent':None, 'restore':inputs[1]}.get(mode,inputs[0])
    if mode.startswith('v8r'):
        raw = package(int(mode[-1]))
    def fault(m,e):
        if mode=='restore' and e['op']=='mount' and e['flags'] & 1:
            return -16
    expected = durable(baseline)
    if mode=='restore':
        expected[CP] = session.expected(raw)
    if mode=='wrong-ref':
        expected[CP] = b'other'
    m = Joined(pair[0],key,baseline,raw,expected,mode,sd_present=mode!='absent',fault=fault)
    m.launch()
    result = m.run_created_worker()
    assert result['status']==status and not m.crc_calls and not m.sd_handles
    assert m.events_cpu==FLOW and m.state_words()==(1,1,1)
    assert m.result()==(DECLINED,None)
    assert m.usr_ro==(mode!='restore')
    if mode=='restore':
        assert SD_LOG not in m.sd_files and JOURNAL not in m.files
        assert m.frozen.files==expected and m.frozen.manifest(key)==m.reference
    else:
        assert durable(m.files)==durable(baseline)
    old = len(m.events)
    again(m)
    assert m.events_cpu==FLOW+FLOW[:3] and m.result()==(DECLINED,None) and len(m.events)==old
    c = Adapter(pair[3][1],key)
    assert c.choose(key,None,None)==DECLINED and c.choose(key,None,None)==SPENT
    mark(record_property,pair,refusal=mode,status=status,flow=m.events_cpu,
         writable_after_return=not m.usr_ro,replayed_worker=False,custom_entry=False)


@pytest.mark.parametrize('mode,n',[('missing',2),('other-owner',3)])
def test_no_boot_provider_or_wrong_owner(pair,baseline,inputs,mode,n,record_property):
    m = Joined(pair[0],Id(),baseline,inputs[0],durable(baseline),mode)
    m.launch()
    old = len(m.events)
    again(m)
    assert len(m.events)==old and m.events_cpu==FLOW[:n] and m.state_words()==(0,0,0)
    assert m.result()==(0,None) and durable(m.files)==durable(baseline)
    mark(record_property,pair,refusal=mode,flow=m.events_cpu,worker_started=False)

"""Actual R2 worker instructions with declared file and media inputs in RAM."""
from copy import deepcopy
import json
import struct
import pytest

from sd260_boot_support import baseline
from sd260_firstframe_stream import SingleDrive, build, sample
from sd260_guard_support import CELL, EXPIRED, STOP_NEW, KEY
from sd260_handoff import DECLINED, SUCCESS
from sd260_session import sha
from sd260_size_support import paths
from test_sd260_integrated import inputs, session
from test_sd_native_transaction import CP, JOURNAL, durable, transaction_events
from tools.sd_lut.runtime import firstframe_stream as reader


@pytest.fixture(scope='module')
def builds(tmp_path_factory):
    return [build(tmp_path_factory.mktemp('single-volume'),lto) for lto in (False,True)]


def report(record_property, m, status, case, **extra):
    calls=[e for e in m.events if e['op'].startswith('sd_')]
    names=[x['op'] for x in calls]
    opens,reads,closes=(names.count(k) for k in ('sd_open','sd_read','sd_close'))
    assert opens<=3 and reads<=192 and closes<=1 and sum([opens,reads,closes])==len(calls)
    assert m.stamp==len(calls)*4
    assert set(e['path'] for e in calls)<= {m.sd_drive+':/A7CR6.BIN'}
    assert names==['sd_open']*opens+['sd_read']*reads+['sd_close']*closes
    assert not m.fds and not m.sd_handles and m.usr_ro
    m.no_log()
    decision,data=m.publish_result()
    if not status:
        assert decision==SUCCESS and data and len(data)==2688 and m.guard.bin_close==0
    else:
        assert (decision,data)==(DECLINED,None) and 'ho_publish' not in m.trace
        assert not m.control('claim')
    assert m.guard.returned and m.guard.status==status
    record_property('firstframe_stream_reader',json.dumps(dict(
        case=case,status=status,opens=opens,reads=reads,closes=closes,
        bytes_observed=m.sd_pos,requested_bytes=sum(e['requested'] for e in calls if e['op']=='sd_read'),
        offered=bool(data),ap_sha256=m.code['sha256'],raw_close=m.guard.bin_close,
        attempts=m.sd_scans,request_sleep_ns=m.virtual_ns,call_stamp=m.stamp,
        files=len(durable(m.files)),host_media_snapshot=True,format=8,revision=2,
        camera_io=False,hardware_receipt=False,installable=False,**extra),sort_keys=True))


def test_layout(builds, record_property):
    assert paths(builds[0][0])==paths(builds[1][0])
    for _,r in builds:
        assert r['external_guard_bytes']==40 and r['margin']>0
        assert r['margin']+r['code_bytes']==32768 and len(r['retained_entries'])==15
        assert not r['extra_allocated_bytes'] and not r['bss_bytes']
        assert not r['installable'] and not r['camera_bindings_verified']
    record_property('firstframe_stream_builds',json.dumps([dict(
        code_bytes=r['code_bytes'],margin=r['margin'],sha256=r['sha256'],
        external_guard_bytes=40,entries=15,camera_bindings_verified=False)
        for _,r in builds],sort_keys=True))


@pytest.mark.parametrize('volume,sleeps,lto', [('A',0,False),('Y',2,False),('Z',1,True)])
def test_select_only_one_volume(builds, baseline, inputs, session, record_property, volume,sleeps,lto):
    expected=durable(baseline)|{CP:session.expected(inputs[1])}
    m=SingleDrive(builds[lto],deepcopy(baseline),inputs[1],expected,drive=volume,
                  media=sample(KEY,volume),sd_ready_after_scans=sleeps)
    log=m.boot(0)
    assert m.sd_scans==1+sleeps and m.virtual_ns==sleeps*1_000_000_000
    assert sum(e['op']=='sd_read' for e in m.events)==26
    assert log['changed_targets']==1 and durable(m.files)==expected
    assert m.frozen.files==expected
    report(record_property,m,0,'reset-'+volume,drive=volume,delayed_opens=sleeps)


@pytest.mark.parametrize('case,expected,opens', [
    ('unconfirmed',reader.NO_ROUTE,0),('bad-drive',reader.NO_ROUTE,0),
    ('missing-epoch',reader.NO_ROUTE,0),('empty',reader.OPEN_FAILED,3),
    ('failed',reader.OPEN_FAILED,3),('null-success',reader.UNCERTAIN,1),
    ('uncertain-error',reader.UNCERTAIN,1),
    ('expired',EXPIRED,1),('short',reader.READ_LIMIT,1),
    ('failed-close',-133,1),('short-close',reader.READ_LIMIT,1),
    ('truncated',-131,1),('excess',-132,1)])
def test_stop_conditions(builds,baseline,inputs,record_property,case,expected,opens):
    def fault(m,e):
        if e['op']=='sd_open':
            if case=='expired': m.cancel(STOP_NEW)
            if case=='failed': return -5
            if case=='null-success': return 0
            if case=='uncertain-error':
                m.uc.mem_write(m.reg(2),struct.pack('<Q',1))
                return -5
        if e['op']=='sd_read' and case in ('short','short-close'): return 1
        if e['op']=='sd_close' and case in ('failed-close','short-close'): return -5
    raw=inputs[0]
    if case=='truncated': raw=raw[:-1]
    if case=='excess': raw+=b'!'
    if case=='empty': raw=None
    m=SingleDrive(builds[0],deepcopy(baseline),raw,durable(baseline),
                  media=None if case=='unconfirmed' else sample(KEY),fault=fault)
    if case in ('bad-drive','missing-epoch'):
        m.uc.mem_write(CELL+reader.MEDIA_OFFSET,struct.pack('<I',ord('A') if case=='missing-epoch' else 0x140))
    m.boot(expected)
    assert m.sd_scans==opens and durable(m.files)==durable(baseline)
    assert not transaction_events(m) and JOURNAL not in m.files
    assert m.virtual_ns==(2_000_000_000 if opens==3 else 0)
    if case in ('short','short-close'): assert sum(e['op']=='sd_read' for e in m.events)==192
    if case in ('short-close','failed-close'): assert m.guard.bin_close==-5
    report(record_property,m,expected,case)


@pytest.mark.parametrize('version,revision',[(6,2),(7,2),(8,1),(8,3),(8,0)])
def test_header_stops_before_body(builds,baseline,inputs,record_property,version,revision):
    raw=bytearray(inputs[0])
    struct.pack_into('<I',raw,8,version)
    struct.pack_into('<I',raw,48,revision)
    m=SingleDrive(builds[0],deepcopy(baseline),bytes(raw),durable(baseline),media=sample(KEY))
    m.boot(-90)
    assert [e['requested'] for e in m.events if e['op']=='sd_read']==[64]
    assert not transaction_events(m) and durable(m.files)==durable(baseline)
    report(record_property,m,-90,'header-%d-%d'%(version,revision),
           input_version=version,input_revision=revision)


@pytest.mark.parametrize("cap,calls,status", [
    (1024,189,0), (1008,192,0), (1007,192,reader.READ_LIMIT),
])
def test_short_provider(builds,baseline,inputs,record_property,cap,calls,status):
    def service(m,e):
        if e["op"]=="sd_read":
            return cap

    m=SingleDrive(builds[0],deepcopy(baseline),inputs[0],durable(baseline),
                  media=sample(KEY), fault=service)
    m.boot(status)
    requests=[e["requested"] for e in m.events if e["op"]=="sd_read"]
    assert requests[:2]==[64,8192] and len(requests)==calls
    assert max(requests[2:])==1024 and (requests[-1]==1)==(not status)
    # At 1007 bytes per call the payload fits but the EOF proof does not.
    assert m.sd_pos==len(inputs[0])==191452
    assert durable(m.files)==durable(baseline) and not transaction_events(m)
    report(record_property,m,status,"cap-%d"%cap,cap=cap,eof_checked=not status)

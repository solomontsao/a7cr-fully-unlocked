"""Execute bounded SD retry and early-log cases on the compiled ARM64 worker.

All storage, Sony calls, and waits are modeled in memory. Fixture mode uses
hash-checked extracted resources and executes the worker's actual CRC code.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import struct
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(ROOT/'scripts')]
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import Machine,File,PowerCut,elf_languages,elf_code
from tools.sd_lut.runtime.oracle import Core
from tools.sd_lut.diagnostics import parse,NOT_REACHED,IN_PROGRESS
from test_sd_runtime import changed_bin,legacy_journal
from verify_sd_runtime_fixtures import read_fixture

TMP='/tmp/a7cr.sd-diagnostic'
RESULT='/tmp/a7cr.sync2.result'
JOURNAL='/usr/share/app/.a7cr-sync2.journal'
CASE_NAMES=frozenset({
 'bin_first_attempt','bin_second_attempt','bin_last_attempt','no_card_bounded',
 'bin_after_deadline_not_loaded','invalid_bin_no_retry','sd_read_failure_no_retry',
 'recovery_failure_no_retry','capacity_failure_no_retry','restore_failure_no_retry',
 'recovery_restored_before_wait','recovery_rechecked_after_wait','wait_eintr_then_success',
 'wait_eintr_exhausted','wait_error_stops','wait_invalid_remainder_stops',
 'missing_jiritsu_parent','tmp_logs_denied_nonfatal','tmp_log_eintr_bounded',
 'staged_snapshot_before_mount','staged_snapshot_before_bin',
 'staged_snapshot_before_preflight','staged_snapshot_before_commit','waiting_snapshot',
 'allocation_snapshot','mount_failure_sd_probe','no_bin_no_arbitrary_sd_log',
 'log_failure_does_not_change_transaction','readonly_mount_waits','rw_mount_waits',
 'sd_open_positive_error_bounded','result_is_not_stale',
})

def raw(files,paths):return {p:files[p].data for p in paths}
def mutation_trace(m):
    return [e for e in m.events if e['path'].startswith(('/usr','/cp'))]

def exercise(elf,files,core,*,accelerate_crc=True,output=None):
    names=elf_languages(elf)
    # The durable journal uses the worker's target order, not extraction JSON
    # order (the latter follows the source filesystem directory layout).
    paths=['/usr/share/app/'+names[i:i+42].split(b'\0',1)[0].decode('ascii') for i in range(0,len(names),42)]
    paths+=['/usr/share/app/image_00_32_IPSX.uxc','/usr/share/app/image_01_32_IPSX.uxc','/cp/cpapp-b.bin']
    assert set(paths)==set(files) and len(files)==71
    files={p:files[p] for p in paths};data=changed_bin(7);before=raw(files,files)
    expected={p:core.transform(p,b,data) for p,b in before.items()}
    cases=[]
    def run(name,source=files,bin_data=data,*,fault=None,expected_status=0,
            require_result=True,power_cut=False,**kw):
        snapshots=[]
        def observe(m,e):
            if e['op']=='after_write' and e['path']==TMP and len(m.files[TMP].data)==256:
                snapshot=m.files[TMP].data
                snapshots.append(parse(snapshot))
            return fault(m,e) if fault else None
        m=Machine(elf,names,source,bin_data,accelerate_crc=accelerate_crc,fault=observe,**kw)
        result=m.run(require_result=require_result)
        if power_cut:assert result.get('power_cut'),(name,result)
        else:
            assert result['status']==expected_status,(name,result)
            assert not m.sd_handles and not m.fds
        diagnostic=parse(m.files[TMP].data) if TMP in m.files and len(m.files[TMP].data)==256 else None
        if not power_cut and diagnostic:
            assert diagnostic['flags']['worker_finished']
            assert diagnostic['lifecycle']['state']=='finished'
            if require_result:assert diagnostic['final_status']==expected_status
        row={'name':name,'ok':True,'result':result,'diagnostic':diagnostic,
             'valid_stage_snapshots':len(snapshots)}
        cases.append(row)
        if output is not None and diagnostic:(output/(name+'.bin')).write_bytes(m.files[TMP].data)
        return m,diagnostic,snapshots

    success,d,_=run('bin_first_attempt')
    assert raw(success.files,files)==expected and d['lifecycle']['attempt_count']==1
    assert d['lifecycle']['wait_count']==0 and not [e for e in success.events if e['op']=='sleep']
    for label,delay in [('bin_second_attempt',1),('bin_last_attempt',30)]:
        m,d,_=run(label,sd_ready_after_scans=delay)
        life=d['lifecycle']
        assert (life['attempt_count'],life['wait_count'],life['bin_scan_count'])==(delay+1,delay,delay+1)
        assert life['requested_wait_ms']==m.virtual_ns//1_000_000==delay*1000
        assert raw(m.files,files)==expected
    for label,kw in [('no_card_bounded',{'sd_present':False}),
                     ('bin_after_deadline_not_loaded',{'sd_ready_after_scans':31})]:
        m,d,_=run(label,expected_status=-130,**kw)
        life=d['lifecycle']
        assert (life['attempt_count'],life['wait_count'],life['bin_scan_count'])==(31,30,31)
        assert len([e for e in m.events if e['op']=='sleep'])==30
        assert m.virtual_ns==30_000_000_000 and raw(m.files,files)==before
        assert not m.sd_files and not [e for e in m.events if e['op']=='mount']

    def read_fail(m,e):
        if e['op']=='sd_read':return -5
    for label,bin_data,kw,status in [
        ('invalid_bin_no_retry',data[:-1],{},-131),
        ('sd_read_failure_no_retry',data,{'fault':read_fail},-131),
        ('capacity_failure_no_retry',data,{'free_blocks':0},-190),
    ]:
        m,d,_=run(label,bin_data=bin_data,expected_status=status,**kw)
        assert d['lifecycle']['attempt_count']==1 and d['lifecycle']['wait_count']==0
        assert raw(m.files,files)==before
    bad=dict(files);bad[JOURNAL]=File(b'invalid journal',20001)
    m,d,_=run('recovery_failure_no_retry',bad,expected_status=-120)
    assert d['lifecycle']['attempt_count']==1 and d['lifecycle']['bin_scan_count']==0
    assert d['lifecycle']['wait_count']==0 and raw(m.files,files)==before
    assert not [e for e in m.events if e['op']=='sd_read']

    # A valid interrupted transaction needs actual recovery writes. The next
    # absent-card wait must occur only after restoration of the original mount.
    journal,old,new=legacy_journal(files,core,data)
    first=next(iter(files));back='/usr/share/app/.'+Path(first).name+'.a7s2-back'
    dirty=dict(files);dirty[first]=File(new[first],20002)
    dirty[back]=File(old[first],20003);dirty[JOURNAL]=File(journal,20004)
    waits=[]
    def recovered_wait(m,e):
        if e['op']=='sleep':
            assert m.usr_flags==m.initial_usr_flags
            assert JOURNAL not in m.files and raw(m.files,files)==before
            waits.append(e)
    m,d,_=run('recovery_restored_before_wait',dirty,sd_ready_after_scans=1,fault=recovered_wait)
    assert len(waits)==1 and raw(m.files,files)==expected
    sleep_index=next(i for i,e in enumerate(m.events) if e['op']=='sleep')
    assert len([e for e in m.events[:sleep_index] if e['op']=='mount'])==2
    assert any(e['op']=='open' and e['path']==JOURNAL for e in m.events[sleep_index+1:])

    def restore_fail(m,e):
        if e['op']=='mount' and e['flags']&1:return -5
    m,d,_=run('restore_failure_no_retry',dirty,sd_present=False,fault=restore_fail,expected_status=-184)
    assert d['primary_status']==-130 and d['restore_mount_status']==-182
    assert d['lifecycle']['attempt_count']==1 and d['lifecycle']['wait_count']==0
    assert raw(m.files,files)==before and not m.usr_ro

    def inject_journal_while_waiting(m,e):
        if e['op']=='sleep':m.files[JOURNAL]=File(b'foreign journal',20005)
    m,d,_=run('recovery_rechecked_after_wait',sd_ready_after_scans=1,
              fault=inject_journal_while_waiting,expected_status=-120)
    assert d['lifecycle']['attempt_count']==2 and d['lifecycle']['bin_scan_count']==1
    assert raw(m.files,files)==before and m.files[JOURNAL].data==b'foreign journal'

    interrupts=[]
    def one_interrupt(m,e):
        if e['op']=='sleep' and not interrupts:
            interrupts.append(e);m.uc.mem_write(e['remaining_address'],struct.pack('<qq',0,250_000_000));return -4
    m,d,_=run('wait_eintr_then_success',sd_ready_after_scans=1,fault=one_interrupt)
    assert d['lifecycle']['wait_interrupts']==1 and d['lifecycle']['last_wait_result']==0
    assert [e['requested_ns'] for e in m.events if e['op']=='sleep']==[1_000_000_000,250_000_000]
    assert d['lifecycle']['requested_wait_ms']==1000 and raw(m.files,files)==expected
    def always_interrupted(m,e):
        if e['op']=='sleep':return -4
    def wait_error(m,e):
        if e['op']=='sleep':return -22
    def invalid_remainder(m,e):
        if e['op']=='sleep':m.uc.mem_write(e['remaining_address'],struct.pack('<qq',2,0));return -4
    for label,fault,result,interrupt_count,calls in [
        ('wait_eintr_exhausted',always_interrupted,-4,4,4),
        ('wait_error_stops',wait_error,-22,0,1),
        ('wait_invalid_remainder_stops',invalid_remainder,-4,1,1),
    ]:
        m,d,_=run(label,sd_ready_after_scans=1,fault=fault,expected_status=-202)
        life=d['lifecycle'];assert life['last_wait_result']==result and life['wait_interrupts']==interrupt_count
        assert (life['attempt_count'],life['wait_count'],life['last_attempt_status'])==(1,1,-130)
        assert len([e for e in m.events if e['op']=='sleep'])==calls
        assert raw(m.files,files)==before and d['primary_status']==-130

    directories=('/','/usr','/usr/share','/usr/share/app','/cp','/proc','/proc/self','/tmp')
    m,d,_=run('missing_jiritsu_parent',directories=directories)
    assert RESULT in m.files and raw(m.files,files)==expected
    assert not [p for p in m.files if p.startswith('/tmp/jiritsu/')]
    assert not any(e['op']=='mkdir' for e in m.events)
    def deny_tmp(m,e):
        if e['op']=='open' and e['path'].startswith('/tmp/'):return -13
    m,d,_=run('tmp_logs_denied_nonfatal',fault=deny_tmp,require_result=False,expected_status=None)
    assert d is None and raw(m.files,files)==expected
    assert mutation_trace(m)==mutation_trace(success) and parse(m.sd_files['A:/A7CRSYN.LOG'])['final_status']==0
    def interrupted_tmp(m,e):
        if e['op']=='write' and e['path']==TMP:return -4
    m,_,_=run('tmp_log_eintr_bounded',fault=interrupted_tmp)
    opens=[e for e in m.events if e['op']=='open' and e['path']==TMP]
    writes=[e for e in m.events if e['op']=='write' and e['path']==TMP]
    assert len(writes)==4*len(opens) and raw(m.files,files)==expected

    stage_specs=[
        ('staged_snapshot_before_mount',1,lambda e:e['op']=='open' and e['path']=='/proc/self/mounts'),
        ('staged_snapshot_before_bin',3,lambda e:e['op']=='sd_open' and e['path']=='A:/A7CR6.BIN'),
        ('staged_snapshot_before_preflight',4,lambda e:e['op']=='read' and e['path']==first),
        ('staged_snapshot_before_commit',11,lambda e:e['op']=='rename' and e['path'].endswith('.a7s2-stage')),
    ]
    for label,stage,trigger in stage_specs:
        def stop(m,e):
            if trigger(e):raise PowerCut()
        m,d,snapshots=run(label,fault=stop,power_cut=True)
        assert snapshots and d['stages'][stage]['result']==IN_PROGRESS
        assert not d['flags']['worker_finished'] and d['lifecycle']['last_attempt_status']==IN_PROGRESS
        if stage==11:assert d['changed_targets']==sum(before[p]!=expected[p] for p in files)
    def stop_wait(m,e):
        if e['op']=='sleep':raise PowerCut()
    m,d,_=run('waiting_snapshot',sd_present=False,fault=stop_wait,power_cut=True)
    assert d['lifecycle']['state']=='waiting' and d['lifecycle']['last_attempt_status']==-130
    assert d['lifecycle']['last_wait_result']==IN_PROGRESS and m.usr_ro
    def stop_mmap(m,e):
        if e['op']=='mmap':raise PowerCut()
    m,d,_=run('allocation_snapshot',fault=stop_mmap,power_cut=True)
    assert d['stages'][0]['result']==IN_PROGRESS and d['lifecycle']['attempt_count']==0
    assert d['lifecycle']['bin_scan_count']==0 and not d['flags']['worker_finished']

    m,d,_=run('mount_failure_sd_probe',mount_data=b'invalid mount state\n',sd_drive='C',expected_status=-181)
    assert d['lifecycle']['bin_scan_count']==0 and d['lifecycle']['last_bin_open_result']==NOT_REACHED
    assert 'C:/A7CRSYN.LOG' in m.sd_files and 'A:/A7CRSYN.LOG' not in m.sd_files
    assert not [e for e in m.events if e['op'] in ('sd_read','mount')]
    m,d,_=run('no_bin_no_arbitrary_sd_log',bin_data=None,sd_drive='C',expected_status=-130)
    assert not m.sd_files
    assert [e['path'] for e in m.events if e['op']=='sd_open' and e['flags']!=1]==['A:/A7CRSYN.LOG']
    assert [d['sd_io'][key] for key in ('open_result','write_result','close_result')]==[-2,NOT_REACHED,NOT_REACHED]
    def deny_all_logs(m,e):
        if e['op']=='open' and e['path'].startswith('/tmp/'):return -13
        if e['op']=='sd_open' and e['path'].endswith('/A7CRSYN.LOG'):return -30
    m,_,_=run('log_failure_does_not_change_transaction',fault=deny_all_logs,require_result=False,expected_status=None)
    assert raw(m.files,files)==expected and mutation_trace(m)==mutation_trace(success)
    for label,flags in [('readonly_mount_waits',0xc11),('rw_mount_waits',0xc10)]:
        m,d,_=run(label,usr_flags=flags,sd_ready_after_scans=2)
        assert all(e['usr_flags']==flags for e in m.events if e['op']=='sleep')
        assert m.usr_flags==flags and raw(m.files,files)==expected
    def positive_error(m,e):
        if e['op']=='sd_open' and e['path'].endswith('/A7CR6.BIN'):return 7
    m,d,_=run('sd_open_positive_error_bounded',fault=positive_error,expected_status=-130)
    assert d['lifecycle']['last_bin_open_result']==7 and d['lifecycle']['attempt_count']==31
    assert raw(m.files,files)==before and set(m.sd_files)=={'A:/A7CRSYN.LOG'}
    stale=dict(files);stale[RESULT]=File(success.files[RESULT].data,20006)
    def deny_results(m,e):
        if e['op']=='open' and e['path'].endswith('/a7cr.sync2.result'):return -13
    m,d,_=run('result_is_not_stale',stale,fault=deny_results,require_result=False,expected_status=None)
    assert raw(m.files,files)==expected and m.files[RESULT].data==success.files[RESULT].data
    assert {c['name'] for c in cases}==CASE_NAMES and len(cases)==len(CASE_NAMES)
    return cases

def verify(fixtures,output,target_fixtures=None,worker=None):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    elf,library,compiled=build(output/'build')
    if worker is not None:assert elf_code(worker)[2]==elf_code(elf)[2],'Different executed worker'
    files,_,_,source_sha=read_fixture(fixtures);binding=None
    if target_fixtures is not None:
        target,_,ap,digest=read_fixture(target_fixtures);entry,_,code,_=elf_code(elf)
        assert ap[entry:entry+len(code)]==code and raw(files,files)==raw(target,files)
        binding={'appFw_sha256':digest,'worker_byte_match':True,'all_71_resources_match':True}
    cases=exercise(elf,files,Core(library),accelerate_crc=False,output=output)
    report={'schema':'a7cr-sd-startup-retry-validation-v1','ok':True,
      'code_sha256':compiled['code_sha256'],'source_appFw_sha256':source_sha,
      'target_binding':binding,'cases':cases,'camera_io':False,'crc_acceleration':False,
      'hardware_acceptance':'pending','attempt_limit':31,'wait_limit':30,'wait_ms':1000,
      'scope':'Actual ARM64 and extracted resource bytes; modeled Linux/Sony calls, virtual waits, no physical persistence or SDK latency guarantee'}
    (output/'startup-retry-validation.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixtures',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--target-fixtures',type=Path);parser.add_argument('--worker',type=Path)
    args=parser.parse_args();report=verify(args.fixtures,args.output,args.target_fixtures,args.worker)
    print(json.dumps({'ok':report['ok'],'cases':len(report['cases']),'code_sha256':report['code_sha256']},indent=2))

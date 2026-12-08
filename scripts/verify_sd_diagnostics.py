"""Exercise the actual ARM64 diagnostic exporter; local files and memory only."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(ROOT/'scripts')]
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import Machine,File,PowerCut,elf_languages,elf_code
from tools.sd_lut.runtime.oracle import Core
from tools.sd_lut.diagnostics import parse,NOT_REACHED,UNKNOWN_MOUNT
from test_sd_runtime import changed_bin
from verify_sd_runtime_fixtures import read_fixture

LOG='A:/A7CRSYN.LOG'
TMP='/tmp/jiritsu/a7cr.sd-diagnostic'
JOURNAL='/usr/share/app/.a7cr-sync2.journal'
CASE_NAMES=frozenset({
 'native_v7_success','same_bin_no_transaction','legacy_v6_success','missing_bin',
 'invalid_bin','sd_absent','sd_readonly','sd_open_null','sd_write_error',
 'sd_short_write','sd_close_error','tmp_log_denied','empty_proc_identifiers',
 'missing_proc_identifiers','mount_inspect_failure','capacity_rejection',
 'remount_failure','second_budget_failure','stage_failure_rollback',
 'commit_failure_rollback','rollback_failure_retains_primary','restore_failure_retains_primary',
 'cleanup_failure_then_recovery','power_cut_log_is_not_journal','allocation_failure',
 'alternate_bin_drive','log_truncates_to_bound','rw_mount_preserved',
 'primary_rollback_restore_failure','startup_journal_rejected','preflight_read_failure',
 'sidecars_rejected','journal_prepare_failure','verify_live_failure','commit_marker_failure',
})

def raw(files,paths):return {p:files[p].data for p in paths}
def fields(data):
    # Independent offset assertions supplement (rather than replace) the parser.
    parse(data)
    return {'final':struct.unpack_from('<i',data,24)[0],
      'primary':struct.unpack_from('<i',data,28)[0],
      'recovery':struct.unpack_from('<i',data,32)[0],
      'rollback':struct.unpack_from('<i',data,36)[0],
      'restore':struct.unpack_from('<i',data,40)[0],
      'failure_stage':struct.unpack_from('<I',data,44)[0],
      'failure_target':struct.unpack_from('<I',data,48)[0],
      'stages':struct.unpack_from('<18i',data,128),
      'sd':struct.unpack_from('<3i',data,204)}

def exercise(elf,files,core,*,accelerate_crc=False,output=None):
    languages=elf_languages(elf);data=changed_bin(7);before=raw(files,files)
    expected={p:core.transform(p,b,data) for p,b in before.items()}
    cases=[]
    def run(name,source=files,bin_data=data,*,fault=None,expected_status=0,stage=None,sd_valid=True,tmp_valid=True,**kw):
        m=Machine(elf,languages,source,bin_data,accelerate_crc=accelerate_crc,fault=fault,**kw)
        result=m.run();assert result['status']==expected_status,(name,result)
        d=fields(m.files[TMP].data) if tmp_valid else None
        if d:
            assert d['final']==result['status']
            assert d['stages'][17]==0
            tmp=m.files[TMP].data
            assert struct.unpack_from('<I',tmp,52)[0]==result['changed']
            if struct.unpack_from('<I',tmp,20)[0]&1:
                assert bin_data is not None
                assert struct.unpack_from('<3I',tmp,56)==(struct.unpack_from('<I',bin_data,8)[0],len(bin_data),zlib.crc32(bin_data))
            if stage is not None:assert d['failure_stage']==stage,(name,d)
        if sd_valid:
            log=kw.get('sd_drive','A')+':/A7CRSYN.LOG';s=fields(m.sd_files[log])
            assert s['final']==result['status'] and s['sd']==(0,NOT_REACHED,NOT_REACHED)
            if tmp_valid:assert m.sd_files[log][:200]==tmp[:200] and m.sd_files[log][216:252]==tmp[216:252]
        # No SD logging until all target operations AND mount restoration finish.
        log_events=[i for i,e in enumerate(m.events) if e['path'].endswith('/A7CRSYN.LOG')]
        if log_events:
            assert not any(e['op']=='mount' or e['path'].startswith(('/usr/','/cp/')) for e in m.events[min(log_events)+1:])
        assert not m.sd_handles
        cases.append({'name':name,'ok':True,'result':result,'diagnostic':d})
        if output is not None and tmp_valid:(output/(name+'.bin')).write_bytes(m.files[TMP].data)
        return m,d
    success,_=run('native_v7_success');assert raw(success.files,files)==expected
    same,d=run('same_bin_no_transaction',success.files)
    assert not any(e['op']=='statfs' for e in same.events) and struct.unpack_from('<I',same.files[TMP].data,52)[0]==0
    assert d['stages'][6]==NOT_REACHED and raw(same.files,files)==expected
    legacy=(ROOT/'research/sd-lut/2.47/sd/A7CR6.BIN').read_bytes()
    m,_=run('legacy_v6_success',bin_data=legacy)
    assert raw(m.files,files)=={p:core.transform(p,b,legacy) for p,b in before.items()}
    for name,b in [('missing_bin',None),('invalid_bin',data[:-1])]:
        m,_=run(name,bin_data=b,expected_status=-130 if b is None else -131,stage=3)
        assert raw(m.files,files)==before
    m,d=run('sd_absent',bin_data=None,sd_present=False,expected_status=-130,stage=3,sd_valid=False)
    assert d['sd'][0]==-2 and raw(m.files,files)==before
    for name,op,value in [('sd_readonly','sd_open',-30),('sd_open_null','sd_open',0),
                         ('sd_write_error','sd_write',-5),('sd_short_write','sd_write',1),
                         ('sd_close_error','sd_close',5)]:
        fired=[]
        def fault(m,e):
            if e['path']==LOG and e['op']==op:fired.append(e);return value
        m,d=run(name,fault=fault,sd_valid=name=='sd_close_error')
        assert len(fired)==1 and raw(m.files,files)==expected
        assert m.capacity()==success.capacity() and m.usr_flags==success.usr_flags
        assert not [p for p in m.files if p.startswith('/usr/') and '.a7cr-sync2' in p]
        index={'sd_open':0,'sd_write':1,'sd_close':2}[op]
        assert d['sd'][index]==(-201 if name=='sd_open_null' else value)
        if name=='sd_short_write':assert len(m.sd_files[LOG])==128
    fired=[]
    def tmp_denied(m,e):
        if e['op']=='open' and e['path']==TMP:fired.append(e);return -13
    m,_=run('tmp_log_denied',fault=tmp_denied,tmp_valid=False);assert fired and raw(m.files,files)==expected and TMP not in m.files
    proc=('/proc/sys/kernel/random/boot_id','/proc/uptime')
    with_proc=dict(files)
    for i,p in enumerate(proc):with_proc[p]=File(b'',10000+i,0o100444,stat_size=0)
    for name,source in [('empty_proc_identifiers',with_proc),('missing_proc_identifiers',files)]:
        m,_=run(name,source);assert raw(m.files,files)==expected and not any(e['path'] in proc for e in m.events)
    m,_=run('mount_inspect_failure',mount_data=b'bad mounts\n',expected_status=-181,stage=1)
    assert raw(m.files,files)==before
    m,d=run('capacity_rejection',free_blocks=1,expected_status=-190,stage=6)
    assert raw(m.files,files)==before and struct.unpack_from('<Q',m.files[TMP].data,88)[0]>1
    def remount_fail(m,e):
        if e['op']=='mount':return -5
    m,d=run('remount_failure',fault=remount_fail,expected_status=-182,stage=7);assert raw(m.files,files)==before
    seen=[]
    def budget_fail(m,e):
        if e['op']=='statfs':
            seen.append(e)
            if len(seen)==2:return -5
    m,_=run('second_budget_failure',fault=budget_fail,expected_status=-191,stage=8)
    assert len(seen)==2 and raw(m.files,files)==before and m.usr_flags==m.initial_usr_flags
    for name,op,stage in [('stage_failure_rollback','write',10),('commit_failure_rollback','rename',11)]:
        fired=[]
        def fail_once(m,e):
            if not fired and e['op']==op and (e['path'].endswith('.a7s2-stage')):
                fired.append(e);return -5
        m,d=run(name,fault=fail_once,expected_status=-103 if op=='write' else -148,stage=stage)
        assert fired and d['rollback']==0 and d['failure_target']==0 and raw(m.files,files)==before
    fired=[]
    def fail_and_fail_restore(m,e):
        if e['op']=='rename' and e['path'].endswith('.a7s2-stage'):
            fired.append(e)
            if len(fired)==2:return -5
        if e['op']=='rename' and e['path'].endswith('.a7s2-back'):return -5
    m,d=run('rollback_failure_retains_primary',fault=fail_and_fail_restore,expected_status=-125,stage=11)
    assert len(fired)==2 and d['primary']==-148 and d['rollback']==-125 and d['failure_target']==1 and JOURNAL in m.files
    fired=[]
    def triple_failure(m,e):
        result=fail_and_fail_restore(m,e)
        if e['op']=='mount' and e['flags']&1:return -5
        return result
    m,d=run('primary_rollback_restore_failure',fault=triple_failure,expected_status=-184,stage=11)
    assert len(fired)==2 and d['primary']==-148 and d['rollback']==-125 and d['restore']==-182 and d['failure_target']==1
    assert JOURNAL in m.files and struct.unpack_from('<Q',m.files[TMP].data,120)[0]==UNKNOWN_MOUNT
    def restore_fail(m,e):
        if e['op']=='mount' and e['flags']&1:return -5
    m,d=run('restore_failure_retains_primary',fault=restore_fail,expected_status=-184,stage=16)
    assert d['primary']==0 and d['restore']==-182 and raw(m.files,files)==expected
    assert struct.unpack_from('<Q',m.files[TMP].data,120)[0]==UNKNOWN_MOUNT
    fired=[]
    def cleanup_fail(m,e):
        if not fired and e['op']=='unlink' and e['path'].endswith('.a7s2-back'):
            fired.append(e);return -5
    m,d=run('cleanup_failure_then_recovery',fault=cleanup_fail,expected_status=-127,stage=14)
    assert fired and raw(m.files,files)==expected and JOURNAL in m.files
    resumed=Machine(elf,languages,m.files,None,accelerate_crc=accelerate_crc,sd_present=False)
    result=resumed.run();assert result['status']==-130 and JOURNAL not in resumed.files
    assert raw(resumed.files,files)==expected and fields(resumed.files[TMP].data)['recovery']==0
    def powercut(m,e):
        if e['op']=='after_rename' and e['path'].endswith('.a7s2-stage'):raise PowerCut()
    stale=b'previous boot record';cut=Machine(elf,languages,files,data,accelerate_crc=accelerate_crc,fault=powercut,sd_files={LOG:stale})
    assert cut.run()['power_cut'] and cut.sd_files[LOG]==stale
    resumed=Machine(elf,languages,cut.files,None,accelerate_crc=accelerate_crc,sd_present=False)
    assert resumed.run()['status']==-130 and raw(resumed.files,files)==before
    assert fields(resumed.files[TMP].data)['recovery']==0 and JOURNAL not in resumed.files
    cases.append({'name':'power_cut_log_is_not_journal','ok':True,'old_log_preserved':True,'recovery_without_sd':True})
    def oom(m,e):
        if e['op']=='mmap':return -12
    m,d=run('allocation_failure',fault=oom,expected_status=-160,stage=0)
    assert raw(m.files,files)==before and d['primary']==-160
    m,_=run('alternate_bin_drive',sd_drive='C');assert 'C:/A7CRSYN.LOG' in m.sd_files and LOG not in m.sd_files
    m,_=run('log_truncates_to_bound',sd_files={LOG:b'x'*8680});assert len(m.sd_files[LOG])==256
    m,_=run('rw_mount_preserved',usr_readonly=False);assert m.usr_flags==m.initial_usr_flags and not any(e['op']=='mount' for e in m.events)
    bad_journal=dict(files);bad_journal[JOURNAL]=File(b'invalid',20001)
    m,d=run('startup_journal_rejected',bad_journal,expected_status=-120,stage=2)
    assert d['recovery']==-120 and raw(m.files,files)==before and m.files[JOURNAL].data==b'invalid'
    first='/usr/share/app/'+languages[:42].split(b'\0',1)[0].decode('ascii');fired=[]
    def preflight_fail(m,e):
        if e['op']=='read' and e['path']==first:fired.append(e);return -5
    m,d=run('preflight_read_failure',fault=preflight_fail,expected_status=-140,stage=4)
    assert fired and d['failure_target']==0 and raw(m.files,files)==before
    foreign='/usr/share/app/.'+Path(first).name+'.a7s2-stage';source=dict(files);source[foreign]=File(b'foreign',20002)
    m,_=run('sidecars_rejected',source,expected_status=-142,stage=5)
    assert raw(m.files,files)==before and m.files[foreign].data==b'foreign'
    for name,suffix,stage in [('journal_prepare_failure','.prepare',9),('commit_marker_failure','.commit',13)]:
        fired=[]
        def journal_fail(m,e):
            if e['op']=='write' and e['path']==JOURNAL+suffix:fired.append(e);return -5
        m,d=run(name,fault=journal_fail,expected_status=-103,stage=stage)
        assert fired and d['failure_target']==0xffffffff and raw(m.files,files)==before
        assert JOURNAL not in m.files
    cp_written=[];fired=[]
    def verify_fail(m,e):
        if e['op']=='after_pwrite':cp_written.append(e)
        if cp_written and not fired and e['op']=='read' and e['path']==first:fired.append(e);return -5
    m,d=run('verify_live_failure',fault=verify_fail,expected_status=-149,stage=12)
    assert fired and d['failure_target']==0 and d['rollback']==0 and raw(m.files,files)==before
    assert {r['name'] for r in cases}==CASE_NAMES and len(cases)==len(CASE_NAMES)
    return cases

def verify(fixtures,output,target_fixtures=None,worker=None):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    elf,library,compiled=build(output/'build')
    if worker is not None:assert elf_code(worker)[2]==elf_code(elf)[2],'Different executed worker'
    files,_,_,source_sha=read_fixture(fixtures)
    if target_fixtures is not None:
        target,_,ap,_=read_fixture(target_fixtures);entry,_,code,_=elf_code(elf)
        assert ap[entry:entry+len(code)]==code and raw(files,files)==raw(target,files)
    cases=exercise(elf,files,Core(library),accelerate_crc=False,output=output)
    report={'schema':'a7cr-sd-diagnostics-validation-v1','ok':True,'code_sha256':compiled['code_sha256'],
      'camera_io':False,'crc_acceleration':False,'hardware_acceptance':'pending',
      'source_appFw_sha256':source_sha,'cases':cases,'record_bytes':256,
      'scope':'Actual ARM64 and extracted resource bytes; modeled Linux/Sony calls, no physical persistence or SDK latency guarantee'}
    (output/'diagnostics-validation.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fixtures',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--target-fixtures',type=Path);p.add_argument('--worker',type=Path)
    a=p.parse_args();r=verify(a.fixtures,a.output,a.target_fixtures,a.worker);print(json.dumps({'ok':r['ok'],'cases':len(r['cases']),'code_sha256':r['code_sha256']},indent=2))

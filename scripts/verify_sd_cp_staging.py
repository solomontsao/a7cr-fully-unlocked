"""Verify CP staging directory ownership on actual ARM64 worker instructions.

The archived 2.51 ELF is a negative control, never recompiled. Filesystems,
syscalls and power interruption are modeled; no camera or physical SD I/O.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts'),str(ROOT/'tests')]
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import Machine,PowerCut,elf_code,elf_languages
from tools.sd_lut.runtime.oracle import Core,check_resources
from tools.sd_lut.diagnostics import parse
from test_sd_runtime import changed_bin
from verify_sd_runtime_fixtures import read_fixture

CP='/cp/cpapp-b.bin'
APP='/usr/share/app'
JOURNAL=APP+'/.a7cr-sync2.journal'
CP_STAGE=APP+'/.a7cr-sync2-cp.stage'
LEGACY=ROOT/'research/sd-lut/2.52/fixtures/legacy-251-worker.elf'
LEGACY_CODE='05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902'
LEGACY_ELF='9aa637a5224c5278d2b76da6d46e53c93bde6bda056249044ec5d3656bc759bb'
SOURCE_AP='69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b'
POLICIES={
 'dir_open_einval':{'directory_open_errors':{'/cp':-22}},
 'dir_open_eloop':{'directory_open_errors':{'/cp':-40}},
 'dir_fsync_einval':{'directory_fsync_errors':{'/cp':-22}},
}
CASE_NAMES=frozenset(
 {f'v{version}_{scope}_{policy}' for version in (6,7) for scope in ('all71','cp_only','cp_unchanged') for policy in POLICIES}
 |{f'legacy251_v{version}_{policy}' for version in (6,7) for policy in POLICIES}
 |{'usr_stage_dir_open_einval','usr_stage_dir_fsync_eio','usr_stage_dir_close_eio',
   'cp_file_fsync_once_rollback','cp_file_fsync_always_retains_journal',
   'cp_file_pwrite_once_rollback','cp_file_short_then_error_rollback',
   'cp_file_readback_failure_rollback','cp_file_close_once_rollback',
   'power_cut_cp_stage_then_recovery','power_cut_cp_partial_then_recovery',
   'power_cut_cp_full_then_recovery','power_cut_committed_then_recovery'})

def raw(files,paths):return {p:files[p].data for p in paths}
def diagnostic(m):
    path='/tmp/a7cr.sd-diagnostic' if '/tmp/a7cr.sd-diagnostic' in m.files else '/tmp/jiritsu/a7cr.sd-diagnostic'
    return parse(m.files[path].data),m.files[path].data
def cp_calls(m):return [e for e in m.events if e['path']=='/cp']
def assert_no_sidecars(m):
    assert not [p for p in m.files if p.startswith(APP+'/') and ('.a7cr-sync2' in p or p.endswith(('.a7s2-back','.a7s2-stage')))]
def assert_cp_window_only(m,before,after):
    assert len(before)==len(after) and before[:0x8008]==after[:0x8008] and before[0x9c9a:]==after[0x9c9a:]
    for event in m.events:
        if event['op']=='pwrite' and event['path']==CP:
            assert 0x8008<=event['offset'] and event['offset']+event['requested']<=0x9c9a
        assert not (event['path']==CP and event['op'] in ('rename','unlink','link','write'))
        if event['path']==CP and event['op']=='open':assert not event['flags']&(64|128|512)

def exercise(elf,files,core,*,legacy_worker=LEGACY,accelerate_crc=True,output=None):
    assert len(files)==71 and CP in files
    assert hashlib.sha256(Path(legacy_worker).read_bytes()).hexdigest()==LEGACY_ELF
    _,_,legacy_code,_=elf_code(legacy_worker)
    assert hashlib.sha256(legacy_code).hexdigest()==LEGACY_CODE
    before=raw(files,files);rows=[]
    def record(name,m,result,*,final_status=0,expected=None,extra=None):
        d,payload=diagnostic(m)
        assert result['status']==d['final_status']==final_status,(name,result,d)
        assert result['usr_flags']==result['initial_usr_flags']==0xc11
        assert not m.fds and not m.sd_handles
        if expected is not None:assert raw(m.files,files)==expected
        row={'name':name,'ok':True,'result':result,'diagnostic':d,
             'cp_directory_calls':len(cp_calls(m))}
        if extra:row.update(extra)
        rows.append(row)
        if output is not None:(output/(name+'.bin')).write_bytes(payload)
        return d
    for version in (6,7):
        data=changed_bin(version);expected={p:core.transform(p,b,data) for p,b in before.items()}
        assert sum(before[p]!=expected[p] for p in files)==71
        for scope in ('all71','cp_only','cp_unchanged'):
            source=copy.deepcopy(files)
            if scope=='cp_only':
                for p in source:
                    if p!=CP:source[p].data=expected[p]
            elif scope=='cp_unchanged':source[CP].data=expected[CP]
            source_bytes=raw(source,files);changed={'all71':71,'cp_only':1,'cp_unchanged':70}[scope]
            for policy,kwargs in POLICIES.items():
                m=Machine(elf,elf_languages(elf),source,data,accelerate_crc=accelerate_crc,**kwargs)
                result=m.run();assert result['changed']==changed and not cp_calls(m)
                check_resources(source_bytes,raw(m.files,files),data)
                assert_cp_window_only(m,source_bytes[CP],m.files[CP].data);assert_no_sidecars(m)
                writes=[i for i,e in enumerate(m.events) if e['op']=='pwrite' and e['path']==CP]
                if scope=='cp_unchanged':
                    assert not writes and not any(e['path'].startswith(APP+'/.a7cr-sync2-cp.') for e in m.events if e['op'] in ('write','fsync'))
                else:
                    assert writes
                    sync=next(i for i,e in enumerate(m.events) if i>writes[-1] and e['op']=='fsync' and e['path']==CP)
                    close=next(i for i,e in enumerate(m.events) if i>sync and e['op']=='close' and e['path']==CP)
                    read=next(i for i,e in enumerate(m.events) if i>close and e['op']=='read' and e['path']==CP)
                    marker=next(i for i,e in enumerate(m.events) if e['op']=='rename' and e['path']==JOURNAL+'.commit')
                    assert writes[-1]<sync<close<read<marker
                record(f'v{version}_{scope}_{policy}',m,result,expected=expected,
                       extra={'scope':scope,'format_version':version,'changed_expected':changed,
                              'cp_update_required':scope!='cp_unchanged','cp_file_barriers_preserved':True})
        for policy,kwargs in POLICIES.items():
            m=Machine(legacy_worker,elf_languages(legacy_worker),files,data,accelerate_crc=accelerate_crc,**kwargs)
            result=m.run();d=record(f'legacy251_v{version}_{policy}',m,result,final_status=-147,expected=before,
                                  extra={'legacy_recompiled':False,'format_version':version})
            assert d['failure_stage']==10 and d['failure_target']==70 and d['rollback_status']==d['restore_mount_status']==0
            assert cp_calls(m) and not [e for e in m.events if e['op']=='pwrite' and e['path']==CP]
            assert_no_sidecars(m)

    data=changed_bin(7);expected={p:core.transform(p,b,data) for p,b in before.items()}
    # The same combined -147 also covers the real /usr parent barrier. Fail it
    # specifically after CP's stage is complete, then let rollback succeed.
    for label,operation,error in [('usr_stage_dir_open_einval','open',-22),
                                  ('usr_stage_dir_fsync_eio','fsync',-5),
                                  ('usr_stage_dir_close_eio','close',-5)]:
        fired=[]
        def usr_fault(m,e):
            if not fired and CP_STAGE in m.files and len(m.files[CP_STAGE].data)==7322 and e['path']==APP and e['op']==operation:
                fired.append(e);return error
        m=Machine(elf,elf_languages(elf),files,data,accelerate_crc=accelerate_crc,fault=usr_fault,**POLICIES['dir_open_einval'])
        result=m.run();d=record(label,m,result,final_status=-147,expected=before)
        assert len(fired)==1 and d['failure_stage']==10 and d['failure_target']==70
        assert d['rollback_status']==0 and not cp_calls(m);assert_no_sidecars(m)

    for scenario in ('fsync_once','fsync_always','pwrite_once','short_then_error','readback_failure','close_once'):
        fired=[];writes=[]
        def cp_fault(m,e):
            if e['path']!=CP:return None
            if e['op']=='after_pwrite':writes.append(e)
            if scenario=='short_then_error' and e['op']=='pwrite' and len(fired)<2:
                fired.append(e);return 100 if len(fired)==1 else -5
            operation={'fsync_once':'fsync','fsync_always':'fsync','pwrite_once':'pwrite',
                       'readback_failure':'read','close_once':'close'}.get(scenario)
            if e['op']==operation and (scenario=='pwrite_once' or writes) and (scenario=='fsync_always' or not fired):
                fired.append(e);return -5
        m=Machine(elf,elf_languages(elf),files,data,accelerate_crc=accelerate_crc,fault=cp_fault,**POLICIES['dir_fsync_einval'])
        result=m.run();always=scenario=='fsync_always'
        label={'fsync_once':'cp_file_fsync_once_rollback','fsync_always':'cp_file_fsync_always_retains_journal',
               'pwrite_once':'cp_file_pwrite_once_rollback','short_then_error':'cp_file_short_then_error_rollback',
               'readback_failure':'cp_file_readback_failure_rollback','close_once':'cp_file_close_once_rollback'}[scenario]
        d=record(label,m,result,final_status=-125 if always else -148,expected=before,
                 extra={'journal_retained':JOURNAL in m.files,'injected_failures':len(fired)})
        assert fired and d['primary_status']==-148 and d['failure_stage']==11 and d['failure_target']==70
        assert d['rollback_status']==(-125 if always else 0) and not cp_calls(m)
        assert_cp_window_only(m,before[CP],m.files[CP].data)
        if always:assert JOURNAL in m.files and len(fired)==2
        else:assert_no_sidecars(m)

    for cut in ('cp_stage','cp_partial','cp_full','committed'):
        def powercut(m,e):
            if cut=='cp_partial' and e['path']==CP and e['op']=='pwrite':return 100
            if (cut=='cp_stage' and e['path']==CP_STAGE and e['op']=='after_write' or
                cut in ('cp_partial','cp_full') and e['path']==CP and e['op']=='after_pwrite' or
                cut=='committed' and e['path']==JOURNAL+'.commit' and e['op']=='after_rename'):raise PowerCut()
        m=Machine(elf,elf_languages(elf),files,data,accelerate_crc=accelerate_crc,fault=powercut,**POLICIES['dir_open_einval'])
        assert m.run()['power_cut'] and JOURNAL in m.files and not cp_calls(m)
        restored=Machine(elf,elf_languages(elf),m.files,None,accelerate_crc=accelerate_crc,**POLICIES['dir_fsync_einval'])
        result=restored.run();wanted=expected if cut=='committed' else before
        d=record('power_cut_'+cut+'_then_recovery',restored,result,final_status=-130,expected=wanted,
                 extra={'power_cut':True,'recovery_without_BIN':True,'committed_state_kept':cut=='committed'})
        assert d['initial_recovery_status']==0 and not cp_calls(restored)
        assert_no_sidecars(restored);assert_cp_window_only(restored,m.files[CP].data,restored.files[CP].data)
        if cut in ('cp_partial','cp_full'):
            assert any(e['op']=='pwrite' and e['path']==CP for e in restored.events)
            assert any(e['op']=='fsync' and e['path']==CP for e in restored.events)
    assert len(rows)==37 and {r['name'] for r in rows}==CASE_NAMES
    return rows

def verify(fixtures,output,target_fixtures=None,worker=None,legacy_worker=LEGACY):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    elf,library,compiled=build(output/'build')
    if worker is not None:assert elf_code(worker)[2]==elf_code(elf)[2]
    files,_,source_ap,source_sha=read_fixture(fixtures);assert source_sha==SOURCE_AP
    _,address,legacy_code,_=elf_code(legacy_worker)
    assert hashlib.sha256(legacy_code).hexdigest()==LEGACY_CODE and source_ap[address:address+len(legacy_code)]==legacy_code
    target_binding=None
    if target_fixtures is not None:
        target,_,target_ap,target_sha=read_fixture(target_fixtures);_,address,code,_=elf_code(elf)
        assert raw(files,files)==raw(target,files) and target_ap[address:address+len(code)]==code
        target_binding={'appFw_sha256':target_sha,'worker_byte_match':True,'all_71_resources_match':True}
    cases=exercise(elf,files,Core(library),legacy_worker=legacy_worker,accelerate_crc=False,output=output)
    report={'schema':'a7cr-cp-staging-validation-v1','ok':True,'code_sha256':compiled['code_sha256'],
            'source_appFw_sha256':source_sha,'target_binding':target_binding,
            'legacy_251_code_sha256':LEGACY_CODE,'legacy_251_elf_sha256':hashlib.sha256(Path(legacy_worker).read_bytes()).hexdigest(),
            'legacy_recompiled':False,'code_matches_published_AP':True,
            'camera_io':False,'crc_acceleration':False,'hardware_acceptance':'pending',
            'case_count':len(cases),'cases':cases,
            'limits':['Actual archived/current ARM64 instructions and hash-checked resources; modeled syscalls and directory capabilities.',
                      'Synthetic valid v6/v7 BINs; the supplied Markdown does not identify the failing physical directory syscall.',
                      'PowerCut preserves completed model operations, not torn sectors or physical flash durability.']}
    (output/'cp-staging-validation.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--fixtures',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--target-fixtures',type=Path);p.add_argument('--worker',type=Path)
    p.add_argument('--legacy-worker',type=Path,default=LEGACY)
    a=p.parse_args();r=verify(a.fixtures,a.output,a.target_fixtures,a.worker,a.legacy_worker)
    print(json.dumps({'ok':r['ok'],'case_count':r['case_count'],'code_sha256':r['code_sha256']},indent=2))

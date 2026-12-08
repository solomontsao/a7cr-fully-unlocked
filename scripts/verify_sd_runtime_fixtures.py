"""Execute real ARM64 on hash-checked extracted resources, without device I/O.

Default /usr is read-only. Linux/Sony interfaces and storage are in memory;
reports distinguish these results from physical persistence or UI acceptance.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import Machine,File,PowerCut,elf_languages,elf_code,ext2_blocks
from tools.sd_lut.runtime.oracle import Core,check_resources
sys.path.insert(0,str(ROOT/'tests'))
from test_sd_runtime import changed_bin,boundary_bin

KNOWN_AP={'aeb71d5dc1e74bde4396dc086c414d752a407145369a49d9e3cdaa53ae9e934b',
          '303366854007fc0c569f89585f6646aa1ab06feaf2dafbf33bd3a3033a0338e7'}
JOURNAL='/usr/share/app/.a7cr-sync2.journal'

def read_fixture(folder):
    folder=Path(folder);manifest=json.loads((folder/'files.json').read_text());files={}
    for i,(path,row) in enumerate(manifest.items()):
        b=(folder/row['local']).read_bytes()
        assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256']
        files[path]=File(b,i+1)
    assert len(files)==71
    ap=(folder/'appFw.so').read_bytes();digest=hashlib.sha256(ap).hexdigest()
    sidecar=folder/'appFw.sha256'
    if sidecar.exists():assert sidecar.read_text().split()[0].lower()==digest
    else:assert digest in KNOWN_AP,'An unpinned AP fixture needs appFw.sha256'
    return files,manifest,ap,digest

def verify(fixtures,output,target_fixtures=None,free_blocks=59690,legacy_worker=None):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    elf,library,compiled=build(output/'build');core=Core(library)
    files,manifest,ap,source_ap_sha=read_fixture(fixtures)
    languages=elf_languages(elf)
    before={p:f.data for p,f in files.items()}
    data=(ROOT/'research/sd-lut/2.49/sd/A7CR6.BIN').read_bytes()
    legacy=(ROOT/'research/sd-lut/2.47/sd/A7CR6.BIN').read_bytes()
    runs=[];started=time.monotonic()
    machine=Machine(elf,languages,files,data,accelerate_crc=False,free_blocks=free_blocks)
    result=machine.run();assert result['status']==0 and result['usr_flags']==0xc11
    after={p:machine.files[p].data for p in files}
    default_files=machine.files
    assert result['changed']==sum(before[p]!=after[p] for p in files)
    counts=check_resources(before,after,data)
    assert after=={p:core.transform(p,b,data) for p,b in before.items()}
    runs.append({'case':'extracted source resources to native v7 BIN','result':result,'checks':counts})
    (output/'default-files').mkdir()
    for p,row in manifest.items():(output/'default-files'/row['local']).write_bytes(after[p])
    target_binding=None
    if target_fixtures is not None:
        target,_,target_ap,digest=read_fixture(target_fixtures)
        assert {p:f.data for p,f in target.items()}==after,'Built DAT differs from runtime default'
        _,address,code,_=elf_code(elf)
        assert target_ap[address:address+len(code)]==code,'Built DAT does not contain this executed worker'
        target_binding={'ap_sha256':digest,'worker_byte_match':True,'all_71_default_files_match':True}
    for name,newbin,slide in [('identical native BIN',data,0),('different native v7 BIN',changed_bin(7),0x40000000),
            ('switch to legacy v6 BIN',legacy,0),('switch back to native v7 BIN',data,0),('repeat after switch back',data,0)]:
        previous={p:machine.files[p].data for p in files}
        machine=Machine(elf,languages,machine.files,newbin,slide=slide,accelerate_crc=False)
        result=machine.run();assert result['status']==0 and result['usr_flags']==0xc11
        current={p:machine.files[p].data for p in files}
        assert result['changed']==sum(previous[p]!=current[p] for p in files)
        assert current=={p:core.transform(p,b,newbin) for p,b in previous.items()}
        assert {p:len(b) for p,b in current.items()}=={p:len(b) for p,b in after.items()}
        runs.append({'case':name,'result':result,'checks':check_resources(before,current,newbin)})
    # A real-resource all-change 2.49 transaction needs 58,072 blocks. Run
    # below that threshold, while other AP readers hold every original inode.
    # Cold boots drop those mappings; do not reset the capacity origin.
    low_files=default_files;low_free=40000;held=[p for p in files if p.startswith('/usr/')]
    for label,newbin in [('v7 longest names / maximum pixels',boundary_bin(7,True)),
                        ('v6 shortest names / minimum pixels',boundary_bin(6,False)),
                        ('v7 shortest names / minimum pixels',boundary_bin(7,False)),
                        ('v6 longest names / maximum pixels',boundary_bin(6,True)),
                        ('return to supplied v7 BIN',data)]:
        previous={p:low_files[p].data for p in files}
        kw={'free_blocks':low_free} if low_files is default_files else {}
        low=Machine(elf,languages,low_files,newbin,accelerate_crc=False,held_paths=held,**kw)
        assert low.capacity()[0]==low_free
        result=low.run();assert result['status']==0 and result['usr_flags']==0xc11
        current={p:low.files[p].data for p in files}
        assert current=={p:core.transform(p,b,newbin) for p,b in previous.items()}
        assert {p:len(b) for p,b in current.items()}=={p:len(b) for p,b in after.items()}
        limit=sum(ext2_blocks(len(b)) for p,b in current.items() if p.startswith('/usr/'))+2*ext2_blocks(7322)+2*ext2_blocks(1168)
        assert result['peak_extra_blocks']<=limit
        assert not [e for e in low.events if e['op'] in ('write','pwrite') and e['path'].endswith('.a7s2-back')]
        for e in low.events:
            if e['op']=='link' and e['target'].endswith('.a7s2-back'):
                assert e['path'] in held
        runs.append({'case':'40000 free blocks with held old inodes: '+label,
                     'result':result,'checks':check_resources(before,current,newbin)})
        reboot=Machine(elf,languages,low.files,newbin,accelerate_crc=False)
        assert reboot.capacity()[0]==low_free
        repeated=reboot.run();assert repeated['status']==0 and repeated['changed']==0
        assert not [e for e in reboot.events if e['op']=='statfs']
        runs.append({'case':'identical BIN on next cold boot: '+label,'result':repeated})
        no_card=Machine(elf,languages,reboot.files,None,accelerate_crc=False)
        missing=no_card.run();assert missing['status']==-130 and no_card.capacity()[0]==low_free
        assert {p:no_card.files[p].data for p in files}==current
        runs.append({'case':'no BIN on next cold boot: '+label,'result':missing})
        low_files=no_card.files
    different=changed_bin(7)
    for cut in ['prepare_partial','prepare_link','image_commit','partial_cp','committed_cleanup']:
        def fault(m,e):
            if cut=='prepare_partial' and e['op']=='write' and e['path']==JOURNAL+'.prepare':return 128
            if cut=='partial_cp' and e['op']=='pwrite':return 100
            if (cut=='prepare_partial' and e['op']=='after_write' and e['path']==JOURNAL+'.prepare' or
                cut=='prepare_link' and e['op']=='after_link' and e['path']==JOURNAL+'.prepare' or
                cut=='image_commit' and e['op']=='after_rename' and 'image_00' in e['path'] or
                cut=='partial_cp' and e['op']=='after_pwrite' or
                cut=='committed_cleanup' and e['op']=='after_unlink' and e['path'].endswith('-back')):raise PowerCut()
        m=Machine(elf,languages,files,different,accelerate_crc=False,fault=fault,free_blocks=free_blocks)
        assert m.run()['power_cut']
        resumed=Machine(elf,languages,m.files,None,accelerate_crc=False)
        result=resumed.run();assert result['status']==-130 and result['usr_flags']==0xc11
        expected={p:core.transform(p,b,different) for p,b in before.items()} if cut=='committed_cleanup' else before
        assert {p:resumed.files[p].data for p in files}==expected
        assert not [p for p in resumed.files if p not in files and p.startswith(('/usr','/cp'))]
        runs.append({'case':cut+' then boot without SD BIN','result':result,'old_or_committed_bytes_exact':True})
    legacy_binding=None
    if legacy_worker is not None:
        legacy_worker=Path(legacy_worker)
        legacy_sha=hashlib.sha256(elf_code(legacy_worker)[2]).hexdigest()
        assert legacy_sha=='3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0','Use the actual published 2.49 worker'
        legacy_binding={'elf_sha256':hashlib.sha256(legacy_worker.read_bytes()).hexdigest(),
                        'published_249_code_sha256':legacy_sha}
        compatibility_start=len(runs)
        for origin,recovery,description,cuts in [
                (legacy_worker,elf,'actual 2.49 copy-backup journal recovered by current worker',['image','committed']),
                (elf,legacy_worker,'current hardlink journal recovered by actual 2.49 worker',['link','image','committed'])]:
            for cut in cuts:
                def stop(m,e):
                    if (cut=='link' and e['op']=='after_link' and e['target'].endswith('.a7s2-back') or
                        cut=='image' and e['op']=='after_rename' and 'image_00' in e['path'] or
                        cut=='committed' and e['op']=='after_unlink' and e['path'].endswith('-back')):raise PowerCut()
                interrupted=Machine(origin,None,files,different,accelerate_crc=False,fault=stop,free_blocks=free_blocks)
                assert interrupted.run()['power_cut']
                resumed=Machine(recovery,None,interrupted.files,None,accelerate_crc=False)
                result=resumed.run();assert result['status']==-130 and result['usr_flags']==0xc11
                expected={p:core.transform(p,b,different) for p,b in before.items()} if cut=='committed' else before
                assert {p:resumed.files[p].data for p in files}==expected
                assert not [p for p in resumed.files if p not in files and p.startswith(('/usr','/cp'))]
                runs.append({'case':description+' at '+cut,'result':result,'old_or_committed_bytes_exact':True})
        legacy_binding['journal_compatibility_cases']=len(runs)-compatibility_start
    for name,kwargs in [('low space',{'free_blocks':0}),('remount denied',{'fault':lambda m,e:-1 if e['op']=='mount' else None})]:
        m=Machine(elf,languages,files,different,accelerate_crc=False,**kwargs)
        result=m.run();assert result['status']<0 and {p:m.files[p].data for p in files}==before
        runs.append({'case':name,'result':result,'all_targets_unchanged':True})
    report={'ok':True,'build':compiled,'source_ap_sha256':source_ap_sha,'input_files':manifest,
        'target_binding':target_binding,'legacy_249_binding':legacy_binding,'configured_initial_free_blocks':free_blocks,'cases':runs,
        'output_files':{p:{'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()} for p,b in after.items()},
        'seconds':time.monotonic()-started,'camera_io':False,'crc_acceleration':False,'hardware_acceptance':'pending',
        'limits':['Linux syscall and Sony VFS behavior are modeled; /usr defaults to ro and /proc/mounts to a symlink.',
            'Capacity preserves unique-inode data and ext2 indirect-block allocation across modeled boots, including held unlinked files; directory growth excluded.',
            'Explicit held resource inodes model external AP FD/mmap lifetimes; cold boots drop these modeled references.',
            'Power-cut tests preserve completed syscall effects, not torn flash sectors.',
            'Actual privileges, live mounts, UI/CP caching, cold-boot hook timing, photography and recovery require hardware acceptance.']}
    (output/'runtime-validation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'ok':True,'cases':len(runs),'checks':counts,'seconds':report['seconds'],'code_sha256':compiled['code_sha256']},indent=2))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fixtures',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    p.add_argument('--target-fixtures',type=Path);p.add_argument('--free-blocks',type=int,default=59690)
    p.add_argument('--legacy-worker',type=Path,help='Optional published 2.49 ELF for bidirectional journal recovery proof')
    a=p.parse_args();verify(a.fixtures,a.output,a.target_fixtures,a.free_blocks,a.legacy_worker)

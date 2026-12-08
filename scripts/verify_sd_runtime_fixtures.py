"""Run the actual AArch64 worker on hash-checked, extracted firmware resources.

The only filesystem modified by the worker is the emulator's dictionary. This
script writes reports and the simulated default outputs to a new local folder.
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
from tools.sd_lut.runtime.emulate import Machine,File,PowerCut
from tools.sd_lut.runtime.oracle import Core,check_resources
sys.path.insert(0,str(ROOT/'tests'))
from test_sd_runtime import changed_bin

def verify(fixtures,output):
    fixtures,output=Path(fixtures),Path(output)
    output.mkdir(parents=True,exist_ok=False)
    elf,library,compiled=build(output/'build');core=Core(library)
    manifest=json.loads((fixtures/'files.json').read_text())
    files={}
    for i,(path,row) in enumerate(manifest.items()):
        b=(fixtures/row['local']).read_bytes()
        assert len(b)==row['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256']
        files[path]=File(b,i+1)
    assert len(files)==71
    ap=(fixtures/'appFw.so').read_bytes()
    assert hashlib.sha256(ap).hexdigest()=='aeb71d5dc1e74bde4396dc086c414d752a407145369a49d9e3cdaa53ae9e934b'
    languages=ap[0x3e94d0c:0x3e94d0c+68*42]
    data=(ROOT/'research/sd-lut/2.47/sd/A7CR6.BIN').read_bytes()
    before={p:f.data for p,f in files.items()};runs=[]
    started=time.monotonic()
    machine=Machine(elf,languages,files,data,accelerate_crc=False)
    result=machine.run();assert result['status']==0 and result['changed']==71
    after={p:machine.files[p].data for p in files}
    counts=check_resources(before,after,data)
    assert after=={p:core.transform(p,b,data) for p,b in before.items()}
    runs.append({'case':'original 2.47 resources to BIN','result':result,'checks':counts})
    (output/'default-files').mkdir()
    for p,row in manifest.items():(output/'default-files'/row['local']).write_bytes(after[p])
    for name,newbin,slide in [('identical cold boot',data,0),('different valid BIN',changed_bin(),0x40000000)]:
        previous={p:machine.files[p].data for p in files}
        machine=Machine(elf,languages,machine.files,newbin,slide=slide,accelerate_crc=False)
        result=machine.run();assert result['status']==0
        assert result['changed']==(0 if name.startswith('identical') else 71)
        current={p:machine.files[p].data for p in files}
        assert current=={p:core.transform(p,b,newbin) for p,b in previous.items()}
        runs.append({'case':name,'result':result,'checks':check_resources(before,current,newbin)})
    for cut in ['image_commit','partial_cp','committed_cleanup']:
        def fault(m,e):
            if cut=='partial_cp' and e['op']=='pwrite':return 100
            if (cut=='image_commit' and e['op']=='after_rename' and 'image_00' in e['path'] or
                cut=='partial_cp' and e['op']=='after_pwrite' or
                cut=='committed_cleanup' and e['op']=='after_unlink' and e['path'].endswith('-back')):
                raise PowerCut()
        m=Machine(elf,languages,files,data,accelerate_crc=False,fault=fault)
        assert m.run()['power_cut']
        resumed=Machine(elf,languages,m.files,None,accelerate_crc=False)
        result=resumed.run();assert result['status']==-130
        expected=after if cut=='committed_cleanup' else before
        assert {p:resumed.files[p].data for p in files}==expected
        assert not [p for p in resumed.files if p not in files and p.startswith(('/usr','/cp'))]
        runs.append({'case':cut+' then boot without SD BIN','result':result,'old_or_committed_bytes_exact':True})
    report={'ok':True,'build':compiled,'input_files':manifest,'cases':runs,
        'output_files':{p:{'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()} for p,b in after.items()},
        'seconds':time.monotonic()-started,'camera_io':False,'crc_acceleration':False,
        'hardware_acceptance':'pending','limits':['Linux syscall and Sony VFS behavior are modeled.',
            'Power-cut tests model completed syscall effects; not torn flash sectors.',
            'Camera UI caching, privileges, mounted filesystems and cold-boot timing need hardware acceptance.']}
    (output/'runtime-validation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'ok':True,'cases':len(runs),'checks':counts,'seconds':report['seconds'],'code_sha256':compiled['code_sha256']},indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fixtures',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();verify(a.fixtures,a.output)

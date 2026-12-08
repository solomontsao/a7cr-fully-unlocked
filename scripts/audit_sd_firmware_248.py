"""Independent read-only audit of the two pinned firmware plaintext images.

Inputs must match the plaintext SHA-256 established by full DAT validation.
Only report/temporary files under the new --output directory are written.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import stat
import sys
import tarfile
import zlib
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'engine/vendor')]
from fwtool.archive.ext2 import readExt2
from fwtool.archive.fat import readFat
from tools.sd_lut.runtime.oracle import check_resources
from tools.sd_lut.runtime.emulate import Machine,File
from tools.sd_lut.runtime.build import build

def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def members(plain,out):
    tree={}
    with plain.open('rb') as f:
        f.seek(1253888)
        with tarfile.open(fileobj=f,mode='r:') as archive:
            for item in archive:
                row={'size':item.size,'mode':item.mode,'mtime':item.mtime,'type':item.type.hex()}
                if item.isfile():row['sha256']=hashlib.file_digest(archive.extractfile(item),'sha256').hexdigest()
                tree[item.name]=row
                if item.name in ['0700_part_image/dev/nflasha8','0700_part_image/dev/nflasha15','0701_part_image_sum/part_image.sum']:
                    with (out/Path(item.name).name).open('xb') as dest:shutil.copyfileobj(archive.extractfile(item),dest,4<<20)
    return tree

def files(path,reader):
    inventory={};resources={};ap=None
    with path.open('rb') as f:
        for entry in reader(f):
            if not stat.S_ISREG(entry.mode):continue
            raw=b''.join(iter(lambda:entry.contents.read(65536),b''))
            inventory[entry.path]={'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),
                'mode':entry.mode,'uid':entry.uid,'gid':entry.gid,'mtime':entry.mtime}
            if entry.path=='/lib/appFw.so':ap=raw
            if (entry.path.startswith('/share/app/string_') and entry.path.endswith(('_horizontal.uxc','_vertical.uxc'))) or entry.path in ['/share/app/image_00_32_IPSX.uxc','/share/app/image_01_32_IPSX.uxc']:
                resources['/usr'+entry.path]=raw
            if entry.path.lower()=='/cpapp-b.bin':resources['/cp/cpapp-b.bin']=raw
    return inventory,resources,ap

def audit(base,target,out):
    assert sha(base)=='48adea49be070ea6877c2c3587e44de96213084f6fdd857e71f97013f6e47533'
    expected=json.loads((ROOT/'research/sd-lut/2.48/build-report.json').read_text())
    assert sha(target)==expected['plaintext_sha256']
    out.mkdir(parents=True,exist_ok=False)
    snapshots=[]
    for name,plain in [('base',base),('target',target)]:
        folder=out/name;folder.mkdir();tree=members(plain,folder)
        n15,res,ap=files(folder/'nflasha15',readExt2)
        n8,cp,_=files(folder/'nflasha8',readFat);res.update(cp)
        snapshots.append((tree,n15,n8,res,ap))
    a,b=snapshots
    assert len(a[0])==len(b[0])==142 and a[0].keys()==b[0].keys()
    changed_members=[p for p in a[0] if a[0][p]!=b[0][p]]
    assert set(changed_members)=={'0700_part_image/dev/nflasha8','0700_part_image/dev/nflasha15','0701_part_image_sum/part_image.sum'}
    for p in changed_members:assert {k:v for k,v in a[0][p].items() if k!='sha256'}=={k:v for k,v in b[0][p].items() if k!='sha256'}
    assert len(a[1])==len(b[1])==1031 and a[1].keys()==b[1].keys()
    changed_n15=[p for p in a[1] if a[1][p]!=b[1][p]]
    assert set(changed_n15)==set(expected['changed_n15_paths']) and len(changed_n15)==71
    for p in changed_n15:
        assert {k:v for k,v in a[1][p].items() if k not in ('size','sha256')}=={k:v for k,v in b[1][p].items() if k not in ('size','sha256')}
    assert a[2].keys()==b[2].keys()
    changed_n8=[p for p in a[2] if a[2][p]!=b[2][p]]
    assert len(changed_n8)==1 and changed_n8[0].lower()=='/cpapp-b.bin'
    assert a[4][:0x3e902f8]==b[4][:0x3e902f8] and a[4][0x3e9385c:]==b[4][0x3e9385c:]
    assert a[4][0x3e90308:0x3e90310]==b[4][0x3e90308:0x3e90310]
    assert b[4][0x3e902f8:0x3e90308]==b'A7C2H001A7CRIC02'
    bin_data=(ROOT/'research/sd-lut/2.47/sd/A7CR6.BIN').read_bytes()
    assert len(a[3])==len(b[3])==71
    fixture_dir=out/'runtime-fixtures';fixture_dir.mkdir()
    (fixture_dir/'appFw.so').write_bytes(a[4])
    manifest={}
    for path,data in a[3].items():
        local=Path(path).name;(fixture_dir/local).write_bytes(data)
        manifest[path]={'local':local,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    (fixture_dir/'files.json').write_text(json.dumps(manifest,indent=2)+'\n')
    counts=check_resources(a[3],b[3],bin_data)
    elf,_,compiled=build(out/'compiled')
    assert compiled['code_sha256']==expected['worker']['code_sha256']
    code=(out/'compiled/sync-worker.bin').read_bytes()
    assert b[4][0x3e90310:0x3e90310+len(code)]==code
    languages=b[4][0x3e94d0c:0x3e94d0c+68*42]
    machine=Machine(elf,languages,{p:File(data,i+1) for i,(p,data) in enumerate(b[3].items())},bin_data,accelerate_crc=False)
    result=machine.run();assert result['status']==result['changed']==0
    assert {p:machine.files[p].data for p in b[3]}==b[3]
    sums=(out/'target/part_image.sum').read_text().splitlines();verified=[]
    for line in sums:
        fields=line.split(',')
        if len(fields)>10 and fields[10].endswith(('nflasha8','nflasha15')):
            p=out/'target'/Path(fields[10]).name;crc=0
            with p.open('rb') as f:
                for data in iter(lambda:f.read(4<<20),b''):crc=zlib.crc32(data,crc)
            assert int(fields[1],16)==crc and int(fields[2],16)==p.stat().st_size
            verified.append(fields[10])
    assert len(verified)==2
    report={'ok':True,'base_plaintext_sha256':sha(base),'target_plaintext_sha256':sha(target),
        'tar_members':142,'changed_members':changed_members,'n15_files':1031,'changed_n15_files':71,
        'unchanged_n15_files':960,'changed_n15_paths':changed_n15,'changed_n8_paths':changed_n8,
        'checks':counts,'compiled_worker':compiled,'new_firmware_first_boot':result,
        'partition_checksums_verified':verified,'camera_io':False,'hardware_acceptance':'pending'}
    (out/'content-audit.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'ok':True,'checks':counts,'new_firmware_first_boot':result},indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-plain',type=Path,required=True);parser.add_argument('--target-plain',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    a=parser.parse_args();audit(a.base_plain,a.target_plain,a.output)

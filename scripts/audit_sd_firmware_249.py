"""Read-only 2.48 -> 2.49 audit, bound to completely validated DAT plaintexts.

Uses independent Ext2/FAT readers and a pixel oracle. Does not rebuild or claim
new acceptance for the archived 2.48 worker. No signing or camera access.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import stat
import struct
import sys
import tarfile
import zlib
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'engine/vendor')]
from fwtool.archive.ext2 import readExt2
from fwtool.archive.fat import readFat
from tools.sd_lut.runtime.oracle import check_resources
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.patch_ap import patch as reproduce_ap
from extract_sd_firmware import PINNED

BASE_PLAIN='d0605be95e52e522e9dbdff77f4b535685b9d222e3a927cb0b17f4005d259da9'
BASE_AP='303366854007fc0c569f89585f6646aa1ab06feaf2dafbf33bd3a3033a0338e7'
BIN_SHA='56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3'
EXPECTED_FILES={'/lib/appFw.so','/share/app/image_00_32_IPSX.uxc','/share/app/image_01_32_IPSX.uxc'}
EXPECTED_MEMBERS={'0700_part_image/dev/nflasha15','0701_part_image_sum/part_image.sum'}

def require(ok,message):
    if not ok:raise ValueError(message)

def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def members(plain,folder):
    tree={};crcs={}
    with plain.open('rb') as f:
        f.seek(1253888)
        with tarfile.open(fileobj=f,mode='r:') as archive:
            for item in archive:
                row={'size':item.size,'mode':item.mode,'mtime':item.mtime,'type':item.type.hex(),'uid':item.uid,'gid':item.gid,'linkname':item.linkname}
                if item.isfile():
                    digest=hashlib.sha256();crc=0;source=archive.extractfile(item)
                    for chunk in iter(lambda:source.read(4<<20),b''):
                        digest.update(chunk);crc=zlib.crc32(chunk,crc)
                    row['sha256']=digest.hexdigest();crcs[item.name]=crc
                tree[item.name]=row
                if item.name in ['0700_part_image/dev/nflasha8','0700_part_image/dev/nflasha15','0701_part_image_sum/part_image.sum']:
                    with (folder/Path(item.name).name).open('xb') as dest:shutil.copyfileobj(archive.extractfile(item),dest,4<<20)
    return tree,crcs

def files(partition,reader):
    inventory={};resources={};ap=None
    with partition.open('rb') as f:
        for entry in reader(f):
            row={'size':entry.size,'mode':entry.mode,'uid':entry.uid,'gid':entry.gid,'mtime':entry.mtime}
            if stat.S_ISREG(entry.mode) or stat.S_ISLNK(entry.mode):
                raw=b''.join(iter(lambda:entry.contents.read(65536),b''))
                require(len(raw)==entry.size,'Filesystem size mismatch: '+entry.path)
                row['sha256']=hashlib.sha256(raw).hexdigest()
                if entry.path=='/lib/appFw.so':ap=raw
                if (entry.path.startswith('/share/app/string_') and entry.path.endswith(('_horizontal.uxc','_vertical.uxc'))) or entry.path in ['/share/app/image_00_32_IPSX.uxc','/share/app/image_01_32_IPSX.uxc']:
                    resources['/usr'+entry.path]=raw
                if entry.path.lower()=='/cpapp-b.bin':resources['/cp/cpapp-b.bin']=raw
            inventory[entry.path]=row
    return inventory,resources,ap

def fixture(folder,resources,ap):
    folder.mkdir();(folder/'appFw.so').write_bytes(ap);manifest={}
    (folder/'appFw.sha256').write_text(hashlib.sha256(ap).hexdigest()+'\n',encoding='utf-8')
    for path,data in resources.items():
        local=Path(path).name;(folder/local).write_bytes(data)
        manifest[path]={'local':local,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    (folder/'files.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')

def audit(base,target,out):
    base,target,out=Path(base),Path(target),Path(out)
    expected=json.loads((ROOT/'research/sd-lut/2.49/build-report.json').read_text(encoding='utf-8'))
    require(expected['ok'] and expected['version']=='2.49' and expected['camera_io'] is False and expected['hardware_acceptance']=='pending','Invalid 2.49 build metadata')
    require((expected['dat_sha256'],expected['plaintext_sha256'])==PINNED['2.49'],'Build metadata differs from pinned identity')
    require(sha(base)==BASE_PLAIN and sha(target)==expected['plaintext_sha256'],'Plaintext identity differs')
    out.mkdir(parents=True,exist_ok=False);snapshots=[]
    for name,plain in [('base',base),('target',target)]:
        folder=out/name;folder.mkdir();tree,crcs=members(plain,folder)
        n15,resources,ap=files(folder/'nflasha15',readExt2)
        n8,cp,_=files(folder/'nflasha8',readFat);resources.update(cp)
        snapshots.append((tree,n15,n8,resources,ap,crcs))
    a,b=snapshots
    require(len(a[0])==len(b[0])==142 and a[0].keys()==b[0].keys(),'Tar membership differs')
    changed_members={p for p in a[0] if a[0][p]!=b[0][p]}
    require(changed_members==EXPECTED_MEMBERS,'2.49 may change only n15 and partition sums')
    for p in changed_members:
        require({k:v for k,v in a[0][p].items() if k!='sha256'}=={k:v for k,v in b[0][p].items() if k!='sha256'},'Tar metadata changed: '+p)
    require(a[1].keys()==b[1].keys() and sum(stat.S_ISREG(v['mode']) for v in b[1].values())==1031,'n15 inventory differs')
    changed_n15={p for p in a[1] if a[1][p]!=b[1][p]}
    require(changed_n15==EXPECTED_FILES==set(expected['changed_n15_paths']),'Unexpected n15 file changes')
    for p in changed_n15:
        require({k:v for k,v in a[1][p].items() if k not in ('size','sha256')}=={k:v for k,v in b[1][p].items() if k not in ('size','sha256')},'Filesystem metadata changed: '+p)
    require(a[2]==b[2] and sha(out/'base/nflasha8')==sha(out/'target/nflasha8'),'2.49 n8 must remain byte-identical to 2.48')
    require(hashlib.sha256(a[4]).hexdigest()==BASE_AP and hashlib.sha256(b[4]).hexdigest()==expected['appFw_sha256'],'AP identity differs')
    require(len(a[4])==len(b[4])==99960744,'AP length changed')
    ranges=[(int(x,0),int(y,0)) for x,y in expected['patched_ap_ranges']]
    require(ranges==[(0x3e902f8,0x3e90308),(0x3e90310,0x3e95834),(0x3e958b8,0x3e958bc),(0x3e959cc,0x3e959d0)],'AP patches differ from four reviewed regions')
    cursor=0
    for start,end in ranges:
        require(start>=cursor and a[4][cursor:start]==b[4][cursor:start],'AP changed outside declared regions')
        cursor=end
    require(a[4][cursor:]==b[4][cursor:],'AP changed after declared regions')
    raw_bin=(ROOT/'research/sd-lut/2.49/sd/A7CR6.BIN').read_bytes()
    require(hashlib.sha256(raw_bin).hexdigest()==BIN_SHA,'Companion BIN identity differs')
    require(len(a[3])==len(b[3])==71,'Resource manifest must contain 71 targets')
    counts=check_resources(a[3],b[3],raw_bin)
    require(counts['names']==408 and counts['exact_icons']==24 and counts['derived_icons']==0 and counts['cp_tables']==6,'Default 2.49 resources do not match all v7 views')
    fixture(out/'runtime-fixtures',a[3],a[4]);fixture(out/'target-fixtures',b[3],b[4])
    elf,_,compiled=build(out/'compiled')
    require(compiled['code_sha256']==expected['worker']['code_sha256'] and compiled['sources']==expected['worker']['sources'],'Compiled worker differs from release')
    code=(out/'compiled/sync-worker.bin').read_bytes();entry=int(compiled['entry'],0)
    require(b[4][entry:entry+len(code)]==code,'Actual DAT does not contain compiled worker')
    require(compiled.get('symbols')==expected['worker'].get('symbols'),'Worker symbol addresses differ')
    require(b[4][0x3e902f8:0x3e90308]==b'A7C2H001A7CRIC03','2.49 AP marker differs')
    end=int(compiled['cave_end'],0);padded=code+bytes(-len(code)%4)
    padded+=bytes.fromhex('1f2003d5')*((end-entry-len(padded))//4)
    require(len(padded)==end-entry and b[4][entry:end]==padded,'AP worker padding differs')
    symbols=compiled['symbols'];factory=int(symbols['a7cr_sync_start'],0);language=int(symbols['a7cr_languages'],0)
    require(int(symbols['a7cr_once'],0)==0x8ec7acc and entry<=factory<end and entry<=language and language+68*42<=entry+len(code),'Worker/factory/language/once addresses differ')
    require(b[4][language:language+68*42]==a[4][0x3e94d0c:0x3e94d0c+68*42],'Relocated language table changed')
    for at in [0x3e958b8,0x3e959cc]:
        word=struct.unpack_from('<I',b[4],at)[0];imm=word&0x3ffffff
        if imm&(1<<25):imm-=1<<26
        require(word&0xfc000000==0x94000000 and at+4*imm==factory,'AP hook BL does not target rebuilt factory')
    for published,extracted in [('n8.img','nflasha8'),('n15.img','nflasha15'),('part_image.sum','part_image.sum')]:
        require(sha(out/'target'/extracted)==expected['partitions'][published],'Build metadata partition digest differs: '+published)
    rebuilt_ap,_=reproduce_ap(a[4],code,compiled)
    require(rebuilt_ap==b[4],'Reproduced complete AP differs from extracted target AP')
    verified=[]
    for line in (out/'target/part_image.sum').read_text().splitlines():
        fields=line.split(',')
        if fields[0]=='0':
            member='0700_part_image/'+fields[10]
            require(int(fields[1],16)==b[5][member] and int(fields[2],16)==b[0][member]['size'],'Partition checksum differs: '+member)
            verified.append(member)
    require(len(verified)==5,'Expected five installation partition checksums')
    report={'ok':True,'version':'2.49','base_version':'2.48','base_plaintext_sha256':BASE_PLAIN,'target_plaintext_sha256':sha(target),
        'tar_members':142,'changed_members':sorted(changed_members),'n15_files':1031,'changed_n15_files':3,'unchanged_n15_files':1028,
        'changed_n15_paths':sorted(changed_n15),'changed_n8_paths':[],'n8_byte_identical':True,'checks':counts,'compiled_worker':compiled,
        'partition_checksums_verified':verified,'reproduced_AP_byte_exact':True,'camera_io':False,'hardware_acceptance':'pending'}
    (out/'content-audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base-plain',type=Path,required=True);p.add_argument('--target-plain',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();audit(a.base_plain,a.target_plain,a.output)

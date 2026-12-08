"""Read-only 2.50 -> 2.51 audit, bound to completely validated DAT plaintexts.

Uses independent Ext2/FAT readers and a pixel oracle. Does not rebuild or claim
new acceptance for the archived 2.49 worker. No signing or camera access.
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
from tools.sd_lut.runtime.emulate import elf_code
from extract_sd_firmware import PINNED

BASE_PLAIN='e87fd0279c606d13f6886892642374b3e55b67dc2f5c2e77a12b9475a26e0047'
BASE_AP='a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e'
BASE_LANGUAGES=0x3e94c45
BIN_SHA='56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3'
EXPECTED_FILES={'/lib/appFw.so'}
EXPECTED_MEMBERS={'0700_part_image/dev/nflasha15','0701_part_image_sum/part_image.sum'}
LEGACY_ELF=ROOT/'research/sd-lut/2.50/fixtures/legacy-249-worker.elf'
LEGACY_ELF_SHA='02faef48aab8f43da2ada55626a9a26bc85acf9fe3c9af00b6dc260b89b2ce9a'
LEGACY_CODE_SHA='3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0'
LEGACY_AP='e7e57c6980ded8749e7d96db3ede30437d54fa0d26c2b1f1b104ba24232d4768'
PREVIOUS_ELF=ROOT/'research/sd-lut/2.51/fixtures/legacy-250-worker.elf'
PREVIOUS_ELF_SHA='f7f4bf44ede0dbd9e38d0f165f920ef44447469c99afb21d8bf7850047644ffc'
PREVIOUS_CODE_SHA='e5b71ff907c87c19505d815450f2d1d1a924fc2f4d000bb1fef8616e1d7f2595'
# Independently reviewed against the pinned 2.50 AP. The old worker is outside
# this allowlist and must remain byte-identical; only the two existing BLs move.
EXPECTED_RANGES=((0x3e902f8,0x3e90308),(0x3e958b8,0x3e958bc),
                 (0x3e959cc,0x3e959d0),(0x3e96000,0x3e9e000))

def require(ok,message):
    if not ok:raise ValueError(message)

def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def ext2_ap_intervals(path,ranges):
    """Independent read-only mapping of reviewed AP bytes to ext2 blocks."""
    with Path(path).open('rb') as f:
        def read(at,size):
            f.seek(at);data=f.read(size)
            require(len(data)==size,'Truncated ext2 block map')
            return data
        sb=read(1024,1024)
        require(sb[56:58]==b'\x53\xef','Expected ext2 superblock')
        u32=lambda b,o:struct.unpack_from('<I',b,o)[0]
        block=1024<<u32(sb,24);ipg=u32(sb,40);inode_size=struct.unpack_from('<H',sb,88)[0]
        require(block==1024 and inode_size>=128,'Unexpected n15 block/inode geometry')
        def inode(number):
            group=(number-1)//ipg;table=u32(read(max(block,2048)+group*32,32),8)
            return read(table*block+(number-1)%ipg*inode_size,inode_size)
        def physical(raw,index):
            pointers=struct.unpack_from('<15I',raw,40)
            if index<12:return pointers[index]
            index-=12;per=block//4
            for depth in (1,2,3):
                count=per**depth
                if index<count:
                    pointer=pointers[11+depth]
                    for level in range(depth-1,-1,-1):
                        require(pointer!=0,'Sparse AP/directory mapping is not expected')
                        slot=index//(per**level);index%=per**level
                        pointer=u32(read(pointer*block+slot*4,4),0)
                    require(pointer!=0,'Sparse AP/directory mapping is not expected')
                    return pointer
                index-=count
            raise ValueError('Ext2 logical block exceeds supported tree')
        current=2
        for component in ('lib','appFw.so'):
            raw=inode(current);size=u32(raw,4)
            require(struct.unpack_from('<H',raw)[0]&0xf000==0x4000,'AP path component is not a directory')
            data=b''.join(read(physical(raw,i)*block,block) for i in range((size+block-1)//block))[:size]
            at=0;matches=[]
            while at<len(data):
                number,length,name_size,_=struct.unpack_from('<IHBB',data,at)
                require(length>=8 and length%4==0 and at+length<=len(data),'Invalid ext2 directory entry')
                if number and data[at+8:at+8+name_size]==component.encode('ascii'):matches.append(number)
                at+=length
            require(len(matches)==1,'AP path is missing or ambiguous');current=matches[0]
        raw=inode(current)
        require(struct.unpack_from('<H',raw)[0]&0xf000==0x8000 and u32(raw,4)==99960744,'Unexpected AP inode')
        intervals=[]
        for start,end in ranges:
            while start<end:
                logical,inside=divmod(start,block);count=min(end-start,block-inside)
                at=physical(raw,logical)*block+inside;intervals.append((at,at+count));start+=count
        intervals.sort()
        require(all(a[1]<=b[0] for a,b in zip(intervals,intervals[1:])),'AP block aliases reviewed patches')
        return intervals,{'block_size':block,'free_blocks':u32(sb,12),'reserved_blocks':u32(sb,8),
                          'free_inodes':u32(sb,16),'AP_inode':current}

def compare_partition_outside_ap(base,target,ranges):
    before,geometry=ext2_ap_intervals(base,ranges);after,target_geometry=ext2_ap_intervals(target,ranges)
    require(before==after and geometry==target_geometry,'AP allocation or n15 capacity metadata changed')
    require(Path(base).stat().st_size==Path(target).stat().st_size,'n15 partition length changed')
    with Path(base).open('rb') as a,Path(target).open('rb') as b:
        cursor=0
        for start,end in before+[(Path(base).stat().st_size,Path(base).stat().st_size)]:
            a.seek(cursor);b.seek(cursor)
            while cursor<start:
                count=min(start-cursor,4<<20)
                require(a.read(count)==b.read(count),'n15 bytes changed outside mapped AP patches')
                cursor+=count
            cursor=end
    return geometry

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

def bind_legacy(plain,folder):
    """Bind archived 2.49 code to the fully validated historical plaintext."""
    plain,folder=Path(plain),Path(folder)
    require(sha(plain)==PINNED['2.49'][1],'Historical 2.49 plaintext differs')
    require(sha(LEGACY_ELF)==LEGACY_ELF_SHA,'Archived 2.49 ELF identity differs')
    folder.mkdir()
    with plain.open('rb') as source:
        source.seek(1253888)
        with tarfile.open(fileobj=source,mode='r:') as archive:
            selected=[item for item in archive if item.name=='0700_part_image/dev/nflasha15']
            require(len(selected)==1 and selected[0].isfile(),'Historical n15 is missing or ambiguous')
            with (folder/'nflasha15').open('xb') as dest:
                shutil.copyfileobj(archive.extractfile(selected[0]),dest,4<<20)
    _,_,ap=files(folder/'nflasha15',readExt2)
    require(ap is not None and hashlib.sha256(ap).hexdigest()==LEGACY_AP,'Historical AP differs')
    entry,address,code,_=elf_code(LEGACY_ELF)
    require(entry==address==0x3e90310 and hashlib.sha256(code).hexdigest()==LEGACY_CODE_SHA
            and ap[address:address+len(code)]==code,'Archived worker differs from fixed 2.49 DAT')
    return {'elf_sha256':LEGACY_ELF_SHA,'code_sha256':LEGACY_CODE_SHA,
            'plaintext_sha256':PINNED['2.49'][1],'appFw_sha256':LEGACY_AP,
            'published_AP_byte_exact':True,'recompiled':False}

def audit(base,target,out,legacy_plain):
    base,target,out=Path(base),Path(target),Path(out)
    expected=json.loads((ROOT/'research/sd-lut/2.51/build-report.json').read_text(encoding='utf-8'))
    require(expected['ok'] and expected['version']=='2.51' and expected['camera_io'] is False and expected['hardware_acceptance']=='pending','Invalid 2.51 build metadata')
    require((expected['dat_sha256'],expected['plaintext_sha256'])==PINNED['2.51'],'Build metadata differs from pinned identity')
    require(expected['base_dat_sha256']==PINNED['2.50'][0]
            and expected['base_appFw_sha256']==BASE_AP and PINNED['2.50'][1]==BASE_PLAIN,
            'Build metadata does not name the fixed 2.50 base')
    require(sha(base)==BASE_PLAIN and sha(target)==expected['plaintext_sha256'],'Plaintext identity differs')
    require(EXPECTED_RANGES,'2.51 AP patch allowlist has not been independently pinned')
    out.mkdir(parents=True,exist_ok=False);snapshots=[]
    legacy_binding=bind_legacy(legacy_plain,out/'legacy-2.49')
    for name,plain in [('base',base),('target',target)]:
        folder=out/name;folder.mkdir();tree,crcs=members(plain,folder)
        n15,resources,ap=files(folder/'nflasha15',readExt2)
        n8,cp,_=files(folder/'nflasha8',readFat);resources.update(cp)
        snapshots.append((tree,n15,n8,resources,ap,crcs))
    a,b=snapshots
    require(len(a[0])==len(b[0])==142 and a[0].keys()==b[0].keys(),'Tar membership differs')
    changed_members={p for p in a[0] if a[0][p]!=b[0][p]}
    require(changed_members==EXPECTED_MEMBERS,'2.51 may change only n15 and partition sums')
    for p in changed_members:
        require({k:v for k,v in a[0][p].items() if k!='sha256'}=={k:v for k,v in b[0][p].items() if k!='sha256'},'Tar metadata changed: '+p)
    require(a[1].keys()==b[1].keys() and sum(stat.S_ISREG(v['mode']) for v in b[1].values())==1031,'n15 inventory differs')
    changed_n15={p for p in a[1] if a[1][p]!=b[1][p]}
    require(changed_n15==EXPECTED_FILES==set(expected['changed_n15_paths']),'Unexpected n15 file changes')
    for p in changed_n15:
        require({k:v for k,v in a[1][p].items() if k not in ('size','sha256')}=={k:v for k,v in b[1][p].items() if k not in ('size','sha256')},'Filesystem metadata changed: '+p)
    require(a[2]==b[2] and sha(out/'base/nflasha8')==sha(out/'target/nflasha8'),'2.51 n8 must remain byte-identical to 2.50')
    require(hashlib.sha256(a[4]).hexdigest()==BASE_AP and hashlib.sha256(b[4]).hexdigest()==expected['appFw_sha256'],'AP identity differs')
    require(sha(PREVIOUS_ELF)==PREVIOUS_ELF_SHA,'Archived 2.50 ELF identity differs')
    previous_entry,previous_address,previous_code,_=elf_code(PREVIOUS_ELF)
    require(previous_entry==previous_address==0x3e90310
            and hashlib.sha256(previous_code).hexdigest()==PREVIOUS_CODE_SHA
            and a[4][previous_address:previous_address+len(previous_code)]==previous_code,
            'Archived 2.50 worker differs from the fixed base DAT')
    require(len(a[4])==len(b[4])==99960744,'AP length changed')
    require(a[4][0x3e96000:0x3e9e000]==bytes(32768),'Reviewed new worker cave is not empty in the base')
    require(a[4][0x3e90310:0x3e95834]==b[4][0x3e90310:0x3e95834],
            'Archived 2.50 worker bytes were changed')
    ranges=[(int(x,0),int(y,0)) for x,y in expected['patched_ap_ranges']]
    require(tuple(ranges)==EXPECTED_RANGES,'AP patches differ from independently reviewed regions')
    cursor=0
    for start,end in ranges:
        require(start>=cursor and a[4][cursor:start]==b[4][cursor:start],'AP changed outside declared regions')
        cursor=end
    require(a[4][cursor:]==b[4][cursor:],'AP changed after declared regions')
    capacity=compare_partition_outside_ap(out/'base/nflasha15',out/'target/nflasha15',ranges)
    raw_bin=(ROOT/'research/sd-lut/2.51/sd/A7CR6.BIN').read_bytes()
    require(hashlib.sha256(raw_bin).hexdigest()==BIN_SHA,'Companion BIN identity differs')
    require(len(a[3])==len(b[3])==71,'Resource manifest must contain 71 targets')
    require(a[3]==b[3],'2.51 must preserve all 71 default resource files byte-for-byte')
    counts=check_resources(a[3],b[3],raw_bin)
    require(counts['names']==408 and counts['exact_icons']==24 and counts['derived_icons']==0 and counts['cp_tables']==6,'Default 2.51 resources do not match all v7 views')
    fixture(out/'runtime-fixtures',a[3],a[4]);fixture(out/'target-fixtures',b[3],b[4])
    elf,_,compiled=build(out/'compiled')
    require(compiled['code_sha256']==expected['worker']['code_sha256'] and compiled['sources']==expected['worker']['sources'],'Compiled worker differs from release')
    code=(out/'compiled/sync-worker.bin').read_bytes();entry=int(compiled['entry'],0)
    require(entry==0x3e96000 and int(compiled['cave_end'],0)==0x3e9e000,'Compiled worker layout differs from review')
    require(b[4][entry:entry+len(code)]==code,'Actual DAT does not contain compiled worker')
    require(compiled.get('symbols')==expected['worker'].get('symbols'),'Worker symbol addresses differ')
    require(b[4][0x3e902f8:0x3e90308]==b'A7C2H001A7CRIC05','2.51 AP marker differs')
    end=int(compiled['cave_end'],0);padded=code+bytes(-len(code)%4)
    padded+=bytes.fromhex('1f2003d5')*((end-entry-len(padded))//4)
    require(len(padded)==end-entry and b[4][entry:end]==padded,'AP worker padding differs')
    symbols=compiled['symbols'];factory=int(symbols['a7cr_sync_start'],0);language=int(symbols['a7cr_languages'],0)
    require(int(symbols['a7cr_once'],0)==0x8ec7acc and entry<=factory<end and entry<=language and language+68*42<=entry+len(code),'Worker/factory/language/once addresses differ')
    require(b[4][language:language+68*42]==a[4][BASE_LANGUAGES:BASE_LANGUAGES+68*42],'Relocated language table changed')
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
    report={'ok':True,'version':'2.51','base_version':'2.50','base_plaintext_sha256':BASE_PLAIN,'target_plaintext_sha256':sha(target),
        'base_appFw_sha256':BASE_AP,'target_appFw_sha256':expected['appFw_sha256'],
        'tar_members':142,'changed_members':sorted(changed_members),'n15_files':1031,'changed_n15_files':1,'unchanged_n15_files':1030,
        'changed_n15_paths':sorted(changed_n15),'changed_n8_paths':[],'n8_byte_identical':True,'checks':counts,'compiled_worker':compiled,
        'partition_checksums_verified':verified,'default_71_resources_byte_identical':True,'reproduced_AP_byte_exact':True,
        'old_250_worker_byte_identical':True,
        'legacy_249_worker':legacy_binding,
        'previous_250_worker':{'elf_sha256':PREVIOUS_ELF_SHA,'code_sha256':PREVIOUS_CODE_SHA,
            'appFw_sha256':BASE_AP,'published_AP_byte_exact':True,'recompiled':False},
        'n15_outside_mapped_AP_patches_byte_identical':True,'n15_capacity':capacity,
        'camera_io':False,'hardware_acceptance':'pending'}
    (out/'content-audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base-plain',type=Path,required=True);p.add_argument('--target-plain',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--legacy-249-plain',type=Path,required=True)
    a=p.parse_args();audit(a.base_plain,a.target_plain,a.output,a.legacy_249_plain)

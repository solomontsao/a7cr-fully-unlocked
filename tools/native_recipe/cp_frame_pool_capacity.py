"""Check the pinned A7CR 2.53 allocation records without mounting media."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

from .cp_frame_pool import (
    FRAME_COUNT, MAIN_POOL_BYTES, MIN_POOL_BYTES, OLD_STRIDE, PAYLOAD_BYTES,
    SECOND_POOL_BYTES, SHARED_BYTES, SLOT_BYTES, SLOT_COUNT, SNAPSHOT_VA, TAIL_BYTES,
)
from .cp_pack import CP_BASE, CP_SHA256


DMM_SHA256='a89728ffe892f5113a6c598f13302b6b3f33229a944116427caf518c2b378bf0'


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _allocation_files(image):
    """Follow both FAT12 copies for the two short-name entries on n8."""
    if len(image)<512 or image[54:62]!=b'FAT12   ' or image[510:512]!=b'\x55\xaa':
        raise ValueError('Expected a FAT12 partition image')
    sector,per_cluster,reserved,tables,entries=struct.unpack_from('<HBHBH',image,11)
    fat_sectors=struct.unpack_from('<H',image,22)[0]
    if (sector,per_cluster,reserved,tables,entries,fat_sectors)!=(512,32,32,2,512,32):
        raise ValueError('Unexpected n8 filesystem geometry')
    first=reserved*sector
    table_size=sector*fat_sectors
    directory=first+2*table_size
    data=directory+entries*32
    cluster_bytes=per_cluster*sector
    fat=image[first:first+table_size]
    if len(image)<data or fat!=image[first+table_size:directory]:
        raise ValueError('FAT copies differ or partition truncated')
    files={}
    for at in range(directory,data,32):
        name=bytes(image[at:at+11])
        if not name[0]:break
        if name not in (b'DMMCFG  BIN',b'CPAPP-B BIN'):continue
        if name in files or image[at+11]&0x18:
            raise ValueError('Unexpected n8 directory entry')
        cluster,size=struct.unpack_from('<HI',image,at+26)
        seen=set();out=bytearray()
        while len(out)<size:
            start=data+(cluster-2)*cluster_bytes
            if not 2<=cluster<0xff0 or cluster in seen or start+cluster_bytes>len(image):
                raise ValueError('Invalid n8 file chain')
            seen.add(cluster)
            out.extend(image[start:start+cluster_bytes])
            raw=struct.unpack_from('<H',fat,cluster+cluster//2)[0]
            cluster=(raw>>(4 if cluster&1 else 0))&0xfff
        if cluster<0xff8:
            raise ValueError('Unexpected file chain terminator')
        files[name]=bytes(out[:size])
    if len(files)!=2:
        raise ValueError('Missing firmware allocation files')
    return files[b'DMMCFG  BIN'],files[b'CPAPP-B BIN']


def audit(image):
    dmm,cp=_allocation_files(image)
    if _sha(dmm)!=DMM_SHA256 or _sha(cp)!=CP_SHA256:
        raise ValueError('Exact A7CR 2.53 CP and DMMCFG sources required')
    instructions={
        0x479622:('0ff2580a','address of two resource IDs at 47967C'),
        0x47962C:('5af82460','load ID by native loop index'),
        0x47963A:('30f08ffa','call original resource opener 4A9B5C'),
        0x479642:('039909eb','read returned handle at +0x0C'),
        0x47964C:('4160edd3','store handle before the next iteration'),
        0x4796A8:('4ff4f572','limit main pool to 490 elements'),
        0x479852:('46f2b873','advance by original 0x67B8 stride'),
        0x23D234:('40f29d31','select expansion resource 0x39D'),
    }
    for va,(raw,_) in instructions.items():
        if cp[va-CP_BASE:va-CP_BASE+4].hex()!=raw:
            raise ValueError('Unexpected resource selection instruction')
    if struct.unpack_from('<2I',cp,0x47967C-CP_BASE)!=(0x2B4,0x2B5):
        raise ValueError('Main and secondary resource ID pair differs')
    rows=[]
    for label,resource,lookup,unit,at,capacity,group in (
        ('frame_pool',0x2B4,0x9DC0,0x3C2,0x490,MAIN_POOL_BYTES,8),
        ('secondary',0x2B5,0x9DD0,0x3C3,0x4A4,SECOND_POOL_BYTES,8),
        ('expanded',0x39D,0xA020,0x4DF,0x1C8C,SHARED_BYTES,12),
    ):
        mapping=struct.unpack_from('<4I',dmm,lookup)
        allocation=struct.unpack_from('<5I',dmm,at)
        if mapping!=(resource,0,unit,0xffffffff) or allocation!=(unit,capacity,0x10F,0,group):
            raise ValueError('Pinned resource mapping or allocation row differs')
        rows.append(dict(name=label,resource_id=hex(resource),lookup_offset=hex(lookup),
            mapping_words=[hex(x) for x in mapping],unit_id=hex(unit),allocation_offset=hex(at),
            allocation_words=[hex(x) for x in allocation],configured_bytes=capacity))
    used=OLD_STRIDE*FRAME_COUNT
    if used+TAIL_BYTES!=MIN_POOL_BYTES or MIN_POOL_BYTES>MAIN_POOL_BYTES or SHARED_BYTES!=4*PAYLOAD_BYTES:
        raise ValueError('Configured pool cannot contain the proposed tail')
    return dict(schema='a7cr-native-frame-pool-static-capacity/1',
        n8_sha256=_sha(image),dmmcfg_sha256=_sha(dmm),cp_sha256=_sha(cp),
        dmmcfg_bytes=len(dmm),both_fat_copies_equal=True,rows=rows,
        cp_evidence=[dict(va=hex(va),bytes=raw,role=role) for va,(raw,role) in instructions.items()],
        handles='runtime replies to 479610, never fixed IDs',native_count=FRAME_COUNT,
        native_stride=OLD_STRIDE,native_frame_bytes=used,configured_free_tail=MAIN_POOL_BYTES-used,
        rejected_larger_stride_bytes=0x6E10*FRAME_COUNT,slot_bytes=SLOT_BYTES,slot_count=SLOT_COUNT,
        frame_and_bank_links_bytes=4*(FRAME_COUNT+2),tail_bytes=TAIL_BYTES,
        unchanged_pool_bytes_remaining=MAIN_POOL_BYTES-MIN_POOL_BYTES,
        native_expansion_slots_reserved=SHARED_BYTES//PAYLOAD_BYTES,
        snapshot_addresses=[hex(SNAPSHOT_VA+i*PAYLOAD_BYTES) for i in range(2)],
        static_configuration_only=True,device_reply_captured=False,
        runtime_capacity_recheck_required=True,hardware_acceptance='pending',camera_io=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--n8',type=Path,required=True)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    raw=json.dumps(audit(args.n8.read_bytes()),indent=2)+'\n'
    if args.output:args.output.write_text(raw,encoding='utf-8')
    else:print(raw,end='')


if __name__=='__main__':main()

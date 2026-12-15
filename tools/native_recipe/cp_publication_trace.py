"""Reproduce bounded static publication/reader evidence from the pinned CP.

This is an instruction inventory, not a reachability or camera acceptance
proof. It includes split MOVW/MOVT callback construction because a direct-BL
search alone misses the B0C242 constructor reader. No firmware is emitted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

from .cp_pack import CP_BASE,CP_SHA256

TARGETS={
    0x4B6E10:'master_initialization_caller',0xB2DF9E:'master_initialization',
    0xB2BFA4:'main_video_reader',0xB2BF1C:'preparation_reader',
    0xB2BF54:'conditional_preparation_reader',0x4E2628:'main_native_upload',
    0x4E2718:'native_prepare',0x4E28E4:'native_processing_parameters',
    0x4E27E0:'native_gamma_postprocess',0x74C408:'colour_getter',
    0x8C9A5A:'gamma_getter',0x771930:'old_colour_copy_consumers',
    0x749C94:'owner_colour_copy',0xB0C242:'frame_constructor_callback',
    0x473C3C:'frame_constructor',0xADADCE:'other_native_upload',
    0xADADC6:'other_native_upload_default',0x48684C:'other_upload_callback',
    0xB1CC3A:'other_upload_control',0xB13DCA:'other_upload_dispatch',
    0x42CF40:'residual_native_uploader',0xADB76A:'published_parameter_table',
    0xACD34C:'parameter_status_query',0xACD37E:'parameter_status_query_2',
    0xADB760:'parameter_table_for_apply_or_status',
    0x74C830:'apply_colour',0x75E0BA:'apply_lut_pointer',
    0xADB58A:'applied_lut_descriptor',0xADB2EA:'main_lut_table_reader',
    0xADB29E:'main_table_first_group',0xADB316:'main_table_third_group',
    0xADB420:'prepare_table_first',0xADB448:'prepare_table_second',
    0xB30726:'frame_first_group',0xB3074E:'frame_prepare_first',
    0xB307AE:'frame_prepare_second',0xB3080E:'frame_residual_group',
    0xB3086E:'frame_third_group',0xB2E73E:'master_bind',
    0x74A6D6:'alternate_builder_a',0x74A9D4:'alternate_builder_b',
    0x74B364:'alternate_builder_c',0xADAF68:'alternate_upload_b',
    0xADB006:'alternate_upload_a',0xADB00E:'alternate_upload_c',
    0x78AC38:'cpu_upload',0x42D0AA:'sync_release',
    0xB289E8:'enqueue_video_record',
}

# Exact function starts avoid interpreting the second halfword of an earlier
# instruction as a new instruction. Selected spans keep the public artifact
# bounded; callbacks/branches outside them are recorded separately below.
SPANS=(
    (0xB2BF1C,0xB2BFE0),(0x4E2628,0x4E2710),(0x4E2718,0x4E27D4),
    (0xADB420,0xADB470),(0xADB2EA,0xADB316),(0x42D0F8,0x42D10A),
    (0xADADCE,0xADAF68),(0x771930,0x771998),(0x749C94,0x749D00),
    (0xB0C242,0xB0C304),(0x473DA2,0x473DF8),(0xB0D752,0xB0D77C),
    (0xB2DF9E,0xB2E00E),(0xB2E460,0xB2E488),(0xB2E6D2,0xB2E73E),
    (0xACD34C,0xACD3B0),(0x4DDC18,0x4DDC66),
)


def trace(cp):
    from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
    if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP required')
    cs=Cs(CS_ARCH_ARM,CS_MODE_THUMB)
    words=struct.unpack('<'+'H'*(len(cp)//2),cp[:len(cp)//2*2])
    refs=[];constructed=[]
    for n in range(len(words)-1):
        a,b=words[n:n+2];at=CP_BASE+2*n
        if a&0xF800==0xF000 and b&0xD000 in (0xD000,0x9000):
            s=(a>>10)&1
            displacement=(s<<24)|((1^((b>>13&1)^s))<<23)|((1^((b>>11&1)^s))<<22)
            displacement|=((a&1023)<<12)|((b&2047)<<1)
            if s:displacement-=1<<25
            target=at+4+displacement
            if target in TARGETS:
                ins=list(cs.disasm(cp[2*n:2*n+4],at))
                if len(ins)==1 and ins[0].mnemonic in ('bl','b.w'):
                    refs.append(dict(at=hex(at),target=hex(target),name=TARGETS[target],
                                     instruction=ins[0].mnemonic,bytes=ins[0].bytes.hex()))
        if a&0xFBF0==0xF240:
            low=(a&15)<<12|((a>>10)&1)<<11|((b>>12)&7)<<8|(b&255)
            candidates=[target for target in TARGETS if low==(target|1)&65535]
            if not candidates:continue
            reg=(b>>8)&15
            for j in range(n+2,min(n+18,len(words)-1)):
                x,y=words[j:j+2]
                if x&0xFBF0!=0xF2C0 or (y>>8)&15!=reg:continue
                high=(x&15)<<12|((x>>10)&1)<<11|((y>>12)&7)<<8|(y&255)
                target=(high<<16)|low
                if target&~1 in candidates:
                    constructed.append(dict(movw=hex(at),movt=hex(CP_BASE+2*j),
                        register=reg,target=hex(target),name=TARGETS[target&~1]))
                break
    # Include 16-bit unconditional tails too. A candidate is not a proof
    # of execution. Search just their signed 11-bit halfword interval.
    short=[]
    for target,name in TARGETS.items():
        for at in range(max(CP_BASE,target-2050),min(CP_BASE+len(cp)-1,target+2046),2):
            ins=words[(at-CP_BASE)//2]
            if ins&0xF800==0xE000 and ins&0x7FF==((target-at-4)//2)&0x7FF:
                short.append(dict(at=hex(at),target=hex(target),name=name))
    literals=[]
    for target,name in TARGETS.items():
        needle=struct.pack('<I',target|1);at=0
        while (at:=cp.find(needle,at))>=0:
            if at%4==0:literals.append(dict(at=hex(CP_BASE+at),target=hex(target|1),name=name))
            at+=1
    spans=[]
    for low,high in SPANS:
        data=cp[low-CP_BASE:high-CP_BASE]
        instructions=[dict(at=hex(i.address),bytes=i.bytes.hex(),mnemonic=i.mnemonic,operands=i.op_str)
                      for i in cs.disasm(data,low)]
        spans.append(dict(start=hex(low),end=hex(high),sha256=hashlib.sha256(data).hexdigest(),
                          instructions=instructions))
    return dict(schema=1,cp_sha256=CP_SHA256,kind='bounded_static_instruction_inventory',
        instruction_execution=False,complete_reader_coverage=False,
        runtime_acceptance=False,capability_issued=False,
        limitations=['Direct encodings and pointer construction are not whole-program reachability.',
                     'No hardware, task wait, allocator failure, or upload is replaced here.'],
        direct_branch_candidates=refs,short_tail_candidates=short,split_pointer_candidates=constructed,
        aligned_literal_candidates=literals,spans=spans)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cp',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    report=trace(args.cp.read_bytes())
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x') as stream:
        json.dump(report,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(output=str(args.output),cp_sha256=CP_SHA256,
        direct_candidates=len(report['direct_branch_candidates']),
        pointer_candidates=len(report['split_pointer_candidates']),
        runtime_acceptance=False)))


if __name__=='__main__':main()

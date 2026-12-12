"""Independent byte decoder for every aligned Thumb BL to three native entries.

This is a direct-encoding inventory, not proof of all executable or indirect
callers. No firmware, camera or installed artifact is modified.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[4]))
from tools.native_recipe.cp_absolute import CALL_SITES
from tools.native_recipe.cp_pack import CP_BASE,CP_SHA256


def verify(cp):
    if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
        raise ValueError('Exact pinned CP source required')
    targets={0x7512AA:'matrix',0x7514FC:'primary_cc1',0x751854:'secondary_cc1'}
    found=[]
    for offset in range(0,len(cp)-3,2):
        a=int.from_bytes(cp[offset:offset+2],'little')
        b=int.from_bytes(cp[offset+2:offset+4],'little')
        if a&0xF800!=0xF000 or b&0xD000!=0xD000:
            continue
        s=(a>>10)&1;j1=(b>>13)&1;j2=(b>>11)&1
        immediate=(s<<24)|(((j1^s)^1)<<23)|(((j2^s)^1)<<22)|((a&1023)<<12)|((b&2047)<<1)
        if s:immediate-=1<<25
        target=CP_BASE+offset+4+immediate
        if target in targets:
            found.append((CP_BASE+offset,targets[target]))
    expected=[(address,name) for address,name,_ in CALL_SITES]
    if sorted(found)!=sorted(expected):
        raise AssertionError('Direct-call encoding inventory differs from patched sites')
    return dict(schema='a7cr-native-direct-call-cross-review/1',passed=True,
        cp_sha256=CP_SHA256,call_sites=[dict(va=hex(a),component=n) for a,n in found],
        count=len(found),all_declared_direct_encodings_covered=True,
        complete_indirect_call_graph_proven=False,camera_io=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp',type=Path,default=os.environ.get('A7CR_NATIVE_CP_SOURCE'))
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.cp is None:parser.error('Provide --cp or A7CR_NATIVE_CP_SOURCE')
    report=verify(args.cp.read_bytes())
    raw=json.dumps(report,indent=2)+'\n'
    if args.output:
        with args.output.open('x') as stream:stream.write(raw)
    else:print(raw,end='')


if __name__=='__main__':main()

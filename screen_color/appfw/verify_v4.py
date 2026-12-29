#!/usr/bin/env python3
"""Independent verification of the V4 appFw candidate and its stage2 windows."""
from __future__ import annotations
import hashlib, json, struct, sys
from pathlib import Path
from io import BytesIO
from elftools.elf.elffile import ELFFile

HERE=Path(__file__).resolve().parent
WS=HERE.parents[4]
V4=HERE.parent
RPRIME=WS/'work/screencolor-port/round7/rprime/appfw/candidates/studio211/appFw-menu.so'
STOCK=WS/'work/screencolor-port/round7/v3/stage2/build/stock_cache/appfw.bin'
CAND=HERE/'candidates/studio211/appFw-menu.so'
RPRIME_SHA='f7a1f6517535d053c14452bac414de0ad7758543fd888329d6e083c45784af26'
STOCK_SHA='10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a'
V4_SHA='26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2'
U=json.load(open(V4/'uxc'/'labels.json')); BY_ID={int(x['id'],16):x for x in U['labels']}

def sha(b): return hashlib.sha256(b).hexdigest()
def foff(va): return va-0x10000 if va>=0x51B7718 else va
def u32(b,o): return struct.unpack_from('<I',b,o)[0]
def q32(b,va): return u32(b,foff(va))

def main():
    a=RPRIME.read_bytes(); s=STOCK.read_bytes(); b=CAND.read_bytes()
    checks=[]; fails=[]
    def ck(name,ok,detail=''):
        checks.append({'name':name,'ok':bool(ok),'detail':str(detail)})
        if not ok: fails.append(name)
    ck('candidate size 99960744', len(b)==99960744, len(b))
    ck('candidate sha == V4', sha(b)==V4_SHA, sha(b))
    ck('rprime input sha', sha(a)==RPRIME_SHA); ck('stock input sha', sha(s)==STOCK_SHA)
    # ELF structure
    ea=ELFFile(BytesIO(a)); eb=ELFFile(BytesIO(b))
    ck('ELF phdr count same', ea.num_segments()==eb.num_segments(), (ea.num_segments(),eb.num_segments()))
    ck('ELF section count same', ea.num_sections()==eb.num_sections())
    ck('ELF type/machine', eb.header['e_type']=='ET_DYN' and eb.header['e_machine']=='EM_AARCH64')
    for i in range(ea.num_segments()):
        pa,pb=ea.get_segment(i),eb.get_segment(i)
        ck(f'phdr {i} type/offset/vaddr/filesz unchanged', (pa['p_type'],pa['p_offset'],pa['p_vaddr'],pa['p_filesz'])==(pb['p_type'],pb['p_offset'],pb['p_vaddr'],pb['p_filesz']))
    def secs(e):
        return [(x.name, x['sh_type'], x['sh_offset'], x['sh_size']) for x in e.iter_sections()]
    ck('section headers identical', secs(ea)==secs(eb))
    # relocations unchanged
    def rels(x):
        s=ELFFile(BytesIO(x)).get_section_by_name('.rela.dyn')
        return [r['r_offset'] for r in s.iter_relocations()], s.data()
    ra,sa_=rels(a); rb,sb_=rels(b)
    ck('reloc count unchanged 973540', len(ra)==len(rb)==973540, (len(ra),len(rb)))
    ck('reloc r_offsets unchanged', ra==rb)
    ck('rela bytes unchanged', sa_==sb_)
    # 5 R-prime reloc targets retained
    for va in (0x51f3960,0x51f3978,0x51f3990,0x5a5a140,0x5a5a150):
        ck(f'reloc target {va:#x} present', va in set(rb))
    # S-A raw bytes
    ck('speech gate patched', b[0x17b07cc:0x17b07d4].hex()=='00008052c0035fd6', b[0x17b07cc:0x17b07d4].hex())
    ck('clamp A stock', b[0x1c11f00:0x1c11f04].hex()=='f303002a', b[0x1c11f00:0x1c11f04].hex())
    ck('clamp B stock', b[0x2578868:0x257886c].hex()=='f303012a', b[0x2578868:0x257886c].hex())
    ck('clamp C stock', b[0x2b2c5f0:0x2b2c5f4].hex()=='610240b9', b[0x2b2c5f0:0x2b2c5f4].hex())
    # hook bytes = b cave; nop
    for site,base in ((0x1c11ee0,0x17b07fc),(0x1c11fd4,0x17b07fc),(0x1c120c8,0x17b07fc)):
        rel=(base-site)>>2; want=struct.pack('<II',0x14000000|(rel&0x03ffffff),0xd503201f)
        ck(f'notify hook {site:#x}', b[site:site+8]==want, b[site:site+8].hex())
    # sequence site bl -> entry2 0x17b0844
    site=0x34c6628; rel=(0x17b0844-site)>>2
    ck('sequence site bl -> 0x17b0844', b[site:site+4]==struct.pack('<I',0x94000000|(rel&0x03ffffff)), b[site:site+4].hex())
    # helper exact via ap_switch module (read-only)
    sys.path.insert(0,str(V4/'ap-switch'))
    import ap_switch as SW
    hl=SW.helper_layout(); h=SW.assemble_switch_helper()
    ck('helper exact at 0x17b07fc', b[0x17b07fc:0x17b07fc+len(h)]==h, f'len={len(h)} sha={sha(h)}')
    ck('helper len 272 / sha', len(h)==272 and sha(h)=='7908a56f47dec318b674c045a03a693fdbd7f7614d8f7a0adeb98d17360a52ee', (len(h),sha(h)))
    ck('cave end <= 0x17b096c', 0x17b07fc+len(h)<=0x17b096c, hex(0x17b07fc+len(h)))
    ck('ap_switch.verify_switch ok', SW.verify_switch(b)['ok'], SW.verify_switch(b)['failed'])
    # menu labels/values
    rows={'0x7d1':(0x5a45248,0x5a2e258,2,0x021c602a,0x021c602b),
          '0x7d2':(0x5a313a0,0x59e9488,7,0x021c602c,0x021c602d),
          '0x7d3':(0x5a3c3f8,0x59f0c60,15,0x021c602e,0x021c602f)}
    for k,(r,lv,cnt,t,d) in rows.items():
        ck(f'{k} title', q32(b,r)==t, hex(q32(b,r)))
        ck(f'{k} desc', q32(b,r+0xc)==d, hex(q32(b,r+0xc)))
        ck(f'{k} count', q32(b,r+0x54)==cnt, q32(b,r+0x54))
        ck(f'{k} optlist', q32(b,r+0x58)==lv, hex(q32(b,r+0x58)))
        ck(f'{k} attr', q32(b,r+0x64)==int(k,16), hex(q32(b,r+0x64)))
        ck(f'{k} ui_type 0x3f4', q32(b,r+0x14)==0x3f4, hex(q32(b,r+0x14)))
        ck(f'{k} getter/setter same as R-prime', (q32(b,r+0x78),q32(b,r+0x80))==(q32(a,r+0x78),q32(a,r+0x80)))
    for i,(lid,val) in enumerate([(0x21c600e,1),(0x21c600f,0)]):
        o=foff(0x5a2e258)+i*0xb8
        ck(f'0x7d1 opt{i} label/value/desc', (u32(b,o+8),u32(b,o+0x60),u32(b,o+0x10))==(lid,val,0x21c602b), (hex(u32(b,o+8)),u32(b,o+0x60)))
        ck(f'0x7d1 opt{i} key unchanged', u32(b,o)==u32(a,o))
    for i in range(7):
        o=foff(0x59e9488)+i*0xb8
        ck(f'0x7d2 opt{i}', (u32(b,o+8),u32(b,o+0x60),u32(b,o+0x10))==(0x21c6030+i,i,0x21c602d), hex(u32(b,o+8)))
        ck(f'0x7d2 opt{i} key unchanged', u32(b,o)==u32(a,o))
    for i in range(15):
        o=foff(0x59f0c60)+i*0xb8
        ck(f'0x7d3 opt{i}', (u32(b,o+8),u32(b,o+0x60),u32(b,o+0x10))==(0x21c6037+i,14-i,0x21c602f), (hex(u32(b,o+8)),u32(b,o+0x60)))
        ck(f'0x7d3 opt{i} key unchanged', u32(b,o)==u32(a,o))
    ck('0x7d3 opt15 untouched', b[foff(0x59f0c60)+15*0xb8:foff(0x59f0c60)+16*0xb8]==a[foff(0x59f0c60)+15*0xb8:foff(0x59f0c60)+16*0xb8])
    # R-prime page/SR invariants
    ck('page 0x36 count 12', q32(b,0x51f3878)==12, q32(b,0x51f3878))
    ents=[(struct.unpack_from('<Q',b,foff(0x51f3870)+0x10+i*0x18)[0],struct.unpack_from('<Q',b,foff(0x51f3870)+0x18+i*0x18)[0]) for i in range(12)]
    ck('page 0x36 entries[9..11]', ents[9:]==[(0x402,0x5a45248),(0x403,0x5a313a0),(0x404,0x5a3c3f8)], ents[9:])
    ck('SR count 2', q32(b,0x5a5a128)==2, q32(b,0x5a5a128))
    sr=[(struct.unpack_from('<Q',b,foff(0x5a5a138)+i*16)[0],struct.unpack_from('<Q',b,foff(0x5a5a138)+i*16+8)[0]) for i in range(2)]
    ck('SR children', sr==[(0x405,0x5a45308),(0x406,0x5a53970)], sr)
    # edit regions: every R-prime->V4 diff must lie in known S-A/menu areas
    diffs=[i for i in range(len(a)) if a[i]!=b[i]]
    allowed=[]
    def allow(off,n): allowed.extend(range(off,off+n))
    for off,n in ((0x1c11ee0,8),(0x1c11f00,4),(0x2578868,4),(0x2b2c5f0,4),(0x34c6628,4),(0x17b07fc,272)): allow(off,n)
    for r,lv,cnt,_,_ in rows.values(): allow(foff(r),16); allow(foff(r)+0x54,4)
    for lv,n in ((0x5a2e258,2),(0x59e9488,7),(0x59f0c60,16)):
        for i in range(n): allow(foff(lv)+i*0xb8+8,12); allow(foff(lv)+i*0xb8+0x60,4)
    ck('all V4 vs R-prime diffs inside expected S-A/menu regions', set(diffs)<=set(allowed), f'{len(diffs)} diff bytes, {len(set(diffs)-set(allowed))} outside')
    # label occurrence counts
    exp={0x021c600e:1,0x021c600f:1,0x021c602a:1,0x021c602b:3,0x021c602c:1,0x021c602d:8,0x021c602e:1,0x021c602f:16}
    for i in range(7): exp[0x021c6030+i]=1
    for i in range(15): exp[0x021c6037+i]=1
    for lid,n in exp.items():
        ck(f'_f {lid:#x} count {n}', b.count(struct.pack('<I',lid))==n, b.count(struct.pack('<I',lid)))
    # windows
    docs={d:json.load(open(HERE/'windows'/f'studio211-appfw-{d}.json')) for d in ('install','rollback','zero-change')}
    sys.path.insert(0,str(WS/'work/screencolor-port/round7/rprime/stage2'))
    import stage2_abi as A
    for d,doc in docs.items():
        errs=A.validate_windows_doc(doc); ck(f'windows {d} valid', not errs, errs[:3])
        ck(f'windows {d} count 64', doc['window_count']==64, doc['window_count'])
        ck(f'windows {d} shas', doc['before_sha256']==(sha(b) if d=='rollback' else sha(s)) and doc['after_sha256']==(sha(b) if d=='install' else sha(s)))
    ck('install before/after bytes 697', docs['install']['before_bytes']==697 and docs['install']['after_bytes']==697 and docs['install']['changed_bytes']==697)
    ck('zero flags 1 changed 0', docs['zero-change']['flags']==1 and docs['zero-change']['changed_bytes']==0 and docs['zero-change']['before_bytes']==697)
    ck('rollback changed 697', docs['rollback']['changed_bytes']==697)
    def replay(base,doc):
        out=bytearray(base)
        for w in doc['windows']:
            off=int(w['offset']); x=bytes.fromhex(w['after_hex']); out[off:off+len(x)]=x
        return bytes(out)
    ck('replay install stock->V4', replay(s,docs['install'])==b)
    ck('replay rollback V4->stock', replay(b,docs['rollback'])==s)
    ck('replay zero-change stock->stock', replay(s,docs['zero-change'])==s)
    req=128+64*16+697+697
    ck('request size 2546 <= 65517', req==2546 and req<=65517, req)
    # semantic mapping
    mapping=[]
    for i in range(15):
        o=foff(0x59f0c60)+i*0xb8; raw=u32(b,o+0x60); lid=u32(b,o+8)
        mapping.append({'i':i,'zh':BY_ID[lid]['zh'],'raw':raw,'display':15-raw,'tag':f'0xB0|{raw}'})
    ck('mapping: G+6 first raw14 display1', mapping[0]['zh']=='偏绿 G+6' and mapping[0]['display']==1)
    ck('mapping: standard index7 raw7 display8', mapping[7]['zh']=='标准 (0)' and mapping[7]['raw']==7 and mapping[7]['display']==8)
    ck('mapping: M+6 last raw0 display15', mapping[14]['zh']=='偏品 M+6' and mapping[14]['display']==15)
    res={'ok':not fails,'checks':checks,'failed':fails,'candidate_sha256':sha(b),'helper':{'len':len(h),'sha256':sha(h),'entry2_va':hex(hl['entry2_va'])},'windows':{'count':64,'before_bytes':697,'changed_bytes':697,'request_bytes':req},'mapping':mapping}
    (HERE/'evidence'/'verification.json').write_text(json.dumps(res,ensure_ascii=False,indent=1)+'\n')
    print(f'checks {len(checks)} total, {len(fails)} failed; candidate {sha(b)}')
    for f in fails: print('FAIL',f)
    print('mapping first/mid/last:',mapping[0],mapping[7],mapping[14])
    return 0 if not fails else 1

if __name__=='__main__':
    sys.exit(main())

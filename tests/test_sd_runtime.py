"""Offline executable-worker tests. Synthetic filesystem; no camera/device I/O."""
from __future__ import annotations
import ctypes
import os
from pathlib import Path
import struct
import sys
import zlib
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools.sd_lut.a7cr6 import A7CR6, build as make_bin, f0_encode_literal
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import Machine, File, PowerCut
from tools.sd_lut.runtime.oracle import Core, check_resources

BIN = (ROOT/'research/sd-lut/2.47/sd/A7CR6.BIN').read_bytes()
CP = '/cp/cpapp-b.bin'
JOURNAL = '/usr/share/app/.a7cr-sync2.journal'

def changed_bin():
    doc=A7CR6.parse(BIN);slots=[]
    for k in range(6):
        raw=bytearray(doc.icons[2*k]['raw']);selected=bytearray(doc.icons[2*k+1]['raw'])
        # Change every visible pixel; do not rely on fonts or the six shipped names.
        for y in range(35):
            for x in range(70):
                at=(y*80+x)*2
                struct.pack_into('<H',raw,at,(x*16+y*256+k*4096)|15)
                struct.pack_into('<H',selected,at,((x+y+k)&15)*4096|0x0f0f)
        slots.append({'name':('Future '+str(k+1)).ljust(31,'x'),'code':'T'+str(k+1),
            'table':bytes([k+1])*1215,'icon_unsel':bytes(raw),'icon_sel':bytes(selected)})
    return make_bin(slots)

def string_fixture():
    count=2866;base=(16+2*count+3)&~3
    b=bytearray(base);b[:8]=b'uxc\7\0\0\0\0';struct.pack_into('<HHI',b,8,8,5,count|(count<<12))
    b[16:16+2*count]=b'\xff\xff'*count
    for i,text in [(0,b'Untouched resource')]+[(2860+k,b'Old '+str(k).encode()) for k in range(6)]:
        struct.pack_into('<H',b,16+2*i,(len(b)-base)//4)
        b+=struct.pack('<I',0x1e00a000+i)+text+b'\0'
        b+=bytes(-len(b)%4)
    return bytes(b)

def image_fixture(group):
    ids=([0x6c5+k for k in range(6)]+[0x8ef+13*k for k in range(6)]+[0x181a+13*k for k in range(6)]) if not group else [0x13a3+k for k in range(6)]
    count=max(ids)+1;desc=count|(((count+1)&~1)<<12);base=16+((desc>>11)&0x7ffc)
    b=bytearray(base);b[:8]=b'uxd\7\0\0\0\0';struct.pack_into('<HHI',b,8,8,group,desc)
    b[16:16+2*count]=b'\xff\xff'*count
    payloads=[]
    for i in [0]+ids:
        at=len(b);struct.pack_into('<H',b,16+2*i,(at-base)//4)
        small=group or i>=0x181a
        w,h,stride=(58,30,64) if small else (70,35,80)
        payload=f0_encode_literal(bytes([0x31,0x42])*(stride*h))
        b+=struct.pack('<IIHHII',0x1a000000+group*8192+i,0xc0000000,w,h,len(payload),0)
        payloads.append((at,payload))
    for at,payload in payloads:
        struct.pack_into('<I',b,at+16,len(b)-at-4);b+=payload
    return bytes(b)

def synthetic():
    langs=[f'string_test{i:02d}_horizontal.uxc' for i in range(68)]
    names=b''.join(n.encode().ljust(42,b'\0') for n in langs)
    data={'/usr/share/app/'+n:string_fixture() for n in langs}
    data.update({'/usr/share/app/image_00_32_IPSX.uxc':image_fixture(0),
                 '/usr/share/app/image_01_32_IPSX.uxc':image_fixture(1)})
    cp=bytearray(b'\xa5'*(0x8020+7290+100));cp[0x8000:0x8008]=b'A7L6'+struct.pack('<I',0x10006)
    data[CP]=bytes(cp)
    return names,{p:File(b,i+1) for i,(p,b) in enumerate(data.items())}

@pytest.fixture(scope='session')
def compiled(tmp_path_factory):
    out=Path(os.environ.get('A7CR_RUNTIME_BUILD',tmp_path_factory.mktemp('runtime-build')))
    elf,library,report=build(out)
    return elf,Core(library),report

def raw(files,keys):return {p:files[p].data for p in keys}

def test_memory_core_and_changed_artwork(compiled):
    _,core,_=compiled;_,files=synthetic();old=raw(files,files)
    for data in [BIN,changed_bin()]:
        assert core.lib.sync_validate(data,len(data))==0
        new={p:core.transform(p,b,data) for p,b in old.items()}
        assert check_resources(old,new,data)=={'language_files':68,'names':408,'exact_icons':12,'derived_icons':12,'cp_tables':6}
        again={p:core.transform(p,b,data) for p,b in new.items()}
        assert again==new
        old=new
    for data in [b'',b'123456789',bytes(range(256))*100]:
        assert core.lib.sync_crc(data,len(data))==zlib.crc32(data)

@pytest.mark.parametrize('offset',[0,8,24,28,64,0x1cba,0x1cc2,0x1e42,0x1e56,0x1fa6,0x14756])
def test_corrupt_bin_rejected(compiled,offset):
    _,core,_=compiled;bad=bytearray(BIN);bad[offset]^=0x40
    assert core.lib.sync_validate(bytes(bad),len(bad))<0

def test_capacity_and_malformed_resources(compiled):
    _,core,_=compiled
    for name,data,fun in [('names',string_fixture(),core.lib.sync_names),('bank',image_fixture(0),core.lib.sync_bank)]:
        buffer=ctypes.create_string_buffer(data)
        args=[buffer,len(data),len(data),BIN]+([0] if name=='bank' else [])
        assert fun(*args)<0 and buffer.raw[:len(data)]==data
        buffer[0]=0
        assert fun(*args)<0
    header=ctypes.create_string_buffer(string_fixture()[:16])
    assert core.lib.sync_names(header,16,16,BIN)<0

@pytest.mark.parametrize('slide',[0,0x40000000])
def test_worker_switch_idempotent_and_aslr(compiled,slide):
    elf,core,_=compiled;languages,files=synthetic();before=raw(files,files)
    for data in [BIN,changed_bin()]:
        machine=Machine(elf,languages,files,data,slide=slide,accelerate_crc=False)
        result=machine.run();assert result['status']==0 and result['changed']==71
        after=raw(machine.files,before)
        check_resources(before,after,data)
        assert after=={p:core.transform(p,b,data) for p,b in before.items()}
        repeat=Machine(elf,languages,machine.files,data,slide=slide,accelerate_crc=False)
        result=repeat.run();assert result['status']==0 and result['changed']==0
        assert not [e for e in repeat.events if e['op'] in ('write','pwrite','rename','unlink') and e['path'].startswith(('/usr','/cp'))]
        files=repeat.files;before=after

@pytest.mark.parametrize('bad',[None,b'',BIN[:-1],b'\0'*len(BIN)])
def test_worker_missing_invalid_bin_no_writes(compiled,bad):
    elf,_,_=compiled;languages,files=synthetic();m=Machine(elf,languages,files,bad)
    assert m.run()['status']<0 and raw(m.files,files)==raw(files,files)
    assert not [e for e in m.events if e['op'] in ('write','pwrite','rename','unlink') and e['path'].startswith(('/usr','/cp'))]

@pytest.mark.parametrize('scenario',['read_only','disk_full','stage_fsync','rename','cp_short_then_error','symlink','orphan','read_error'])
def test_faults_preserve_or_restore_old_files(compiled,scenario):
    elf,_,_=compiled;languages,files=synthetic();fired=0
    if scenario=='symlink':files[next(iter(files))].mode=0o120777
    if scenario=='orphan':files['/usr/share/app/.string_test00_horizontal.uxc.a7s2-stage']=File(b'foreign',9999)
    def fault(m,e):
        nonlocal fired
        match=(scenario=='read_only' and e['op']=='open' and e['flags']&64 and e['path']==JOURNAL or
            scenario=='disk_full' and e['op']=='write' and 'image_00' in e['path'] or
            scenario=='stage_fsync' and e['op']=='fsync' and e['path'].endswith('-stage') or
            scenario=='rename' and e['op']=='rename' and 'test03' in e['path'] or
            scenario=='read_error' and e['op']=='read' and 'test03' in e['path'])
        if match and not fired:fired+=1;return -28 if scenario=='disk_full' else -5
        if scenario=='cp_short_then_error' and e['op']=='pwrite' and fired<2:
            fired+=1;return 100 if fired==1 else -5
    m=Machine(elf,languages,files,BIN,fault=fault)
    result=m.run();assert result['status']<0
    assert raw(m.files,files)==raw(files,files)
    assert not [p for p in m.files if p not in files and p.startswith(('/usr','/cp'))]

@pytest.mark.parametrize('cut',['journal','backup','stage','first_rename','middle_rename','cp_partial','cp_complete','commit_rename','cleanup'])
def test_power_cut_then_recovery_without_bin(compiled,cut):
    elf,core,_=compiled;languages,files=synthetic()
    def fault(m,e):
        if cut=='cp_partial' and e['op']=='pwrite':return 100
        match=(cut=='journal' and e['op']=='fsync' and e['path']==JOURNAL or
            cut=='backup' and e['op']=='after_write' and e['path'].endswith('-back') or
            cut=='stage' and e['op']=='after_write' and e['path'].endswith('-stage') or
            cut=='first_rename' and e['op']=='after_rename' and 'test00' in e['path'] or
            cut=='middle_rename' and e['op']=='after_rename' and 'test40' in e['path'] or
            cut in ('cp_partial','cp_complete') and e['op']=='after_pwrite' or
            cut=='commit_rename' and e['op']=='after_rename' and e['path']==JOURNAL+'.commit' or
            cut=='cleanup' and e['op']=='after_unlink' and e['path'].endswith('-back'))
        if match:raise PowerCut()
    m=Machine(elf,languages,files,BIN,fault=fault);assert m.run()['power_cut']
    resumed=Machine(elf,languages,m.files,None);result=resumed.run();assert result['status']==-130
    expected=raw(files,files)
    if cut in ('commit_rename','cleanup'):expected={p:core.transform(p,b,BIN) for p,b in expected.items()}
    assert raw(resumed.files,files)==expected
    assert not [p for p in resumed.files if p not in files and p.startswith(('/usr','/cp'))]
    retry=Machine(elf,languages,resumed.files,changed_bin());assert retry.run()['status']==0
    check_resources(raw(files,files),raw(retry.files,files),changed_bin())

"""Run the immutable 48 B hand-off separately from the original queue."""
import gzip
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_ARCH_ARM64, UC_MODE_ARM, UC_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_LR, UC_ARM_REG_SP
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_LR, UC_ARM64_REG_SP

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'tools/native_recipe'
INPUT=ROOT/'docs/validation/sd260-continuity/video-timer.xml.gz'
BASE, BOX, BODY, LEASE, OTHER, FINAL, STOP = (0x10000,0x20000,0x20200,0x20400,
                                             0x20440,0x20480,0x30000)
SESSION=79


def sha(b):
    return hashlib.sha256(b).hexdigest()


def snapshots():
    root=ET.fromstring(gzip.decompress(INPUT.read_bytes()))
    reports=[json.loads(p.get('value')) for p in root.findall('.//property[@name="continuity_timer"]')]
    assert len(reports)==2 and sorted(x['interrupted_copy'] for x in reports)==[False,True]
    for x in reports:
        words=x['snapshot_words']
        a,b,c=[struct.pack('<12I',*words[k]) for k in ('before','after','private')]
        assert x['delta']==[0,8,36]
        assert c==(a[:24]+b[24:] if x['interrupted_copy'] else b)
        if x['interrupted_copy']:
            measured=a,b,c
    return measured


def arm_code(arch, folder):
    thumb=arch=='thumb'
    ld,elf=folder/'layout.ld',folder/'test.elf'
    ld.write_text('SECTIONS { . = 0x10000; .code : { KEEP(*(.text*)) *(.rodata*) } '
                  '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
    target=(['-target','thumb-freestanding-eabi','-mcpu=cortex_a9','-mthumb',
             '-mfloat-abi=soft','-mfpu=none'] if thumb else ['-target','aarch64-freestanding-none'])
    subprocess.run([sys.executable,'-m','ziglang','cc',*target,'-std=c11','-Oz','-g','-ffreestanding',
                    '-fno-builtin','-fno-lto','-fno-vectorize','-fno-slp-vectorize','-fno-pic',
                    '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
                    '-Wall','-Wextra','-Werror','-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none',
                    '-Wl,--entry=snap_start',f'-Wl,--script={ld}',str(SRC/'continuity_snapshot.c'),
                    '-o',str(elf)],check=True)
    with elf.open('rb') as f:
        linked=ELFFile(f)
        code=linked.get_section_by_name('.code').data()
        names={s.name:s['st_value'] for s in linked.get_section_by_name('.symtab').iter_symbols()
               if s.name.startswith('snap_')}
        assert len(names)==5 and all(BASE<=pc<BASE+len(code) for pc in names.values())
        assert not [s for s in linked.iter_sections()
                    if s['sh_flags']&2 and s.name!='.code' and s['sh_size']]
    return code,names


@pytest.mark.parametrize('arch',('thumb','aarch64'))
def test_splits(arch,tmp_path,record_property):
    old,new,mixed=snapshots()
    assert len(set((old,new,mixed)))==3
    code,names=arm_code(arch,tmp_path)
    thumb=arch=='thumb'
    if thumb:
        u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
        base,lr,sp=UC_ARM_REG_R0,UC_ARM_REG_LR,UC_ARM_REG_SP
    else:
        u=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
        base,lr,sp=UC_ARM64_REG_X0,UC_ARM64_REG_LR,UC_ARM64_REG_SP
    u.mem_map(BASE,0x30000)
    u.mem_write(BASE,code)
    mode=int(thumb)
    n=0

    def call(name,*values):
        nonlocal n
        for i,x in enumerate(values):
            u.reg_write(base+i,x)
        u.reg_write(sp,STOP-0x100)
        u.reg_write(lr,STOP+mode)
        u.emu_start(names['snap_'+name],STOP,count=6000)
        assert u.reg_read(sp)==STOP-0x100
        from unicorn.arm_const import UC_ARM_REG_PC
        from unicorn.arm64_const import UC_ARM64_REG_PC
        assert u.reg_read(UC_ARM_REG_PC if thumb else UC_ARM64_REG_PC)==STOP
        n+=1
        return struct.unpack('<i',struct.pack('<I',u.reg_read(base)&0xffffffff))[0]

    def put(data):
        u.mem_write(BODY,data)
        return call('publish',BOX,SESSION,BODY)

    def view(p):
        return int.from_bytes(u.mem_read(p+(12 if thumb else 16),4 if thumb else 8),'little')

    def clean():
        u.mem_write(BOX-8,b'L'*8+bytes(164)+b'R'*8)
        assert call('start',BOX,SESSION,8,2)==1

    def guards():
        assert u.mem_read(BOX-8,8)==b'L'*8 and u.mem_read(BOX+164,8)==b'R'*8

    for f,r in ((6,2),(7,2),(8,1),(8,3),(9,2)):
        assert call('start',BOX,SESSION,f,r)==-1
    naive=[]
    for cut in range(49):
        clean()
        assert call('begin',BOX,SESSION,LEASE)==0
        assert put(old)==1 and call('begin',BOX,SESSION,LEASE)==1
        p=view(LEASE)
        first=bytes(u.mem_read(p,cut))
        assert put(new)==1
        assert call('begin',BOX,SESSION,OTHER)==-1
        last=bytes(u.mem_read(p+cut,48-cut))
        assert first+last==old
        if old[:cut]+new[cut:] not in (old,new):
            naive.append(cut)
        assert call('end',BOX,LEASE,1)==1 and call('pending',BOX,SESSION)==1
        assert call('end',BOX,LEASE,1)==-1
        assert call('begin',BOX,SESSION,OTHER)==1 and u.mem_read(view(OTHER),48)==new
        assert call('end',BOX,OTHER,0)==1 and call('pending',BOX,SESSION)==1
        assert call('begin',BOX,SESSION,FINAL)==1
        assert call('end',BOX,OTHER,1)==-1 and u.mem_read(view(FINAL),48)==new
        assert call('end',BOX,FINAL,1)==1 and call('pending',BOX,SESSION)==0
        guards()
    assert naive==list(range(1,37))
    # An immutable read, with many later updates. Only the newest is pending.
    clean()
    assert put(old)==1 and call('begin',BOX,SESSION,LEASE)==1
    for i in range(1,257):
        payload=struct.pack('<12I',*([i]*12))
        assert put(payload)==1 and u.mem_read(view(LEASE),48)==old
    assert call('end',BOX,LEASE,1)==1 and call('begin',BOX,SESSION,OTHER)==1
    assert u.mem_read(view(OTHER),48)==payload and call('end',BOX,OTHER,1)==1
    guards()
    clean()
    assert put(old)==1 and call('publish',BOX,SESSION+1,BODY)==-1
    assert call('begin',BOX,SESSION+1,LEASE)==-1
    u.mem_write(BOX+16,struct.pack('<I',0xfffffffd))
    assert call('begin',BOX,SESSION,LEASE)==1 and call('end',BOX,LEASE,0)==1
    assert call('pending',BOX,SESSION)==1 and call('begin',BOX,SESSION,OTHER)==-3
    assert put(new)==-3
    guards()
    clean()
    u.mem_write(BOX+4,struct.pack('<I',0xfffffff5))
    assert put(new)==1 and put(old)==-3
    assert call('begin',BOX,SESSION,LEASE)==1 and u.mem_read(view(LEASE),48)==new
    assert call('end',BOX,LEASE,1)==1
    guards()
    record_property('continuity_snapshot',json.dumps(dict(
        arch=arch,box_bytes=164,code_bytes=len(code),code_sha256=sha(code),calls=n,
        samples=[sha(q) for q in (old,new,mixed)],cuts=49,naive_mixed_at=naive,
        protected_mixed=0,extra_publications=256,last_lease_abort=True,
        version_rotation=True,original_code_modified=False,hardware_overlap=False,
        integrated=False,platform_scheduler=False,format=8,revision=2),sort_keys=True))


def test_threads(tmp_path, record_property):
    binary=tmp_path/'snapshot'
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-pthread','-I',str(SRC),
                    str(ROOT/'tests/sd260_continuity_snapshot.c'),str(SRC/'continuity_snapshot.c'),
                    '-o',str(binary)],check=True)
    runs=[]
    for _ in range(5):
        total,read,skipped,retried=map(int,subprocess.check_output([str(binary)],timeout=30).split())
        assert total==100000 and read+skipped==total and read>=2 and skipped>=126
        runs.append(dict(published=total,consumed=read,coalesced=skipped,retries=retried))
    record_property('continuity_threads',json.dumps(runs,sort_keys=True))

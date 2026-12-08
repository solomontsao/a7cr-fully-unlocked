"""Execute the new factory through both original register-preserving AP hooks."""
from pathlib import Path
import struct
import pytest
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_HOOK_CODE
from unicorn.arm64_const import *
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import elf_code
from tools.sd_lut.runtime.patch_ap import retarget_stubs,STUB_START,BASE_FACTORY

ROOT=Path(__file__).resolve().parents[1]
@pytest.fixture(scope='module')
def factory_elf(tmp_path_factory):return build(tmp_path_factory.mktemp('factory'))[0]

@pytest.mark.parametrize('slide',[0,0x40000000])
@pytest.mark.parametrize('failure',[None,'missing_symbol','attr_init','stack','create'])
def test_actual_hook_preserves_registers_and_once_factory(factory_elf,slide,failure):
    entry,address,code,symbols=elf_code(factory_elf)
    factory=symbols['a7cr_sync_start']
    stubs=retarget_stubs((ROOT/'research/sd-lut/2.50/fixtures/original-249-hook-stubs.bin').read_bytes(),factory,BASE_FACTORY)
    uc=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    mapped=set()
    def memmap(start,size):
        for p in range(start&~4095,(start+size+4095)&~4095,4096):
            if p not in mapped:uc.mem_map(p,4096);mapped.add(p)
    for a,n in [(address,len(code)),(STUB_START,len(stubs)),(symbols['a7cr_once'],4),(0x165e8f0,4),(0x337b050,4),(0x34a93f4,4)]:memmap(a+slide,n)
    uc.mem_write(address+slide,code);uc.mem_write(STUB_START+slide,stubs)
    memmap(0x20000000,0x40000);memmap(0x30000000,4096)
    actions=[];created=[]
    funcs=['pthread_attr_init','pthread_attr_setdetachstate','pthread_attr_setstacksize','pthread_create','pthread_attr_destroy']
    fake={name:0x30000000+16*i for i,name in enumerate(funcs)}
    def reg(i):return uc.reg_read(UC_ARM64_REG_X0+i)
    def ret(v):uc.reg_write(UC_ARM64_REG_X0,v);uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_X30))
    def dlsym(uc,pc,size,user):
        name=bytes(uc.mem_read(reg(1),64)).split(b'\0',1)[0].decode()
        assert name in fake;actions.append(('resolve',name))
        ret(0 if failure=='missing_symbol' and name=='pthread_create' else fake[name])
    uc.hook_add(UC_HOOK_CODE,dlsym,begin=0x165e8f0+slide,end=0x165e8f0+slide)
    def call(uc,pc,size,name):
        actions.append(('call',name))
        if name=='pthread_attr_setdetachstate':assert reg(1)==1
        if name=='pthread_attr_setstacksize':assert reg(1)==0x40000
        if name=='pthread_create':
            assert reg(2)==entry+slide and reg(3)==0
            if failure!='create':created.append(reg(2));uc.mem_write(reg(0),struct.pack('<Q',1234))
        bad=(name=='pthread_attr_init' and failure=='attr_init' or name=='pthread_attr_setstacksize' and failure=='stack' or name=='pthread_create' and failure=='create')
        # Deliberately clobber all ABI caller-saved registers and SIMD state.
        for r in range(1,19):uc.reg_write(UC_ARM64_REG_X0+r,0x99990000+r)
        for r in list(range(8))+list(range(16,32)):uc.reg_write(UC_ARM64_REG_Q0+r,0x987654321)
        uc.reg_write(UC_ARM64_REG_NZCV,0xf0000000)
        ret(1 if bad else 0)
    for name,a in fake.items():uc.hook_add(UC_HOOK_CODE,call,user_data=name,begin=a,end=a)
    for hook,resume in [(STUB_START,0x337b050),(0x3e95948,0x34a93f4)]:
        regs=[0xabc00000+37*i for i in range(31)]
        # Unicorn x29/x30 constants are not contiguous with x0..x28.
        identifiers=[UC_ARM64_REG_X0+i for i in range(29)]+[UC_ARM64_REG_X29,UC_ARM64_REG_X30]
        for rid,v in zip(identifiers,regs):uc.reg_write(rid,v)
        vectors=[(i+1)*0x0102030405060708090a0b0c0d0e0f for i in range(32)]
        for i,v in enumerate(vectors):uc.reg_write(UC_ARM64_REG_Q0+i,v)
        stack=0x20040000-16;uc.reg_write(UC_ARM64_REG_SP,stack)
        uc.reg_write(UC_ARM64_REG_NZCV,0xa0000000);uc.reg_write(UC_ARM64_REG_FPCR,0x400000);uc.reg_write(UC_ARM64_REG_FPSR,0x10)
        uc.emu_start(hook+slide,resume+slide,timeout=1_000_000)
        assert uc.reg_read(UC_ARM64_REG_PC)==resume+slide
        assert [uc.reg_read(rid) for rid in identifiers]==regs
        assert [uc.reg_read(UC_ARM64_REG_Q0+i) for i in range(32)]==vectors
        assert uc.reg_read(UC_ARM64_REG_SP)==stack-0x40
        assert bytes(uc.mem_read(stack-0x40,16))==struct.pack('<QQ',regs[29],regs[30])
        assert uc.reg_read(UC_ARM64_REG_NZCV)==0xa0000000
        assert uc.reg_read(UC_ARM64_REG_FPCR)==0x400000 and uc.reg_read(UC_ARM64_REG_FPSR)==0x10
    assert len([x for x in actions if x[0]=='resolve'])==5,'Factory ran more than once'
    assert created==([entry+slide] if failure is None else [])
    assert struct.unpack('<I',bytes(uc.mem_read(symbols['a7cr_once']+slide,4)))[0]==1

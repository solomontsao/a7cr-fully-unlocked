"""Offline A7CR CPU transfer receipts on the existing 2.53 uploader.

Do not infer that an ISP latched the writes. The local status is useful for
rejecting interrupted, failed, stale or duplicate software completions.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from .cp_pack import CP_BASE, CP_SHA256
from .cp_publication_mutex import STATE as WORKSPACE, BYTES as WORKSPACE_BYTES

BASE,LIMIT=0x125900,0x125E80
STATE=WORKSPACE+28
BYTES=68
UPLOAD=0x42D01C
LOCK_RETURN=0x78AC52
UNLOCK_RETURN=0x78ACE4


@dataclass(frozen=True)
class AcknowledgementImage:
    base:int
    code:bytes
    entries:dict
    source_sha256:str


def build_ack(*,sd260=False):
    if type(sd260) is not bool:
        raise TypeError('sd260 must be a boolean')
    names={'na_begin','na_finish','na_reuse'}
    if sd260:
        names.add('na_invalidate')
    defines=['-DNR_SD260=1'] if sd260 else []
    from elftools.elf.elffile import ELFFile
    from tools.video_lut.clang_thumb import asm
    source=Path(__file__).with_suffix('.c')
    zig=[sys.executable,'-m','ziglang']
    if subprocess.check_output(zig+['version'],text=True).strip()!='0.13.0':
        raise ValueError('Transfer receipts require Zig 0.13.0')
    with tempfile.TemporaryDirectory() as directory:
        out=Path(directory)/'ack.elf';linker=Path(directory)/'ack.ld'
        linker.write_text(f'SECTIONS {{ . = {BASE}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9',
            '-mthumb','-mfloat-abi=soft','-mfpu=none','-fno-vectorize','-fno-slp-vectorize',
            '-Oz','-g','-fno-lto','-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
            '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
            '-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none','-Wl,--entry=na_begin',
            '-Wl,--script='+str(linker),*defines,str(source),'-o',str(out)],check=True)
        with out.open('rb') as stream:
            elf=ELFFile(stream);section=elf.get_section_by_name('.code')
            code=bytearray(section.data())
            entries={s.name:s['st_value']&~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                     if s.name.startswith('na_') and s['st_info']['type']=='STT_FUNC'}
            if (elf.header['e_machine']!='EM_ARM' or section['sh_addr']!=BASE
                    or set(entries)!=names
                    or any(not BASE<=v<BASE+len(code) for v in entries.values())):
                raise ValueError('Invalid transfer receipt entry layout')
            if any(s['sh_flags']&2 and s['sh_size'] and s.name!='.code' for s in elf.iter_sections()):
                raise ValueError('Transfer receipts cannot use implicit storage')
            if any(s['sh_type'] in ('SHT_REL','SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Unresolved transfer receipt relocation')

    def append(name,lines):
        while len(code)&3:code.extend(b'\x00\xbf')
        entries[name]=at=BASE+len(code)
        code.extend(asm('\n'.join(lines),at))

    # The 2.53 ack path checks the uploader's saved LR. Only an unmanaged
    # original call returns to 42D020. All managed transfers reach the same
    # native lock, eight CPU copy calls, unlock and gate clear. Keep a local
    # copy of the two transfer words so neither target nor source can change
    # between segments. The original arguments are checked after return.
    # Our return address excludes the two native pointer-only ACK stores.
    append('na_transfer',(
        'push {r0-r4,lr}','sub sp,#16','ldr r2,[r0,#4]','str r2,[sp,#4]',
        'ldr r2,[r1,#4]','str r2,[sp,#12]','mov r0,sp','add r1,sp,#8',
        'mov r2,r4',f'bl {entries["na_begin"]}',
        'cmn r0,#1','beq legacy','mov r4,r0','mov r0,sp','add r1,sp,#8','bl 0x78ac38',
        'add sp,#16',
        'push {r0-r3}','mov r0,r4','ldr r1,[sp,#16]','ldr r2,[sp,#20]',
        f'bl {entries["na_finish"]}','pop {r0-r3}','add sp,#16','pop {r4,pc}',
        'legacy:','add sp,#16','pop {r0-r4,lr}','b.w 0x78ac38',
    ))
    # The uploader pushes five registers and R11, leaving LR at SP+20.
    # Use the linked instruction address to recognize exactly our call.
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    calls=[i.address+5 for i in Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(
        bytes(code[entries['na_transfer']-BASE:]),entries['na_transfer'])
        if i.mnemonic=='bl' and int(i.op_str.lstrip('#'),0)==0x78AC38]
    if len(calls)!=1:raise ValueError('Missing managed transfer call')
    address=calls[0]
    caller=('ldr r1,[sp,#20]',f'movw r12,#{address&65535}',
            f'movt r12,#{address>>16}','cmp r1,r12')
    # Native 60747C can reject before locking or terminate after releasing
    # its interlock. Do not copy or unlock when such a rejection occurs.
    append('na_lock_return',(
        *caller,'bne original','cbz r0,original','mov r3,r0','b.w 0x78ace4',
        'original:','ldr r0,[r4,#4]','ldr r1,[r5,#4]','b.w 0x78ac56',
    ))
    # 42D0AA preserves R0 from 6075DC. Carry that result across the
    # remaining original STR and epilogue in caller-clobbered R3.
    append('na_unlock_return',(
        *caller,'it eq','moveq r3,r0','ldr r0,[r4,#4]','movs r1,#0','b.w 0x78ace8',
    ))
    if BASE+len(code)>LIMIT:
        raise ValueError(f'Transfer receipt code exceeds interval ({len(code)} bytes)')
    return AcknowledgementImage(BASE,bytes(code),entries,hashlib.sha256(source.read_bytes()).hexdigest())


def ack_patches(cp,image):
    """Retain the component's existing mutable workspace initializer."""
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP is required')
    if (STATE!=0x111FAC or STATE+BYTES!=WORKSPACE+WORKSPACE_BYTES
            or any(cp[STATE-CP_BASE:STATE-CP_BASE+BYTES])):
        raise ValueError('Unexpected transfer receipt storage')
    if (image.base!=BASE or not image.code or BASE+len(image.code)>LIMIT
            or any(cp[BASE-CP_BASE:LIMIT-CP_BASE])
            or any(v&1 or not BASE<=v<BASE+len(image.code) for v in image.entries.values())):
        raise ValueError('Unexpected transfer receipt layout')
    patches={BASE-CP_BASE:image.code}
    for site,original,branch,name in (
        (UPLOAD,'bl 0x78ac38','bl','na_transfer'),
        (LOCK_RETURN,'ldr r0,[r4,#4]\nldr r1,[r5,#4]','b.w','na_lock_return'),
        (UNLOCK_RETURN,'ldr r0,[r4,#4]\nmovs r1,#0','b.w','na_unlock_return'),
    ):
        if cp[site-CP_BASE:site-CP_BASE+4]!=asm(original,site):
            raise ValueError('Unexpected 2.53 transfer boundary')
        patches[site-CP_BASE]=asm(f'{branch} {image.entries[name]}',site)
    return patches

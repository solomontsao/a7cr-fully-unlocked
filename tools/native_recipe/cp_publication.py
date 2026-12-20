"""Pinned native reader ownership, with no upload/body success substitutes.

This module supplies the nonblocking protocol and the three common-reader
path's real readiness/tail hooks. It does not claim all readers, collector
coverage, task rescheduling or hardware visibility are complete.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from .cp_pack import CP_BASE,CP_SHA256

CODE_VA,CODE_LIMIT=0x125A00,0x126000
FRAME_CODE_VA,FRAME_LIMIT=0x10D500,0x10E000
STATE_VA,STATE_BYTES=0x111E80,80
MAGIC=0x3150554E
READINESS_CALL,UPLOAD_TAIL=0xB2BFBE,0xB2BFD0
PREPARE_READINESS=(0xB2BF30,0xB2BF68)
PREPARE_TAILS=(0xB2BF48,0xB2BF98)
PREPARE_NO_TAIL=0xB2BF90
COLLECTOR_ENTRIES=(0x4DCE08,0x4DDB24)
RESIDUAL_REUSE=0x42CF8A
FRAME_FIRST,FRAME_LAST=0x77194E,0x771964
FRAME_GETTERS=(0x75A11A,0x76D792,0x7600EA)
FRAME_COPY_ENTRY,FRAME_SOURCE=0x749C94,0x749CDA
STATUS_TABLE_ENTRY=0xACC59C
MASTER_PAIR_START,MASTER_PAIR_BIND=0xB2E46A,0xB2E4C6


@dataclass(frozen=True)
class PublicationImage:
    base: int
    code: bytes
    entries: dict
    assembly: dict
    source_sha256: str
    extra: object | None=None
    ack: object | None=None


def initial_state():
    return struct.pack('<I',MAGIC)+bytes(STATE_BYTES-4)


def build_publication(*, collector_return=None, frame_pool=None, post_return=None):
    from elftools.elf.elffile import ELFFile
    from tools.video_lut.clang_thumb import asm
    source=Path(__file__).with_suffix('.c')
    base=FRAME_CODE_VA if frame_pool is not None else CODE_VA
    options=[]
    ack=None
    if frame_pool is not None:
        from .cp_frame_pool import CODE_VA as frame_base, CODE_LIMIT as frame_limit
        if (frame_pool.base!=frame_base or not frame_pool.code
                or frame_pool.base+len(frame_pool.code)>frame_limit
                or any(not frame_base<=frame_pool.entries.get(name,0)<frame_base+len(frame_pool.code)
                       or frame_pool.entries[name]&1
                       for name in ('nf_frame_copy','nf_frame_epoch','nf_worker_capture'))):
            raise ValueError('Invalid frame ownership callback allocation')
        reader = 'nf_frame_readable' if 'nf_frame_alternate' in frame_pool.entries else 'nf_frame_epoch'
        entry = frame_pool.entries.get(reader, 0)
        if entry & 1 or not frame_base <= entry < frame_base+len(frame_pool.code):
            raise ValueError('Missing frame read eligibility check')
        options.append(f'-DNF_FRAME_EPOCH={entry}u')
        from .cp_publication_ack import build_ack
        sd260 = 'nf_frame_alternate' in frame_pool.entries
        if sd260:
            options.append('-DNP_BOUNDED_ADMISSION=1')
        ack=build_ack(sd260=sd260)
        options.append(f'-DNA_REUSE={ack.entries["na_reuse"]}u')
    zig=[sys.executable,'-m','ziglang']
    if subprocess.check_output(zig+['version'],text=True).strip()!='0.13.0':
        raise ValueError('Publication adapter requires Zig 0.13.0')
    with tempfile.TemporaryDirectory() as temporary:
        output,linker=Path(temporary)/'publication.elf',Path(temporary)/'publication.ld'
        linker.write_text(f'SECTIONS {{ . = {base}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9',
            '-mthumb','-mfloat-abi=soft','-mfpu=none','-fno-vectorize','-fno-slp-vectorize',
            '-Oz','-g','-fno-lto','-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
            '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
            '-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none','-Wl,--entry=np_read_try',
            '-Wl,--script='+str(linker),*options,str(source),'-o',str(output)],check=True)
        with output.open('rb') as stream:
            elf=ELFFile(stream);section=elf.get_section_by_name('.code')
            code=bytearray(section.data())
            entries={s.name:s['st_value']&~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                     if s.name.startswith('np_') and s['st_info']['type']=='STT_FUNC'}
            if elf.header['e_machine']!='EM_ARM' or section['sh_addr']!=base:
                raise ValueError('Publication adapter architecture/address differs')
            if any(s['sh_flags']&2 and s['sh_size'] and s.name!='.code' for s in elf.iter_sections()):
                raise ValueError('Publication adapter has unowned runtime storage')
            if any(s['sh_type'] in ('SHT_REL','SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Publication adapter has unresolved relocations')
    assembly={}
    def append(name,lines):
        while len(code)&3:code.extend(b'\x00\xbf')
        at=base+len(code);text='\n'.join(lines)
        entries[name]=at;assembly[name]=text;code.extend(asm(text,at))
    readiness=['push {r4,lr}']
    if frame_pool is not None:readiness.append('mov r4,r0')
    readiness+=['bl 0xb2724e','cmp r0,#0','beq rejected']
    if frame_pool is not None:
        readiness+=['mov r0,r4',f'bl {entries["np_frame_ready"]}']
    else:readiness.append(f'bl {entries["np_read_try"]}')
    append('np_readiness',readiness+['rejected:','pop {r4,pc}'])
    append('np_upload_return',(
        'push {r4,lr}','bl 0x4e2628','mov r4,r0',
        f'bl {entries["np_read_end"]}','mov r0,r4','pop {r4,pc}',
    ))
    append('np_prepare_return',(
        'push {r4,lr}','bl 0x4e27e0','mov r4,r0',
        f'bl {entries["np_read_end"]}','mov r0,r4','pop {r4,pc}',
    ))
    # B2BF54 may complete a successful readiness path without calling its
    # final native uploader. Release exactly that path; early frame/readiness
    # refusals share B2BFA2 but never own a reader and must not decrement it.
    append('np_prepare_no_tail',(
        'cbnz r0,native_tail','push {r0-r3,r12,lr}',
        'mrs r3,apsr','push {r3,r4}',f'bl {entries["np_read_end"]}',
        'pop {r3,r4}','msr APSR_nzcvq,r3','pop {r0-r3,r12,lr}','b.w 0xb2bfa2',
        'native_tail:','mov r0,r4','b.w 0xb2bf94',
    ))
    append('np_residual_reuse_branch',(
        'push {r0-r3,r12,lr}','mov r2,r0','mov r0,r6','mov r1,r4',
        f'bl {entries["np_residual_reuse"]}','str r0,[sp,#8]',
        'pop {r0-r3,r12,lr}','cmp r2,#0','beq force_upload',
        'tst r2,#0x80000000','bne already_uploaded','b.w 0x42d002',
        'force_upload:','b.w 0x42d000','already_uploaded:','b.w 0x42d036',
    ))
    # The full 749C94 owns the token, including its preceding 5A8/110-byte
    # copies and later native work. Its original frame pointer is retained
    # by 771930 at [sp+16]; the outer wrapper's token is [parent_r7+8].
    append('np_frame_native',('push {r4-r7,lr}','add r7,sp,#12',
                              f'b.w {FRAME_COPY_ENTRY+4}'))
    copy=[
        'push {r0-r4,lr}',f'bl {entries["np_frame_begin"]}','push {r0,r1}',
        'add r12,sp,#8','ldm.w r12,{r0-r3}','ldr r4,[sp,#24]',
        f'bl {entries["np_frame_native"]}','mov r4,r0',
    ]
    if frame_pool is not None:
        # A cold token contains only the copy count. Bank zero requests
        # private storage without claiming a managed epoch. The original
        # return is kept unmodified. A failed copy cannot set a valid epoch.
        copy+=['ldr r1,[sp]','tst r1,#1','beq release',
               'bic r1,r1,#3','ldr r0,[sp,#8]',f'bl {frame_pool.entries["nf_frame_copy"]}',
               'release:']
    append('np_frame_copy',copy+[
        'ldr r0,[sp]',f'bl {entries["np_frame_end"]}',
        'mov r0,r4','add sp,#24','pop {r4,pc}',
    ])
    clear_copy_mark=('bic r0,r0,#0x80000000',) if frame_pool is not None else ()
    append('np_frame_source',(
        'ldr r1,[r7,#8]','tst r1,#2','beq legacy',
        'bic r0,r1,#3',*clear_copy_mark,'add.w r0,r0,#0x2dc','legacy:','bx lr',
    ))
    # R8 is zero before the first call and used as zero again only after the
    # third. The original 771930 saves/restores its caller's R8. Its three
    # consumer entries have no other direct or table-pointer references in
    # the pinned source inventory; their getter hooks therefore use this
    # explicit, register-carried token, not a global/per-CPU scratch pointer.
    append('np_frame_first',(
        'ldr r12,[sp,#16]','ldr r8,[r12,#8]','b.w 0x75a10e',
    ))
    append('np_frame_last',(
        'push {r4,lr}','bl 0x7600b2','mov r4,r0','movs r0,#0','mov r8,r0',
        'mov r0,r4','pop {r4,pc}',
    ))
    for name,first in (('np_frame_saved_getter','ldr r0,[sp]'),
                       ('np_frame_getter','mov r0,r8')):
        append(name,(first,'tst r0,#2','beq legacy','bic r0,r0,#3',*clear_copy_mark,'bx lr',
                     'legacy:','b.w 0x74c408'))
    if frame_pool is not None:
        # In the original 4DCE08 frame R7 stays at entry SP - 8. The spare
        # word at [R7+12] is private to this caller. Preserve only the need
        # to dispatch and the scalar request; the native stack descriptor
        # dies at the original return. R0 is overwritten immediately.
        append('np_post_capture',(
            'push {r0-r3,r12,lr}',f'bl {entries["np_post_managed"]}',
            'cmp r0,#0','pop {r0-r3,r12,lr}','beq legacy',
            'movs r0,#1','str r0,[r7,#12]','str r2,[r7,#16]',
            'movs r0,#0','bx lr','legacy:','b.w 0x51013c',
        ))
        tail=['push {r4,lr}',f'bl {entries["np_post_run"]}']
        if post_return is not None:
            if not 0x1248D0 <= post_return < 0x124C00 or post_return&1:
                raise ValueError('Invalid post-return entry')
            tail += ['cbz r0,done',f'bl {post_return}']
        append('np_post_callback',tail+['done:','pop {r4,pc}'])
    # Both callbacks take only r0. Retain all entry registers while taking
    # the short ownership lock, then execute the full original function.
    # In particular, do not release at the event-2B setter: the main body
    # still has native bookkeeping and possible diagnostic work afterwards.
    for entry,name in zip(COLLECTOR_ENTRIES,('main','alternate')):
        native_name=f'np_{name}_native'
        append(native_name,('push {r4-r7,lr}','add r7,sp,#12',f'b.w {entry+4}'))
        lines=[
            'push {r0-r4,lr}',f'bl {entries["np_collector_enter"]}',
            'push {r0,r1}','add r12,sp,#8','ldm.w r12,{r0-r3}',
            'ldr r4,[sp,#24]',f'bl {entries[native_name]}','mov r4,r0',
            'ldr r0,[sp]','cbz r0,unregistered',f'bl {entries["np_collector_end"]}',
        ]
        if frame_pool is not None and name=='main':
            invoke=entries['np_post_callback']|1
            lines.insert(2,'movs r1,#0')
            before=lines.index('ldr r0,[sp]')
            lines[before:before]=[
                'ldr r1,[sp,#4]','cbz r1,skip_post','ldr r0,[sp,#8]',
                f'movw r1,#{invoke&65535}',f'movt r1,#{invoke>>16}',
                f'bl {entries["np_post_send"]}','skip_post:',
            ]
        if collector_return is not None:
            lines.append(f'bl {collector_return}')
        lines += ['unregistered:','mov r0,r4','add sp,#24','pop {r4,pc}']
        append(f'np_{name}_collector',lines)
    if frame_pool is not None:
        # Table entries 40h/41h both dereference the published parameter
        # table. Keep ownership until the eight-byte status cache returns.
        # On conflict take the existing "no query" epilogue, retaining the
        # last status. Every unrelated dispatch remains on its native path.
        append('np_status_dispatch',(
            'sub.w r1,r5,#64','cmp r1,#1','bhi native',
            'push {r0,r1}',f'bl {entries["np_read_try"]}','pop {r1,r2}','cbz r0,done',
            'ldr.w r1,[r1,r5,lsl #2]','mov r0,sp','blx r1',
            'mov r1,sp','mov r0,r4','bl 0xb4242e',
            'push {r0,r1}',f'bl {entries["np_read_end"]}','pop {r0,r1}',
            'done:','b.w 0xacc5c2',
            'native:','ldr.w r1,[r0,r5,lsl #2]','b.w 0xacc5a0',
        ))
        # R5 is dead until B2E4CE and preserved by all intervening callees.
        # Carry the read result through both original getters, their master
        # stores and the owner's derived pointers. In a busy reinitialization
        # leave just the two collector-owned families untouched, including
        # at the second (owner) binding. Execute unrelated bindings normally.
        append('np_master_pair',(
            f'bl {entries["np_read_try"]}','mov r5,r0','cbz r0,busy',
            'bl 0x8c9a5a','b.w 0xb2e46e',
            'busy:','bl 0x991e28','movw r1,#0x4e40','str r0,[r4,r1]','b.w 0xb2e488',
        ))
        append('np_master_bind',(
            'cbz r5,busy','push {r4,lr}','bl 0xb2e73e','mov r4,r0',
            f'bl {entries["np_read_end"]}','mov r0,r4','pop {r4,pc}',
            'busy:','push {r4,r5,r7,lr}','add r7,sp,#8','mov r4,r1','mov r5,r0',
            'bl 0xb2ea2c','movw r0,#0x4e40','ldr r0,[r5,r0]','str r0,[r4,#0x44]',
            'add.w r1,r0,#0x1ec','add.w r0,r0,#0x1e8','str r1,[r4,#0x70]',
            'str.w r0,[r4,#0x98]','b.w 0xb2e78e',
        ))
    if base+len(code)>(FRAME_LIMIT if frame_pool is not None else CODE_LIMIT):
        raise ValueError(f'Publication adapter exceeds reserved interval: {len(code)} bytes')
    extra=None
    if frame_pool is not None:
        from .cp_publication_mutex import build_workspace
        extra=build_workspace(frame_pool,entries)
    return PublicationImage(base,bytes(code),entries,assembly,
                            hashlib.sha256(source.read_bytes()).hexdigest(),extra,ack)


def publication_patches(cp,image,*,collector_guard=False):
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP is required')
    expected_base=FRAME_CODE_VA if 'np_frame_ready' in image.entries else CODE_VA
    if image.base!=expected_base or image.base+len(image.code)>(FRAME_LIMIT if expected_base==FRAME_CODE_VA else CODE_LIMIT):
        raise ValueError('Publication adapter is outside its reserved interval')
    if any(cp[STATE_VA-CP_BASE:STATE_VA-CP_BASE+STATE_BYTES]):
        raise ValueError('Publication state is not source-zero')
    patches={image.base-CP_BASE:image.code,STATE_VA-CP_BASE:initial_state()}
    if 'np_frame_ready' in image.entries:
        from .cp_publication_mutex import workspace_patches
        if any(cp[0x111F20-CP_BASE:0x111F40-CP_BASE]):
            raise ValueError('POST state is not vacant')
        if image.extra is None:raise ValueError('Missing native colour workspace ownership')
        patches.update(workspace_patches(cp,image.extra))
        from .cp_publication_ack import ack_patches
        if image.ack is None:raise ValueError('Missing transfer receipt callbacks')
        patches.update(ack_patches(cp,image.ack))
    hooks=[
        (READINESS_CALL,'bl 0xb2724e',f'bl {image.entries["np_readiness"]}'),
        (UPLOAD_TAIL,'b.w 0x4e2628',f'b.w {image.entries["np_upload_return"]}'),
    ]
    hooks += [(at,'bl 0xb2724e',f'bl {image.entries["np_readiness"]}') for at in PREPARE_READINESS]
    hooks += [(at,'b.w 0x4e27e0',f'b.w {image.entries["np_prepare_return"]}') for at in PREPARE_TAILS]
    hooks.append((PREPARE_NO_TAIL,'cbz r0,0xb2bfa2\nmov r0,r4',
                  f'b.w {image.entries["np_prepare_no_tail"]}'))
    hooks.append((RESIDUAL_REUSE,'lsls r1,r0,#24\nbpl 0x42d000',
                  f'b.w {image.entries["np_residual_reuse_branch"]}'))
    hooks += [(FRAME_FIRST,'bl 0x75a10e',f'bl {image.entries["np_frame_first"]}'),
              (FRAME_LAST,'bl 0x7600b2',f'bl {image.entries["np_frame_last"]}')]
    hooks += [(FRAME_COPY_ENTRY,'push {r4-r7,lr}\nadd r7,sp,#12',
               f'b.w {image.entries["np_frame_copy"]}'),
              (FRAME_SOURCE,'bl 0x75971a',f'bl {image.entries["np_frame_source"]}')]
    hooks += [(at,'bl 0x74c408',f'bl {image.entries[name]}') for at,name in zip(
        FRAME_GETTERS,('np_frame_saved_getter','np_frame_getter','np_frame_getter'))]
    if 'np_frame_ready' in image.entries:
        hooks += [
            (STATUS_TABLE_ENTRY,'ldr.w r1,[r0,r5,lsl #2]',f'b.w {image.entries["np_status_dispatch"]}'),
            (MASTER_PAIR_START,'bl 0x8c9a5a',f'b.w {image.entries["np_master_pair"]}'),
            (MASTER_PAIR_BIND,'bl 0xb2e73e',f'bl {image.entries["np_master_bind"]}'),
        ]
    if collector_guard and 'np_post_capture' in image.entries:
        hooks += [(0x4DD4AC,'bl 0x51013c',f'bl {image.entries["np_post_capture"]}')]
    if collector_guard:
        hooks += [(at,'push {r4-r7,lr}\nadd r7,sp,#12',
                   f'b.w {image.entries[f"np_{name}_collector"]}')
                  for at,name in zip(COLLECTOR_ENTRIES,('main','alternate'))]
    for at,before,instruction in hooks:
        if cp[at-CP_BASE:at-CP_BASE+4]!=asm(before,at):
            raise ValueError('Pinned common-reader callsite differs')
        patches[at-CP_BASE]=asm(instruction,at)
    return patches

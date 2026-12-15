"""Task-only serialized access to the native colour workspace.

A private, statically initialized mutex has the same queue/owner layout and
priority inheritance descriptor as initialized by 5E6708. Its entry adapters
check the execution context and private object directly. Neither the 55-ID
public table nor any existing lock owner is changed. The actual waits, owner
chain, priority changes and release use the original kernel bodies.
"""
from __future__ import annotations
from dataclasses import dataclass
import struct

from .cp_pack import CP_BASE

BASE,LIMIT=0xC2F680,0xC2FF00
STATE,BYTES=0x111F90,96
POLICY=0xEB066C
MAGIC=0x314D584E
WORKER_CALL=0x74C4DE
# Full pinned builder/upload pairs. All sites take four register arguments.
# Between the calls only R0, R1 and the optional 6033CC trace are live.
PAIRS={
    0x486880:(0x74A6D6,0xADADC6,'c3f229ff484654f29ef2',('mov r0,r9',)),
    0xB1CC62:(0x74A6D6,0xADB006,'2df438fd20460021bef7ccf9',('mov r0,r4','movs r1,#0')),
    0xB1CC92:(0x74A6D6,0xADADC6,'2df420fd2046bef795f8',('mov r0,r4',)),
    0xB1CAE4:(0x74A9D4,0xADAF68,'2df476ff2846bef73dfa',('mov r0,r5',)),
    0x4AB75A:(0x74B364,0xADB00E,'9ff203fe9af83100800705d543f25e00c0f2fc0057f12eee40462ff24bf4',
              ('ldrb.w r0,[r10,#0x31]','lsls r0,r0,#30','bpl no_trace',
               'movw r0,#0x305e','movt r0,#0xfc','movw r12,#0x33cc',
               'movt r12,#0x60','blx r12','no_trace:','mov r0,r8')),
}


@dataclass(frozen=True)
class WorkspaceImage:
    base:int
    code:bytes
    entries:dict
    assembly:dict


def initial_mutex():
    # Circular empty wait queue, policy, no owner or predecessor. This is
    # static data. Installing/replacing it at run time would lose waiters.
    return struct.pack('<6I',STATE,STATE,POLICY,0,0,MAGIC)+bytes(BYTES-24)


def build_workspace(frame_pool):
    from tools.video_lut.clang_thumb import asm
    code=bytearray();entries={};assembly={}
    def append(name,lines):
        while len(code)&3:code.extend(b'\x00\xbf')
        at=BASE+len(code)
        entries[name]=at;assembly[name]='\n'.join(lines)
        code.extend(asm(assembly[name],at))
    def addr(reg,value):
        return [f'movw {reg},#{value&65535}',f'movt {reg},#{value>>16}']
    # Retain both CPSR and OS interrupt-context checks. The kernel routines
    # return with IRQ enabled, therefore callers with IRQ masked are denied.
    # No path here waits for another task with IRQ masked. The original
    # short kernel interlock is released before its real scheduler call.
    def context(block,object_reg,*,release):
        return [
            'mrs r0,cpsr','tst r0,#128','bne invalid','and r1,r0,#31',
            'cmp r1,#19','beq task','cmp r1,#31','bne invalid',
            'task:',*addr(object_reg,STATE),f'ldr r1,[{object_reg},#20]',*addr('r2',MAGIC),
            'cmp r1,r2','bne invalid',f'ldr r1,[{object_reg},#8]',*addr('r2',POLICY),
            'cmp r1,r2','bne invalid',
            *addr('r2',0x1A8EDB0),'ldr r1,[r2]',*addr('r2',0x5E67E0),
            'cmp r1,r2','bne invalid',
            *addr(block,0x1B2F308),'cpsid i','mrc p15,0,r2,c0,c0,5',
            'and r2,r2,#3',f'ldr.w r2,[{block},r2,lsl #2]','cbz r2,restore',
            'ldr r3,[r2,#0x40]','cbnz r3,restore',
            *([] if release else ['ldr r3,[r2,#12]','cbz r3,restore']),
            'ldr r3,[r2]','cbz r3,restore',
        ]
    invalid=['restore:','msr cpsr_c,r0','invalid:','mvn r0,#24']
    append('nx_lock',[
        'push {r4-r10,lr}','sub sp,#40',*context('r12','r8',release=False),
        *addr('r6',0x1B845DC),'add r0,sp,#4','add r10,r8,#12','add r9,r8,#8',
        'ldr.w pc,body',*invalid,'add sp,#40','pop {r4-r10,pc}',
        '.align 2','body:','.word 0x5e7058',
    ])
    append('nx_unlock',[
        'push {r4-r8,lr}','sub sp,#8',*context('r8','r4',release=True),
        *addr('r7',0x1B845DC),'add r0,sp,#4','ldr.w pc,body',
        *invalid,'add sp,#8','pop {r4-r8,pc}',
        '.align 2','body:','.word 0x5e7ab8',
    ])
    # A zero boot window on legacy cards must preserve native operation.
    # Boot magic also closes the interval before the resource probes set
    # want. This is a storage decision, never an activation/classifier.
    append('nx_begin',[
        *addr('r0',0x111F40),'ldr r1,[r0]','cmp r1,#1','beq managed',
        *addr('r0',0x112000),'ldr r1,[r0]',*addr('r2',0x524E3741),
        'cmp r1,r2','beq managed','movs r0,#1','bx lr',
        'managed:',*addr('r0',STATE),'ldr r0,[r0,#24]','cbnz r0,fault',
        f'b.w {entries["nx_lock"]}','fault:','bx lr',
    ])
    # Only an original successful worker may reach the selector/completion
    # tail. On unexpected lock failure no native success is synthesized.
    # Keep an explicit, sticky fault for the scheduler/acceptance checks.
    for at in (WORKER_CALL,*PAIRS):
        worker=at==WORKER_CALL
        if worker:
            native=0x23CF10
            body=[f'bl {native}']
        else:
            native,upload,expected,between=PAIRS[at]
            resume=at+len(bytes.fromhex(expected))
            # The unmanaged branch still executes the original adjacent
            # instructions in place. A managed operation holds one native
            # lock across the complete builder, optional trace and uploader.
            body=[f'bl {native}',*between,f'bl {upload}']
        lines=[
            'push {r0-r4,lr}',f'bl {entries["nx_begin"]}',
            'cmp r0,#1','beq legacy','cbnz r0,error',
            'ldm.w sp,{r0-r3}',*body,'mov r4,r0',
            *([f'bl {frame_pool.entries["nf_worker_capture"]}'] if worker else []),
            f'bl {entries["nx_unlock"]}','cbnz r0,error',
            'mov r0,r4','add sp,#16',
            *(['pop {r4,pc}'] if worker else ['pop {r4,lr}','b resume']),
            'legacy:','pop {r0-r4,lr}',f'b.w {native}',
            'error:',*addr('r1',STATE),'str r0,[r1,#24]','dmb sy',
            'add sp,#16','pop {r4,lr}',
        ]
        if worker:
            # Called only by 74C4B2's direct call at 74C4DE. Abort that
            # callback before the original deferred-bank and completion tail.
            # A running admission is rejected, never marked returned.
            lines += [
                *addr('r1',0x111D00),'ldr r2,[r1,#8]','cbz r2,abort',
                'ldr r2,[r1,#28]','cmp r2,#3','bne abort','movs r2,#1',
                'str r2,[r1,#40]','dmb sy','movs r2,#5','str r2,[r1,#28]',
                'abort:','pop {r4,r5,r7,pc}',
            ]
        else:lines+=['resume:',*addr('lr',resume|1),f'b.w {resume}']
        append(f'nx_{at:x}',lines)
    if BASE+len(code)>LIMIT:raise ValueError('Colour workspace adapter exceeds its interval')
    return WorkspaceImage(BASE,bytes(code),entries,assembly)


def workspace_patches(cp,image):
    from tools.video_lut.clang_thumb import asm
    if image.base!=BASE or not image.code or BASE+len(image.code)>LIMIT:
        raise ValueError('Invalid workspace adapter allocation')
    if any(cp[BASE-CP_BASE:LIMIT-CP_BASE]) or any(cp[STATE-CP_BASE:STATE-CP_BASE+BYTES]):
        raise ValueError('Native workspace adapter or state is not source-zero')
    if struct.unpack_from('<I',cp,POLICY-CP_BASE)[0]!=2:
        raise ValueError('Unexpected priority-inheritance mutex attributes')
    patches={BASE-CP_BASE:image.code,STATE-CP_BASE:initial_mutex()}
    hooks=[(WORKER_CALL,'bl 0x23cf10',f'bl {image.entries["nx_74c4de"]}')]
    for at,(builder,upload,expected,_) in PAIRS.items():
        raw=bytes.fromhex(expected)
        if (cp[at-CP_BASE:at-CP_BASE+len(raw)]!=raw
                or raw[-4:]!=asm(f'bl {upload}',at+len(raw)-4)):
            raise ValueError('Pinned alternate builder/upload pair differs')
        target=image.entries[f'nx_{at:x}']
        hooks.append((at,f'bl {builder}',f'bl {target}'))
    for at,before,after in hooks:
        if cp[at-CP_BASE:at-CP_BASE+4]!=asm(before,at):
            raise ValueError('Pinned colour workspace instruction differs')
        patches[at-CP_BASE]=asm(after,at)
    return patches

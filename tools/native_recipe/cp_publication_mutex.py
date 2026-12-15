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
CONSTRUCTOR=0xB0C242
READERS = {
    0xB2BFA4: ('push {r4-r7,lr}', 'add r7,sp,#12'),
    0xB2BF1C: ('push {r4,r5,r7,lr}', 'add r7,sp,#8'),
    0xB2BF54: ('push {r4,r5,r7,lr}', 'add r7,sp,#8'),
}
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


def build_workspace(frame_pool,publication):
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
    def begin(acquire):
        return [
            *addr('r0',0x111F40),'ldr r1,[r0]','cmp r1,#1','beq managed',
            *addr('r0',0x112000),'ldr r1,[r0]',*addr('r2',0x524E3741),
            'cmp r1,r2','beq managed','movs r0,#1','bx lr',
            'managed:',*addr('r0',STATE),'ldr r0,[r0,#24]','cbnz r0,fault',
            f'b.w {entries[acquire]}','fault:','bx lr',
        ]
    append('nx_begin',begin('nx_lock'))
    # Native timed-lock body 5E7598 with a timeout of zero. Preserve
    # mode/IRQ/dispatch checks and kernel ownership-chain validation.
    # Contention does not enqueue the calling reader. The normal refusal
    # path is safe even for an already-owned or unavailable frame.
    append('nx_poll',[
        'push {r4-r11,lr}','sub sp,#36',*context('r11','r9',release=False),
        *addr('r7',0x1B845DC),'mov r4,sp','movs r5,#0',
        'add r10,r9,#12','add r12,r9,#8','ldr.w pc,body',
        *invalid,'add sp,#36','pop {r4-r11,pc}',
        '.align 2','body:','.word 0x5e765c',
    ])
    append('nx_reader_begin',begin('nx_poll'))
    # B0C242 samples the owner both before and after 749C94. The outer
    # copy lease blocks new sources and publication for that entire span.
    # Keep the inner lease too, for direct copies without a constructor.
    # No task mutex is held while the native constructor calls services.
    append('nx_constructor',[
        'push {r0-r4,lr}',f'bl {publication["np_frame_begin"]}',
        'push {r0,r1}','add r12,sp,#8','ldm.w r12,{r0-r3}',
        'bl original','mov r4,r0','ldr r0,[sp]',
        'tst r0,#1','beq revoke','cmp r0,#0','bpl release',
        # If the writer finished between B0C242 and 749C94, the inner
        # call may have credited a frame built from two owners. Revoke
        # exactly that link using the invalid-bank path before exposure.
        'revoke:','ldr r0,[sp,#8]','movw r1,#0x2e7c','add r0,r1',
        'mov.w r1,#0x80000000',f'bl {frame_pool.entries["nf_frame_copy"]}',
        'ldr r0,[sp]','release:',f'bl {publication["np_frame_end"]}',
        'mov r0,r4','add sp,#24','pop {r4,pc}',
        'original:','push {r4-r7,lr}','add r7,sp,#12',f'b.w {CONSTRUCTOR+4}',
    ])
    for at,prologue in READERS.items():
        # Own NX before evaluating native readiness, and release it only
        # after the original frame function including its tail returns.
        # This encloses all NP read lifetimes. The bypass branch transfers
        # directly to the original body without acquiring a mutex.
        append(f'nx_reader_{at:x}',[
            'push {r0-r4,lr}',f'bl {entries["nx_reader_begin"]}',
            'cmp r0,#1','beq legacy','cbnz r0,refused',
            'ldm.w sp,{r0-r3}','bl native','mov r4,r0',
            f'bl {entries["nx_unlock"]}','cbnz r0,fault',
            'mov r0,r4','add sp,#16','pop {r4,pc}',
            'fault:',*addr('r1',STATE),'str r0,[r1,#24]','dmb sy',
            'refused:','pop {r0-r4,lr}','movw r1,#0x14f7','add r1,r0',
            'ldrb r0,[r1]','cbnz r0,done','mov r0,r1','movs r1,#1','strb r1,[r0]',
            'done:','bx lr','legacy:','pop {r0-r4,lr}',
            'native:',*prologue,f'b.w {at+4}',
        ])
    # Each original builder gets frame+2E7C. Use the common frame admission
    # with its original flags address (frame+14AF). This also obtains an NP
    # reader, covering the entire alternate builder and uploader under NX.
    # 0 = both acquired, 1 = immutable legacy bypass, 2 = ordinary refusal.
    # A refused stale frame or busy writer never poisons a later frame.
    retire = frame_pool.entries.get('nf_frame_alternate')
    # A managed frame cannot be reused for main colour after an alternate
    # builder, even when a later copy reinstates a matching residual pointer.
    # Mark under both leases, before any builder stores. On failure balance
    # the NP lease here. The outer caller balances NX on normal refusal.
    reserve = [] if retire is None else [
        'mov r0,r4',f'bl {retire}','cbnz r0,reserved',
        f'bl {publication["np_read_end"]}','b refuse','reserved:',
    ]
    append('nx_alternate_begin',[
        'push {r4,lr}','mov r4,r0',f'bl {entries["nx_begin"]}','cbnz r0,done',
        'movw r1,#0x19cd','subs r0,r4,r1','blo refuse',
        f'bl {publication["np_frame_ready"]}','cbz r0,refuse',*reserve,
        'movs r0,#0','done:','pop {r4,pc}',
        'refuse:','movs r0,#2','pop {r4,pc}',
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
        acquire=entries['nx_begin' if worker else 'nx_alternate_begin']
        # A native alternate builder reads two halfwords at SP-0xE4
        # (75DCDE). Unwind the saved argument area before unlock so the
        # scheduler's 5F5954 store cannot become the next builder's input.
        after=([f'bl {frame_pool.entries["nf_worker_capture"]}','add sp,#16'] if worker else [
            f'bl {publication["np_read_end"]}','cbz r0,read_fault','b leave',
            'refused:','movs r4,#0','leave:','add sp,#16',
        ])
        lines=[
            'push {r0-r4,lr}',f'bl {acquire}',
            *([] if worker else ['cmp r0,#2','beq refused']),
            'cmp r0,#1','beq legacy','cbnz r0,error',
            'ldm.w sp,{r0-r3}',*body,'mov r4,r0',
            *after,f'bl {entries["nx_unlock"]}','cbnz r0,fault',
            'mov r0,r4',
            *(['pop {r4,pc}'] if worker else ['pop {r4,lr}','b resume']),
            'legacy:','pop {r0-r4,lr}',f'b.w {native}',
            *([] if worker else ['read_fault:',f'bl {entries["nx_unlock"]}','mvn r0,#24']),
            'error:','add sp,#16','fault:',*addr('r1',STATE),'str r0,[r1,#24]','dmb sy',
            'pop {r4,lr}',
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
        else:
            lines+=['resume:',*addr('lr',resume|1),f'b.w {resume}']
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
    hooks.append((CONSTRUCTOR,'push {r4-r7,lr}\nadd r7,sp,#12',
                  f'b.w {image.entries["nx_constructor"]}'))
    for at,prologue in READERS.items():
        hooks.append((at,'\n'.join(prologue),f'b.w {image.entries[f"nx_reader_{at:x}"]}'))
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

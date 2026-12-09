"""Reviewable Thumb source for A7CR 2.53; not used by the byte-only patcher.

Addresses come from the exact A7CR 2.52 CP, not a constant translation of
A7C2. The producer differs by 0x20, consumer by 0x218, and native globals
and owner frames have their own independently verified addresses.

The pending protocol follows QAQLeonard/a7c2-tools uploadpending v3. Two
A7CR adaptations matter: preserve the original producer LSLS instruction,
and require the FNV-verified descriptor before settling native update state.
"""

BASE = 0x108000
WINDOWS = (
    ('producer_islands', 0x1354dc, 12),
    ('initial_branch', 0x13552c, 2),
    ('native_gate', 0x13555a, 4),
    ('cache_branch', 0x13556c, 2),
    ('settle_exits', 0xb274f4, 10),
    ('pending_dispatch', 0xb2750e, 18),
    ('preview_guard', 0xb27520, 56),
    ('pending_tail', 0xb27578, 22),
    ('consumer_copy', 0x324f52, 108),
    ('consume', 0x324ffc, 58),
    ('consumer_override_copy', 0x32507a, 144),
    ('unlock_hook', 0x682ce0, 4),
)


def build(assemble=None):
    """Assemble only declared replacement ranges, including their padding."""
    if assemble is None:
        from .clang_thumb import asm
        assemble = asm

    def block(address, size, source):
        value = bytes(assemble(source, address))
        if len(value) > size or len(value) % 2:
            raise ValueError(f'A7CR code exceeds owned range: {address:x}: {len(value)}/{size}')
        return value + bytes.fromhex('00bf') * ((size - len(value)) // 2)

    result = {}
    # A7CR has six NOPs, not A7C2's seven. Keep LSLS r1,#6 at 0x23d4e8.
    result['producer_islands'] = block(0x23d4dc, 12, '''
        b 0x23d4e8
        b.w 0xc2f50e
        bl 0x42cf68
        b 0x23d56e
    ''')
    result['initial_branch'] = block(0x23d52c, 2, 'bne 0x23d4e2')
    result['native_gate'] = block(0x23d55a, 4, 'movw r0, #0x1760')
    result['cache_branch'] = block(0x23d56c, 2, 'b 0x23d4de')
    result['settle_exits'] = block(0xc2f4f4, 10, '''
        b.w 0x23d536
        mov r0, sb
        b.w 0x23d508
    ''')
    result['pending_dispatch'] = block(0xc2f50e, 18, '''
        cbnz r4, 0xc2f588
        ldrh.w r1, [r5, #0x188]
        subw r1, r1, #0x201
        cbnz r1, 0xc2f588
        b.w 0xc2f578
    ''')
    # Marker AND successful descriptor are required. Failed FNV/native
    # fallback must not clear the native state machine. The settling writes
    # live in bytes freed by the equivalent native config-copy loop below.
    result['preview_guard'] = block(0xc2f520, 56, '''
        cmp r4, #0
        bne 0xc2f4f8
        ldrb.w r0, [sl, #0x2e]
        subs r0, #249
        cmp r0, #5
        bhi 0xc2f4f4
        ldrh.w r0, [r5, #0x188]
        movw r1, #0x201
        cmp r0, r1
        bne 0xc2f4f4
        ldr.w r0, [sb, #4]
        ldrb r0, [r0, #6]
        cmp r0, #1
        beq take
        bhi 0xc2f4f4
        ldr.w r0, [r8, #0xc]
        ldr.w r0, [r0, #0x6b0]
        cmp r0, #0
        beq 0xc2f4f4
    take:
        b.w 0x42d0e6
    ''')
    result['pending_tail'] = block(0xc2f578, 22, '''
        ldrb.w r1, [r5, #0x24]
        orr r1, r1, #0x80
        strb.w r1, [r5, #0x24]
        b.w 0x23d56e
        b.w 0x23d5b8
    ''')
    config_copy = block(0x42cf52, 22, '''
        add r1, sp, #0xc
        movs r2, #0
    loop:
        cmp r2, #2
        beq next
        ldrb r0, [r6, r2]
        strb r0, [r1], #1
    next:
        adds r2, #1
        cmp r2, #0x13
        blo loop
        b 0x42cfbe
    ''')
    mark = block(0x42cf68, 34, '''
        cbnz r4, done
        ldrh.w r1, [r5, #0x188]
        subw r1, r1, #0x201
        cbnz r1, done
        movw r1, #0x1760
        movt r1, #0x179
        ldrb r1, [r1, #0x14]
        lsls r1, r1, #25
        bmi done
        movs r1, #0x81
        strb.w r1, [r0, #0x24]
    done:
        bx lr
    ''')
    resolver = block(0x42cf8a, 52, '''
        lsls r1, r0, #24
        bpl 0x42d000
        bl 0x42d0f8
        addw r5, r0, #0x664
        ldrb r0, [r5, #0x24]
        lsls r1, r0, #24
        bpl 0x42d000
        ldr r1, [r5, #0x20]
        ldr r2, [r6, #0x14]
        cmp r1, r2
        bne 0x42d000
        ldr r1, [r4, #4]
        ubfx r1, r1, #20, #3
        cmp r1, #3
        beq 0x42d000
        cmp r1, #4
        bhi 0x42d000
        movs r2, #2
        lsls r2, r1
        tst r0, r2
        bne 0x42d036
        b 0x42d002
    ''')
    result['consumer_copy'] = config_copy + mark + resolver
    result['consume'] = block(0x42cffc, 58, '''
        cbz r0, 0x42d036
        b 0x42cf8a
    native:
        movs r2, #0
        ldr r0, [r6, #0x14]
        cbz r0, 0x42d036
        movs r1, #0
        str r1, [sp, #4]
        str r0, [sp, #8]
        add r1, sp, #4
        mov r0, r4
        mov r4, r2
        b upload
        b native
        nop; nop; nop
    upload:
        bl 0x78ac38
        b 0x42d036
    ''')
    override = block(0x42d07a, 48, '''
        ldrb r1, [r0, #0x95]
        strb.w r1, [sp, #0xc]
        ldrb r1, [r0, #0x96]
        strb.w r1, [sp, #0xd]
        addw r0, r0, #0x98
        add r1, sp, #0xe
        movs r2, #15
    loop:
        ldrb r3, [r0], #1
        strb r3, [r1], #1
        subs r2, #1
        bne loop
        ldrb r0, [r0, #-16]
        strb.w r0, [sp, #0x1d]
        b 0x42d10a
    ''')
    # The final ARM BLX is fixed daf17cea = BLX 0x6075dc at 0x42d0e0.
    # Spell out its bytes because extracting an unlinked clang .o would
    # otherwise leave an unresolved R_ARM_THM_CALL relocation. The validator
    # independently checks the target and executes the unlock path.
    ack = block(0x42d0aa, 60, '''
        push {r4, r6, r7, lr}
        ldr r0, [sp, #36]
        subw r1, pc, #0x8f
        cmp r0, r1
        bne unlock
        ldr r6, [sp, #20]
        cbz r6, unlock
        movw r2, #0x3b88
        movt r2, #0x200
        movs r3, #2
    frame:
        ldrb r0, [r2, #0x18]
        lsls r1, r0, #24
        bpl next
        ldr r1, [r2, #0x14]
        ldr r4, [r5, #4]
        cmp r1, r4
        bne next
        orrs r0, r6
        strb r0, [r2, #0x18]
    next:
        movw r4, #0x19fc
        add r2, r4
        subs r3, #1
        bne frame
    unlock:
        .byte 0xda, 0xf1, 0x7c, 0xea
        pop {r4, r6, r7, pc}
    ''')
    settle = block(0x42d0e6, 18, '''
        ldrd r0, r1, [r8, #8]
        movs r2, #0
        strb.w r2, [r0, #0x28]
        strb.w r2, [r1, #0x27]
        b.w 0xc2f4f8
    ''')
    # The firmware's owner getter assumes a 0/1 selector. An unsupported
    # selector keeps native behavior without reading outside the two known
    # frames or acknowledging a custom destination.
    owner = block(0x42d0f8, 18, '''
        movw r0, #0xc337
        movt r0, #0x1ac
        ldrb r0, [r0]
        cmp r0, #1
        bhi 0x42d014
        b.w 0x74c408
    ''')
    result['consumer_override_copy'] = override + ack + settle + owner
    result['unlock_hook'] = block(0x78ace0, 4, 'bl 0x42d0aa')
    for name, at, size in WINDOWS:
        if len(result[name]) != size:
            raise ValueError(f'Unexpected A7CR code length: {name}')
    return result

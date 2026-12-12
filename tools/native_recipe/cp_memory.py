"""Exact A7CR CP data/code ownership and native page-table replay.

The BOOT reservation is writable but execute-never after native memory init.
A small trampoline in the existing text segment requests execution for only
four dedicated code pages using the original A7CR mapping routine. This is an
offline installation component, not physical MMU or lifetime acceptance.
"""
from __future__ import annotations

import hashlib
import struct

from .cp_audit import audit_source
from .cp_pack import CP_BASE, PROPOSED_FILE_OFFSET

CAPABILITY_FILE = 0x1B300
CAPABILITY_BYTES = 64
CODE_FILE = 0x1C000
CODE_VA = CP_BASE + CODE_FILE
CODE_BYTES = 0x4000
IMMUTABLE_DATA_VA = CP_BASE + PROPOSED_FILE_OFFSET
IMMUTABLE_DATA_BYTES = CODE_VA - IMMUTABLE_DATA_VA
STATE_FILE = 0x9D00
STATE_VA = CP_BASE + STATE_FILE
STATE_BYTES = 0x300
MAP_HOOK_VA = 0x6117E8
MAP_HOOK_ORIGINAL = bytes.fromhex('139f08ee')
MAP_STUB_VA = 0xC2F590
MAP_STUB_LIMIT = 0xC2FF10
MAP_NATIVE_VA = 0x61194C


def audit_layout(cp):
    report = audit_source(cp)
    from .cp_gamma import SHADOW_TABLE_FILE, SHADOW_TABLE_BYTES
    for low, high in ((STATE_FILE, STATE_FILE + STATE_BYTES),
                      (CAPABILITY_FILE, CAPABILITY_FILE + CAPABILITY_BYTES),
                      (SHADOW_TABLE_FILE, SHADOW_TABLE_FILE + SHADOW_TABLE_BYTES),
                      (CODE_FILE, CODE_FILE + CODE_BYTES),
                      (MAP_STUB_VA - CP_BASE, MAP_STUB_LIMIT - CP_BASE)):
        if any(cp[low:high]):
            raise ValueError('Proposed immutable CP installation region is occupied')
    if cp[MAP_HOOK_VA - CP_BASE:MAP_HOOK_VA - CP_BASE + 4] != MAP_HOOK_ORIGINAL:
        raise ValueError('Native post-map TLB flush instruction differs')
    if STATE_FILE < 0x8000 + 7322 or STATE_FILE + STATE_BYTES > PROPOSED_FILE_OFFSET:
        raise ValueError('Mutable ticket overlaps legacy payload or native pack')
    if not CAPABILITY_FILE+CAPABILITY_BYTES <= SHADOW_TABLE_FILE < SHADOW_TABLE_FILE+SHADOW_TABLE_BYTES <= CODE_FILE:
        raise ValueError('Independent Gamma table overlaps capability or code')
    report.update(capability_file=CAPABILITY_FILE, code_file=CODE_FILE,
                  code_bytes=CODE_BYTES, map_stub_va=MAP_STUB_VA,
                  state_file=STATE_FILE, state_bytes=STATE_BYTES,
                  shadow_gamma_file=SHADOW_TABLE_FILE, shadow_gamma_bytes=SHADOW_TABLE_BYTES,
                  boot_code_requires_explicit_execute_mapping=True,
                  executable_mapping_hardware_accepted=False)
    return report


def mapping_patch(cp, *, immutable=False):
    """Return immutable patch fragments; never modifies a CP file itself."""
    audit_layout(cp)
    from tools.video_lut.clang_thumb import asm
    # ARM state at the hook is retained. APSR and every general register are
    # saved before requesting the mapping, including the original mcr source.
    protect_data = (
        f'movw r0, #{IMMUTABLE_DATA_VA & 0xffff}',
        f'movt r0, #{IMMUTABLE_DATA_VA >> 16}',
        f'movw r1, #{IMMUTABLE_DATA_BYTES & 0xffff}',
        f'movt r1, #{IMMUTABLE_DATA_BYTES >> 16}',
        'mov r2, r0', 'mov r3, #13', 'movw r12, #0x194c',
        'movt r12, #0x61', 'blx r12',
    ) if immutable else ()
    source = '\n'.join((
        '.arm', 'push {r0-r12, lr}', 'mrs r0, cpsr', 'push {r0, r1}',
        *protect_data,
        'movw r0, #0x4000', 'movt r0, #0x12', 'mov r1, #0x4000',
        'mov r2, r0', f'mov r3, #{15 if immutable else 14}', 'movw r12, #0x194c',
        'movt r12, #0x61', 'blx r12', 'pop {r0, r1}', 'msr cpsr_f, r0',
        'pop {r0-r12, lr}', 'mcr p15, #0, r9, c8, c3, #0',
        'ldr pc, [pc, #-4]', f'.word {MAP_HOOK_VA + 4}',
    ))
    stub = asm(source, MAP_STUB_VA)
    if MAP_STUB_VA + len(stub) > MAP_STUB_LIMIT:
        raise ValueError('Mapping trampoline exceeds pinned text window')
    delta = MAP_STUB_VA - (MAP_HOOK_VA + 8)
    if delta & 3 or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError('ARM mapping hook branch is not encodable')
    hook = struct.pack('<I', 0xEA000000 | ((delta >> 2) & 0xFFFFFF))
    return {MAP_HOOK_VA - CP_BASE: hook, MAP_STUB_VA - CP_BASE: stub}


def replay_main_mmu(cp, *, executable_code=False, immutable=False):
    """Execute bootstrap, native registry and native page table construction.

    The only modeled boundaries are startup locks, hardware preparation and
    cache/TLB instructions. All descriptor allocation, memory registration and
    page-table writes execute original instructions. The patched case executes
    the real trampoline and original mapping routine as well.
    """
    audit_layout(cp)
    if immutable and not executable_code:
        raise ValueError('Immutable prototype requires its dedicated executable code mapping')
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC,
                                   UC_ARM_REG_SP, UC_ARM_REG_R0, UC_ARM_REG_R1,
                                   UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                                   UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                                   UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                                   UC_ARM_REG_R11, UC_ARM_REG_R12)
    code_image = bytearray(cp)
    if executable_code:
        for offset, data in mapping_patch(cp, immutable=immutable).items():
            code_image[offset:offset + len(data)] = data
    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.mem_map(0xC0000, 0x3100000 - 0xC0000)
    u.mem_map(0x3E40000, 0x10000)
    u.mem_write(CP_BASE, bytes(code_image))
    low, high = CP_BASE + PROPOSED_FILE_OFFSET, CODE_VA + CODE_BYTES
    sentinel = bytes((i * 37 + 11) & 255 for i in range(high - low))
    u.mem_write(low, sentinel)
    state_sentinel = bytes((i * 13 + 19) & 255 for i in range(STATE_BYTES))
    u.mem_write(STATE_VA, state_sentinel)
    main = struct.unpack_from('<I', cp, 0x20000)[0]
    stop, stack = 0x3000000, 0x300F000
    stage = 'boot'
    result = dict(schema='a7cr-native-main-mmu-replay/2', instructions=0,
                  executable_code_requested=executable_code,
                  immutable_mapping_requested=immutable,
                  memory_writes_to_reserved_window=[], modeled_boundaries=[],
                  memory_writes_to_ticket=[],
                  modeled_cache_tlb=[], map_calls=[])
    regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
            UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
            UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
            UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR)
    saved = {}
    stubs = {0x61C150: 'startup_lock', 0x613DB4: 'hardware_mmu_prepare',
             0x613740: 'lock_init', 0x61CB8C: 'unlock'}

    def trace(cpu, at, size, unused):
        result['instructions'] += 1
        if stage == 'boot' and at == main or at == stop:
            cpu.emu_stop()
            return
        if at == 0x108728:
            result['modeled_cache_tlb'].append(at)
            cpu.reg_write(UC_ARM_REG_PC, at + 4)
            return
        if stage != 'main':
            return
        if at in stubs:
            result['modeled_boundaries'].append(dict(at=at, name=stubs[at]))
            cpu.reg_write(UC_ARM_REG_R0, 0)
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
            return
        if at == MAP_HOOK_VA:
            saved['registers'] = [cpu.reg_read(x) for x in regs]
            saved['flags'] = cpu.reg_read(UC_ARM_REG_CPSR) & 0xF8000000
        if at == MAP_HOOK_VA + 4 and executable_code:
            if [cpu.reg_read(x) for x in regs] != saved['registers']:
                raise AssertionError('Mapping trampoline changed a live native register')
            if cpu.reg_read(UC_ARM_REG_CPSR) & 0xF8000000 != saved['flags']:
                raise AssertionError('Mapping trampoline changed native condition flags')
            result['trampoline_registers_and_flags_preserved'] = True
        if at == 0x61AA34:
            result['map_calls'].append(dict(args=[cpu.reg_read(x) for x in regs[:4]],
                options=list(struct.unpack('<3I', cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP), 12)))))
        if size == 4:
            word = struct.unpack('<I', cpu.mem_read(at, 4))[0]
            # All observed CP15 coprocessor transfers are cache/TLB boundaries.
            if word & 0x0F000F10 == 0x0E000F10:
                result['modeled_cache_tlb'].append(at)
                cpu.reg_write(UC_ARM_REG_PC, at + 4)

    def write(cpu, access, at, size, value, unused):
        if at < high and at + size > low:
            result['memory_writes_to_reserved_window'].append(dict(at=at, bytes=size))
        if at < STATE_VA + STATE_BYTES and at + size > STATE_VA:
            result['memory_writes_to_ticket'].append(dict(at=at, bytes=size))

    u.hook_add(UC_HOOK_CODE, trace)
    u.hook_add(UC_HOOK_MEM_WRITE, write)
    u.reg_write(UC_ARM_REG_CPSR, 0xD3)
    u.reg_write(UC_ARM_REG_SP, stack)
    u.emu_start(0x108398, 0, count=2000000)
    if u.reg_read(UC_ARM_REG_PC) != main:
        raise AssertionError('Bootstrap did not enter native main')
    stage = 'main'
    u.reg_write(UC_ARM_REG_SP, stack)
    u.reg_write(UC_ARM_REG_LR, stop)
    u.emu_start(0x61113C, stop, count=3000000)
    result['returned'] = u.reg_read(UC_ARM_REG_PC) == stop and u.reg_read(UC_ARM_REG_SP) == stack
    result['entire_reserved_window_preserved'] = bytes(u.mem_read(low, high - low)) == sentinel
    result['ticket_preserved'] = bytes(u.mem_read(STATE_VA, STATE_BYTES)) == state_sentinel
    l1_base, l2_base = struct.unpack('<2I', u.mem_read(0x1A92AF4, 8))
    result['page_table_bases'] = [l1_base, l2_base]
    pages = []
    for va in range(low & ~4095, high, 4096):
        first = struct.unpack('<I', u.mem_read(l1_base + (va >> 20) * 4, 4))[0]
        if first & 3 != 1:
            raise AssertionError('BOOT mapping is not a native small-page table')
        second = struct.unpack('<I', u.mem_read((first & ~1023) + ((va >> 12) & 255) * 4, 4))[0]
        expected_xn = not (executable_code and CODE_VA <= va < CODE_VA + CODE_BYTES)
        # AP=1 is privileged RW; AP=7 is RO at both privilege levels. These
        # are decoded software descriptors, not hardware MMU enforcement.
        ap = ((second >> 4) & 3) | ((second >> 7) & 4)
        expected_ap = 7 if immutable else 1
        if second & ~4095 != va or ap != expected_ap or bool(second & 1) != expected_xn or second & 2 != 2:
            raise AssertionError('Native code/data page mapping differs from the bounded contract')
        pages.append(dict(va=va, physical=second & ~4095, l1=first, l2=second, ap=ap, xn=bool(second & 1)))
    result['pages'] = pages
    result['passed'] = bool(result['returned'] and result['entire_reserved_window_preserved']
                            and not result['memory_writes_to_reserved_window']
                            and result['ticket_preserved'] and not result['memory_writes_to_ticket'])
    result.update(camera_io=False, actual_hardware_mmu=False,
                  post_init_lifetime_accepted=False,
                  source_sha256=hashlib.sha256(cp).hexdigest())
    if not result['passed']:
        raise AssertionError('Native memory initialization did not preserve the allocation')
    return result

"""Exact A7CR CP data/code ownership and native page-table replay.

The BOOT reservation is writable but execute-never after native memory init.
A small trampoline in the existing text segment requests execution for only
dedicated code pages using the original A7CR mapping routine. This is an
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
SNAPSHOT_VA = 0x10F000
SNAPSHOT_BYTES = 2 * 0x654
FRAME_CODE_VA = 0x10E000
FRAME_CODE_BYTES = 0x1000
TIMER_CODE_VA = 0x10D000
TIMER_CODE_BYTES = 0x1000
RECEIPT_VA = 0x111F80
MAP_HOOK_VA = 0x6117E8
MAP_HOOK_ORIGINAL = bytes.fromhex('139f08ee')
MAP_STUB_VA = 0xC2F590
MAP_STUB_LIMIT = 0xC2FF10
MAP_NATIVE_VA = 0x61194C
AUX_CODE_VA = 0xC2F680
AUX_CODE_LIMIT = 0xC2FF00


def audit_layout(cp):
    report = audit_source(cp)
    # The service owns only four expansion slots. Two banks of stable
    # software data must outlive both service and frame-pool close/reopen.
    start, end = TIMER_CODE_VA, SNAPSHOT_VA+SNAPSHOT_BYTES
    if TIMER_CODE_VA+TIMER_CODE_BYTES != FRAME_CODE_VA or FRAME_CODE_VA+FRAME_CODE_BYTES != SNAPSHOT_VA:
        raise ValueError('Frame code and data must occupy distinct adjacent pages')
    owner = report['named_owner']
    if not owner['start'] <= start < end <= min(owner['start']+owner['bytes'], CP_BASE+0x8000):
        raise ValueError('Bank snapshots exceed the independent BOOT data extent')
    ranges = [(item['va'],item['bytes']) for item in report['program_segments']]
    ranges += [(item['start'],item['bytes']) for item in report['cpu_stacks']]
    ranges += [(item[key],item['bytes']) for item in report['memory_regions'] if item!=owner
               for key in ('start','backing')]
    if any(n and base < end and base+n > start for base,n in ranges):
        raise ValueError('Another owner intersects the bank snapshots')
    if not STATE_VA <= RECEIPT_VA < RECEIPT_VA+8 <= STATE_VA+STATE_BYTES:
        raise ValueError('Immutable-input receipt exceeds ticket storage')
    from .cp_gamma import SHADOW_TABLE_FILE, SHADOW_TABLE_BYTES
    for low, high in ((STATE_FILE, STATE_FILE + STATE_BYTES),
                      (start-CP_BASE, end-CP_BASE),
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
                  snapshot_va=SNAPSHOT_VA, snapshot_bytes=SNAPSHOT_BYTES,
                  frame_code_va=FRAME_CODE_VA, frame_code_bytes=FRAME_CODE_BYTES,
                  timer_code_va=start, timer_code_bytes=TIMER_CODE_BYTES,
                  immutable_receipt_va=RECEIPT_VA,
                  shadow_gamma_file=SHADOW_TABLE_FILE, shadow_gamma_bytes=SHADOW_TABLE_BYTES,
                  auxiliary_text_va=AUX_CODE_VA,
                  auxiliary_text_bytes=AUX_CODE_LIMIT-AUX_CODE_VA,
                  boot_code_requires_explicit_execute_mapping=True,
                  executable_mapping_hardware_accepted=False)
    return report


def mapping_patch(cp, *, immutable=False, frames=False):
    """Return immutable patch fragments; never modifies a CP file itself."""
    audit_layout(cp)
    if frames and not immutable:
        raise ValueError('Frame deployment requires the immutable pack mapping')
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
    map_frame = (
        'movw r0, #0xd000', 'movt r0, #0x10', 'mov r1, #0x2000',
        'mov r2, r0', 'mov r3, #15', 'movw r12, #0x194c',
        'movt r12, #0x61', 'blx r12',
    ) if frames else ()
    source = '\n'.join((
        '.arm', 'push {r0-r12, lr}', 'mrs r0, cpsr', 'push {r0, r1}',
        *map_frame, *protect_data,
        'movw r0, #0x4000', 'movt r0, #0x12', 'mov r1, #0x4000',
        'mov r2, r0', f'mov r3, #{15 if immutable else 14}', 'movw r12, #0x194c',
        'movt r12, #0x61', 'blx r12', 'pop {r0, r1}', 'msr cpsr_f, r0',
        'pop {r0-r12, lr}', 'mcr p15, #0, r9, c8, c3, #0',
        'ldr pc, [pc, #-4]', f'.word {MAP_HOOK_VA + 4}',
    ))
    stub = asm(source, MAP_STUB_VA)
    if MAP_STUB_VA + len(stub) > AUX_CODE_VA:
        raise ValueError('Mapping trampoline exceeds pinned text window')
    delta = MAP_STUB_VA - (MAP_HOOK_VA + 8)
    if delta & 3 or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError('ARM mapping hook branch is not encodable')
    hook = struct.pack('<I', 0xEA000000 | ((delta >> 2) & 0xFFFFFF))
    return {MAP_HOOK_VA - CP_BASE: hook, MAP_STUB_VA - CP_BASE: stub}


def replay_main_mmu(cp, *, executable_code=False, immutable=False, frames=False, cp_image=None):
    """Execute bootstrap, native registry and native page table construction.

    The only modeled boundaries are startup locks, hardware preparation and
    cache/TLB instructions. All descriptor allocation, memory registration and
    page-table writes execute original instructions. The patched case executes
    the real trampoline and original mapping routine as well.
    """
    audit_layout(cp)
    if frames and not (immutable and executable_code):
        raise ValueError('Frame replay requires bounded immutable code and data')
    if immutable and not executable_code:
        raise ValueError('Immutable prototype requires its dedicated executable code mapping')
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC,
                                   UC_ARM_REG_SP, UC_ARM_REG_R0, UC_ARM_REG_R1,
                                   UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                                   UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                                   UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
                                   UC_ARM_REG_R11, UC_ARM_REG_R12)
    if cp_image is not None:
        if not (frames and executable_code and immutable) or len(cp_image) != len(cp):
            raise ValueError('Complete CP replay requires the immutable frame-linked image')
        code_image = bytearray(cp_image)
        for offset, data in mapping_patch(cp, immutable=True, frames=True).items():
            if code_image[offset:offset+len(data)] != data:
                raise ValueError('Complete CP replay image has a different bootstrap mapping')
    else:
        code_image = bytearray(cp)
    if executable_code and cp_image is None:
        for offset, data in mapping_patch(cp, immutable=immutable, frames=frames).items():
            code_image[offset:offset + len(data)] = data
    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.mem_map(0xC0000, 0x3100000 - 0xC0000)
    u.mem_map(0x3E40000, 0x10000)
    u.mem_write(CP_BASE, bytes(code_image))
    low, high = CP_BASE + PROPOSED_FILE_OFFSET, CODE_VA + CODE_BYTES
    sentinel = (bytes(u.mem_read(low, high-low)) if cp_image is not None else
                bytes((i * 37 + 11) & 255 for i in range(high - low)))
    u.mem_write(low, sentinel)
    state_sentinel = (bytes(u.mem_read(STATE_VA, STATE_BYTES)) if cp_image is not None else
                      bytes((i * 13 + 19) & 255 for i in range(STATE_BYTES)))
    u.mem_write(STATE_VA, state_sentinel)
    snapshots = (bytes(u.mem_read(SNAPSHOT_VA, SNAPSHOT_BYTES)) if cp_image is not None else
                 bytes((i * 29 + 71) & 255 for i in range(SNAPSHOT_BYTES)))
    u.mem_write(SNAPSHOT_VA, snapshots)
    frame_code = (bytes(u.mem_read(TIMER_CODE_VA, FRAME_CODE_BYTES+TIMER_CODE_BYTES))
                  if cp_image is not None else
                  bytes((i * 37 + 13) & 255 for i in range(FRAME_CODE_BYTES+TIMER_CODE_BYTES)))
    u.mem_write(TIMER_CODE_VA, frame_code)
    auxiliary_sentinel = (bytes(u.mem_read(AUX_CODE_VA, AUX_CODE_LIMIT-AUX_CODE_VA))
                          if cp_image is not None else
                          bytes((i * 17 + 31) & 255 for i in range(AUX_CODE_LIMIT-AUX_CODE_VA)))
    u.mem_write(AUX_CODE_VA, auxiliary_sentinel)
    main = struct.unpack_from('<I', cp, 0x20000)[0]
    stop, stack = 0x3000000, 0x300F000
    stage = 'boot'
    result = dict(schema='a7cr-native-main-mmu-replay/2', instructions=0,
                  complete_image_sha256=hashlib.sha256(cp_image).hexdigest() if cp_image is not None else None,
                  reserved_bytes_from_actual_image=cp_image is not None,
                  executable_code_requested=executable_code,
                  immutable_mapping_requested=immutable,
                  memory_writes_to_reserved_window=[], modeled_boundaries=[],
                  memory_writes_to_ticket=[],
                  memory_writes_to_snapshots=[],
                  memory_writes_to_frame_code=[],
                  memory_writes_to_auxiliary_text=[],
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
        if at < SNAPSHOT_VA + SNAPSHOT_BYTES and at + size > SNAPSHOT_VA:
            result['memory_writes_to_snapshots'].append(dict(at=at,bytes=size))
        if at < FRAME_CODE_VA + FRAME_CODE_BYTES and at + size > TIMER_CODE_VA:
            result['memory_writes_to_frame_code'].append(dict(at=at, bytes=size))
        if at < AUX_CODE_LIMIT and at + size > AUX_CODE_VA:
            result['memory_writes_to_auxiliary_text'].append(dict(at=at, bytes=size))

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
    result['snapshots_preserved'] = bytes(u.mem_read(SNAPSHOT_VA,SNAPSHOT_BYTES)) == snapshots
    result['frame_code_preserved'] = bytes(u.mem_read(TIMER_CODE_VA,len(frame_code))) == frame_code
    result['auxiliary_text_preserved'] = bytes(u.mem_read(AUX_CODE_VA,
        AUX_CODE_LIMIT-AUX_CODE_VA)) == auxiliary_sentinel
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
    # Cross-core exclusive accesses require a shareable Normal-memory mapping.
    # Inspect the actual native descriptor for the writable ticket page; data
    # permission checks on the neighboring immutable pack do not establish it.
    state_page = STATE_VA & ~4095
    state_l1 = struct.unpack('<I', u.mem_read(l1_base + (state_page >> 20) * 4, 4))[0]
    if state_l1 & 3 != 1:
        raise AssertionError('Native state mapping is not a small-page table')
    state_l2 = struct.unpack('<I', u.mem_read(
        (state_l1 & ~1023) + ((state_page >> 12) & 255) * 4, 4))[0]
    state_attributes = dict(ap=((state_l2 >> 4) & 3) | ((state_l2 >> 7) & 4),
        xn=bool(state_l2 & 1), shareable=bool(state_l2 & 0x400),
        tex=(state_l2 >> 6) & 7, cacheable=bool(state_l2 & 8),
        bufferable=bool(state_l2 & 4), non_global=bool(state_l2 & 0x800))
    if (state_l2 & ~4095 != state_page or state_l2 & 2 != 2 or
            state_attributes != dict(ap=1, xn=True, shareable=True, tex=0,
                                     cacheable=True, bufferable=True, non_global=False)):
        raise AssertionError('Native state page lost its shared writable Normal-memory mapping')
    result['state_page'] = dict(va=state_page, physical=state_l2 & ~4095,
                               l1=state_l1, l2=state_l2, **state_attributes)
    snapshot_l1 = struct.unpack('<I', u.mem_read(l1_base+(SNAPSHOT_VA>>20)*4,4))[0]
    if snapshot_l1 & 3 != 1:
        raise AssertionError('Expected small pages for independent snapshots')
    snapshot_l2 = struct.unpack('<I', u.mem_read(
        (snapshot_l1 & ~1023)+((SNAPSHOT_VA>>12)&255)*4,4))[0]
    if (SNAPSHOT_BYTES > 4096 or snapshot_l2 & ~4095 != SNAPSHOT_VA
            or snapshot_l2 & 4095 != state_l2 & 4095):
        raise AssertionError('Snapshot storage lost shared writable XN mapping')
    result['snapshot_page'] = dict(va=SNAPSHOT_VA, physical=snapshot_l2 & ~4095,
        l1=snapshot_l1,l2=snapshot_l2, **state_attributes)
    frame_l2 = struct.unpack('<I', u.mem_read(
        (snapshot_l1 & ~1023)+((FRAME_CODE_VA>>12)&255)*4,4))[0]
    expected = (state_l2 & 4095) ^ (0x221 if frames else 0)
    if frame_l2 != FRAME_CODE_VA | expected:
        raise AssertionError('Frame code does not have the requested page permissions')
    timer_l2 = struct.unpack('<I', u.mem_read(
        (snapshot_l1 & ~1023)+((TIMER_CODE_VA>>12)&255)*4,4))[0]
    if timer_l2 != TIMER_CODE_VA | expected:
        raise AssertionError('Timer code does not have the requested page permissions')
    result['timer_code_page'] = dict(va=TIMER_CODE_VA, l2=timer_l2,
        physical=timer_l2 & ~4095, ap=(timer_l2>>4 & 3)|(timer_l2>>7 & 4), xn=bool(timer_l2&1))
    result['frame_code_page'] = dict(va=FRAME_CODE_VA, l2=frame_l2,
        physical=frame_l2 & ~4095, ap=(frame_l2>>4 & 3)|(frame_l2>>7 & 4), xn=bool(frame_l2&1))
    # The existing text gap is independently owned by the exact pinned CP.
    # It already has native RX permissions, and does not expand BOOT's four
    # executable pages or make any BIN/native-pack data executable.
    text_page = AUX_CODE_VA & ~4095
    text_l1 = struct.unpack('<I', u.mem_read(l1_base+(text_page>>20)*4, 4))[0]
    if text_l1 & 3 != 1:
        raise AssertionError('Native auxiliary text is not a small-page mapping')
    text_l2 = struct.unpack('<I', u.mem_read((text_l1 & ~1023)+((text_page>>12)&255)*4,4))[0]
    text_attributes = dict(ap=((text_l2>>4)&3)|((text_l2>>7)&4), xn=bool(text_l2&1),
        shareable=bool(text_l2&0x400), tex=(text_l2>>6)&7,
        cacheable=bool(text_l2&8), bufferable=bool(text_l2&4),
        non_global=bool(text_l2&0x800))
    if (text_l2 & ~4095 != text_page or text_l2 & 2 != 2 or
            text_attributes != dict(ap=7, xn=False, shareable=True, tex=0,
                cacheable=True, bufferable=True, non_global=False)):
        raise AssertionError('Native auxiliary text lost its original RX mapping')
    result['auxiliary_text_page'] = dict(va=text_page, physical=text_l2 & ~4095,
        l1=text_l1,l2=text_l2, **text_attributes)
    result['passed'] = bool(result['returned'] and result['entire_reserved_window_preserved']
                            and not result['memory_writes_to_reserved_window']
                            and result['ticket_preserved'] and not result['memory_writes_to_ticket']
                            and result['snapshots_preserved'] and not result['memory_writes_to_snapshots']
                            and result['frame_code_preserved'] and not result['memory_writes_to_frame_code']
                            and result['auxiliary_text_preserved']
                            and not result['memory_writes_to_auxiliary_text'])
    result.update(camera_io=False, actual_hardware_mmu=False,
                  post_init_lifetime_accepted=False,
                  source_sha256=hashlib.sha256(cp).hexdigest())
    if not result['passed']:
        raise AssertionError('Native memory initialization did not preserve the allocation')
    return result

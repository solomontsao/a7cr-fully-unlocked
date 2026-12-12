"""Read-only structural audit of the proposed A7CR BOOT data allocation.

Named BOOT ownership and bootstrap retention are necessary, not sufficient:
this module does not certify every later MMU mapping, indirect reference, or
the temporal relation between independently scheduled Gamma/color producers.
"""
from __future__ import annotations

import hashlib
import struct

from .cp_pack import CP_BASE, CP_BYTES, CP_SHA256, PACK_BYTES, PROPOSED_FILE_OFFSET

MEMORY_TABLE_FILE = 0xDAEB9C
SEGMENT_FILE = 0x20124
SEGMENTS = (
    (0, 0xB07FB0, 0x128000), (0xB08000, 0x495470, 0xC30000),
    (0xF9E000, 0x142878, 0x10C6000), (0x10E1000, 0x97BB5C, 0x1209000),
    (0, 0x4000, 0x1B88000), (0, 0x8000, 0x1B8C000),
)
GAMMA_REFERENCE_SITES = ((0x323672, 0x32367C, 11), (0x323F9A, 0x323FA2, 1),
                         (0x323FE8, 0x323FF0, 1), (0x3240CE, 0x3240D2, 0),
                         (0x9CF294, 0x9CF29C, 1))
GAMMA_BOUND_SITES = (0x323474, 0x323490, 0x9CF262)


def audit_source(cp):
    if len(cp) != CP_BYTES or hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact A7CR 2.53 source required for ownership audit')
    regions = []
    for index in range(19):
        at = MEMORY_TABLE_FILE + index * 20
        start, size, kind, name, backing = struct.unpack_from('<5I', cp, at)
        string = name - CP_BASE
        end = cp.find(b'\0', string, string + 64)
        if not 0 <= string < end <= len(cp):
            raise ValueError('Invalid native memory-region name')
        regions.append(dict(index=index, name=cp[string:end].decode('ascii'), start=start,
                            bytes=size, kind=kind, backing=backing, file_offset=at))
    boot = regions[3]
    if (boot['name'], boot['start'], boot['bytes'], boot['kind'], boot['backing']) != ('BOOT', CP_BASE, 0x20000, 0, CP_BASE):
        raise ValueError('Native BOOT reservation differs')
    low, high = CP_BASE + PROPOSED_FILE_OFFSET, CP_BASE + PROPOSED_FILE_OFFSET + PACK_BYTES
    if not boot['start'] <= low < high <= boot['start'] + boot['bytes']:
        raise ValueError('Prospective data image exceeds named BOOT reservation')
    for row in regions:
        if row['index'] == 3 or not row['bytes']:
            continue
        for start in (row['start'], row['backing']):
            if start != 0xffffffff and start < high and start + row['bytes'] > low:
                raise ValueError('Another named memory owner overlaps proposed BOOT image')
    observed = tuple(struct.unpack_from('<3I', cp, SEGMENT_FILE + 12 * i) for i in range(6))
    if observed != SEGMENTS:
        raise ValueError('Native data/BSS/text descriptor differs')
    for offset, size, address in observed:
        if address < high and address + size > low:
            raise ValueError('A declared standard segment overlaps proposed BOOT image')
    stacks = []
    for cpu in range(4):
        for mode in range(6):
            start, size, top = struct.unpack_from('<3I', cp, 0x20004 + cpu * 0x48 + mode * 12)
            if start + size != top or start < high and top > low:
                raise ValueError('Native CPU mode stack conflicts with BOOT image')
            stacks.append(dict(cpu=cpu, mode=mode, start=start, bytes=size, top=top))
    if any(cp[PROPOSED_FILE_OFFSET:PROPOSED_FILE_OFFSET + PACK_BYTES]):
        raise ValueError('Named BOOT data window has an existing file occupant')
    # These exact encodings are checked independently of the disassembler.
    for at in GAMMA_BOUND_SITES:
        if cp[at:at + 2] != bytes.fromhex('3428'):
            raise ValueError('A7CR Gamma row-limit instruction differs')
    return dict(schema='a7cr-native-cp-structural-audit/1', source_sha256=CP_SHA256,
                proposed_file_range=[PROPOSED_FILE_OFFSET, PROPOSED_FILE_OFFSET + PACK_BYTES],
                proposed_va_range=[low, high], named_owner=boot, memory_regions=regions,
                program_segments=[dict(offset=a, bytes=b, va=c) for a, b, c in observed],
                cpu_stacks=stacks, source_window_unoccupied=True,
                gamma_table_references=[dict(movw_file=a, movt_file=b, register=c) for a, b, c in GAMMA_REFERENCE_SITES],
                gamma_row_limit_sites=list(GAMMA_BOUND_SITES),
                native_52_row_end_is_route_start=0x1208220 + 52 * 28 == 0x12087d0,
                structural_checks_passed=True,
                later_runtime_lifetime_accepted=False, complete_reference_graph_accepted=False,
                joint_activation_accepted=False, installation_authorized_by_this_audit=False,
                camera_io=False)


def replay_bootstrap(cp, *, nor=False):
    """Run actual bootstrap over the whole proposed image, with modeled MMU.

    RAM/NOR sources are preloaded as a deliberate test precondition. NOR loader
    I/O and cache/MMU hardware require separate evidence, not this replay.
    """
    audit_source(cp)
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_CPSR
    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.mem_map(0x100000, 0x3000000)
    u.mem_map(0x3E40000, 0x10000)
    u.mem_write(CP_BASE, cp)
    if nor:
        u.mem_map(0xD0200000, (len(cp) + 4095) & ~4095)
        u.mem_write(0xD0200000, cp)
        u.mem_write(0x3E42000, b'\x01')
    low = CP_BASE + PROPOSED_FILE_OFFSET
    sentinel = bytes((i * 37 + 11) & 255 for i in range(PACK_BYTES))
    u.mem_write(low, sentinel)
    main = struct.unpack_from('<I', cp, 0x20000)[0]
    result = dict(nor_source_selected=nor, instructions=0, modeled_mmu_operations=0,
                  prospective_image_overwrites=[], entered_main=False, main=main)
    def code(cpu, at, size, unused):
        result['instructions'] += 1
        if at == main:
            result['entered_main'] = True
            cpu.emu_stop()
        elif at == 0x108728:
            result['modeled_mmu_operations'] += 1
            cpu.reg_write(UC_ARM_REG_PC, at + 4)
    def write(cpu, access, at, size, value, unused):
        if at < low + PACK_BYTES and at + size > low:
            result['prospective_image_overwrites'].append(dict(at=at, bytes=size))
    u.hook_add(UC_HOOK_CODE, code)
    u.hook_add(UC_HOOK_MEM_WRITE, write)
    u.reg_write(UC_ARM_REG_CPSR, 0xd3)
    u.reg_write(UC_ARM_REG_SP, 0x300F000)
    u.emu_start(0x108398, 0, count=1000000)
    result['final_pc'] = u.reg_read(UC_ARM_REG_PC)
    result['entire_proposed_image_preserved'] = bytes(u.mem_read(low, PACK_BYTES)) == sentinel
    result['passed'] = bool(result['entered_main'] and result['entire_proposed_image_preserved'] and not result['prospective_image_overwrites'])
    result.update(camera_io=False, actual_cache_mmu=False, runtime_after_main_executed=False)
    if not result['passed']:
        raise ValueError('Actual bootstrap did not preserve the entire prospective image')
    return result

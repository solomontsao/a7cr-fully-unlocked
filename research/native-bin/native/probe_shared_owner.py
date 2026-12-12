"""Replay pointer transport and native basis-event copies, not worker execution.

The only substituted function is 51013C queue insertion: it returns success
without running a job. All constructors and memcpy callees execute original
instructions. The CP input is read from a user-supplied local file.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import struct

SHA = '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c'


def probe(raw):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
        UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
        UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
        UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError('Exact A7CR 2.53 CP SHA-256 is required')
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(0x100000, 0x3000000)
    u.mem_map(0x30000000, 0x40000)
    u.mem_write(0x108000, raw)
    stack, stop, callback = 0x3003E000, 0x3003F000, 0x3003D000
    snapshot, vector = 0x1733C88, 0x1A6960C
    queued = []
    registers = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
    preserved = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                 UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)
    original = [0x61700000+i*0x161 for i in range(8)]

    def hook(cpu, at, size, unused):
        if at == 0x51013C:
            descriptor = cpu.reg_read(UC_ARM_REG_R1)
            queued.append(dict(queue=hex(cpu.reg_read(UC_ARM_REG_R0)),
                callback=hex(struct.unpack('<I', cpu.mem_read(descriptor+8, 4))[0])))
            cpu.reg_write(UC_ARM_REG_R0, 1)
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    u.hook_add(UC_HOOK_CODE, hook)

    def call(at, *args):
        for reg, value in zip(registers, args):
            u.reg_write(reg, value)
        for reg, value in zip(preserved, original):
            u.reg_write(reg, value)
        u.reg_write(UC_ARM_REG_SP, stack)
        u.reg_write(UC_ARM_REG_LR, stop | 1)
        u.emu_start(at | 1, stop, count=2000000)
        assert u.reg_read(UC_ARM_REG_PC) == stop
        assert u.reg_read(UC_ARM_REG_SP) == stack
        assert [u.reg_read(r) for r in preserved] == original

    rows = []
    for slot in range(6):
        u.mem_write(snapshot, bytes(0x5000))
        u.mem_write(snapshot+0x964, struct.pack('<I', 0xF9+slot))
        u.mem_write(snapshot+0x4E38, struct.pack('<9I', *[0x30010000+i*0x1000 for i in range(9)]))
        call(0xB2E73E, snapshot, vector)
        source = bytes(u.mem_read(vector, 0xC8))
        assert struct.unpack_from('<I', source)[0] == snapshot
        u.mem_write(callback, struct.pack('<5I', 0x63728D, 0, 0x4DE3AD, 0, 0))
        call(0x8C6F1A, vector, callback, 2)
        call(0x74C42E, vector, callback, 3)
        gamma = bytes(u.mem_read(0x186DA0C, 0xC8))
        color = bytes(u.mem_read(0x128A338, 0xC8))
        assert gamma == color == source
        rows.append(dict(slot=slot+1, snapshot=hex(snapshot), source_vector=hex(vector),
            gamma_copy='0x186da0c', color_copy='0x128a338', identical_pointer_vector=True,
            transported_mode=struct.unpack('<I', u.mem_read(snapshot+0x964, 4))[0]))

    # Changing the pointed-to mode after both enqueues is intentionally a
    # negative control. A copied pointer vector does not freeze its referents.
    u.mem_write(snapshot+0x964, struct.pack('<I', 2))
    observed = []
    for copied in (0x186DA0C, 0x128A338):
        owner = struct.unpack('<I', u.mem_read(copied, 4))[0]
        observed.append(struct.unpack('<I', u.mem_read(owner+0x964, 4))[0])
    assert observed == [2, 2]

    updates = []
    for event, target, size in ((0x2A40001, 0x1792960, 0x2000),
                              (0x2A4000D, 0x1794E60, 0x7000)):
        data = bytes((i*13+7) & 255 for i in range(size))
        u.mem_write(0x30020000, data)
        call(0x749C88, event, size, 0x30020000, target)
        assert bytes(u.mem_read(target, size)) == data
        updates.append(dict(event=hex(event), target=hex(target), bytes=size,
                            entire_native_destination_replaced=True))
    return dict(schema='a7cr-shared-owner-instruction-probe/1', source_sha256=SHA,
        cases=rows, queued=queued, basis_event_updates=updates,
        source_vector_copies_do_not_freeze_pointed_snapshot=True,
        observed_after_snapshot_rewrite=observed,
        callee_registers_and_return_stack_preserved=True,
        actual_instructions=['B2E73E/B2EA2C', '8C6F1A', '74C42E', '61E824', '749C88/52242C'],
        modeled_boundary='51013C queue insertion returns 1; jobs are not executed',
        joint_scheduling_or_commit_accepted=False, camera_io=False, passed=True)


def main():
    if not __debug__:
        raise SystemExit('Run without -O so instruction assertions remain enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, default=os.environ.get('A7CR_NATIVE_CP_SOURCE'))
    parser.add_argument('--output', type=Path, help='Create a new JSON file; omit to print')
    args = parser.parse_args()
    if args.cp is None:
        parser.error('Supply --cp or A7CR_NATIVE_CP_SOURCE')
    raw = json.dumps(probe(args.cp.read_bytes()), indent=2)+'\n'
    if args.output:
        with args.output.open('x') as handle:
            handle.write(raw)
    else:
        print(raw, end='')


if __name__ == '__main__':
    main()

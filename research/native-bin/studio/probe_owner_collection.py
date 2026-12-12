"""Verify exact 2.53 output collection branches; getter returns are synthetic."""
import struct

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R5, UC_ARM_REG_R11,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

from probe_support import CP_SHA256 as SHA, read_input, write_report

DATA = b""


def case(gamma_busy, color_busy):
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x100000, 0x2200000)
    cpu.mem_write(0x108000, DATA)
    cpu.mem_map(0x30000000, 0x20000)
    master, output = 0x172EC00, 0x30001000
    gamma_old, color_old = 0x30002000, 0x30003000
    gamma_new, color_new = 0x30004000, 0x30006000
    calls = []

    def put(at, value):
        cpu.mem_write(at, struct.pack("<I", value))

    def get(at):
        return struct.unpack("<I", cpu.mem_read(at, 4))[0]

    def getter(cpu, at, size, userdata):
        if at not in (0x8C9A5A, 0x74C408):
            return
        calls.append(hex(at))
        cpu.reg_write(UC_ARM_REG_R0, gamma_new if at == 0x8C9A5A else color_new)
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    put(master + 0x19AC, (int(gamma_busy) << 2) | (int(color_busy) << 3))
    put(output + 0x40, gamma_old)
    put(output + 0x48, color_old)
    put(master + 0x4E3C, gamma_old)
    put(master + 0x4E44, color_old)
    cpu.reg_write(UC_ARM_REG_R11, master)
    cpu.reg_write(UC_ARM_REG_R5, output)
    cpu.reg_write(UC_ARM_REG_SP, 0x3001E000)
    cpu.hook_add(UC_HOOK_CODE, getter)
    cpu.emu_start(0x4DD077, 0x4DD11E, count=1000)
    assert cpu.reg_read(UC_ARM_REG_PC) == 0x4DD11E
    assert get(output + 0x40) == (gamma_old if gamma_busy else gamma_new)
    assert get(output + 0x48) == (color_old if color_busy else color_new)
    assert get(master + 0x4E3C) == get(output + 0x40)
    assert get(master + 0x4E44) == get(output + 0x48)
    return {"gamma_busy": gamma_busy, "color_busy": color_busy,
            "gamma_generation": "old" if gamma_busy else "new",
            "color_generation": "old" if color_busy else "new",
            "getter_calls": calls}


def main():
    global DATA
    DATA, output = read_input(__doc__)
    report = {
        "schema": "a7cr-native-owner-collection/1",
        "source_cp_sha256": SHA,
        "instruction_range": "4DD076..4DD11E",
        "scope": "exact collector instructions; synthetic busy flags and stubbed buffer getters",
        "camera_io": False,
        "proves_runtime_reachability_of_mixed_busy_state": False,
        "collector_accepts_components_independently": True,
        "cases": [case(gamma_busy, color_busy)
                  for gamma_busy in (False, True) for color_busy in (False, True)],
    }
    write_report(report, output)


if __name__ == "__main__":
    main()

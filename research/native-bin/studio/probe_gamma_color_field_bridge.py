"""Run exact 2.53 adapter instructions with explicit synthetic input fields.

This verifies field transport only. It does not prove that a live AP request
reaches this snapshot, that two callbacks share one epoch, or camera colour.
"""
import struct

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R7, UC_ARM_REG_R8,
    UC_ARM_REG_R11, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
)

from probe_support import CP_SHA256 as EXPECTED, read_input, write_report

DATA = b""


def machine():
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x100000, 0x2200000)
    cpu.mem_write(0x108000, DATA)
    cpu.mem_map(0x30000000, 0x20000)
    cpu.reg_write(UC_ARM_REG_SP, 0x3001E000)
    cpu.reg_write(UC_ARM_REG_LR, 0x3001F001)
    return cpu


def word(cpu, at, value):
    cpu.mem_write(at, struct.pack("<I", value))


def readword(cpu, at):
    return struct.unpack("<I", cpu.mem_read(at, 4))[0]


def gamma_adapter(mode):
    cpu = machine()
    packet, gamma = 0x30000000, 0x30001000
    # ad67ee is the registered input adapter, not the gamma renderer.
    word(cpu, packet + 0x10, mode)
    cpu.reg_write(UC_ARM_REG_R0, packet)
    cpu.reg_write(UC_ARM_REG_R1, gamma)
    cpu.emu_start(0xAD67EF, 0x3001F000, count=1000)
    assert cpu.reg_read(UC_ARM_REG_PC) == 0x3001F000
    value = readword(cpu, gamma + 0xC)
    assert value == mode
    return {"mode": mode, "gamma_input_0c": value}


def color_adapter(mode, source_mode=0):
    cpu = machine()
    snapshot, root, vector, subrecord = (0x30000000, 0x30002000,
                                         0x30003000, 0x30004000)
    word(cpu, snapshot + 0x964, mode)
    word(cpu, snapshot + 0x250, 0)  # ST input for the conditional path.
    word(cpu, vector + 0xC, subrecord)
    word(cpu, subrecord + 0x128, source_mode)
    word(cpu, 0x3001E000 + 0x2C, vector)
    word(cpu, 0x3001E000 + 0x24, vector)
    cpu.reg_write(UC_ARM_REG_R11, snapshot)
    cpu.reg_write(UC_ARM_REG_R8, root)
    # Stop just after marker assignment and before unrelated colour fields.
    cpu.emu_start(0x24DA6B, 0x24DB2C, count=1000)
    assert cpu.reg_read(UC_ARM_REG_PC) == 0x24DB2C
    value = cpu.mem_read(root + 0x2E, 1)[0]
    expected = 0x1C if source_mode in (1, 2) else mode
    assert value == expected
    return {"snapshot_964": mode, "subrecord_128": source_mode,
            "color_root_2e": value}


def main():
    global DATA
    DATA, output = read_input(__doc__)
    modes = [1, 2, 5, 6, 7, 8, 9, 19, 20, *range(249, 255)]
    report = {
        "schema": "a7cr-gamma-color-field-bridge/1",
        "source_cp_sha256": EXPECTED,
        "input_scope": "synthetic field values, exact 2.53 instructions",
        "camera_io": False,
        "proves_live_ap_transport": False,
        "proves_shared_capture_epoch": False,
        "proves_a7cr_color_acceptance": False,
        "gamma_adapter": [gamma_adapter(mode) for mode in modes],
        "color_adapter": [color_adapter(mode) for mode in modes],
        "color_override": [color_adapter(mode, state)
                           for mode in range(249, 255) for state in (1, 2)],
    }
    write_report(report, output)


if __name__ == "__main__":
    main()

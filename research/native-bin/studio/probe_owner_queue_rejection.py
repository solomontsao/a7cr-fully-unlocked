"""Exact dispatch rejection paths; memcpy/queue API responses are synthetic."""
import struct

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

from probe_support import CP_SHA256 as SHA, read_input, write_report

DATA = b""


def case(component):
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x100000, 0x2200000)
    cpu.mem_write(0x108000, DATA)
    cpu.mem_map(0x30000000, 0x20000)
    source, descriptor = 0x30000000, 0x30001000
    index, entry, output_selector = ((2, 0x8C6F1A, 0x1AD32CD)
                                    if component == "gamma" else
                                    (3, 0x74C42E, 0x1ACC337))
    cpu.mem_write(descriptor, struct.pack("<5I", 0x63728D, 0, 0x4DE3AD, 0, 0))
    cpu.mem_write(0x1A695CC + index * 4, struct.pack("<I", 1))
    cpu.mem_write(output_selector, b"\x01")
    events = []

    def observe(cpu, at, size, data):
        if at == 0x61E824:
            dst, src, length = (cpu.reg_read(reg) for reg in
                                (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
            cpu.mem_write(dst, bytes(cpu.mem_read(src, length)))
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
        elif at == 0x51013C:
            events.append("queue_rejected")
            cpu.reg_write(UC_ARM_REG_R0, 0)
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))
        elif at == 0x4DE3AC:
            events.append("completion_callback")
        elif at in (0x351780, 0x23CF10):
            events.append("producer_executed")

    cpu.hook_add(UC_HOOK_CODE, observe)
    cpu.reg_write(UC_ARM_REG_R0, source)
    cpu.reg_write(UC_ARM_REG_R1, descriptor)
    cpu.reg_write(UC_ARM_REG_R2, index)
    cpu.reg_write(UC_ARM_REG_SP, 0x3001E000)
    cpu.reg_write(UC_ARM_REG_LR, 0x3001F001)
    cpu.emu_start(entry | 1, 0x3001F000, count=1000)
    assert cpu.reg_read(UC_ARM_REG_PC) == 0x3001F000
    busy = struct.unpack("<I", cpu.mem_read(0x1A695CC + index * 4, 4))[0]
    selector = cpu.mem_read(output_selector, 1)[0]
    assert busy == 0 and selector == 1
    assert events == ["queue_rejected", "completion_callback"]
    return {"component": component, "entry": hex(entry), "events": events,
            "busy_after": busy, "output_selector_unchanged": True}


def main():
    global DATA
    DATA, output = read_input(__doc__)
    report = {"schema": "a7cr-native-owner-queue-rejection/1",
              "source_cp_sha256": SHA, "camera_io": False,
              "scope": "exact dispatch/trampoline/completion instructions; stub queue rejection and memcpy",
              "cases": [case("gamma"), case("color")]}
    write_report(report, output)


if __name__ == "__main__":
    main()

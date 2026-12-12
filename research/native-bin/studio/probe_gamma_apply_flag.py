"""Execute 2.53 flag production and bank-toggle prefix; constructed state only."""
import struct

from probe_support import CP_SHA256, read_input, write_report

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP,
                               UC_ARM_REG_LR, UC_ARM_REG_PC)

def case(data, prepared_flag, skip, initial_bank):
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x100000, 0x2200000)
    cpu.mem_write(0x108000, data)
    cpu.mem_map(0x30000000, 0x20000)
    master, owner, prepared = 0x172EC00, 0x173DD98, 0x30001000
    output = master + 0x2950
    stop = 0x3001F000
    bank_addr = 0x206E198 + 0x3F88
    calls = []

    def byte(at):
        return cpu.mem_read(at, 1)[0]

    def hook(cpu, at, size, userdata):
        if at in (0xB269D8, 0x8A392E, 0x457A18):
            calls.append(hex(at))
            cpu.reg_write(UC_ARM_REG_R0, 0)
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def run(entry, r0, r1=0, end=stop):
        cpu.reg_write(UC_ARM_REG_SP, 0x3001E000)
        cpu.reg_write(UC_ARM_REG_LR, stop | 1)
        cpu.reg_write(UC_ARM_REG_R0, r0)
        cpu.reg_write(UC_ARM_REG_R1, r1)
        cpu.emu_start(entry | 1, end, count=10000)
        assert cpu.reg_read(UC_ARM_REG_PC) == end

    cpu.hook_add(UC_HOOK_CODE, hook)
    # The actual vector constructor resolves owner+0x90 to master+0x3448.
    run(0xB2EA2C, master, owner)
    control = struct.unpack("<I", cpu.mem_read(owner + 0x90, 4))[0]
    assert control == master + 0x3448
    flags = control + 0x4D2
    assert flags == output + 0xFCA
    cpu.mem_write(prepared + 0x5D, bytes([prepared_flag]))
    cpu.mem_write(prepared + 0x1309, bytes([skip]))
    cpu.mem_write(flags, b"\xAA\xAA\xAA\xAA\xAA")
    cpu.mem_write(bank_addr, bytes([initial_bank]))
    run(0x8B4A38, prepared, output)
    expected_flag = 0 if skip == 1 else int(prepared_flag != 0)
    produced = list(cpu.mem_read(flags, 5))
    assert produced[:3] == [expected_flag, 0, 0 if skip == 1 else 1]
    assert byte(prepared + 0x5D) == (prepared_flag if skip == 1 else 0)
    # Stop before the second flag is examined. The 457A18 helper is stubbed;
    # only the real AD500E/AD5010/AD5014 selector update is claimed.
    run(0xAD4FF2, flags, end=0xAD5048)
    bank_after = byte(bank_addr)
    assert bank_after == (initial_bank ^ expected_flag)
    # A subsequent flag-generation pass clears the consumed one-shot flag.
    run(0x8B4A38, prepared, output)
    assert byte(flags) == 0
    run(0xAD4FF2, flags, end=0xAD5048)
    assert byte(bank_addr) == bank_after
    return {"prepared_flag": prepared_flag, "skip_1309": skip,
            "initial_bank": initial_bank, "produced_flags": produced,
            "first_bank": bank_after, "second_bank": byte(bank_addr),
            "prepared_after": byte(prepared + 0x5D), "stub_calls": calls}


def relay_case(data, busy):
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x100000, 0x2200000)
    cpu.mem_write(0x108000, data)
    cpu.mem_map(0x30000000, 0x20000)
    master, owner = 0x172EC00, 0x173DD98
    working, persistent = 0x2012838, 0x2018BD8
    output, stop, stack = master + 0x2950, 0x3001F000, 0x3001E000
    flag, bank_addr = output + 0xFCA, 0x206E198 + 0x3F88
    calls = []

    def put(at, value):
        cpu.mem_write(at, struct.pack("<I", value))

    def byte(at):
        return cpu.mem_read(at, 1)[0]

    def hook(cpu, at, size, userdata):
        if at in (0xB269D8, 0x8A392E, 0x457A18):
            calls.append(hex(at))
            cpu.reg_write(UC_ARM_REG_R0, 0)
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def run(entry, r0, r1=0, end=stop):
        cpu.reg_write(UC_ARM_REG_SP, stack)
        cpu.reg_write(UC_ARM_REG_LR, stop | 1)
        cpu.reg_write(UC_ARM_REG_R0, r0)
        cpu.reg_write(UC_ARM_REG_R1, r1)
        cpu.emu_start(entry | 1, end, count=50000)
        assert cpu.reg_read(UC_ARM_REG_PC) == end

    cpu.hook_add(UC_HOOK_CODE, hook)
    run(0xB2EA2C, master, owner)
    put(master + 0x19AC, 4 if busy else 0)
    # A previous worker has produced a new flag, while the persistent state
    # already consumed its previous copy. No new worker runs in either pass.
    cpu.mem_write(working + 0x5D, b"\x01")
    cpu.mem_write(persistent + 0x5D, b"\x00")
    cpu.mem_write(persistent + 0xA1F, b"\x5A")
    cpu.mem_write(0x1AD2E99, b"\x00")  # Normal debug-override branch.
    passes = []
    for _ in range(2):
        put(stack + 0x10, persistent)  # Argument 9, loaded via r7+0x18.
        relay_end = 0x89DC7C if busy else 0x8A6FBE
        run(0x89D9CC, owner, working, relay_end)
        assert byte(persistent + 0x1309) == int(busy)
        assert byte(persistent + 0x5D) == int(not busy)
        assert byte(persistent + 0xA1F) == 0x5A
        run(0x8B4A38, persistent, output)
        assert byte(flag) == int(not busy)
        run(0xAD4FF2, flag, end=0xAD5048)
        passes.append({"produced_flag": byte(flag), "bank": byte(bank_addr),
                       "working_flag": byte(working + 0x5D),
                       "persistent_flag": byte(persistent + 0x5D)})
    expected_banks = [0, 0] if busy else [1, 0]
    assert [p["bank"] for p in passes] == expected_banks
    return {"busy": busy, "debug_override": 0,
            "new_worker_between_passes": False, "passes": passes,
            "stub_calls": calls}


def main():
    data, output = read_input(__doc__)
    report = {
        "schema": "a7cr-native-gamma-apply-flag/1",
        "source_cp_sha256": CP_SHA256,
        "scope": "actual vector/flag-generation/bank-toggle instructions with constructed state",
        "instruction_ranges": ["B2EA2C vector constructor", "8B4A38 flag producer",
                               "AD4FF2..AD5048 bank-toggle prefix",
                               "89D9CC..8A6FBE or 89DC7C prepared-state relay",
                               "8A6FA2 with real 61E824 memcpy"],
        "stubbed_helpers": {"B269D8": "return 0 for secondary status",
                            "8A392E": "return 0 for secondary status",
                            "457A18": "return 0; hardware update is not exercised"},
        "camera_io": False,
        "proves_complete_apply_or_runtime_timing": False,
        "cases": [case(data, flag, skip, bank)
                  for flag in (0, 1, 255) for skip in (0, 1) for bank in (0, 1)],
        "relay_cases": [relay_case(data, busy) for busy in (False, True)],
    }
    write_report(report, output)


if __name__ == "__main__":
    main()

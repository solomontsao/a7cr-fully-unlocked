"""Reproduce the four observed application colour state transitions.

Only lookup return values are examined. Calling a mapping is a controlled
calculation and does not establish which camera mode owns that table.
"""

import json
import os
from struct import unpack
import pytest
import unicorn as U
from unicorn import arm_const as A
from sd260_firstframe_native import BOX, STACK, STOP, cp_input, standalone

pytestmark = pytest.mark.skipif(
    not all(os.getenv(s) for s in ('A7CR_TEST_PROGRAMS', 'A7CR_NATIVE_CP_SOURCE',
                                   'A7CR_CONTROL_270_CP')),
    reason='Requires three private application inputs')

# Mode families used by the stock scene and registry tests. The additional
# values are scalar inputs to pure table lookups only, not requests to send
# to a body. No conclusion on selectable/exposed modes is drawn from them.
MODES = tuple(range(0x300, 0x340))
TABLES = {
    0: (0x10F8E58, 0x350DE9),
    17: (0x10F8DAC, 0x34F995),
    1: (0x10F8DDC, 0x8C8B23),
    3: (0x10F8E40, 0x350D65),
}
COMMON = {0x321:9, 0x322:13, 0x323:1, 0x324:1, 0x327:10, 0x329:11,
          0x32C:1, 0x32D:1}


def lookup(cpu, table, method, value):
    assert unpack('<I', cpu.mem_read(table+20,4))[0] == method
    assert value in MODES
    for reg, arg in enumerate((table, value, method, 4096)):
        cpu.reg_write(A.UC_ARM_REG_R0+reg,arg)
    cpu.reg_write(A.UC_ARM_REG_SP, STACK)
    cpu.reg_write(A.UC_ARM_REG_LR, STOP | 1)
    cpu.emu_start(method, STOP, count=4000)
    assert cpu.reg_read(A.UC_ARM_REG_PC) == STOP
    assert cpu.reg_read(A.UC_ARM_REG_SP) == STACK
    return cpu.reg_read(A.UC_ARM_REG_R0)


@pytest.mark.parametrize('version', ('211','253','270'))
def test_application_registry(version, record_property):
    cpu = standalone(cp_input(version))
    cpu.mem_map(BOX,0x4000)

    def private_only(u, access, addr, n, value, data):
        assert BOX <= addr and addr+n <= STACK, (hex(addr),n)

    watch = cpu.hook_add(U.UC_HOOK_MEM_WRITE, private_only)
    results = {}
    try:
        for key,(table,method) in TABLES.items():
            values = {mode:lookup(cpu,table,method,mode) for mode in MODES}
            assert values == {m:lookup(cpu,table,method,m) for m in reversed(MODES)}
            expected = {
                0: {**COMMON,0x302:3,0x307:3,0x320:17,0x326:2},
                17: COMMON,
                1: {0x301:0,0x302:3,0x307:3,0x325:16,0x326:2,0x327:10},
                3: {0x301:0,0x303:4,0x305:6,0x30B:4,0x30D:6,0x30E:6,0x30F:7,
                    0x310:7,0x313:6,0x317:7,0x318:7,0x323:1,0x324:1,0x327:10,
                    0x329:11,0x32A:18,0x32C:1,0x32D:1},
            }[key]
            assert unpack('<I',cpu.mem_read(table,4))[0] == key
            assert all(values[v] == expected.get(v,key) for v in MODES)
            results[str(key)] = list(values.values())
    finally:
        cpu.hook_del(watch)
    record_property('firstframe_registry', json.dumps(dict(
        version=version, start=MODES[0], count=len(MODES), values=results,
        forward_and_reverse=True, cpu_input_only=True, camera_io=False), sort_keys=True))

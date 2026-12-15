"""Original ready-task, dispatch, nonblocking event and mutex primitives.

All RAM and interrupt-controller registers are declared emulator inputs. No
task switch, worker body, blocking wakeup or hardware completion is claimed.
"""
import hashlib
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_pack import CP_BASE, CP_SHA256
from tools.native_recipe.cp_kernel_probe import NativeKernelFixture

E_CTX, E_PAR = 0xFFFFFFE7, 0xFFFFFFEF


@pytest.fixture(scope='module')
def cp():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path: pytest.skip('Set A7CR_NATIVE_CP_SOURCE to the pinned offline CP')
    raw = Path(path).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == CP_SHA256
    return raw


def machine(cp):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_FPEXC
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(0x100000, 0x3000000)
    u.mem_write(CP_BASE, cp)
    u.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    fixture = NativeKernelFixture(u)
    fixture.initialize()
    return fixture


def test_original_task_creation_and_enable_own_all_dispatch_flag_writes(cp):
    from unicorn import UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_PC
    k = machine(cp)
    assert k.read32(k.base+0xC) == 0 and k.read32(k.base+0x54) == 0
    writes = []
    def record(cpu, access, address, size, value, unused):
        if address in (k.base+0xC, k.base+0x54, k.base+0x58):
            writes.append((cpu.reg_read(UC_ARM_REG_PC), address-k.base, value))
    k.u.hook_add(UC_HOOK_MEM_WRITE, record)
    report = k.enable_task_context()
    assert writes == [(0x5E53AC, 0x54, 1), (0x5E53C8, 0xC, 1),
                      (0x5F26D8, 0x58, 1), (0x5F26E0, 0xC, 0),
                      (0x5F281C, 0x58, 0), (0x5F2830, 0xC, 1)]
    forbidden = {k.base+cpu*0x100+offset for cpu in range(4)
                 for offset in (0xC, 0x14, 0x16, 0x54, 0x58)}
    assert not any(int(row['address'], 16) in forbidden for row in k.fixture_writes)
    assert report['task_context_initialized'] and report['dispatch_enabled']
    assert report['native_task_switch_executed'] is False
    assert report['original_calls']['0x5e8ca0'] == 1
    assert report['full_boot_executed'] is False and report['service_tasks_executed'] is False
    with pytest.raises(ValueError): k.enable_task_context()


def test_original_event_refuses_disabled_dispatch_then_passes_after_native_enable(cp):
    k = machine(cp); k.initialize_events()
    assert k.call(0x5E9A4C, 0x3A, 0x100, thumb=False) == 0
    def wait(): return k.call(0x5EA744, 0x3A, 0x100, 2, k.base+0x50000, 0, thumb=False)
    assert wait() == E_CTX
    k.enable_task_context()
    assert wait() == 0 and k.read32(k.base+0x50000) & 0x100
    assert k.call(0x5F25C8, thumb=False) == 0
    assert wait() == E_CTX
    assert k.call(0x5F270C, thumb=False) == 0
    assert wait() == 0
    # A nonzero logical priority mask disables dispatch even after ena_dsp.
    assert k.call(0x5E5268, 0xFFFFFFFF, thumb=False) == 0
    assert k.read32(k.base+0x54) == k.read32(k.base+0xC) == 0
    assert k.call(0x5F270C, thumb=False) == 0 and wait() == E_CTX
    assert k.call(0x5E5268, 0, thumb=False) == 0 and wait() == 0


@pytest.mark.parametrize('mask', (1, 0xFFFFFFE0))
def test_invalid_priority_mask_is_native_rejection_without_flag_mutation(cp, mask):
    k = machine(cp); k.enable_task_context()
    before = bytes(k.u.mem_read(k.base, 0x100))
    assert k.call(0x5E5268, mask, thumb=False) == E_PAR
    assert bytes(k.u.mem_read(k.base, 0x100)) == before


def test_irq_masked_native_enable_refuses_instead_of_fabricating_a_task(cp):
    from unicorn.arm_const import UC_ARM_REG_CPSR
    k = machine(cp); k.enable_task_context()
    assert k.call(0x5F25C8, thumb=False) == 0
    cpsr = k.u.reg_read(UC_ARM_REG_CPSR)
    k.u.reg_write(UC_ARM_REG_CPSR, cpsr | 0x80)
    assert k.call(0x5F270C, thumb=False) == E_CTX
    assert k.read32(k.base+0xC) == 0 and k.read32(k.base+0x58) == 1
    k.u.reg_write(UC_ARM_REG_CPSR, cpsr)
    assert k.call(0x5F270C, thumb=False) == 0 and k.read32(k.base+0xC) == 1


@pytest.mark.parametrize('mutex', (1, 250))
def test_original_mutex_lock_and_unlock_return_without_a_success_stub(cp, mutex):
    k = machine(cp); k.enable_task_context()
    assert k.call(0x5F5254, mutex, thumb=False) == 0
    assert k.call(0x5F559C, mutex, thumb=False) == 0
    assert k.calls['0x5f5254'] == 1 and k.calls['0x5f559c'] == 1
    assert k.read32(0x1B845DC) == 0

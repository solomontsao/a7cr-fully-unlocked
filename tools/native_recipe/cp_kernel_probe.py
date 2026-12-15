"""Explicit offline kernel environment for original allocator/worker probes.

This is a synthetic execution environment, not a booted camera or RAM dump.
Native allocator, mutex and priority-mask instructions execute without return
stubs. Allocator initialization deliberately stops at its final event-router
registration tail; that unrelated service registration is NOT called or marked
complete. No producer, response service, scheduling or hardware success is
implied by this helper.
"""
from __future__ import annotations

from collections import Counter
import struct


class NativeKernelFixture:
    """Install declared task/IRQ fixtures in a private emulated allocation.

    The caller must already map the exact CP and its native RAM. This class
    adds its own 1 MiB test allocation and the original allocator's empty
    reserved shared region. All memory belongs to the emulator only.
    """

    def __init__(self, u, *, private_base=0x30600000):
        from unicorn import UC_HOOK_CODE
        from unicorn import arm_const as a
        if private_base & 0xFFFFF:
            raise ValueError('fixture allocation must be 1 MiB aligned')
        self.u, self.a, self.base = u, a, private_base
        u.mem_map(private_base, 0x100000)
        u.mem_map(0xCA21000, 0x101000)
        self.stack = private_base + 0xFE000
        self.return_pc = private_base + 0xFF000
        self.initialization_boundary = False
        self.stop_registration = False
        self.active = False
        self.calls = Counter()
        self.instructions = 0
        self.fixture_writes = []
        self.initialized = False
        self.event_count = 0
        self.task_context_initialized = False
        self.task_context_calls = []
        # Current/scheduled task pointers are declared test inputs. +0xC is
        # the kernel's dispatch-enabled flag, not a task-presence flag. Leave
        # it zero: only original priority/dispatch services may enable it.
        first_task = private_base + 0x10000
        for cpu in range(4):
            block = private_base + cpu * 0x100
            task = first_task + cpu * 88
            self.put(0x1B2F308 + 4*cpu, block)
            self.put(block, task)
            self.put(block + 4, task)
        self.put(0x1B2F930, first_task)
        # Original 60F52C/60F560 priority-register accesses use base+4.
        # No interrupts fire and no physical interrupt controller is accessed.
        self.put(0x1A8EF98 + 8, private_base + 0xF0000)
        self.put(0x1A8EF98 + 0x1218, 0)
        self.put(private_base + 0xF0004, 0xFF)
        # The original initializer wakes two declared dormant service tasks.
        # Wake-bit changes execute, but those services never run in this model.
        for task_id in (182, 183):
            task = first_task + (task_id - 1)*88
            self.put(0x1B2F930 + (task_id - 1)*4, task)
            u.mem_write(task + 0xC, b'\x01')
        u.reg_write(a.UC_ARM_REG_CPSR, 0x13)
        u.hook_add(UC_HOOK_CODE, self._code)

    def put(self, address, value):
        self.u.mem_write(address, struct.pack('<I', value))
        self.fixture_writes.append(dict(address=hex(address), value=hex(value)))

    def read32(self, address):
        return struct.unpack('<I', self.u.mem_read(address, 4))[0]

    def _code(self, u, address, size, unused):
        if not self.active:
            return
        self.instructions += 1
        if address in (0x563728, 0x56541C, 0x56585C, 0x564708, 0x566590,
                       0xBEB7B2, 0xBEB7F4, 0xBEB636, 0xBEB692, 0x5F51A4,
                       0x5F5254, 0x5F559C, 0x5EF040, 0x5E9964,
                       0x5E8BC0, 0x5E8BEC, 0x5E8CA0, 0x5E5268,
                       0x5F25C8, 0x5F270C, 0x5F5928):
            self.calls[hex(address)] += 1
        if self.stop_registration and address == 0x522300:
            self.initialization_boundary = True
            u.emu_stop()
        if address in (0x605E54, 0xB443D8):
            raise AssertionError('Native diagnostic at %08x, caller %08x' %
                                 (address, u.reg_read(self.a.UC_ARM_REG_LR)))

    def call(self, entry, *args, thumb=True, budget=5000000):
        """Execute an original function; never synthesize a successful return."""
        u, a = self.u, self.a
        for reg, value in zip((a.UC_ARM_REG_R0, a.UC_ARM_REG_R1,
                               a.UC_ARM_REG_R2, a.UC_ARM_REG_R3), args):
            u.reg_write(reg, value)
        for index, value in enumerate(args[4:]):
            u.mem_write(self.stack+4*index, struct.pack('<I', value))
        u.reg_write(a.UC_ARM_REG_SP, self.stack)
        u.reg_write(a.UC_ARM_REG_LR, self.return_pc | 1)
        saved_regs = [getattr(a, 'UC_ARM_REG_R'+str(i)) for i in range(4, 12)]
        before = [u.reg_read(r) for r in saved_regs]
        control = u.reg_read(a.UC_ARM_REG_CPSR) & 0xDF
        self.active = True
        try:
            u.emu_start(entry | int(thumb), self.return_pc, count=budget)
        finally:
            self.active = False
        pc = u.reg_read(a.UC_ARM_REG_PC)
        boundary = self.stop_registration and pc == 0x522300
        if not boundary and pc != self.return_pc:
            raise AssertionError('Original instruction budget exhausted at %08x' % pc)
        assert u.reg_read(a.UC_ARM_REG_SP) == self.stack
        assert [u.reg_read(r) for r in saved_regs] == before
        assert u.reg_read(a.UC_ARM_REG_CPSR) & 0xDF == control
        return None if boundary else u.reg_read(a.UC_ARM_REG_R0)

    def initialize(self):
        if self.initialized:
            raise ValueError('allocator fixture initialization is one-shot')
        self.stop_registration = True
        try:
            result = self.call(0x563728)
            assert result is None
            assert self.initialization_boundary
        finally:
            self.stop_registration = False
        result = self.call(0x5F51A4, thumb=False)
        assert result == 0
        self.initialized = True
        return self.report()

    def report(self):
        return dict(schema='a7cr-native-kernel-fixture/1',
                    fixture='authored task and interrupt-register environment',
                    fixture_writes=self.fixture_writes,
                    original_calls=dict(self.calls), instructions=self.instructions,
                    allocator_prefix_executed=self.initialization_boundary,
                    authored_event_objects=self.event_count,
                    task_context_initialized=self.task_context_initialized,
                    task_context_calls=list(self.task_context_calls),
                    dispatch_enabled=bool(self.read32(self.base+0xC)),
                    priority_allows_dispatch=bool(self.read32(self.base+0x54)),
                    dispatch_disabled_by_service=bool(self.read32(self.base+0x58)),
                    manual_dispatch_flag_writes=False,
                    native_task_switch_executed=bool(self.calls.get('0x5f5928')),
                    event_registration_tail_executed=False,
                    service_tasks_executed=False, full_boot_executed=False,
                    camera_io=False)

    def enable_task_context(self):
        """Create one declared ready task using original kernel instructions.

        This is opt-in and not a boot sequence. The current task, its static
        descriptor, an empty priority-zero queue and the emulated priority
        register calibration are authored inputs. Original 5E8BC0/5E8BEC
        initialize/enqueue it and set both ready bitmaps. Original 5E5268(0)
        permits dispatch; disable/enable then selects that same task through
        5E8CA0. No +0xC/+0x54/+0x58 flag or ready bitmap is written by the host,
        and no actual context switch, blocking wait or task body is required.
        """
        if not self.initialized or self.task_context_initialized:
            raise ValueError('task context requires one initialized allocator fixture')
        task, descriptor, head = self.base+0x10000, self.base+0x20000, self.base+0x60
        if (self.read32(self.base) != task or self.read32(self.base+4) != task
                or self.read32(self.base+0x14) or self.read32(head) or self.read32(head+4)):
            raise ValueError('task context requires the original empty fixture queue')
        self.put(task+8, descriptor)
        self.put(task+0x14, self.base)
        self.put(descriptor+0x10, 0x1000)
        self.put(descriptor+0x14, self.base+0x80000)
        self.put(head, head)
        self.put(head+4, head)
        # Authored 32-level / 8-bit priority register model. Native 5F6058 and
        # 60F52C map logical mask 0 to (32-1)<<3, rather than treating zeroed
        # calibration RAM as a valid platform initialization.
        self.put(0x1A8ED94, 32)
        self.put(0x1A8EF98+0x1218, 3)

        def native(entry, *args, expected=None):
            result = self.call(entry, *args, thumb=False)
            self.task_context_calls.append(dict(entry=hex(entry), arguments=[hex(v) for v in args],
                                                result=hex(result)))
            if expected is not None and result != expected:
                raise AssertionError('Native task primitive %08x returned %08x' % (entry, result))
            return result

        native(0x5E8BC0, task)
        assert self.u.mem_read(task+0xC, 3) == bytes(3)
        native(0x5E8BEC, task)
        assert self.u.mem_read(task+0xC, 3) == b'\x01\0\0'
        assert self.u.mem_read(self.base+0x14, 4) == b'\x01\0\x01\0'
        assert self.read32(head) == self.read32(head+4) == task
        assert self.read32(task) == self.read32(task+4) == head
        native(0x5E5268, 0, expected=0)
        assert self.read32(self.base+0x54) == self.read32(self.base+0xC) == 1
        assert self.read32(self.base+0xF0004) == 0xF8
        native(0x5F25C8, expected=0)
        assert self.read32(self.base+0x58) == 1 and self.read32(self.base+0xC) == 0
        switches = self.calls.get('0x5f5928', 0)
        selections = self.calls.get('0x5e8ca0', 0)
        native(0x5F270C, expected=0)
        assert self.read32(self.base+0x58) == 0 and self.read32(self.base+0xC) == 1
        assert self.read32(self.base) == self.read32(self.base+4) == task
        assert self.calls.get('0x5e8ca0', 0) == selections+1
        assert self.calls.get('0x5f5928', 0) == switches
        self.task_context_initialized = True
        return self.report()

    def initialize_events(self):
        """Allocate fixture event objects and run their original initializer.

        This supplies only kernel object storage, not a fabricated event signal
        or waiter completion. The native CP's 90 static default descriptors
        supply initial flags. Waiter lists are initialized by original code.
        """
        if not self.initialized or self.event_count:
            raise ValueError('events require a fresh initialized kernel fixture')
        count = self.read32(0xEB4548)
        if count != 90:
            raise ValueError('unexpected native static event table extent')
        for index in range(count):
            self.put(0x1B2FDA4+index*4, self.base+0x40000+index*16)
        self.call(0x5E9964, thumb=False)
        for index in range(count):
            pointer = self.base+0x40000+index*16
            assert self.read32(pointer) == self.read32(pointer+4) == pointer
            assert self.read32(pointer+8) == 0xEAE15C+index*8
            assert self.read32(pointer+12) == self.read32(0xEAE160+index*8)
        self.event_count = count

"""Replay the assembled ordinary-display feature at actual A7CR call sites.

Native inputs and live routing/active records are explicit synthetic fixtures.
The original getter, upload, callback and bounded caller instructions execute;
MMIO is RAM and this is neither a full RTOS run nor physical latch evidence.
"""
from __future__ import annotations

import struct

from .candidate import build_candidate
from .config import CONFIG_BYTES
from .evidence import CP_BASE, sha256
from .layout import CONFIG_FILE, STATE_FILE, STATE_BYTES
from .native import NativeParameters
from .native_replay import NativeUploadReplay, _effective

REGISTERS = 0xF42A7000
STACK = 0x2FF8000
RETURN = 0x2FFF000
NATIVE_STATE = 0x229BA30
CHANNELS = 0x1A7D5B8
ACTIVE = 0x2269E94
FACTORY = 0x226A200


class ConsumerReplay:
    def __init__(self, cp, ap, parameters=None, *, enabled=True, original_control=False):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
        self.candidate = build_candidate(cp, ap, parameters, enabled=enabled)
        self.original_control = original_control
        self.image = cp if original_control else self.candidate['image']
        self._uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self._uc.mem_map(0x100000, 0x2F00000)
        self._uc.mem_write(CP_BASE, self.image)
        self._uc.mem_map(REGISTERS, 0x1000)
        self._uc.mem_write(REGISTERS, b'\xa5' * 0x1000)
        self._instructions, self._writes, self._trace = 0, [], []
        self._stop, self._returned = RETURN, False
        self._executed = set()
        self._baseline = {}

        def code(uc, address, size, _):
            self._instructions += 1
            self._executed.add(address)
            self._trace.append(address)
            if address == self._stop:
                self._returned = True
                uc.emu_stop()

        def write(uc, access, address, size, value, _):
            allowed = ((REGISTERS, REGISTERS + 0x1000), (STACK - 0x4000, STACK + 0x1000),
                       (CP_BASE + STATE_FILE, CP_BASE + STATE_FILE + STATE_BYTES),
                       (NATIVE_STATE, NATIVE_STATE + 5 * 0xE8), (0x1B1DF89, 0x1B1DF90))
            if not any(low <= address and address + size <= high for low, high in allowed):
                raise RuntimeError(f'Display replay wrote outside owned state/stack/native bookkeeping/MMIO: {address:x}')
            self._writes.append((address, size, value))

        self._uc.hook_add(UC_HOOK_CODE, code)
        self._uc.hook_add(UC_HOOK_MEM_WRITE, write)

    def _run(self, address, *args, stop=RETURN, extra=None):
        from unicorn import arm_const as arm
        for i, value in enumerate(args):
            self._uc.reg_write(getattr(arm, 'UC_ARM_REG_R' + str(i)), value)
        self._uc.reg_write(arm.UC_ARM_REG_SP, STACK)
        self._uc.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        for name, value in (extra or {}).items():
            self._uc.reg_write(getattr(arm, 'UC_ARM_REG_' + name), value)
        self._stop, self._returned = stop, False
        self._uc.emu_start(address | 1, RETURN + 2, count=1000000)
        if not self._returned:
            raise RuntimeError(f'Display caller failed to reach its return boundary: {self._uc.reg_read(arm.UC_ARM_REG_PC):x}')
        observed = bytes(self._uc.mem_read(CP_BASE, len(self.image)))
        if (observed[:STATE_FILE] != self.image[:STATE_FILE]
                or observed[STATE_FILE + STATE_BYTES:] != self.image[STATE_FILE + STATE_BYTES:]):
            raise RuntimeError('Display caller changed immutable code or configuration')

    def set_native(self, slot, baseline, *, channel=1, active=True):
        if type(slot) is not int or not 0 <= slot < 5 or not isinstance(baseline, NativeParameters):
            raise ValueError('A native fixture and a logical slot in 0..4 are required')
        if type(channel) is not int or channel not in (0, 1):
            raise ValueError('Upload replay only covers the inspected native channels 0 and 1')
        if type(active) is not bool:
            raise ValueError('Synthetic active state must be explicit')
        self._baseline[slot] = baseline
        self._uc.mem_write(CHANNELS + slot * 4, struct.pack('<I', channel))
        self._uc.mem_write(ACTIVE + slot * 0xA8 + 8, struct.pack('<I', int(active)))
        record = FACTORY + slot * 0x84BA
        r, g, b = baseline.rgb_gain
        for offset, value in ((0x82AC, 1), (0x82AB, r), (0x82AA, b),
                              (0x53B7, g), (0x53B8, r), (0x53B6, b)):
            self._uc.mem_write(record + offset, bytes((value,)))
        self._uc.mem_write(NATIVE_STATE + slot * 0xE8 + 0xCB, bytes((r, b, 0, 0)))

    def channel(self, slot):
        return struct.unpack('<I', self._uc.mem_read(CHANNELS + slot * 4, 4))[0]

    def _fresh_buffers(self, slot):
        value = self._baseline[slot]
        matrix = struct.pack('<12H', *value.matrix2_words)
        gamma = struct.pack('<147H', *(v for row in value.gamma for v in row))
        self._uc.mem_write(STACK + 0x13C, matrix)
        self._uc.mem_write(STACK + 0x14, gamma)
        return matrix, gamma

    def matrix_gamma(self, slot):
        """Execute the original consecutive Matrix/Gamma caller instructions."""
        matrix, gamma = self._fresh_buffers(slot)
        self._run(0x5595A4, stop=0x5595B4, extra={'R4': slot, 'R9': self.channel(slot)})
        if (bytes(self._uc.mem_read(STACK + 0x13C, len(matrix))) != matrix
                or bytes(self._uc.mem_read(STACK + 0x14, len(gamma))) != gamma):
            raise RuntimeError('Display feature modified the native caller buffers')

    def matrix_only(self, slot):
        self._fresh_buffers(slot)
        self._run(0x5595A4, stop=0x5595AC, extra={'R4': slot, 'R9': self.channel(slot)})

    def gamma_only(self, slot):
        self._fresh_buffers(slot)
        self._run(0x5595AC, stop=0x5595B4, extra={'R4': slot, 'R9': self.channel(slot)})

    def gains(self, slot, *, caller='main'):
        """Execute original getter + patched upload + native state bookkeeping.

        Main executes its complete original function.  The three alternative
        entries start after unrelated native transitions have produced inputs;
        their actual getter, upload and following bookkeeping run unchanged.
        """
        base = NATIVE_STATE + slot * 0xE8
        if caller == 'main':
            self._uc.mem_write(base + 0xC4, struct.pack('<I', 5))
            self._uc.mem_write(base + 0xCA, b'\x00')
            self._run(0x559618, slot)
        elif caller == 'a':
            frame = STACK + 0x30
            self._run(0xBE174E, stop=0xBE179C,
                      extra={'R4': slot, 'R5': base, 'R7': frame, 'R8': self.channel(slot),
                             'R9': 0, 'R10': 1, 'R2': frame - 0x1B, 'R3': slot})
        elif caller == 'b':
            self._run(0xBE17FA, stop=0xBE1836,
                      extra={'R4': slot, 'R7': STACK + 0x30, 'R8': self.channel(slot)})
        elif caller == 'c':
            self._run(0xBE1E54, stop=0xBE1E8E,
                      extra={'R4': slot, 'R5': self.channel(slot), 'R7': STACK + 0x44})
        else:
            raise ValueError('Unknown ordinary gain caller')

    def restore(self):
        if self.original_control:
            raise ValueError('An original control image has no new consumer')
        self._run(self.candidate['report']['consumer']['entries']['dc_restore'])

    def native_state_bytes(self):
        return bytes(self._uc.mem_read(NATIVE_STATE, 5 * 0xE8)) + bytes(self._uc.mem_read(0x1B1DF89, 7))

    def state(self):
        raw = bytes(self._uc.mem_read(CP_BASE + STATE_FILE, STATE_BYTES))
        magic, active, generation = struct.unpack_from('<3I', raw)
        return dict(magic=magic, baseline_prepared=active == 1, generation=generation, sha256=sha256(raw))

    def config_bytes(self):
        return self.image[CONFIG_FILE:CONFIG_FILE + CONFIG_BYTES]

    def register_bytes(self):
        return bytes(self._uc.mem_read(REGISTERS, 0x1000))

    read_parameters = NativeUploadReplay.read_parameters

    def assert_parameters(self, expected):
        if self.read_parameters() != _effective(expected):
            raise RuntimeError('Complete native display register readback differs')

    def report(self):
        return dict(schema='a7cr-display-caller-replay/1',
                    source_firmware=self.candidate['report']['source_firmware'],
                    source_cp_sha256=self.candidate['report']['source_cp_sha256'],
                    candidate_cp_sha256=self.candidate['report']['candidate_cp_sha256'],
                    resource_sha256=self.candidate['report']['consumer']['resource_sha256'],
                    ordinary_native_instructions=self._instructions,
                    simulated_register_writes=sum(REGISTERS <= a < REGISTERS + 0x1000 for a, _, _ in self._writes),
                    actual_caller_sites_executed=[f'{a:08x}' for a in (0x5595A8, 0x5595B0, 0x5596F4,
                        0xBE176C, 0xBE181A, 0xBE1E72) if a in self._executed],
                    original_getter_executed=0xBCEA70 in self._executed,
                    native_active_reader_executed=0xBC9EB2 in self._executed,
                    synthetic_native_baselines=True, actual_bk4_observed=False,
                    registers_simulated=True, hardware_latch_confirmed=False,
                    physical_output_isolation_verified=False, camera_io=False,
                    firmware_installed=False, hardware_acceptance='pending')

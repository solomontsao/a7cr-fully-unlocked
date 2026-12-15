"""Execute original A7CR display upload functions against RAM-backed registers.

This is more than a mathematical model: the native CP instruction bytes and
its native callback table perform every upload.  The registers are simulated;
no firmware is patched, no device is opened and no LCD route is presumed.
"""
from __future__ import annotations

import struct

from .evidence import CP_BASE, require_cp, sha256
from .native import NativeParameters

RGB_CONSUMER = 0xBE7412
MATRIX_CONSUMER = 0xBE6CB0
GAMMA_CONSUMER = 0xBE7564
_REGISTERS = 0xF42A7000
_REGISTERS_BYTES = 0x1000
_PAYLOAD = 0x2FFD000
_MATRIX_PAYLOAD = _PAYLOAD + 0x10
_GAMMA_PAYLOAD = _PAYLOAD + 0x40
_STACK = 0x2FFE000
_RETURN = 0x2FFF000


def _effective(parameters):
    return dict(rgb_gain=list(parameters.rgb_gain),
                matrix_coefficients=[word & 1023 for word in parameters.matrix2_words[:9]],
                matrix_offsets=[word & 255 for word in parameters.matrix2_words[9:]],
                gamma=[list(channel) for channel in parameters.gamma])


class NativeUploadReplay:
    """One isolated native upload session; channel denotes hardware-table index.

    Channel 1 is intentionally not called LCD.  The live per-slot configuration
    that selects this table entry has not yet been proved for every A7CR mode.
    """
    def __init__(self, cp):
        self.firmware = require_cp(cp)
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
        self._cp = cp
        self._uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self._uc.mem_map(0x100000, 0x2F00000)
        self._uc.mem_write(CP_BASE, cp)
        self._uc.mem_map(_REGISTERS, _REGISTERS_BYTES)
        self._uc.mem_write(_REGISTERS, b'\xa5' * _REGISTERS_BYTES)
        self._writes = []
        self._instructions = 0
        self._returned = False
        self._callbacks = {}
        self._callback_addresses = set()
        for channel in (0, 1):
            table = 0x11D53F0 + channel * 0x4B0 - CP_BASE
            for offset, count in ((0x3FC, 3), (0x45C, 12), (0x4A4, 3)):
                self._callback_addresses.update(value & ~1 for value in struct.unpack_from('<' + 'I' * count, cp, table + offset))

        def code(uc, address, size, unused):
            self._instructions += 1
            if address == _RETURN:
                self._returned = True
                uc.emu_stop()
            if address in self._callback_addresses:
                self._callbacks[address] = self._callbacks.get(address, 0) + 1

        def write(uc, access, address, size, value, unused):
            if _REGISTERS <= address and address + size <= _REGISTERS + _REGISTERS_BYTES:
                self._writes.append((address, size, value))
            elif not (_STACK - 0x1000 <= address and address + size <= _STACK):
                raise RuntimeError('Native consumer wrote outside its stack or simulated display registers')

        self._uc.hook_add(UC_HOOK_CODE, code)
        self._uc.hook_add(UC_HOOK_MEM_WRITE, write)

    def register_bytes(self):
        return bytes(self._uc.mem_read(_REGISTERS, _REGISTERS_BYTES))

    def _call(self, address, *args):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_PC
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            self._uc.reg_write(register, value)
        self._uc.reg_write(UC_ARM_REG_SP, _STACK)
        self._uc.reg_write(UC_ARM_REG_LR, _RETURN | 1)
        self._returned = False
        self._uc.emu_start(address | 1, _RETURN + 2, count=100000)
        if not self._returned:
            raise RuntimeError(f'Original display consumer did not return (PC={self._uc.reg_read(UC_ARM_REG_PC):x})')

    def read_parameters(self):
        def word(address):
            return struct.unpack('<I', self._uc.mem_read(address, 4))[0]
        gain = word(_REGISTERS + 0x328)
        coefficients = []
        for index in range(8):
            coefficients.append((word(_REGISTERS + 0x340 + (index // 2) * 4) >> (16 if index % 2 == 0 else 0)) & 1023)
        coefficients.append(word(_REGISTERS + 0x350) & 1023)
        offsets = [(word(_REGISTERS + 0x350) >> 16) & 255,
                   (word(_REGISTERS + 0x354) >> 16) & 255, word(_REGISTERS + 0x354) & 255]
        gamma = [[(word(_REGISTERS + start + (index // 2) * 4) >> (16 if index % 2 else 0)) & 2047
                  for index in range(49)] for start in (0x400, 0x480, 0xC00)]
        return dict(rgb_gain=[gain & 255, (gain >> 8) & 255, (gain >> 16) & 255],
                    matrix_coefficients=coefficients, matrix_offsets=offsets, gamma=gamma)

    def apply(self, parameters, *, channel=1):
        if not isinstance(parameters, NativeParameters):
            raise TypeError('A validated native parameter set is required')
        if type(channel) is not int or channel not in (0, 1):
            raise ValueError('Only independently inspected native table channels 0 and 1 are available')
        before = self.register_bytes()
        count_before, instructions_before = len(self._writes), self._instructions
        callbacks_before = sum(self._callbacks.values())
        # The compact research snapshot is a serialization, not the native ABI.
        # Original callers use aligned stack buffers; preserve that alignment
        # rather than relying on the emulator accepting unaligned halfwords.
        self._uc.mem_write(_MATRIX_PAYLOAD, struct.pack('<12H', *parameters.matrix2_words))
        self._uc.mem_write(_GAMMA_PAYLOAD, struct.pack('<147H', *(value for row in parameters.gamma for value in row)))
        self._call(RGB_CONSUMER, *parameters.rgb_gain, channel)
        self._call(MATRIX_CONSUMER, _MATRIX_PAYLOAD, channel)
        self._call(GAMMA_CONSUMER, _GAMMA_PAYLOAD, channel)
        after = self.register_bytes()
        if bytes(self._uc.mem_read(CP_BASE, len(self._cp))) != self._cp:
            raise RuntimeError('The original CP image changed during read-only replay')
        writes = len(self._writes) - count_before
        callbacks = sum(self._callbacks.values()) - callbacks_before
        observed = self.read_parameters()
        consumed = observed == _effective(parameters) if channel == 1 else before == after
        if callbacks != 162 or writes != (162 if channel == 1 else 0) or not consumed:
            raise RuntimeError('Native callback count or complete parameter readback differs')
        return dict(schema='a7cr-display-native-upload-replay/1', firmware=self.firmware,
                    cp_sha256=sha256(self._cp), parameter_sha256=parameters.sha256,
                    native_instructions=self._instructions - instructions_before,
                    native_callback_calls=callbacks, simulated_register_writes=writes,
                    hardware_table_channel=channel, lcd_identity_established=False,
                    complete_native_parameter_readback=consumed,
                    register_before_sha256=sha256(before), register_after_sha256=sha256(after),
                    observed_parameters=observed if channel == 1 else None,
                    native_input_buffers_aligned=True,
                    code_unmodified=True, registers_simulated=True, camera_io=False,
                    hardware_latch_confirmed=False, deployment_ready=False)


def replay_restore(cp, baseline, adjusted):
    replay = NativeUploadReplay(cp)
    initial = replay.apply(baseline)
    reference = replay.register_bytes()
    changed = replay.apply(adjusted)
    restored = replay.apply(baseline)
    if replay.register_bytes() != reference:
        raise RuntimeError('Whole native display register restore differs')
    noop_before = replay.register_bytes()
    noop = replay.apply(adjusted, channel=0)
    if replay.register_bytes() != noop_before:
        raise RuntimeError('Native no-op channel changed the register image')
    return dict(schema='a7cr-display-native-restore-replay/1', baseline=initial,
                adjusted=changed, restored=restored, noop_channel=noop,
                complete_simulated_register_restore=True, camera_io=False,
                hardware_acceptance='pending', lcd_evf_isolation_confirmed=False,
                deployed_to_firmware=False)

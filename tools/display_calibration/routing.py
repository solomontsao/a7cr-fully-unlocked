"""Read-only evidence for A7CR logical display routing.

The examined native instructions distinguish Panel slot 0 from EVF slots 2/4.
The hardware channel is still loaded from the body's BK4 configuration.  This
module neither supplies those real values nor changes firmware or a device.
RTOS queue services and the EVF selector query are explicit simulation seams.
"""
from __future__ import annotations

import struct

from .evidence import CP_BASE, require_cp, sha256

PANEL_SUBSYSTEM = 0x90590819
EVF_SUBSYSTEM = 0x9059081A
QUEUE_ID = 0x906605D9
LOGICAL_PANEL_SLOT = 0
LOGICAL_EVF_SLOTS = (2, 4)
CHANNELS = 0x1A7D5B8
ALIASES = 0x1A7D5CC
RECORDS = 0x226A200
RECORD_STRIDE = 0x84BA
CONFIGURED_CHANNEL_OFFSET = 0x82AE
PENDING = 0x2264E10
PENDING_STRIDE = 0x488

ROUTING_REGIONS = {
    'panel_subsystem_constructor': (0x6DB604, 0x6DB644),
    'evf_subsystem_constructor': (0x6D9804, 0x6D9844),
    'shared_subsystem_constructor': (0x6C54D0, 0x6C551E),
    'subsystem_to_external_enum': (0x1F8E5C, 0x1F8EAA),
    'panel_external_to_command': (0x1FA684, 0x1FA6CE),
    'evf_external_to_command': (0x1FA5F0, 0x1FA642),
    'panel_enqueue': (0xBC1720, 0xBC1774),
    'evf_enqueue': (0xBC1A76, 0xBC1ADC),
    'queue_packet_builder': (0xBC6E5E, 0xBC6EA8),
    'queue_receiver': (0x54F330, 0x54F80E),
    'panel_pending_loop': (0xBC2EFC, 0xBC3086),
    'evf_pending_loop': (0xBC20C8, 0xBC21DC),
    'panel_enum_to_slot': (0xBE19D4, 0xBE1A02),
    'panel_dynamic_channel_read': (0x559728, 0x559768),
    'evf_enum_to_slot': (0xBE2490, 0xBE24D4),
    'evf_dynamic_channel_read': (0xBE22FE, 0xBE2320),
    'channel_alias_initializer': (0xBE0CB2, 0xBE0D1C),
    'configured_channel_getter': (0xBD608A, 0xBD60A2),
    'backup_init_cpapp': (0x55DEBC, 0x55DF64),
    'bk4_root_initializer': (0x55E1B4, 0x55E226),
    'bk4_group_item_lookup': (0xBE9720, 0xBE97B6),
}


def routing_evidence(cp):
    version = require_cp(cp)
    for address, name in ((0xCD4160, b'N3VDF17SubsystemDevPanelE\0'),
                          (0xCD3D60, b'N3VDF15SubsystemDevEvfE\0')):
        if cp[address - CP_BASE:address - CP_BASE + len(name)] != name:
            raise ValueError('The examined subsystem type identity differs')
    return dict(schema='a7cr-display-logical-routing/1', firmware=version,
                cp_sha256=sha256(cp),
                existing_regions={name: dict(va_start=hex(start), bytes=end - start,
                                            sha256=sha256(cp[start - CP_BASE:end - CP_BASE]))
                                  for name, (start, end) in ROUTING_REGIONS.items()},
                panel=dict(subsystem_id=hex(PANEL_SUBSYSTEM), external_enum=1,
                           command=17, internal_enum=2, logical_slot=0),
                evf=dict(subsystem_id=hex(EVF_SUBSYSTEM), external_enums=[2, 32],
                         command=3, internal_enums=[4, 6], logical_slots=[2, 4]),
                slot_1_lcd_identity_established=False,
                logical_panel_routing_established=True,
                channel_source='native per-slot BK4 configuration, not a fixed LCD channel',
                alias_source='native initializer marks equal non-disabled channel values',
                bk4_values_observed=False, physical_output_isolation_verified=False,
                complete_scheduler_replayed=False, camera_io=False,
                firmware_modified=False, hardware_acceptance='pending')


def _channel_map(values):
    if type(values) not in (tuple, list) or len(values) != 5 or any(type(v) is not int or v not in range(4) for v in values):
        raise ValueError('A synthetic five-slot channel map requires integers 0..3')
    return tuple(values)


class RoutingReplay:
    """Bounded original-instruction replay with synthetic configuration values.

    Values 0..3 exercise the initializer, including its disabled sentinel 3.
    This does not execute display upload tables for channel 2 or 3.  Only the
    normal routing and parameter-handler prefix is executed, ending immediately
    after it loads the hardware channel.  It is not an RTOS scheduler replay.
    """
    _PAYLOAD = 0x2FF9000
    _MESSAGE = 0x2FFA000
    _RESULT = 0x2FFB000
    _STACK = 0x2FFE000
    _RETURN = 0x2FFF000

    def __init__(self, cp):
        self.version = require_cp(cp)
        self.cp = cp
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_PC, UC_ARM_REG_LR
        self._uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self._uc.mem_map(0x100000, 0x2F00000)
        self._uc.mem_write(CP_BASE, cp)
        self._stop = None
        self._stopped = False
        self._external_evf = False
        self._sent = None
        self._instructions = 0
        self.configured_channels = None

        def hook(uc, address, size, unused):
            self._instructions += 1
            if address in (self._RETURN, self._stop):
                self._stopped = True
                uc.emu_stop()
                return
            if address == 0x6CF950:  # Normal runtime selector: internal/external EVF.
                uc.reg_write(UC_ARM_REG_R0, int(self._external_evf))
            elif address == 0x56541C:  # RTOS allocation: real code builds the message.
                count = uc.reg_read(UC_ARM_REG_R2)
                if not 4 <= count <= 64:
                    raise ValueError('Unexpected native routing packet size')
                uc.mem_write(uc.reg_read(UC_ARM_REG_R1), struct.pack('<I', self._MESSAGE))
                uc.mem_write(self._MESSAGE, bytes(64))
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif address == 0x564D50:  # RTOS enqueue, retained in this isolated RAM model.
                if uc.reg_read(UC_ARM_REG_R0) != QUEUE_ID or uc.reg_read(UC_ARM_REG_R1) != self._MESSAGE:
                    raise ValueError('Native display queue identity differs')
                self._sent = bytes(uc.mem_read(self._MESSAGE, 64))
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif address == 0x5655C0:  # RTOS dequeue.
                if self._sent is None or uc.reg_read(UC_ARM_REG_R0) != QUEUE_ID:
                    raise ValueError('No captured native display message is available')
                uc.mem_write(uc.reg_read(UC_ARM_REG_R1), struct.pack('<I', self._MESSAGE))
                uc.reg_write(UC_ARM_REG_R0, 0)
            elif address == 0x565518:  # RTOS free.
                uc.reg_write(UC_ARM_REG_R0, 0)
            else:
                return
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        self._uc.hook_add(UC_HOOK_CODE, hook)

    def _call(self, function, *arguments, stop=None):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), arguments):
            self._uc.reg_write(register, value)
        self._uc.reg_write(UC_ARM_REG_SP, self._STACK)
        self._uc.reg_write(UC_ARM_REG_LR, self._RETURN | 1)
        self._stop, self._stopped = stop, False
        self._uc.emu_start(function | 1, self._RETURN + 2, count=100000)
        if not self._stopped:
            raise RuntimeError(f'Native routing replay did not reach its boundary: {self._uc.reg_read(UC_ARM_REG_PC):x}')

    def code_unchanged(self):
        return bytes(self._uc.mem_read(CP_BASE, len(self.cp))) == self.cp

    def initialize_channels(self, configured):
        """Execute native channel/alias initialization from five synthetic bytes."""
        values = _channel_map(configured)
        for slot, value in enumerate(values):
            self._uc.mem_write(RECORDS + slot * RECORD_STRIDE + CONFIGURED_CHANNEL_OFFSET, bytes([value]))
        before = self._instructions
        self._call(0xBE0CB2)
        channels = list(struct.unpack('<5I', self._uc.mem_read(CHANNELS, 20)))
        aliases = list(struct.unpack('<5I', self._uc.mem_read(ALIASES, 20)))
        self.configured_channels = values
        return dict(configured_values=list(values), channels=channels, aliases=aliases,
                    native_instructions=self._instructions - before, configuration_source='synthetic',
                    actual_bk4_observed=False, camera_io=False)

    def route(self, surface, *, external_evf=False):
        """Trace a named subsystem through native payload/queue/handler routing."""
        if type(surface) is not str or surface not in ('panel', 'evf') or type(external_evf) is not bool or (surface == 'panel' and external_evf):
            raise ValueError('Expected panel or EVF; the external selector applies only to EVF')
        if self.configured_channels is None:
            raise ValueError('Initialize an explicitly synthetic channel map first')
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R8
        before = self._instructions
        self._external_evf = external_evf
        self._uc.mem_write(self._RESULT, bytes(16))
        self._call(0x1F8E5C, PANEL_SUBSYSTEM if surface == 'panel' else EVF_SUBSYSTEM, self._RESULT, 0)
        external = struct.unpack('<I', self._uc.mem_read(self._RESULT, 4))[0]
        if surface == 'panel':
            self._call(0x1FA684, external, 1, stop=0x6E12F4)
            command, words = 17, 2
        else:
            self._call(0x1FA5F0, external, 1, 1, stop=0x6E135C)
            command, words = 3, 3
        pointer = self._uc.reg_read(UC_ARM_REG_R0)
        payload = bytes(self._uc.mem_read(pointer, words * 4))
        parsed = list(struct.unpack('<' + 'I' * words, payload))
        internal = parsed[-1]
        self._uc.mem_write(self._PAYLOAD, payload)
        self._sent = None
        # Real packet-building and memcpy instructions; only RTOS services are stubbed.
        self._call(0xBC6E5E, QUEUE_ID, command, self._PAYLOAD, len(payload))
        if self._sent is None or self._sent[:4 + len(payload)] != struct.pack('<I', command) + payload:
            raise RuntimeError('The original packet builder changed the payload')
        pending_size = 8 * PENDING_STRIDE
        self._uc.mem_write(PENDING, bytes(pending_size))
        self._call(0x54F330, QUEUE_ID, PENDING)
        flag_offset, data_offset = (0x278, 0x27C) if surface == 'panel' else (0x36C, 0x370)
        record = PENDING + internal * PENDING_STRIDE
        expected_pending = bytearray(pending_size)
        expected_pending[internal * PENDING_STRIDE + flag_offset] = 1
        expected_pending[internal * PENDING_STRIDE + data_offset:internal * PENDING_STRIDE + data_offset + len(payload)] = payload
        actual_pending = bytes(self._uc.mem_read(PENDING, pending_size))
        if actual_pending != expected_pending:
            raise RuntimeError('The original queue receiver selected a different pending record')
        # Native handler prefix consumes the actual receiver output, ending
        # before hardware upload or reads of absent body calibration tables.
        if surface == 'panel':
            self._call(0xBE19D4, record + data_offset, stop=0x559768)
            slot, channel = self._uc.reg_read(UC_ARM_REG_R5), self._uc.reg_read(UC_ARM_REG_R8)
        else:
            self._call(0xBE2490, record + data_offset, stop=0xBE2320)
            slot, channel = self._uc.reg_read(UC_ARM_REG_R2), self._uc.reg_read(UC_ARM_REG_R4)
        return dict(schema='a7cr-display-routing-replay/1', firmware=self.version,
                    cp_sha256=sha256(self.cp), surface=surface, external_evf=external_evf,
                    external_enum=external, command=command, payload_words=parsed,
                    internal_enum=internal, logical_slot=slot, configured_channel=channel,
                    configured_map=list(self.configured_channels), configuration_source='synthetic',
                    native_packet_preserved=True, native_pending_record_preserved=True,
                    pending_bank_sha256=sha256(actual_pending),
                    native_instructions=self._instructions - before,
                    rt_os_services_simulated=True, complete_scheduler_replayed=False,
                    hardware_upload_executed=False, actual_bk4_observed=False,
                    physical_output_isolation_verified=False, camera_io=False)

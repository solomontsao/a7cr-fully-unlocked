"""A strict offline model of the colour shared-buffer service boundary.

The allocation prefix, request allocation, 510A90/512384 reply validation,
23D208 physical-range conversion, and 5FED6C page query run original code.
Only BEBE76's command-55/resource-39D transport has an authored reply. It is
not a captured device service response. No algorithm or worker is stubbed.
"""
from __future__ import annotations

import hashlib
import struct
from collections import Counter

BUFFER_PHYSICAL = 0x500100000
BUFFER_VIRTUAL = 0x80100000
# Resource 39D's device allocation size has not been captured. The native
# reply validator requires a nonzero segment length; the model supplies one
# contiguous allocation it actually owns. Three native expansion slots need
# 3*0x654=0x12FC bytes, so this declared model owns two pages. This does not
# establish the device service's actual allocation size. The caller's 0x2A4 argument is passed to 565F3C's
# identifier construction and is NOT asserted to be a requested byte count.
BUFFER_BYTES = 0x2000
EXPANDED_SLOT_BYTES = 0x654
EXPANDED_SLOT_COUNT = 3
REPLY_BYTES = 0xD8
L1_FIXTURE = 0x303D0000
WORK = 0x1FFDC60


class ColourBufferService:
    def __init__(self, machine, *, fault=None):
        from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
        if machine.kernel is None or not machine.kernel.initialized:
            raise ValueError('Original allocator/kernel fixture must already be initialized')
        if fault not in (None, 'transport_reject', 'short_reply', 'wrong_command',
                         'remote_reject', 'zero_segments', 'zero_length', 'invalid_physical',
                         'unmapped_page', 'unmapped_buffer'):
            raise ValueError('Unknown shared-buffer service fault')
        self.machine, self.fault = machine, fault
        self.requests, self.stores = [], []
        self.expanded_writes = []
        self.enabled = False
        self.registered = fault != 'unmapped_buffer'
        u = machine.u
        if self.registered:
            u.mem_map(BUFFER_VIRTUAL, BUFFER_BYTES)
            u.mem_write(BUFFER_VIRTUAL, bytes(BUFFER_BYTES))
        # A declared emulator OS page-table fixture, not physical MMU proof.
        # The native 611FF4/61B2E0 decoder reads this section entry itself.
        machine.write32(0x1A92AF4, L1_FIXTURE)
        machine.write32(L1_FIXTURE+(BUFFER_VIRTUAL >> 20)*4,
                        0 if fault == 'unmapped_page' else 0x80100C02)
        u.hook_add(UC_HOOK_CODE, self._code, begin=0xBEBE76, end=0xBEBE76)
        u.hook_add(UC_HOOK_MEM_WRITE, self._write, begin=WORK+0x6B0, end=WORK+0x6B3)
        if self.registered:
            u.hook_add(UC_HOOK_MEM_WRITE, self._expanded_write,
                       begin=BUFFER_VIRTUAL, end=BUFFER_VIRTUAL+BUFFER_BYTES-1)

    def _expanded_write(self, u, access, address, size, value, unused):
        # Emulator memory-write hooks observe original STR/VSTR/memcpy stores;
        # host initialization of this private buffer is not an executed store.
        self.expanded_writes.append(dict(pc=hex(u.reg_read(self.machine.a.UC_ARM_REG_PC)),
            offset=address-BUFFER_VIRTUAL, bytes=size))

    def expanded_write_report(self):
        rows = self.expanded_writes
        return dict(write_count=len(rows),
            total_store_bytes=sum(row['bytes'] for row in rows),
            first_offset=min((row['offset'] for row in rows), default=None),
            end_offset=max((row['offset']+row['bytes'] for row in rows), default=None),
            original_store_pcs=dict(Counter(row['pc'] for row in rows)),
            allocation_bytes=BUFFER_BYTES, native_slot_bytes=EXPANDED_SLOT_BYTES,
            native_slot_count=EXPANDED_SLOT_COUNT,
            host_authored_expanded_payload=False)

    def _write(self, u, access, address, size, value, unused):
        if self.enabled:
            self.stores.append(dict(pc=hex(u.reg_read(self.machine.a.UC_ARM_REG_PC)),
                                    address=hex(address), bytes=size, value=hex(value)))

    def _code(self, u, address, size, unused):
        if not self.enabled:
            return
        m, a = self.machine, self.machine.a
        transport = u.reg_read(a.UC_ARM_REG_R0)
        pointer = u.reg_read(a.UC_ARM_REG_R1)
        request = bytes(u.mem_read(pointer, REPLY_BYTES))
        if (transport != 0x61003C or struct.unpack_from('<H', request)[0] != 0x20
                or struct.unpack_from('<I', request, 4)[0] != 0x39D
                or struct.unpack_from('<I', request, 12)[0] != 0
                or struct.unpack_from('<HH', request, 20) != (0x55, 1)):
            raise AssertionError('Unexpected native shared-buffer request')
        reply = bytearray(REPLY_BYTES)
        struct.pack_into('<HHHHHHI', reply, 0, 0x8020, 0, 0x39D, 0x55, 1, 0, 0x1001)
        physical = BUFFER_PHYSICAL
        if self.fault == 'wrong_command':
            struct.pack_into('<H', reply, 6, 0x56)
        elif self.fault == 'remote_reject':
            struct.pack_into('<H', reply, 2, 6)
        elif self.fault == 'zero_segments':
            struct.pack_into('<H', reply, 8, 0)
        elif self.fault == 'invalid_physical':
            physical = 0x900000000
        struct.pack_into('<QI', reply, 0x18, physical, BUFFER_BYTES)
        if self.fault == 'zero_length':
            struct.pack_into('<I', reply, 0x20, 0)
        result = 0
        accepted = True
        if self.fault == 'transport_reject':
            result, accepted = 1, False
        elif self.fault == 'short_reply':
            # The transport refuses a short service frame; it never zero-pads
            # a partial frame into an apparently complete native response.
            reply = reply[:-1]
            result, accepted = 1, False
        elif not self.registered:
            result, accepted = 1, False
        if accepted:
            assert len(reply) == REPLY_BYTES
            u.mem_write(pointer, bytes(reply))
        self.requests.append(dict(transport=hex(transport), command=0x55, resource=0x39D,
            request_sha256=hashlib.sha256(request).hexdigest(), reply_bytes=len(reply),
            reply_sha256=hashlib.sha256(reply).hexdigest(), result=result,
            delivered=accepted, fault=self.fault,
            physical=hex(physical), virtual=hex(BUFFER_VIRTUAL), buffer_bytes=BUFFER_BYTES))
        u.reg_write(a.UC_ARM_REG_R0, result)
        u.reg_write(a.UC_ARM_REG_PC, u.reg_read(a.UC_ARM_REG_LR))

    def initialize_native(self):
        m = self.machine
        if not hasattr(m, 'native_output_descriptor'):
            raise ValueError('First obtain the output descriptor from an actual colour worker')
        self.enabled = True
        try:
            result = m.kernel.call(0x23D208, 0, m.native_output_descriptor)
        finally:
            self.enabled = False
        assert len(self.requests) == 1
        assert all(row['pc'] == '0x23d29a' for row in self.stores)
        return result

    def report(self):
        return dict(schema='a7cr-native-colour-buffer-service-model/1',
            modeled_boundary='BEBE76 command55/resource39D transport',
            device_response_captured=False, original_reply_validator=True,
            original_allocator=True, original_physical_range_mapper=True,
            original_page_attribute_query=True, page_table_kind='authored emulator OS fixture',
            requests=self.requests, native_pointer_stores=self.stores,
            manual_work_pointer_write=False, buffer_bytes=BUFFER_BYTES,
            expanded_stores=self.expanded_write_report(),
            device_buffer_size_known=False, model_buffer_alignment=0x1000,
            original_alignment_validation_claimed=False,
            worker_or_algorithm_success_stub=False, camera_io=False)

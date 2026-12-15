"""Complete queued Gamma worker in a declared, offline algorithm fixture.

No worker, producer calculation, allocator, or completion is replaced with a
successful return. The asynchronous OS transport retains two native messages
without running their consumers. Returning from 351780 therefore establishes
worker completion, not completion of the later hardware publication path.
The fixture contains no camera backup or private parameter dump.
"""
from __future__ import annotations

from collections import Counter
import argparse
import hashlib
import json
from pathlib import Path
import struct

from .cp_lifecycle_probe import LifecycleMachine
from .cp_workers_probe import ColourWorkerMachine, SNAPSHOT

GAMMA_BANK = 0x203F2D8
GAMMA_BYTES = 0x920
GAMMA_SELECTOR = 0x1AD32CD
PARAMETER_KEYS = (0xF900E9, 0xF90118)
ASYNC_IDENTITY = 0x80920871
ASYNC_BYTES = 0xD0


def authored_parameter_database():
    """Minimal BK4 table: only two explicitly unset Gamma debug parameters.

    Both values are authored FFFFFFFF, not copied from a camera database. The
    original 55E1B4 and BE9720/BE97B6/BE97EA decoder operate on this fixture.
    Every other parameter record is absent and unexpected reads are rejected
    by this probe instead of silently becoming a synthetic camera default.
    """
    banks, records = 0xFA, 0x119
    table = 0x100 + banks*6
    data = table + records*6
    raw = bytearray(data+8)
    raw[12:15] = b'BK4'
    struct.pack_into('<I', raw, 16, banks)
    struct.pack_into('<HI', raw, 0x100+0xF9*6, records, 0)
    for index in range(records):
        struct.pack_into('<HI', raw, table+index*6, 0, 0xFFFFFFFF)
    for offset, key in enumerate(PARAMETER_KEYS):
        struct.pack_into('<HI', raw, table+(key & 65535)*6, 0,
                         (4 << 24) | (data+offset*4))
        struct.pack_into('<I', raw, data+offset*4, 0xFFFFFFFF)
    return bytes(raw)


class GammaWorkerMachine(ColourWorkerMachine):
    """Both native workers can execute in the same explicitly authored RAM.

    Geometry is a bounded 320x240 algorithm input, not a claim about any
    recording mode. Transport ownership is recorded independently of native
    callback completion. No camera or SD device is accessed.
    """

    def __init__(self, cp, image, *, slot=0, reject_async=False, mode=0, cp_image=None):
        self.gamma_counts = Counter()
        self.parameter_reads = Counter()
        self.parameter_mutex_results = []
        self.allocations = {}
        self.pending_allocations = []
        self.pending_frees = []
        self.free_results = []
        self.async_messages = []
        self.reject_async = reject_async
        self.async_callback = 0x30311000
        self.gamma_ready = False
        self.inner_ready = False
        super().__init__(cp, image, slot=slot, kernel=True, cp_image=cp_image)
        self.kernel.enable_task_context()
        self.kernel.initialize_events()
        self.gamma_fixture = dict(kind='authored_gamma_algorithm_fixture',
            camera_ram_capture=False, writes=[], original_initializers=[])

        def put(address, raw, purpose):
            self.u.mem_write(address, raw)
            self.gamma_fixture['writes'].append(dict(address=hex(address),
                bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(), purpose=purpose))

        put(SNAPSHOT+6, struct.pack('<H', mode),
            'authored native mode; original 32886C and 8C8D08 select the registry')
        for offset in (0x50, 0x58, 0x60, 0x68, 0x70):
            put(0x1AA3EFA+offset, struct.pack('<4H', 0, 0, 319, 239),
                'explicit nondegenerate authored IDT rectangle')
        put(0x1AA357A+0x10, b'\xff', 'disable all six native debug rectangle overrides')
        put(0x1AA3EFA+0xB6, struct.pack('<2H', 0, 0), 'additional IDT rectangle start')
        put(0x1AA3EFA+0xDA, struct.pack('<2H', 319, 239), 'additional IDT rectangle end')
        put(0x1A7D718, struct.pack('<I', 0x30310000), 'authored asynchronous OS transport table')
        put(0x30310000, struct.pack('<I', self.async_callback | 1),
            'explicit offline queue boundary, not a native algorithm')
        self.u.mem_map(0x31000000, 0x1000)
        database = authored_parameter_database()
        put(0x31000000, database, 'minimal authored BK4; no camera backup')
        assert self.kernel.call(0x55E1B4, 0x31000000) == 0
        for entry, args in ((0xA7AC28, ()), (0x98BE7E, (0x18ADBCC,)),
                            (0x98A672, ()), (0x34F404, ())):
            self.kernel.call(entry, *args)
            self.gamma_fixture['original_initializers'].append(hex(entry))
        put(SNAPSHOT+0x3B8, struct.pack('<I', 0x1000), 'nonzero authored ratio denominator')
        put(SNAPSHOT+0x3BC, struct.pack('<H', 0x1000), 'authored bounded Q12 ratio multiplier')
        self.kernel.call(0x8C745C, self.source, GAMMA_BANK+GAMMA_BYTES)
        self.gamma_ready = True

    def prepare_inner_route(self, *, mode=0x302, token=1, available=1):
        """Initialize a declared Gamma route using original registration code.

        The external producer's two input bytes are authored test data. They
        are NOT prepared/result flags, a captured producer response, or a
        firmware strategy for forcing regeneration. Original 89C3EA decides
        whether those inputs require work; all subsequent builders execute.
        """
        if self.inner_ready or self.state()['epoch']:
            raise ValueError('inner Gamma fixture must be initialized before admission')
        if mode not in (0x302, 0x307):
            raise ValueError('This fixture declares only the two native index-3 routes')
        self.u.mem_write(SNAPSHOT+6, struct.pack('<H', mode))
        self.gamma_fixture['writes'].append(dict(address=hex(SNAPSHOT+6), bytes=2,
            value=hex(mode), purpose='authored source mode; native registry selection remains intact'))
        for entry in (0x99B07A, 0x99B090):
            self.kernel.call(entry, self.source)
            self.gamma_fixture['original_initializers'].append(hex(entry))
        # Exact Gamma sub-initializer called by original AD4AE6. The r1
        # value is unused by AD7308 before it supplies its own native input.
        self.kernel.call(0xAD7308, 1, 0, 0x206E198+0x1D8, 0x206E198+0x2178)
        assert self.read32(0x2075634+12) == 0x42BE41
        self.gamma_fixture['original_initializers'].append('0xad7308')
        self.inner_ready = True
        self.set_inner_producer_input(token, available)

    def set_inner_producer_input(self, token, available):
        """Supply explicit external input; never write prepared+B or +940."""
        if not self.inner_ready or not 0 <= token <= 255 or available not in (0, 1):
            raise ValueError('Invalid authored Gamma producer input')
        address = 0x2015470+0xAC2
        self.u.mem_write(address, bytes((token, available)))
        self.gamma_fixture['writes'].append(dict(address=hex(address), bytes=2,
            value=[token, available], purpose='authored external producer change token and availability',
            device_response_captured=False, prepared_or_result_flag=False))

    def _code(self, u, address, size, unused):
        a = self.a
        if self.pending_allocations and address == self.pending_allocations[-1]['return']:
            request = self.pending_allocations.pop()
            result = u.reg_read(a.UC_ARM_REG_R0)
            pointer = self.read32(request['output']) if result == 0 else None
            if pointer is not None:
                self.allocations[pointer] = dict(identity=request['identity'],
                    length=request['length'], result=result, state='allocated')
        if self.pending_frees and address == self.pending_frees[-1]['return']:
            request = self.pending_frees.pop()
            result = u.reg_read(a.UC_ARM_REG_R0)
            self.free_results.append(dict(pointer=hex(request['pointer']), result=result))
            if result == 0 and request['pointer'] in self.allocations:
                self.allocations[request['pointer']]['state'] = 'freed'
        if address == 0x56541C:
            self.pending_allocations.append(dict(
                identity=u.reg_read(a.UC_ARM_REG_R0), output=u.reg_read(a.UC_ARM_REG_R1),
                length=u.reg_read(a.UC_ARM_REG_R2),
                return_=u.reg_read(a.UC_ARM_REG_LR) & ~1))
            self.pending_allocations[-1]['return'] = self.pending_allocations[-1].pop('return_')
        elif address == 0x565518:
            pointer = u.reg_read(a.UC_ARM_REG_R1)
            self.pending_frees.append({'pointer': pointer,
                                      'return': u.reg_read(a.UC_ARM_REG_LR) & ~1})
            if pointer in self.allocations:
                self.allocations[pointer]['state'] = 'native_free_entered'
        elif address == 0xBE9146:
            key = u.reg_read(a.UC_ARM_REG_R0)
            if key not in PARAMETER_KEYS:
                raise AssertionError('Unexpected parameter read %08x' % key)
            self.parameter_reads[hex(key)] += 1
        elif address in (0xBE9164, 0xBE918C):
            result = u.reg_read(a.UC_ARM_REG_R0)
            self.parameter_mutex_results.append(dict(address=hex(address), result=result))
            if result:
                raise AssertionError('Original parameter mutex failed at %08x: %08x' %
                                     (address, result))
        elif address == self.async_callback:
            identity, pointer = u.reg_read(a.UC_ARM_REG_R0), u.reg_read(a.UC_ARM_REG_R1)
            allocation = self.allocations.get(pointer)
            if identity != ASYNC_IDENTITY or allocation != dict(
                    identity=identity, length=ASYNC_BYTES, result=0, state='allocated'):
                raise AssertionError('Unmodeled or unowned asynchronous message')
            raw = bytes(u.mem_read(pointer, ASYNC_BYTES))
            accepted = not self.reject_async
            allocation['state'] = 'queued' if accepted else 'transport_rejected'
            self.async_messages.append(dict(identity=hex(identity), pointer=hex(pointer),
                bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                accepted_into_offline_queue=accepted, consumer_executed=False))
            # This is the declared OS transport boundary. The native caller
            # retains/frees the real allocation according to this result.
            u.reg_write(a.UC_ARM_REG_R0, int(not accepted))
            u.reg_write(a.UC_ARM_REG_PC, u.reg_read(a.UC_ARM_REG_LR))
            return
        if address in (0x351780, 0x351788, 0x8C6F9E, 0x8C6FCE,
                       0x42BE40, 0xAD4F00, 0x56541C, 0x565518):
            self.gamma_counts[hex(address)] += 1
        if address == 0x605E54:
            raise AssertionError('Native diagnostic at %08x' % u.reg_read(a.UC_ARM_REG_LR))
        if address in (0x351780, 0x351788):
            # Run the complete body, while retaining the base entry record.
            if address == 0x351780:
                LifecycleMachine._code(self, u, address, size, unused)
            if address == self.pause_at:
                self.pause_at = None
                self.paused = True
                self.paused_context = u.context_save()
                u.emu_stop()
            return
        super()._code(u, address, size, unused)

    def receive(self, record, *, pause_at=None):
        if record[0] == 2:
            return super().receive(record, pause_at=pause_at)
        if record[0] != 1 or not self.gamma_ready:
            raise ValueError('Original Gamma queue and initialized fixture required')
        a, u = self.a, self.u
        self.receiver = True
        self.delivered = self.paused = False
        self.incoming = [record]
        self.pause_at = pause_at
        self.minimum_stack = 0x300EE000
        u.reg_write(a.UC_ARM_REG_R0, 0x186DAE8)
        u.reg_write(a.UC_ARM_REG_SP, 0x300EE000)
        u.reg_write(a.UC_ARM_REG_LR, 0x300EF001)
        u.emu_start(0x510241, 0x300EF000, count=4000000)
        self.receiver = False
        if not self.paused:
            assert u.reg_read(a.UC_ARM_REG_PC) == 0x510266
        return self.paused

    def gamma_bank(self, index):
        return bytes(self.u.mem_read(GAMMA_BANK+index*GAMMA_BYTES, GAMMA_BYTES))

    def gamma_selector(self):
        return self.u.mem_read(GAMMA_SELECTOR, 1)[0]

    def run_gamma(self):
        before, message_count = self.gamma_counts.copy(), len(self.async_messages)
        old = self.gamma_selector()
        self.enqueue(0)
        assert not self.receive(self.records[-1])
        return dict(previous_selector=old, selector=self.gamma_selector(), output_bank=old ^ 1,
            counts=dict(self.gamma_counts-before),
            output_sha256=hashlib.sha256(self.gamma_bank(old ^ 1)).hexdigest(),
            messages=self.async_messages[message_count:],
            worker_stack_bytes=0x300EE000-self.minimum_stack)

    def gamma_report(self):
        return dict(schema='a7cr-native-gamma-worker-probe/1',
            fixture=self.gamma_fixture, native_kernel=self.kernel.report(),
            original_worker='351780', worker_or_algorithm_success_stub=False,
            parameter_database='authored minimal two-key BK4',
            parameter_reads=dict(self.parameter_reads), messages=self.async_messages,
            parameter_mutex_results=self.parameter_mutex_results,
            original_gamma_function_counts=dict(self.gamma_counts),
            inner_gamma_builder_calls=self.gamma_counts.get('0x42be40', 0),
            modeled_services=[
                dict(boundary='5ECD9C OS queue send',
                     calls=sum(event['kind'] == 'native_send' for event in self.events)),
                dict(boundary='5EDBB0 OS queue receive',
                     callbacks_completed=sum(event['kind'] == 'native_receiver_completed_one_callback'
                                             for event in self.events)),
                dict(boundary='6033CC trace sink', calls=self.modeled.get('trace_sink_6033CC', 0)),
                dict(boundary='564D50 registered asynchronous OS transport callback',
                     calls=len(self.async_messages), consumers_executed=False)],
            asynchronous_consumers_executed=False, hardware_publication_verified=False,
            full_boot_executed=False, camera_io=False)


def probe(cp):
    """Reproduce all six authored slot inputs without claiming joint apply."""
    from .cp_lifecycle import build_lifecycle
    from .cp_pack import CP_SHA256
    image = build_lifecycle()
    rows = []
    for slot in range(6):
        machine = GammaWorkerMachine(cp, image, slot=slot)
        gamma = machine.run_gamma()
        colour_initial, colour_generated = machine.warmup()
        assert gamma['counts']['0x351780'] == gamma['counts']['0x8c6fce'] == 1
        assert gamma['selector'] == 1 and not machine.read32(0x1A695D4)
        assert colour_generated['counts']['matrix_callsite'] == 16
        assert colour_generated['counts']['primary_cc1_callsite'] == 1
        assert all(row['result'] == 0 for row in machine.parameter_mutex_results)
        rows.append(dict(slot=slot+1, gamma=gamma, colour_initial=colour_initial,
            colour_generated=colour_generated, evidence=machine.gamma_report()))
    return dict(schema='a7cr-native-complete-worker-pair-probe/1', passed=True,
        cp_sha256=CP_SHA256, slots=rows, case_count=len(rows),
        lifecycle_code_sha256=hashlib.sha256(image.code).hexdigest(),
        original_queue_callback_and_worker_bodies_executed=True,
        gamma_outer_worker_return_proven=True, colour_outer_worker_return_proven=True,
        inner_gamma_builder_executed=False, complete_four_stage_generation_proven=False,
        production_scheduler_executed=False, native_recovery_rearm_proven=False,
        camera_ram_capture=False, camera_io=False, installable=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--json', type=Path, required=True)
    args = parser.parse_args()
    report = probe(args.cp.read_bytes())
    with args.json.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, indent=2)
        handle.write('\n')
    print(json.dumps({key: report[key] for key in ('passed', 'case_count', 'installable')}))


if __name__ == '__main__':
    main()

"""Original queued colour-worker execution using an authored RAM fixture.

This is an offline instruction probe, not a camera RAM dump or a boot image.
The original constructors, source-vector builder, queue record construction,
receiver, callback, complete 23CF10 body and completion callback execute.
Only RTOS queue transport and the 6033CC trace sink are modeled. In particular,
no worker, coefficient calculation, completion, or bank flip is a return stub.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

from .cp_lifecycle import build_lifecycle, STATE_VA
from .cp_lifecycle_probe import LifecycleMachine
from .cp_pack import CP_BASE, CP_SHA256, PROPOSED_VA, compile_pack
from .schema import neutral_recipe

SNAPSHOT = 0x1733C88
COLOUR_SELECTOR = 0x1ACC337
COLOUR_BANK = 0x2003518
COLOUR_BYTES = 0x19FC
WORKER = 0x23CF10
WORKER_RETURN = 0x74C4E2
POINTS = {
    0x51013C: 'queue_record', 0x510240: 'receiver', 0x870A90: 'pmf_dispatch',
    0x74C4B2: 'colour_callback', WORKER: 'colour_worker',
    WORKER_RETURN: 'colour_worker_return', 0x4DE3AC: 'native_completion',
    0x750584: 'matrix_callsite', 0x74E748: 'primary_cc1_callsite',
    0x7512AA: 'native_matrix', 0x7514FC: 'native_primary_cc1',
    0x751854: 'native_secondary_cc1', 0xC2F490: 'residual_producer',
}


class ColourWorkerMachine(LifecycleMachine):
    """A bounded, explicitly synthetic algorithm environment.

    Unspecified fixture RAM starts at zero. Nine source referents and an
    auxiliary table are private emulated allocations, not inferred firmware
    allocations. Their values select one native algorithm route only.
    """

    def __init__(self, cp, image, *, slot=0, frame=0x480, profile=1, override=3,
                 kernel=False, cp_image=None):
        super().__init__(cp, image, cp_image=cp_image)
        self.counts = Counter()
        self.modeled = Counter()
        self.parameters = []
        self.residual_inputs = []
        self.extra_points = {}
        self.instructions = 0
        self.minimum_stack = 0xFFFFFFFF
        self.pause_at = None
        self.paused_context = None
        self.u.mem_map(0x30100000, 0x300000)
        self.kernel = None
        if kernel:
            from .cp_kernel_probe import NativeKernelFixture
            self.kernel = NativeKernelFixture(self.u)
            self.kernel.initialize()
        self.u.mem_write(self.source, bytes(0xC8))
        self.u.mem_write(COLOUR_SELECTOR, b'\x00')
        self.fixture = dict(kind='authored_algorithm_fixture', camera_ram_capture=False,
                            slot=slot, frame=frame, profile=profile, override=override,
                            unspecified_ram='zero initialized, not asserted to be native defaults',
                            writes=[])

        def put(at, raw, purpose):
            self.u.mem_write(at, raw)
            self.fixture['writes'].append(dict(address=hex(at), bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(), purpose=purpose))

        for index in range(9):
            put(SNAPSHOT+0x4E38+index*4, struct.pack('<I', 0x30110000+index*0x10000),
                'private zero-filled referent for original B2E73E vector construction')
        put(0x1791750, struct.pack('<I', 0x30210000), 'private colour auxiliary table')
        put(SNAPSHOT+0xA, struct.pack('<H', frame), 'native frame-code input')
        put(SNAPSHOT+0xD68+0x18, struct.pack('<I', 1), 'native context domain input')
        put(SNAPSHOT+0x964, struct.pack('<I', 249+slot), 'custom marker source')
        put(SNAPSHOT+0xAFC, struct.pack('<I', override), 'native special-route input')
        put(SNAPSHOT+0xE18+0x3C, struct.pack('<I', profile),
            'original 24E1A2 copies this field to context+224; profile 1 selects parameter 0')
        put(0x1794E60+0x100, struct.pack('<16H', *range(0, 1024, 64)),
            'strictly increasing authored interpolation abscissas')
        recipe = neutral_recipe(contract=2)
        put(0x1794E60+0x1E0, bytes.fromhex(recipe['basis']['matrix_hex']),
            'pinned parameter-0 matrix basis asset')
        put(0x1792960+0x1250, bytes.fromhex(recipe['basis']['cc1_hex']),
            'pinned parameter-0 CC1 basis asset')
        # These object constructors execute original code, including vtables.
        self.call(0x86F0FC, 0x1861E94)
        self.call(0x86F25A, 0x164EB20)
        self.call(0xB2E73E, SNAPSHOT, self.source)
        self.fixture['original_initializers'] = ['86F0FC', '86F25A', 'B2E73E']

    def _code(self, u, at, size, unused):
        a = self.a
        self.instructions += 1
        if self.receiver:
            self.minimum_stack = min(self.minimum_stack, u.reg_read(a.UC_ARM_REG_SP))
        if at in POINTS:
            self.counts[POINTS[at]] += 1
        if at in self.extra_points:
            self.counts[self.extra_points[at]] += 1
        if at == 0x750584:
            self.parameters.append(u.reg_read(a.UC_ARM_REG_R3))
        if at == 0xC2F490:
            root = u.reg_read(a.UC_ARM_REG_R10)
            context = u.reg_read(a.UC_ARM_REG_R9)
            environment = self.read32(context+4)
            alternate = self.read32(u.reg_read(a.UC_ARM_REG_R8)+0xC)
            self.native_output_descriptor = u.reg_read(a.UC_ARM_REG_R8)
            self.residual_inputs.append(dict(root_first_two=list(u.mem_read(root, 2)),
                marker=u.mem_read(root+0x2E, 1)[0],
                native_priority=u.mem_read(environment+6, 1)[0],
                alternate_source=hex(alternate),
                alternate_enable=self.read32(alternate+0x6B0)))
        if at == 0x6033CC:
            self.modeled['trace_sink_6033CC'] += 1
            u.reg_write(a.UC_ARM_REG_R0, 0)
            u.reg_write(a.UC_ARM_REG_PC, u.reg_read(a.UC_ARM_REG_LR))
            return
        if at == 0xB443D8:
            raise AssertionError(f'Native diagnostic at caller {u.reg_read(a.UC_ARM_REG_LR):08x}')
        if at == self.pause_at:
            self.pause_at = None
            self.paused = True
            self.paused_context = u.context_save()
            u.emu_stop()
            return
        # Unlike LifecycleMachine's boundary probe, run the full colour body.
        if at == 0x23CF20:
            return
        if at in (0x351780, 0x351788):
            raise AssertionError('Colour probe must not fabricate a Gamma worker')
        super()._code(u, at, size, unused)

    def receive(self, record, *, pause_at=None):
        a, u = self.a, self.u
        handle, _ = record
        if handle != 2:
            raise ValueError('This probe executes only the original colour queue')
        self.receiver = True
        self.delivered = self.paused = False
        self.incoming = [record]
        self.pause_at = pause_at
        stack = getattr(self, 'colour_stack_top', 0x300EE000)
        self.minimum_stack = stack
        u.reg_write(a.UC_ARM_REG_R0, 0x179C69C)
        u.reg_write(a.UC_ARM_REG_SP, stack)
        u.reg_write(a.UC_ARM_REG_LR, 0x300EF001)
        u.emu_start(0x510241, 0x300EF000, count=2000000)
        self.receiver = False
        if not self.paused:
            assert u.reg_read(a.UC_ARM_REG_PC) == 0x510266
        return self.paused

    def resume(self):
        if self.paused_context is None:
            raise ValueError('No delayed original worker')
        a, u = self.a, self.u
        u.context_restore(self.paused_context)
        self.paused_context = None
        self.paused = False
        self.receiver = True
        u.emu_start(u.reg_read(a.UC_ARM_REG_PC) | 1, 0x300EF000, count=2000000)
        self.receiver = False
        assert u.reg_read(a.UC_ARM_REG_PC) == 0x510266

    def bank(self, index):
        return bytes(self.u.mem_read(COLOUR_BANK+index*COLOUR_BYTES, COLOUR_BYTES))

    def selector(self):
        return self.u.mem_read(COLOUR_SELECTOR, 1)[0]

    def run_colour(self):
        before = self.counts.copy()
        old = self.selector()
        output = old ^ 1
        self.enqueue(1)
        assert not self.receive(self.records[-1])
        return dict(counts=dict(self.counts-before), previous_selector=old,
            selector=self.selector(), output_bank=output,
            output_sha256=hashlib.sha256(self.bank(output)).hexdigest(),
            native_mode=self.bank(output)[0x640],
            native_parameter=self.bank(output)[0x665],
            worker_stack_bytes=getattr(self, 'colour_stack_top', 0x300EE000)-self.minimum_stack)

    def warmup(self):
        initialization = self.run_colour()
        generated = self.run_colour()
        assert initialization['native_mode'] == 1
        assert initialization['counts'].get('matrix_callsite', 0) == 0
        assert generated['native_mode'] == 2
        assert generated['counts'].get('matrix_callsite', 0) == 16
        assert generated['counts'].get('primary_cc1_callsite', 0) == 1
        return initialization, generated


def install_candidate(machine, images, absolute, *, slot=0, admit=True):
    """Install probe fragments only; this does not emit a firmware file."""
    from .cp_absolute import caller_patches
    from .cp_commit import commit_patches
    from .cp_residual import residual_patches
    machine.extra_points.update({images.commit.entries['nc_absolute_acquire']: 'absolute_acquire',
        images.commit.entries['nc_residual_acquire']: 'residual_acquire',
        images.commit.entries['nc_residual_completed']: 'residual_completed'})
    for image in (images.runtime, images.policy, absolute):
        machine.u.mem_write(image.base, image.code)
    for patches in (commit_patches(machine.cp, images.commit),
                    caller_patches(machine.cp, absolute),
                    residual_patches(machine.cp, images.residual)):
        for offset, raw in patches.items():
            machine.u.mem_write(CP_BASE+offset, raw)
            machine.u.ctl_remove_cache(CP_BASE+offset, CP_BASE+offset+len(raw))
    recipe = neutral_recipe(contract=2)
    for plane in range(3):
        for row in recipe['matrix'][plane]:
            row[0] += 10*(plane+1)
        recipe['cc1'][plane][0] += 10*(plane+1)
    pack, _ = compile_pack(machine.cp, [recipe]*6, [bytes([1])*1215]*6, contract=2)
    machine.u.mem_write(PROPOSED_VA, pack)
    machine.recipe = recipe
    if not admit:
        return None
    epoch = machine.admit()
    assert epoch
    mode = machine.call(images.commit.entries['nc_begin'], 0x173DD98, epoch,
                        slot, SNAPSHOT, count=12000000)
    assert mode == 4
    return epoch


def load_native_coefficients(machine, recipe):
    """Independent native-bank oracle; no custom consumer is installed here."""
    matrix = [value for plane in recipe['matrix'] for row in plane for value in row]
    cc1 = recipe['cc1'][0]+[(recipe['cc1'][plane][index]-recipe['cc1'][0][index]) & 65535
                          for plane in (1, 2) for index in range(8)]
    machine.u.mem_write(0x1794E60+0x1E0, struct.pack('<288h', *matrix))
    machine.u.mem_write(0x1792960+0x1250, struct.pack('<24H', *[x & 65535 for x in cc1]))


def probe(cp):
    from .cp_absolute import build_absolute
    from .cp_commit import STATE_VA as COMMIT_STATE
    from .cp_commit_probe import build_images
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP required')
    images = build_images()
    absolute = build_absolute(cp, images.commit.entries['nc_absolute_acquire'])
    rows = []
    for slot in range(6):
        m = ColourWorkerMachine(cp, images.lifecycle, slot=slot)
        initialized, native = m.warmup()
        epoch = install_candidate(m, images, absolute, slot=slot)
        m.enqueue(0)  # Real Gamma queue record remains pending, never delivered.
        before = m.counts.copy()
        generated = m.run_colour()
        m.call('nl_dispatch_end', epoch)
        status = struct.unpack('<5I', m.u.mem_read(COMMIT_STATE+92, 20))
        assert m.state()['colour'] == 4 and m.state()['gamma'] == 2
        assert m.read32(0x1A695D8) == 0 and m.selector() == 0
        assert m.call('nl_pair_returned', epoch) == 0
        assert m.call(images.commit.entries['nc_collector_mask'], 0) == 12
        assert generated['counts']['colour_worker_return'] == 1
        assert generated['counts']['native_completion'] == 1
        assert status[:2] == (1, 1)
        assert generated['counts']['absolute_acquire'] == 17
        assert m.parameters[-16:] == [0]*16
        oracle = ColourWorkerMachine(cp, images.lifecycle, slot=slot)
        oracle.warmup()
        load_native_coefficients(oracle, m.recipe)
        expected = oracle.run_colour()
        assert m.bank(1) == oracle.bank(1)
        rows.append(dict(case='queued_full_colour_candidate', slot=slot+1,
            initialization=initialized, native_generation=native, candidate=generated,
            statuses=list(status), failure=m.read32(COMMIT_STATE+20), state=m.state(),
            stages=dict(m.counts-before), matrix_parameters=m.parameters[-16:],
            residual_source=m.residual_inputs[-1],
            native_full_worker_oracle=dict(output_bytes=COLOUR_BYTES,
                exact_equal=True, output_sha256=expected['output_sha256'],
                algorithm_callees_stubbed=False, custom_consumers_installed=False),
            gamma_pending_blocks_collection=True, fixture=m.fixture))

    return dict(schema=1, passed=True, cp_sha256=CP_SHA256, cases=rows,
        case_count=len(rows), full_colour_worker_return_proven=True,
        full_gamma_worker_return_proven=False, camera_ram_capture=False,
        input_kind='authored algorithm fixture with original object constructors',
        modeled_services=['RTOS send 5ECD9C', 'RTOS receive 5EDBB0', 'trace sink 6033CC'],
        worker_or_algorithm_success_stubs=False, manual_worker_terminal_writes=False,
        manual_bank_flip_writes_between_generations=False,
        complete_four_stage_generation_proven=False, native_recovery_rearm_proven=False,
        producer_source_exclusion_proven=False, production_patch_enabled=False,
        capability_release_allowed=False, camera_io=False,
        code_sha256={name:hashlib.sha256(image.code).hexdigest() for name,image in
            [('lifecycle',images.lifecycle),('commit',images.commit),('absolute',absolute)]})


def probe_buffer_colour(cp):
    """Three real colour stages after a modeled OS reply and native init."""
    from .cp_absolute import build_absolute
    from .cp_commit import STATE_VA as COMMIT_STATE
    from .cp_commit_probe import build_images
    from .cp_workers_services import ColourBufferService, BUFFER_VIRTUAL
    from tools.sd_lut.a7cr6 import fnv1a32
    images = build_images()
    absolute = build_absolute(cp, images.commit.entries['nc_absolute_acquire'])
    rows = []
    for slot in range(6):
        m = ColourWorkerMachine(cp, images.lifecycle, slot=slot, kernel=True)
        m.warmup()
        service = ColourBufferService(m)
        assert service.initialize_native() == BUFFER_VIRTUAL
        epoch = install_candidate(m, images, absolute, slot=slot)
        m.enqueue(0)
        generated = m.run_colour()
        m.call('nl_dispatch_end', epoch)
        status = list(struct.unpack('<5I', m.u.mem_read(COMMIT_STATE+92, 20)))
        assert status == [1, 1, 0, 0, 1]
        assert m.read32(COMMIT_STATE+20) == 0
        assert m.state()['colour'] == 4 and m.state()['gamma'] == 2
        assert m.call(images.commit.entries['nc_collector_mask'], 0) == 12
        assert m.selector() == 0
        oracle = ColourWorkerMachine(cp, images.lifecycle, slot=slot, kernel=True)
        oracle.warmup()
        oracle_service = ColourBufferService(oracle)
        assert oracle_service.initialize_native() == BUFFER_VIRTUAL
        load_native_coefficients(oracle, m.recipe)
        grid = bytes([1])*1215
        oracle.u.mem_write(0x110000, b'A7L6'+struct.pack('<7I', 0x10006,
            *([fnv1a32(grid)]*6))+grid*6)
        expected = oracle.run_colour()
        actual_bank, expected_bank = m.bank(1), oracle.bank(1)
        # The only legitimate output difference is the owned residual pointer:
        # candidate points into immutable pack; native oracle uses old A7L6.
        pointer_offset = 0x7E8
        actual_pointer = struct.unpack_from('<I', actual_bank, pointer_offset)[0]
        expected_pointer = struct.unpack_from('<I', expected_bank, pointer_offset)[0]
        assert actual_pointer == PROPOSED_VA+0xF400+slot*1215
        assert expected_pointer == 0x110020+slot*1215
        assert bytes(m.u.mem_read(actual_pointer, 1215)) == grid
        assert bytes(oracle.u.mem_read(expected_pointer, 1215)) == grid
        normalized = bytearray(actual_bank)
        normalized[pointer_offset:pointer_offset+4] = expected_bank[pointer_offset:pointer_offset+4]
        assert bytes(normalized) == expected_bank
        assert actual_bank[0x7EC:0x7EE] == expected_bank[0x7EC:0x7EE] == b'\x01\x02'
        rows.append(dict(case='real_colour_matrix_cc1_residual_with_service_model', slot=slot+1,
            candidate=generated, statuses=status, failure=0, state=m.state(),
            service=service.report(), residual_source=m.residual_inputs[-1],
            native_full_worker_oracle=dict(compared_bytes=COLOUR_BYTES-4,
                normalized_only_owned_pointer_at=hex(pointer_offset), exact_equal=True,
                candidate_pointer=hex(actual_pointer), native_pointer=hex(expected_pointer),
                both_grid_payloads_exact=True, descriptor_tag=0x201,
                native_output_sha256=expected['output_sha256']),
            gamma_pending_blocks_collection=True))
    return dict(schema=1, passed=True, cases=rows, case_count=len(rows), cp_sha256=CP_SHA256,
        full_colour_worker_return_proven=True, real_colour_stage_count=3,
        full_gamma_worker_return_proven=False, service_response_is_authored_model=True,
        camera_ram_capture=False, complete_four_stage_generation_proven=False,
        native_recovery_rearm_proven=False, producer_source_exclusion_proven=False,
        production_patch_enabled=False, capability_release_allowed=False, camera_io=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cp', type=Path)
    parser.add_argument('--json', type=Path, required=True)
    parser.add_argument('--buffer-service', action='store_true',
                        help='model the resource39D OS reply, then run its original initializer')
    args = parser.parse_args(argv)
    result = (probe_buffer_colour if args.buffer_service else probe)(args.cp.read_bytes())
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps({key:result[key] for key in ('passed','case_count','cp_sha256')}))


if __name__ == '__main__':
    main()

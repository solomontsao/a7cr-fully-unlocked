"""Four actual consumer stages through both original queued worker bodies.

Admission is explicit in this component probe. It is not the production
parent, collector, recovery scheduler, or camera acceptance. The input and OS
service models are carried in the report; no stage/worker result is authored.
"""
from __future__ import annotations

import hashlib
import struct

from .cp_bundle import build_bundle
from .cp_commit import STATE_VA as COMMIT_STATE
from .cp_gamma_worker_probe import GammaWorkerMachine
from .cp_pack import (CP_BASE, PROPOSED_VA, RECORDS_OFFSET, RECORD_BYTES,
                     GAMMA_OFFSET, NATIVE_TABLE_VA, compile_pack, source_records)
from .cp_workers_probe import (SNAPSHOT, COLOUR_BANK, COLOUR_BYTES,
                              load_native_coefficients)
from .cp_workers_services import ColourBufferService, BUFFER_VIRTUAL
from .schema import neutral_recipe

INNER_BANK = 0x206E198+0x1FCC+0xA94
INNER_BYTES = 0xA94


class WorkerWriteFootprint:
    """Observe real worker writes, without changing memory or execution.

    Private emulation stacks/OS buffers are outside this RAM interval. The
    report compares every written byte outside the explicitly named output
    banks and protocol state; a match is not proof of reader isolation.
    """
    def __init__(self, machine):
        from unicorn import UC_HOOK_MEM_WRITE
        self.machine, self.addresses = machine, set()
        self.before, self.last_pc = {}, {}
        self.hook = machine.u.hook_add(UC_HOOK_MEM_WRITE, self._write,
                                      begin=0x100000, end=0x2FFFFFF)

    def _write(self, cpu, access, address, size, value, unused):
        raw = bytes(cpu.mem_read(address, size))
        pc = cpu.reg_read(self.machine.a.UC_ARM_REG_PC)
        for index, byte in enumerate(raw):
            self.before.setdefault(address+index, byte)
            self.last_pc[address+index] = pc
        self.addresses.update(range(address, address+size))

    def finish(self):
        self.machine.u.hook_del(self.hook)


def compare_worker_writes(candidate, oracle):
    """Expose shared/native writes for a separate reader-footprint review."""
    from .cp_gamma_worker_probe import GAMMA_BANK, GAMMA_BYTES
    regions = ((COLOUR_BANK, COLOUR_BANK+2*COLOUR_BYTES, 'colour_output_banks'),
               (GAMMA_BANK, GAMMA_BANK+2*GAMMA_BYTES, 'outer_gamma_output_banks'),
               (INNER_BANK-INNER_BYTES, INNER_BANK+INNER_BYTES, 'inner_gamma_output_banks'),
               (0x111D00, 0x111ED0, 'joint_protocol_state'))
    excluded = {name:0 for _,_,name in regions}
    compared, differences, transitions = [], [], []
    for address in sorted(candidate.addresses | oracle.addresses):
        region = next((name for low,high,name in regions if low<=address<high), None)
        if region:
            excluded[region] += 1
            continue
        actual = candidate.machine.u.mem_read(address, 1)[0]
        expected = oracle.machine.u.mem_read(address, 1)[0]
        compared.append(address)
        if actual != expected:
            differences.append((address, actual, expected))
        if address in candidate.before and actual != candidate.before[address]:
            transitions.append((address, candidate.before[address], actual,
                                candidate.last_pc[address]))
    spans = []
    for address, actual, expected in differences:
        if not spans or spans[-1]['end'] != address:
            spans.append(dict(start=address, end=address, candidate=bytearray(), oracle=bytearray()))
        row = spans[-1]
        row['end'] += 1
        row['candidate'].append(actual)
        row['oracle'].append(expected)
    changed = []
    for address, before, after, pc in transitions:
        if not changed or changed[-1]['end'] != address or changed[-1]['last_store_pc'] != hex(pc):
            changed.append(dict(start=address, end=address, before=bytearray(), after=bytearray(),
                                last_store_pc=hex(pc)))
        row = changed[-1]
        row['end'] += 1
        row['before'].append(before)
        row['after'].append(after)
    return dict(observed_ram_range=['0x100000', '0x3000000'],
        candidate_written_bytes=len(candidate.addresses), oracle_written_bytes=len(oracle.addresses),
        excluded_named_regions=excluded, compared_bytes=len(compared), differing_bytes=len(differences),
        differences=[dict(start=hex(row['start']), end=hex(row['end']),
            candidate_hex=row['candidate'].hex(), oracle_hex=row['oracle'].hex()) for row in spans],
        candidate_changed_shared_bytes=len(transitions),
        candidate_shared_transitions=[dict(start=hex(row['start']), end=hex(row['end']),
            before_hex=row['before'].hex(), after_hex=row['after'].hex(),
            last_store_pc=row['last_store_pc']) for row in changed],
        reader_isolation_proven=False,
        expanded_service_buffer_outside_observed_range=True)


def authored_recipe(slot, *, contract=2):
    recipe = neutral_recipe(contract=contract)
    for plane in range(3):
        for row in recipe['matrix'][plane]:
            row[0] += 10*(plane+1)
        recipe['cc1'][plane][0] += 10*(plane+1)
    for index, curve in enumerate(recipe['gamma']):
        end = curve['y'][-1]
        exponent = 1.08 + slot*0.12 + index*0.003
        curve['y'] = [round(end*(step/128)**exponent) for step in range(129)]
    return recipe


def fixture(cp, lifecycle, *, slot=0, fragments=None, mode=0x302):
    machine = GammaWorkerMachine(cp, lifecycle, slot=slot)
    for offset, raw in (fragments or {}).items():
        machine.u.mem_write(CP_BASE+offset, raw)
        machine.u.ctl_remove_cache(CP_BASE+offset, CP_BASE+offset+len(raw))
    machine.prepare_inner_route(mode=mode)
    machine.warmup()
    service = ColourBufferService(machine)
    assert service.initialize_native() == BUFFER_VIRTUAL
    return machine, service


def install_native_table_oracle(machine, cp, recipe, pack, grids, slot):
    """Change native coefficient/table DATA, keeping original consumer code.

    Native ST rows refer to privately owned, compiled curve records. The
    original selector still chooses its original row; comparison relocates
    only its four explicit row-identity fields. No custom callback is present.
    """
    from tools.sd_lut.a7cr6 import fnv1a32
    _, _, routes = source_records(cp)
    row0, row1 = struct.unpack_from('<2I', routes)
    pointer = 0x31100000
    machine.u.mem_map(pointer, 0x3000)
    start = RECORDS_OFFSET+slot*RECORD_BYTES+GAMMA_OFFSET
    machine.u.mem_write(pointer, pack[start:start+14*576])
    for domain, row in enumerate((row0, row1)):
        addresses = [pointer+(domain*7+index)*576 for index in range(7)]
        machine.u.mem_write(NATIVE_TABLE_VA+row*28, struct.pack('<7I', *addresses))
    load_native_coefficients(machine, recipe)
    legacy = b'A7L6'+struct.pack('<7I', 0x10006, *[fnv1a32(grid) for grid in grids])+b''.join(grids)
    machine.u.mem_write(0x110000, legacy)
    return row0, row1


def probe_slot(cp, bundle, slot, *, mode=0x302, observe_writes=False):
    images = bundle.images
    machine, service = fixture(cp, images['lifecycle'], slot=slot,
                               fragments=bundle.fragments, mode=mode)
    recipes = [authored_recipe(index) for index in range(6)]
    grids = [bytes([index+1])*1215 for index in range(6)]
    pack, _ = compile_pack(cp, recipes, grids, contract=2)
    machine.u.mem_write(PROPOSED_VA, pack)
    epoch = machine.admit()
    assert epoch
    assert machine.call(images['commit'].entries['nc_begin'], 0x173DD98, epoch,
                        slot, SNAPSHOT, count=12000000) == 4
    observed = WorkerWriteFootprint(machine) if observe_writes else None
    gamma = machine.run_gamma()
    colour = machine.run_colour()
    if observed: observed.finish()
    machine.call('nl_dispatch_end', epoch)
    statuses = list(struct.unpack('<5I', machine.u.mem_read(COMMIT_STATE+92, 20)))
    assert statuses == [1, 1, 0, 1, 1]
    assert machine.read32(COMMIT_STATE+20) == 0
    assert machine.state()['gamma'] == machine.state()['colour'] == 4
    assert machine.gamma_selector() == machine.selector() == 0
    assert gamma['counts']['0x351780'] == gamma['counts']['0x42be40'] == 1
    assert machine.u.mem_read(0x2012838+0x5D, 1) == b'\x01'

    oracle, oracle_service = fixture(cp, images['lifecycle'], slot=slot, mode=mode)
    rows = install_native_table_oracle(oracle, cp, recipes[slot], pack, grids, slot)
    oracle_observed = WorkerWriteFootprint(oracle) if observe_writes else None
    oracle_gamma = oracle.run_gamma()
    oracle_colour = oracle.run_colour()
    if oracle_observed: oracle_observed.finish()
    actual_inner = bytes(machine.u.mem_read(INNER_BANK, INNER_BYTES))
    expected_inner = bytearray(oracle.u.mem_read(INNER_BANK, INNER_BYTES))
    domain = machine.read32(COMMIT_STATE+68)
    assert domain in (0, 1)
    native_row, custom_row = rows[domain], 52+slot*2+domain
    for offset in (0x18, 0x20, 0x1C0, 0x1C4):
        assert struct.unpack_from('<I', expected_inner, offset)[0] == native_row
        assert struct.unpack_from('<I', actual_inner, offset)[0] == custom_row
        struct.pack_into('<I', expected_inner, offset, custom_row)
    assert actual_inner == bytes(expected_inner)
    # Original residual upload input differs only in storage identity. Verify
    # both complete grids before relocating that one pointer in the oracle.
    actual_colour = machine.bank(1)
    expected_colour = bytearray(oracle.bank(1))
    actual_pointer = struct.unpack_from('<I', actual_colour, 0x7E8)[0]
    oracle_pointer = struct.unpack_from('<I', expected_colour, 0x7E8)[0]
    assert actual_pointer == PROPOSED_VA+0xF400+slot*1215
    assert oracle_pointer == 0x110020+slot*1215
    assert bytes(machine.u.mem_read(actual_pointer, 1215)) == grids[slot]
    assert bytes(oracle.u.mem_read(oracle_pointer, 1215)) == grids[slot]
    struct.pack_into('<I', expected_colour, 0x7E8, actual_pointer)
    assert actual_colour == bytes(expected_colour)
    return dict(slot=slot+1, mode=hex(mode), domain=domain, statuses=statuses,
        shared_writes=compare_worker_writes(observed, oracle_observed) if observed else None,
        failure=0, lifecycle=machine.state(), gamma=gamma, colour=colour,
        gamma_oracle=dict(compared_bytes=INNER_BYTES, exact_after_row_relocation=True,
            native_row=native_row, custom_row=custom_row,
            relocated_row_offsets=[0x18, 0x20, 0x1C0, 0x1C4],
            candidate_sha256=hashlib.sha256(actual_inner).hexdigest(),
            original_worker=oracle_gamma, custom_consumers_installed=False),
        colour_oracle=dict(compared_bytes=len(actual_colour), exact_after_pointer_relocation=True,
            relocated_pointer_offset=0x7E8, both_grid_payloads_exact=True,
            candidate_sha256=hashlib.sha256(actual_colour).hexdigest(),
            original_worker=oracle_colour, custom_consumers_installed=False),
        gamma_environment=machine.gamma_report(), colour_service=service.report(),
        oracle_service=oracle_service.report(),
        explicit_probe_admission=True, four_actual_consumer_stages=True,
        residual_stage_scope='compact grid binding; expanded upload buffer requires a separate proof',
        expanded_residual_verified=False,
        production_parent_executed=False, complete_collector_executed=False,
        recovery_scheduler_executed=False, camera_io=False, installable=False)

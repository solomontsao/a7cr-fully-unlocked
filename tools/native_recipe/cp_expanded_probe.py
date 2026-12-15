"""Original compact-residual expansion and shared-buffer lifetime evidence.

This never authors expanded payloads or native ready flags. The numerical
oracle covers the observed unadjusted compact mode, not arbitrary native
colour adjustments. Explicit probe admission is not the production parent.
"""
from __future__ import annotations
import hashlib
import struct

from .cp_pack import CP_BASE, CP_SHA256, PROPOSED_VA, compile_pack
from .cp_workers_probe import ColourWorkerMachine, SNAPSHOT, COLOUR_BANK, COLOUR_BYTES
from .cp_workers_services import (ColourBufferService, BUFFER_VIRTUAL, BUFFER_BYTES,
                                  EXPANDED_SLOT_BYTES)


def authored_grids():
    """Nonuniform signed [-64,63] inputs exercise all three raw planes."""
    return [bytes((((index*37+slot*11) % 128)-64) & 255 for index in range(1215))
            for slot in range(6)]


def compact_expansion_oracle(cp, raw):
    if hashlib.sha256(cp).hexdigest() != CP_SHA256 or len(raw) != 1215:
        raise ValueError('Pinned CP and one complete compact grid required')
    if any(64 <= value < 192 for value in raw):
        raise ValueError('The compact oracle requires signed 7-bit residuals')
    order = struct.unpack_from('<405H', cp, 0xEC6A2C-CP_BASE)
    if sorted(order) != list(range(405)):
        raise ValueError('Pinned native expansion permutation differs')
    result = bytearray(EXPANDED_SLOT_BYTES)
    for index, destination in enumerate(order):
        # Original 23E1B8..23E1DC packs three signed 7-bit plane values,
        # with two low zero bits in each 10-bit hardware field.
        word = ((raw[index] & 127) << 22) | ((raw[405+index] & 127) << 12) | ((raw[810+index] & 127) << 2)
        struct.pack_into('<I', result, destination*4, word)
    return bytes(result)


def install_legacy_grids(machine, grids):
    from tools.sd_lut.a7cr6 import fnv1a32
    payload = b'A7L6'+struct.pack('<7I', 0x10006, *[fnv1a32(grid) for grid in grids])+b''.join(grids)
    machine.u.mem_write(0x110000, payload)


class ExpansionObserver:
    def __init__(self, machine, service):
        from unicorn import UC_HOOK_CODE
        self.machine, self.service = machine, service
        self.decisions, self.inputs, self.assignments = [], [], []
        machine.u.hook_add(UC_HOOK_CODE, self._code, begin=0x23D000, end=0x23E250)

    def _code(self, u, at, size, unused):
        m, a = self.machine, self.machine.a
        if at == 0x23D50E:
            self.decisions.append(u.reg_read(a.UC_ARM_REG_R0))
        elif at == 0x23DC4C:
            context, view = u.reg_read(a.UC_ARM_REG_R0), u.reg_read(a.UC_ARM_REG_R1)
            root, state = m.read32(context), m.read32(view+8)
            self.inputs.append(dict(root_adjustments=u.mem_read(root+0x36, 1)[0],
                strength=u.mem_read(root+0x2F, 1)[0], raw_kind=u.mem_read(state+0x188, 1)[0],
                raw_flag=u.mem_read(state+0x189, 1)[0], raw_pointer=hex(m.read32(state+0x184)),
                expansion_index=u.mem_read(m.read32(view+0x10)+0xB, 1)[0]))
        elif at in (0x23D586, 0x23D5AE):
            reg = a.UC_ARM_REG_R2 if at == 0x23D586 else a.UC_ARM_REG_R3
            self.assignments.append(dict(pc=hex(at), state=hex(u.reg_read(a.UC_ARM_REG_R0)),
                buffer=hex(u.reg_read(reg))))

    def run(self, cp, raw):
        m, service = self.machine, self.service
        starts = len(service.expanded_writes), len(self.decisions), len(self.inputs), len(self.assignments)
        worker = m.run_colour()
        bank = COLOUR_BANK+worker['output_bank']*COLOUR_BYTES
        pointer = m.read32(bank+0x684)
        assert pointer == BUFFER_VIRTUAL
        actual = bytes(m.u.mem_read(pointer, EXPANDED_SLOT_BYTES))
        expected = compact_expansion_oracle(cp, raw)
        assert actual == expected
        inputs = self.inputs[starts[2]:]
        for row in inputs:
            assert row['root_adjustments'] == 0 and row['strength'] == 8
            assert row['raw_kind'] == 1 and row['raw_flag'] == 2 and row['expansion_index'] == 0
        writes = service.expanded_writes[starts[0]:]
        assert all(row['pc'] == '0x23e1dc' and row['bytes'] == 4
                   and 0 <= row['offset'] <= EXPANDED_SLOT_BYTES-4 for row in writes)
        assert bytes(m.u.mem_read(BUFFER_VIRTUAL+EXPANDED_SLOT_BYTES,
                                 BUFFER_BYTES-EXPANDED_SLOT_BYTES)) == bytes(BUFFER_BYTES-EXPANDED_SLOT_BYTES)
        return dict(worker=worker, dirty_decisions=self.decisions[starts[1]:],
            expansion_inputs=inputs, pointer_assignment_sites=self.assignments[starts[3]:],
            expanded_pointer=hex(pointer), expanded_flag=m.u.mem_read(bank+0x688, 1)[0],
            raw_pointer=hex(m.read32(bank+0x7E8)), raw_sha256=hashlib.sha256(raw).hexdigest(),
            compared_bytes=len(actual), numerical_oracle_equal=True,
            expanded_sha256=hashlib.sha256(actual).hexdigest(), store_count=len(writes),
            store_bytes=sum(row['bytes'] for row in writes), untouched_tail_bytes=BUFFER_BYTES-EXPANDED_SLOT_BYTES)


def original_cache_probe(cp):
    from .cp_lifecycle import build_lifecycle
    m = ColourWorkerMachine(cp, build_lifecycle(), kernel=True)
    m.kernel.enable_task_context()
    m.warmup()
    service = ColourBufferService(m)
    assert service.initialize_native() == BUFFER_VIRTUAL
    grids = authored_grids()
    install_legacy_grids(m, grids)
    observer = ExpansionObserver(m, service)
    rows = []
    for slot in (0, 0, 0, 1, 1, 0, 2, 3, 4, 5):
        # An authored input marker between completed native worker calls;
        # no derived ready/cache flag or expanded byte is supplied here.
        m.write32(SNAPSHOT+0x964, 249+slot)
        rows.append(dict(slot=slot+1, **observer.run(cp, grids[slot])))
    assert [row['store_count'] for row in rows] == [405, 0, 0, 405, 0, 405, 405, 405, 405, 405]
    assert [row['dirty_decisions'] for row in rows] == [[1], [0], [0], [1], [0], [1], [1], [1], [1], [1]]
    return dict(cases=rows, service=service.report(), native_worker_returns=len(rows),
        complete_generation_scheduler_executed=False, original_consumers_only=True,
        native_expansion_slot_indices_executed=[0], other_two_expansion_slots_executed=False)


def held_candidate_alias_probe(cp):
    from .cp_bundle import build_bundle
    from .cp_commit import STATE_VA
    from .schema import neutral_recipe
    bundle = build_bundle(cp, publication=True)
    images = bundle.images
    m = ColourWorkerMachine(cp, images['lifecycle'], kernel=True)
    m.kernel.enable_task_context()
    grids = authored_grids()
    pack, _ = compile_pack(cp, [neutral_recipe(contract=2)]*6, grids, contract=2)
    m.u.mem_write(PROPOSED_VA, pack)
    install_legacy_grids(m, grids)
    m.warmup()
    service = ColourBufferService(m)
    assert service.initialize_native() == BUFFER_VIRTUAL
    observer = ExpansionObserver(m, service)
    original = observer.run(cp, grids[0])
    old_selector = m.selector()
    old_bank_address = COLOUR_BANK+old_selector*COLOUR_BYTES
    old_bank = bytes(m.u.mem_read(old_bank_address, COLOUR_BYTES))
    old_pointer = m.read32(old_bank_address+0x684)
    old_expanded = bytes(m.u.mem_read(old_pointer, EXPANDED_SLOT_BYTES))
    # Establish an original native output as the component's input fixture,
    # then install experimental code fragments without touching that output
    # or the immutable package. This is not a production hotpatch workflow.
    for offset, raw in bundle.fragments.items():
        m.u.mem_write(CP_BASE+offset, raw)
        m.u.ctl_remove_cache(CP_BASE+offset, CP_BASE+offset+len(raw))
    assert m.call(images['publication'].entries['np_read_try']) == 1
    # This is explicit component admission with the same immutable pack and
    # matching legacy residual payload throughout. It is not proof that a
    # production source IRQ allows this interleaving. It tests what the
    # present late publication lease protects.
    m.write32(SNAPSHOT+0x964, 250)
    epoch = m.admit()
    assert epoch and m.call(images['commit'].entries['nc_begin'], 0x173DD98,
                           epoch, 1, SNAPSHOT, count=12000000) == 4
    m.enqueue(0)  # Gamma remains genuinely queued; never run a success stub.
    candidate = observer.run(cp, grids[1])
    m.call('nl_dispatch_end', epoch)
    statuses = list(struct.unpack('<5I', m.u.mem_read(STATE_VA+92, 20)))
    assert statuses == [1, 1, 0, 0, 1]
    assert m.selector() == old_selector
    assert bytes(m.u.mem_read(old_bank_address, COLOUR_BYTES)) == old_bank
    assert m.read32(old_bank_address+0x684) == old_pointer
    changed = bytes(m.u.mem_read(old_pointer, EXPANDED_SLOT_BYTES))
    assert changed != old_expanded and changed == compact_expansion_oracle(cp, grids[1])
    assert bytes(m.u.mem_read(PROPOSED_VA, len(pack))) == pack
    assert m.call(images['commit'].entries['nc_collector_mask'], 0) == 12
    assert m.read32(0x111E80+8) == 1 and m.read32(0x111E80+12) == 0
    return dict(original=original, candidate=candidate, statuses=statuses,
        old_selector=old_selector, selector_unchanged=True, old_bank_bytes_unchanged=True,
        old_expanded_pointer=hex(old_pointer), old_pointer_payload_changed=True,
        old_expanded_sha256=hashlib.sha256(old_expanded).hexdigest(),
        new_expanded_sha256=hashlib.sha256(changed).hexdigest(),
        pack_unchanged=True, pack_sha256=hashlib.sha256(pack).hexdigest(),
        actual_reader_lease_retained=True, actual_writer_lease=0, actual_collector_mask=12,
        lifecycle=m.state(), explicit_probe_admission=True, production_source_irq_executed=False,
        baseline_generated_by_original_code=True, candidate_fragments_installed_after_baseline=True,
        production_code_hotpatch_performed=False,
        camera_reachability_or_frame_corruption_claimed=False,
        finding='Late selector publication does not by itself preserve the shared expanded payload',
        component_layout=bundle.report)


def probe(cp):
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Pinned offline CP required')
    return dict(schema='a7cr-native-residual-expansion-evidence/1', cp_sha256=CP_SHA256,
        original_cache=original_cache_probe(cp), held_candidate=held_candidate_alias_probe(cp),
        mathematical_oracle_scope='compact kind1/flag2, strength8, no native per-colour adjustments',
        expanded_bytes_host_authored=False, ready_flags_host_authored=False,
        production_parent_executed=False, hardware_upload_executed=False,
        unified_commit_accepted=False, camera_io=False, installable=False)


def main():
    import argparse,json
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    report=probe(args.cp.read_bytes())
    args.output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(native_cache_cases=len(report['original_cache']['cases']),
        old_pointer_payload_changed=report['held_candidate']['old_pointer_payload_changed'],
        unified_commit_accepted=False)))


if __name__=='__main__':main()

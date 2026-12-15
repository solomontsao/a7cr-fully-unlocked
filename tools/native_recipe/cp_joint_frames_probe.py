"""Linked consumer, collector and frame replay on the pinned CP.

Admission, retirement and native scheduler inputs are explicit boundaries.
No status receipt, selector, accepted descriptor or expanded payload is
manufactured. These tests neither supply a production parent nor write a DAT.
"""
from __future__ import annotations

import hashlib
import struct

from .cp_bundle import build_bundle
from .cp_commit import STATE_VA as COMMIT
from .cp_commit_collector_probe import CollectorMachine, run_collector
from .cp_expanded_probe import authored_grids, compact_expansion_oracle, install_legacy_grids
from .cp_frame_pool import (FRAME_COUNT, OLD_STRIDE, SLOT_BYTES, SLOT_COUNT, MAIN_POOL_BYTES,
                            SHARED_BYTES, SNAPSHOT_VA)
from .cp_frame_pool_probe import BoundedColourService, FramePoolProbe
from .cp_joint_workers_probe import authored_recipe
from .cp_pack import CP_BASE, PROPOSED_VA, compile_pack
from .cp_workers_probe import COLOUR_BANK, COLOUR_BYTES, SNAPSHOT
from .cp_workers_services import BUFFER_VIRTUAL

MASTER, OWNER = 0x172EC00, 0x173DD98
NATIVE_INPUT, MODE = 0x1ACAF37, 0x31400100
SIZE, DST = 0x654, 0x2E7C


class JointFrames:
    def __init__(self, cp, bundle, *, machine_factory=CollectorMachine, ap_window=None, contract=2,
                 all_authored=False, sd_bin=None, cp_image=None):
        self.cp, self.images = cp, bundle.images
        self.commit = self.images['commit'].entries
        self.publication = self.images['publication'].entries
        assert bundle.report['frame_storage_linked']
        if cp_image is not None:
            from .cp_image_270 import verify_image
            if contract != 4 or sd_bin is None or ap_window is not None:
                raise ValueError('A complete 2.70 image requires its v9 package and no later input overlay')
            verify_image(cp, bundle, sd_bin, cp_image)
            self.machine = m = machine_factory(cp, self.images['lifecycle'], cp_image=cp_image.raw)
            assert m.loaded_cp_sha256 == cp_image.report['cp_sha256']
        else:
            self.machine = m = machine_factory(cp, self.images['lifecycle'])
            for offset, data in bundle.fragments.items():
                m.u.mem_write(CP_BASE+offset, data)
                m.u.ctl_remove_cache(CP_BASE+offset, CP_BASE+offset+len(data))
        if sd_bin is not None:
            from tools.sd_lut.native_bin import parse_package
            from tools.sd_lut.native_bin_v9 import NativeBIN9
            doc = NativeBIN9.parse(sd_bin) if contract == 4 else parse_package(sd_bin)
            if doc.native_contract != contract or (ap_window is None and cp_image is None) or all_authored:
                raise ValueError('An exported BIN requires the matching AP window and revision')
            recipes = doc.native_recipes
            self.grids = list(doc.residuals) if contract == 4 else [row[0] for row in doc.legacy.tables]
        else:
            self.grids = authored_grids()
            # The mixed fixture uses slot 4 for residual only and 5 for reset.
            recipes = [authored_recipe(i, contract=4 if contract == 4 else 2)
                       if all_authored or i not in (3, 4) else None for i in range(6)]
            if not all_authored:
                self.grids[4] = bytes(1215)
                if contract == 4:
                    self.grids[3] = bytes(1215)
            if contract == 3:
                from .schema import migrate_to_profile
                recipes = [migrate_to_profile(value) for value in recipes]
        self.expected_modes = [4 if r is not None else 3 if any(g) else 2
                               for r, g in zip(recipes, self.grids, strict=True)]
        self.recipes = recipes
        pack, _ = compile_pack(cp, recipes, self.grids, contract=contract)
        if cp_image is not None:
            assert bytes(m.u.mem_read(PROPOSED_VA, len(pack))) == pack
        elif ap_window is None:
            m.u.mem_write(PROPOSED_VA, pack)
            install_legacy_grids(m, self.grids)
        else:
            # Only the AP output window is introduced. The fixture's
            # synthetic capability descriptor never enters the CP probe.
            assert len(ap_window)==0x13280 and ap_window[0x2000:]==pack
            pristine = m.u.mem_read(0x110000+7322,0x2000-7322)
            assert ap_window[7322:0x2000]==pristine, [(hex(i+0x9C9A), x, y) for i,(x,y) in enumerate(zip(ap_window[7322:0x2000],pristine,strict=True)) if x!=y][:8]
            m.u.mem_write(0x110000,ap_window)
        from unicorn import UC_PROT_READ
        m.u.mem_protect(PROPOSED_VA, (len(pack)+4095) & ~4095, UC_PROT_READ)
        self.pack = pack
        m.prepare_inner_route(token=0)
        # The private task mutex requires the original 5E6708 kernel
        # initialization even for the two original warm-up worker calls.
        self.pool = x = FramePoolProbe(cp, capacity=MAIN_POOL_BYTES, machine=m, want=None,
                                       patched=False, image=self.images['frame_pool'])
        m.warmup()
        self.service = BoundedColourService(m, SHARED_BYTES)
        assert self.service.initialize_native() == BUFFER_VIRTUAL
        self.first_frame = x.factory()
        assert self.first_frame and x.call('nf_admission_ready') == 1
        assert x.state()[3:5] == [MAIN_POOL_BYTES, FRAME_COUNT] and x.state()[9] == SHARED_BYTES
        self.first_payload = x.state()[2]+FRAME_COUNT*OLD_STRIDE+4*(FRAME_COUNT+2)+12
        m.u.mem_map(MODE & ~4095, 0x20000)
        m.u.mem_write(MASTER, bytes(m.u.mem_read(SNAPSHOT, 0x5088)))
        m.call(0xB2E73E, MASTER, OWNER)
        m.write32(m.read32(OWNER+4), 0x1357)
        for entry in (0x8D0F84, 0x8CEF7A, 0xA15A46):
            m.call(entry)
        # Deliberately distinct native raw input. This is never a prepacked
        # result, nor data from a physical camera's calibration memory.
        self.native = bytes((((i*19+73) % 128)-64) & 255 for i in range(1215))
        m.u.mem_write(NATIVE_INPUT, self.native)
        self.frames = []
        self.history = []

    def verify_retained(self):
        m = self.machine
        assert m.u.mem_read(PROPOSED_VA, len(self.pack)) == self.pack
        for frame, epoch, expected, pointer in self.frames:
            assert self.pool.call('nf_frame_epoch', frame+DST) == epoch
            assert m.read32(frame+0x33F4) == pointer
            delta = pointer-self.first_payload
            assert 0 <= delta < SLOT_COUNT*SLOT_BYTES and delta % SLOT_BYTES == 0
            assert m.u.mem_read(pointer, SIZE) == expected

    def generation(self, slot, *, fault=False, recover=False, drain=False):
        m, x = self.machine, self.pool
        assert 0 <= slot < 6 and not (recover and fault)
        before = m.selector()
        assert before == m.gamma_selector()
        index = before ^ 1
        bank = COLOUR_BANK+index*COLOUR_BYTES
        m.write32(SNAPSHOT+0x964, 249+slot)
        m.write32(MASTER+0x964, 249+slot)
        epoch = m.admit()
        assert epoch and m.state()['native_only'] == int(recover)
        mode = m.call(self.commit['nc_begin'], OWNER, epoch, slot, SNAPSHOT, count=12000000)
        assert mode == self.expected_modes[slot]
        if self.frames:
            # A distinct per-frame descriptor must not acquire this worker's
            # recipe, advance a stage or cancel a concurrent BUILDING epoch.
            before_callback = bytes(m.u.mem_read(COMMIT, 256))
            frame = self.frames[0][0]
            assert not m.call(self.commit['nc_residual_acquire'], MODE, 0, frame+0x33D4, slot)
            m.call(self.commit['nc_residual_completed'], MODE, frame+0x33D4, 0, 0)
            assert m.u.mem_read(COMMIT, 256) == before_callback
        native = recover or mode == 2
        expected = compact_expansion_oracle(self.cp, self.native if native else self.grids[slot])
        prior_writes = len(self.service.expanded_writes)
        assert m.run_gamma()['counts']['0x42be40'] == 1
        m.run_colour()
        m.call('nl_dispatch_end', epoch)
        kinds = list(struct.unpack('<5I', m.u.mem_read(COMMIT+92, 20)))
        assert kinds == ([6, 6, 0, 6, 6] if native else
                         [6, 6, 0, 6, 1] if mode == 3 else [1, 1, 0, 1, 1]), kinds
        assert m.state()['gamma'] == m.state()['colour'] == 4
        assert m.selector() == m.gamma_selector() == before
        self.verify_retained()
        source = m.read32(bank+0x684)
        writes = len(self.service.expanded_writes)-prior_writes
        assert source == BUFFER_VIRTUAL, hex(source)
        assert m.u.mem_read(source, SIZE) == expected, (epoch, slot, writes)
        assert writes == 405
        assert m.read32(0x111F88) == epoch and m.read32(0x111F8C) == source
        sealed = SNAPSHOT_VA+index*SIZE
        assert m.u.mem_read(sealed, SIZE) == expected
        assert m.u.mem_read(bank+0x67C, 1) == b'\1'
        assert m.u.mem_read(bank+0x688, 1)[0] == (1 if native else 0x81)
        if native:
            assert m.read32(bank+0x7E8) == NATIVE_INPUT and m.read32(bank+0x7EC) & 65535 == 1
        else:
            assert m.read32(bank+0x7E8) == PROPOSED_VA+0xF400+slot*1215
        # The external event is asserted once. A delayed collector must be
        # able to retry without any changes to the banks or stage receipts.
        assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
        if drain:
            assert m.call(self.publication['np_read_try']) == 1
            held = run_collector(m)
            assert not held['error'] and held['actual_apply_return_bits'] == 0
            assert held['outer_selectors'] == [before]*2
            assert held['publication_words'][6] == epoch
            assert m.call(self.publication['np_read_try']) == 0
            assert m.call(self.publication['np_read_end']) == 1
        if fault:
            # Negative input at the final worker/collector boundary only.
            # This is inside 39D but not the start of an expansion slot.
            m.write32(bank+0x684, source+4)
        elif drain:
            # Model an independent user recycling scratch after the worker
            # released its task mutex. Neither the pointer nor any candidate
            # metadata is changed. The collector must use its sealed copy.
            overwritten = bytes(v^0x55 for v in expected)
            m.u.mem_write(source, overwritten)
            assert m.u.mem_read(sealed, SIZE) == expected
        out = run_collector(m)
        assert out['original_collector_returned'] and out['error'] is None, out['error']
        pub = out['publication_words']
        assert pub[2:5] == [0, 0, 0] and pub[6] == pub[15] == 0
        bits = out['actual_apply_return_bits']
        row = dict(slot=slot+1, epoch=epoch, mode=mode, stages=kinds, original_apply_bits=bits,
                   native_replacement=recover, invalid_pointer_injected=fault, reader_drain=drain,
                   scratch_overwritten_after_unlock=drain and not fault,
                   expanded_stores=writes, expected_sha256=hashlib.sha256(expected).hexdigest(),
                   selectors=out['outer_selectors'], published_epoch=pub[13])
        self.history.append(row)
        if fault:
            assert bits == 0 and out['commit_words'][4:6] == [1, 40]
            assert out['outer_selectors'] == [before]*2
            assert pub[13] == self.frames[-1][1]
            assert m.call(self.commit['nc_discard'], epoch) == 1
            assert m.call('nl_retire', epoch) == 1
        else:
            assert bits == 3 and out['commit_words'][4:6] == [3, 0]
            assert out['outer_selectors'] == [index]*2 and pub[13] == epoch
            assert out['inner_gamma_bank_selector'] == index and m.state()['epoch'] == 0
            assert out['original_calls']['0x74c830'] == out['original_calls']['0xadb18c'] == 1
            snapshot = SNAPSHOT_VA+index*SIZE
            assert m.read32(bank+0x684) == snapshot
            assert m.u.mem_read(snapshot, SIZE) == expected
            frame = self.first_frame if not self.frames else x.factory()
            assert frame and frame not in [item[0] for item in self.frames]
            m.kernel.call(0x749C94, frame+DST, OWNER, MODE, 0)
            self.frames.append((frame, epoch, expected, m.read32(frame+0x33F4)))
        self.verify_retained()
        return row


def replay(cp, bundle, scenario):
    joint = JointFrames(cp, bundle)
    joint.generation(0, drain=True)
    if scenario == 'reuse':
        for slot in (5, 2, 2, 3, 4, 0):
            joint.generation(slot)
    elif scenario == 'recovery':
        joint.generation(5, fault=True)
        joint.generation(5, recover=True)
        joint.generation(5)
    else:
        raise ValueError('Unknown joint frame scenario')
    return dict(schema='a7cr-native-joint-frames/1', scenario=scenario,
                cp_sha256=hashlib.sha256(cp).hexdigest(),
                pack_sha256=hashlib.sha256(joint.pack).hexdigest(),
                code_sha256={r['name']:r['sha256'] for r in bundle.report['code']},
                generations=joint.history, retained_frames=len(joint.frames),
                native_raw_input='authored 1215-byte grid at 0x1acaf37',
                service_bytes=dict(frame_pool=joint.pool.capacity, resource39d=joint.pool.state()[9]),
                full_parent_executed=False, explicit_admission_and_retirement=True,
                external_set_flag_per_generation='0x1000100', stage_success_stub=False,
                camera_io=False, hardware_acceptance=False, installable=False)


def main():
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cp = args.cp.read_bytes()
    bundle = build_bundle(cp, frames=True)
    results = [replay(cp, bundle, scenario) for scenario in ('reuse', 'recovery')]
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(results, stream, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()

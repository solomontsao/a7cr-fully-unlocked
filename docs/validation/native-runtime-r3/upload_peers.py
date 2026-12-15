"""Time-slice the 2.53 CPU upload and three original peer handlers.

MPIDR core identity, delivery order, WFE wakeups and target register storage
are model inputs. Only native instructions may write the peer response word.
No physical ISP acknowledgement, interrupt timing or real device is modeled.
"""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from unicorn import UC_HOOK_CODE
from tools.native_recipe.cp_absolute_profile_probe import install_profile21, profile_inputs
from tools.native_recipe.cp_joint_frames_probe import JointFrames, MASTER, SNAPSHOT
from tools.native_recipe.cp_publication_ack_probe import (
    TransferObserver, ACK, PRIMARY, TARGETS, HANDLE, configure,
)
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_pack import CP_SHA256


WORD, PEER, WFE, PEER_WAIT = 0x1A8EF84, 0x607618, 0x607568, 0x60768C


class Peers(TransferObserver):
    def __init__(self, kernel, ack):
        super().__init__(kernel, ack)
        self.cpu = 0
        self.waiting = False
        self.identity_reads = []
        for pc in (0x613C90, PEER_WAIT, 0x607660, 0x607668, 0x607604):
            self.u.hook_add(UC_HOOK_CODE, self._edge, begin=pc, end=pc)

    def _edge(self, u, pc, size, data):
        if pc == 0x613C90 and self.cpu:
            # A single Unicorn instance exposes CPU0. Supply only the
            # current CPU identity immediately after the MRC on peers.
            self.identity_reads.append(self.cpu)
            reg = self.a.UC_ARM_REG_R0
            u.reg_write(reg, (u.reg_read(reg) & ~15) | self.cpu)
        elif pc == PEER_WAIT:
            assert self.cpu and self.k.read32(WORD) & (1 << self.cpu)
            self.waiting = True
            u.emu_stop()
        elif pc == 0x607660:
            assert self.cpu and self.k.read32(WORD) == self.mask
            self.mask |= 1 << self.cpu
            assert u.reg_read(self.a.UC_ARM_REG_R0) == self.mask
        elif pc == 0x607668:
            assert self.cpu and self.k.read32(WORD) == self.mask
        elif pc == 0x607604:
            assert self.cpu == 0 and self.k.read32(WORD) == 0

    def _observe(self, u, pc, size, data):
        if pc == WFE:
            assert self.cpu == 0 and self.k.read32(self.io+0xF00) == 0xE0004
            assert self.k.read32(WORD) == self.mask and self.mask != 15
            assert self.pending and not self.pending[0]['copies']
            self.waiting = True
            u.emu_stop()
            return
        if pc == 0x61E824 and self.pending:
            assert not self.cpu and self.k.read32(WORD) == 15
        super()._observe(u, pc, size, data)

    def run_to_stop(self, entry, end):
        self.waiting = False
        self.u.emu_start(entry, self.k.return_pc, count=5000000)
        at = self.u.reg_read(self.a.UC_ARM_REG_PC)
        assert at == end, (self.cpu, hex(at), hex(end), self.mask, self.waiting)
        assert self.waiting == (end in (WFE, PEER_WAIT))

    def upload(self, frame, target, order):
        k, a, u = self.k, self.a, self.u
        k.put(HANDLE+0x184, target)
        assert k.read32(WORD) == 0 and not self.pending
        before = len(self.transfers)
        start = len(self.identity_reads)
        self.mask = 1
        self.cpu = 0
        u.reg_write(a.UC_ARM_REG_R0, frame)
        u.reg_write(a.UC_ARM_REG_R1, 6)
        u.reg_write(a.UC_ARM_REG_SP, k.stack)
        u.reg_write(a.UC_ARM_REG_LR, k.return_pc | 1)
        control = u.reg_read(a.UC_ARM_REG_CPSR) & 0xDF
        k.active = True
        try:
            self.run_to_stop(PRIMARY | 1, WFE)
            assert self.pending[0]['ticket'] and k.read32(ACK+52)
            peers = []
            masks = [self.mask]
            for cpu in order:
                suspended = u.context_save()
                self.cpu = cpu
                # Original ARM handler, separate peer stack, no return override.
                u.reg_write(a.UC_ARM_REG_CPSR, 0x13)
                u.reg_write(a.UC_ARM_REG_SP, 0x3008F000+cpu*0x10000)
                u.reg_write(a.UC_ARM_REG_LR, k.return_pc)
                self.run_to_stop(PEER, PEER_WAIT)
                assert not self.pending[0]['copies']
                peers.append((cpu, u.context_save()))
                masks.append(self.mask)
                u.context_restore(suspended)
                self.cpu = 0
                self.run_to_stop(WFE+4, k.return_pc if self.mask == 15 else WFE)
            if len(order) < 3:
                # A peer failed to arrive. Require an explicit fault input
                # so the real initiator can abort its wait and unwind.
                assert self.waiting and self.mask != 15
                assert not self.pending[0]['copies'] and not k.read32(0x1A9D2A4)
                k.put(0x1A9D2A4, 1)
                try:
                    self.run_to_stop(WFE+4, k.return_pc)
                finally:
                    k.put(0x1A9D2A4, 0)
            assert u.reg_read(a.UC_ARM_REG_SP) == k.stack and u.reg_read(a.UC_ARM_REG_CPSR) & 0xDF == control
            assert k.read32(WORD) == 0 and len(self.transfers) == before+1 and not self.pending
            done = u.context_save()
            for cpu, context in reversed(peers):
                u.context_restore(context)
                self.cpu = cpu
                self.run_to_stop(PEER_WAIT+4, k.return_pc)
                assert u.reg_read(a.UC_ARM_REG_SP) == 0x3008F000+cpu*0x10000
                assert u.reg_read(a.UC_ARM_REG_R0) == 0
            u.context_restore(done)
            self.cpu = 0
            assert self.identity_reads[start:] == list(order)
            if len(order) < 3:
                # A delayed handler after cancellation must not restore the
                # cleared response word or consume the next transaction.
                self.cpu = min({1,2,3} - set(order))
                u.reg_write(a.UC_ARM_REG_CPSR, 0x13)
                stack = 0x3008F000+self.cpu*0x10000
                u.reg_write(a.UC_ARM_REG_SP, stack)
                u.reg_write(a.UC_ARM_REG_LR, k.return_pc)
                self.run_to_stop(PEER, k.return_pc)
                assert u.reg_read(a.UC_ARM_REG_SP) == stack and u.reg_read(a.UC_ARM_REG_R0) == 0
                assert not k.read32(WORD)
                u.context_restore(done)
                self.cpu = 0
            return masks
        finally:
            k.active = False


def replay(cp, bundle):
    j = JointFrames(cp, bundle, contract=3, all_authored=True)
    m = j.machine
    install_profile21(m)
    profile_inputs(m, SNAPSHOT, MASTER)
    j.pool.call(0xADB6A2)
    obs = Peers(m.kernel, bundle.images['ack'])
    rows = []
    for slot, order in enumerate(itertools.permutations((1, 2, 3))):
        j.generation(slot, drain=not slot)
        assert m.parameters[-16:] == [21]*16
        frame, epoch, expected, snapshot = configure(j)
        channel = slot % 4
        target = TARGETS[channel]
        before = obs.payload(target)
        interruptions = []
        rejected = set()
        for length in range(3):
            prefix = order[:length]
            disrupted = obs.upload(frame, target, prefix)
            failed = obs.transfers[-1]
            assert not failed['copies'] and before == obs.payload(target)
            assert failed['status'] == failed['lock_result'] == (-41 & 0xFFFFFFFF)
            assert failed['ticket'] and not failed['unlocks'] and not m.read32(target+0xAD40)
            assert not m.read32(ACK+52) and not m.read32(ACK+12*channel)
            assert failed['ticket'] not in rejected
            rejected.add(failed['ticket'])
            interruptions.append(dict(responding=list(prefix), masks=disrupted,
                                      missing=sorted({1, 2, 3} - set(prefix)), status=-41,
                                      copies=0, receipt=False, late_handler_left_response_clear=True))
        masks = obs.upload(frame, target, order)
        row = obs.assert_success(expected, target)
        assert row['payload'] == snapshot and row['ticket'] and m.read32(ACK+12*channel) == epoch
        assert row['ticket'] not in rejected
        m.kernel.call(PRIMARY, frame, 6)
        assert len(obs.transfers) == 4*epoch
        rows.append(dict(slot=slot+1, epoch=epoch, delivery=list(order), masks=masks,
                         copies=len(row['copies']), target=hex(target), same_epoch_reuse=True,
                         interruptions=interruptions, fresh_retry_ticket=True))
    prefixes = {tuple(t['responding']) for r in rows for t in r['interruptions']}
    assert prefixes == {p for n in range(3) for p in itertools.permutations((1, 2, 3), n)}
    assert len(obs.identity_reads) == 54
    return dict(schema='a7cr-upload-peer-control/1', cases=rows,
                cp_sha256=CP_SHA256,
                component_code_sha256={r['name']:r['sha256'] for r in bundle.report['code']},
                inputs=['CPU IDs', 'peer interrupt delivery order', 'WFE resumption', 'register storage', 'explicit fault flag',
                        'synthetic slot data, declared worker admission and collector events'],
                actual_handler_executions=len(obs.identity_reads), distinct_incomplete_orders=len(prefixes),
                physical_multicore_timing=False, hardware_latch_confirmed=False,
                camera_io=False, installable=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cp = args.cp.read_bytes()
    if not __debug__ or hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Use assertions and the pinned 2.53 offline input')
    bundle = build_bundle(cp, frames=True)
    result = replay(cp, bundle)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(result, out, indent=2)
        out.write('\n')

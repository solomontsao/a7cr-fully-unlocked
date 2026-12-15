"""Interrupt re-entry while one old peer has not retired after an upload.

Run with Python 3.12 from the repository root. The ARM code runs in a single
emulated CPU. Explicit delivery and WFE wakes cannot establish liveness.
"""
import argparse
import hashlib
import json
from pathlib import Path

from upload_peers import (
    Peers, PEER, PEER_WAIT, WFE, WORD, ACK, HANDLE, PRIMARY, TARGETS,
    CP_SHA256, JointFrames, install_profile21, profile_inputs, SNAPSHOT, MASTER,
    configure, build_bundle,
)


class Deferred(Peers):
    def initiate(self, frame, target):
        a, u, k = self.a, self.u, self.k
        assert self.cpu == k.read32(WORD) == 0 and not self.pending
        k.put(HANDLE+0x184, target)
        self.mask = 1
        u.reg_write(a.UC_ARM_REG_R0, frame)
        u.reg_write(a.UC_ARM_REG_R1, 6)
        u.reg_write(a.UC_ARM_REG_SP, k.stack)
        u.reg_write(a.UC_ARM_REG_LR, k.return_pc | 1)
        k.active = True
        self.run_to_stop(PRIMARY | 1, WFE)
        assert self.pending[0]['ticket'] and k.read32(ACK+52)
        return self.pending[0]['ticket']

    def respond(self, cpu):
        a, u, k = self.a, self.u, self.k
        assert self.cpu == 0
        owner = u.context_save()
        self.cpu = cpu
        u.reg_write(a.UC_ARM_REG_CPSR, 0x13)
        u.reg_write(a.UC_ARM_REG_SP, 0x3008F000+cpu*0x10000)
        u.reg_write(a.UC_ARM_REG_LR, k.return_pc)
        self.run_to_stop(PEER, PEER_WAIT)
        peer = u.context_save()
        self.cpu = 0
        u.context_restore(owner)
        assert k.read32(WORD) == self.mask
        self.run_to_stop(WFE+4, k.return_pc if self.mask == 15 else WFE)
        return peer

    def retire(self, cpu, saved):
        a, u, k = self.a, self.u, self.k
        owner = u.context_save()
        start = k.read32(WORD)
        u.context_restore(saved)
        self.cpu = cpu
        self.run_to_stop(PEER_WAIT+4, k.return_pc)
        assert u.reg_read(a.UC_ARM_REG_SP) == 0x3008F000+cpu*0x10000
        assert u.reg_read(a.UC_ARM_REG_R0) == 0 and k.read32(WORD) == start
        self.cpu = 0
        u.context_restore(owner)


def replay(cp, bundle):
    j = JointFrames(cp, bundle, contract=3, all_authored=True)
    m = j.machine
    install_profile21(m)
    profile_inputs(m, SNAPSHOT, MASTER)
    j.pool.call(0xADB6A2)
    o = Deferred(m.kernel, bundle.images['ack'])
    rows = []
    for main in (1, 2, 3):
        target = TARGETS[main-1]
        others = sorted({1, 2, 3} - {main})
        first = (main-1)*2
        j.generation(first, drain=not first)
        frame, old_epoch, old, ptr = configure(j)
        ticket = o.initiate(frame, target)
        active = {cpu:o.respond(cpu) for cpu in (main, *others)}
        assert not m.read32(WORD)
        assert o.assert_success(old, target)['payload'] == ptr
        for cpu in others:
            o.retire(cpu, active.pop(cpu))
        o.k.active = False
        stack = 0x3008F000+main*0x10000-16
        suspended = bytes(m.u.mem_read(stack,16))
        # This peer remains suspended in its handler, with its private stack.
        j.generation(first+1)
        frame, epoch, expected, ptr = configure(j)
        assert epoch == old_epoch+1 and expected != old
        fresh = o.initiate(frame, target)
        assert fresh != ticket and m.read32(WORD) == 1
        for cpu in others:
            active[cpu] = o.respond(cpu)
        partial = 15 ^ (1 << main)
        assert m.read32(WORD) == partial and not o.pending[0]['copies']
        # Let the old handler observe the missing bit and finish. Even
        # another CPU0 wake cannot turn that return into a new response.
        assert bytes(m.u.mem_read(stack,16)) == suspended
        o.retire(main, active.pop(main))
        o.run_to_stop(WFE+4, WFE)
        assert m.read32(WORD) == partial and not o.pending[0]['copies']
        assert m.read32(ACK+52) == fresh and not m.read32(ACK+12*(main-1))
        assert o.payload(target) == old
        active[main] = o.respond(main)
        result = o.assert_success(expected, target)
        assert result['payload'] == ptr and result['ticket'] == fresh
        assert m.read32(WORD) == 0 and m.read32(ACK+12*(main-1)) == epoch
        for cpu, context in active.items():
            o.retire(cpu, context)
        o.k.active = False
        rows.append(dict(delayed_cpu=main, prior_epoch=old_epoch, current_epoch=epoch,
                         before_new_delivery=partial, old_handler_granted_credit=False,
                         copies_after_fresh_delivery=len(result['copies'])))
    assert len(o.identity_reads) == 18 and len(o.transfers) == 6
    return dict(schema='a7cr-delayed-peer/1', cp_sha256=CP_SHA256,
                component_code_sha256={r['name']:r['sha256'] for r in bundle.report['code']},
                cases=rows, peer_entries=len(o.identity_reads), cpu_transfers=len(o.transfers),
                hardware_latch_confirmed=False, physical_parallelism=False, camera_io=False,
                limitations=['new interrupt delivery and extra CPU0 wake are inputs',
                             'no automatic timeout, controller, or cache model'], installable=False)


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

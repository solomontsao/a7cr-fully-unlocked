"""Replay real comparator entry, parent, queue interleavings and recovery.

Run from the repository root with paths to the pinned 2.53 CP and a new JSON.
Only synthetic events and modeled peripherals are used. No device access.
"""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile

sys.path[:0] = [str(Path.cwd()), str(Path.cwd()/'tests')]
from test_native_cp_irq_schedule import (
    ComparatorMachine, prepare_comparator, interrupt, STAGES, PUBLICATION, SECONDARY, TIMER,
    PARENT, POST, COLLECTOR, COLOUR, GAMMA, AUXILIARY, _initialize, receive_scheduler,
    TransferObserver, configure, TARGETS, HANDLE, PRIMARY, ACK,
    install_ap_window, JointFrames, MASTER, MODE, OWNER, SNAPSHOT, DST,
    install_profile21, profile_inputs, compact_expansion_oracle,
)
from tools.native_recipe.cp_absolute_profile_probe import CC1_COEFFICIENTS
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_pack import CP_SHA256
from tools.native_recipe.cp_joint_workers_probe import INNER_BANK, INNER_BYTES
from tools.sd_lut.runtime.build import build


def scenario(cp, bundle, window, case):
    j = JointFrames(cp, bundle, machine_factory=ComparatorMachine, contract=3, ap_window=window)
    m = j.machine
    a, u = m.a, m.u
    m.extra_messages = []
    m.fixture['slot'] = 4 if case == 'reset_control' else 5
    _initialize(m)
    install_profile21(m)
    profile_inputs(m, MASTER, SNAPSHOT)
    def change_cc1():
        ptr = CC1_COEFFICIENTS+63
        u.mem_write(ptr, bytes([u.mem_read(ptr, 1)[0]^1]))
    if case == 'reset_control':
        change_cc1()
    j.pool.call(0xADB6A2)
    request = prepare_comparator(m)
    start = len(m.records)
    events = []
    queues = []
    def event(mask):
        events.append(hex(mask))
        assert m.kernel.call(0x5E9A4C, 0x3A, mask, thumb=False) == 0
    def take(index, queue):
        record = m.records[start+index]
        assert record[0] == m.read32(queue+24)
        receive_scheduler(m, record, queue)
        assert m.delivered and not m.incoming
        queues.append(index)
    def stages():
        return list(struct.unpack('<5I', u.mem_read(STAGES+92, 20)))

    interrupt(m, 0x1357)
    assert m.read32(request) == 0 and m.state()['source_phase'] == 2
    take(0, PARENT)
    assert len(m.records) == start+14 and m.state()['epoch'] == 1
    # Independent FIFO queues. Freeze the original colour worker before its
    # calculation. Gamma and six siblings can return first.
    stop = 0x23CF20
    m.receiver, m.delivered, m.incoming = True, False, [m.records[start+9]]
    u.reg_write(a.UC_ARM_REG_R0, COLOUR)
    u.reg_write(a.UC_ARM_REG_SP, 0x300EE000)
    u.reg_write(a.UC_ARM_REG_LR, 0x300EF001)
    m.pause_at = stop
    m.paused = False
    u.emu_start(0x510241, 0x300EF000, count=16000000)
    assert m.paused and u.reg_read(a.UC_ARM_REG_PC) == stop and m.delivered and not m.incoming
    saved = m.paused_context
    m.paused_context = None
    m.paused = False
    m.receiver = False
    assert m.state()['colour'] == 3
    interrupt(m, 0x1358)
    take(1, PARENT)
    for i in (9, 4, 6, 2, 7, 8, 3):
        take(i+4, GAMMA if i == 2 else AUXILIARY[i][0])
    assert m.state()['gamma'] == 4 and m.state()['colour'] == 3
    assert m.call(0x7A78EE, TIMER, count=300000) == 1
    assert m.read32(TIMER+28) == 2 and len(m.records) == start+14
    assert m.call(j.commit['nc_collector_mask'], 0) == 12
    assert m.selector() == m.gamma_selector() == m.read32(PUBLICATION+52) == 0
    u.context_restore(saved)
    m.receiver, m.delivered, m.incoming = True, True, []
    u.emu_start(stop | 1, 0x300EF000, count=16000000)
    m.receiver = False
    assert u.reg_read(a.UC_ARM_REG_PC) == 0x510266
    queues.append(9)
    assert m.parameters[-16:] == [21]*16 and m.read32(STAGES+68) == 1
    initial = stages()
    assert initial == ([6, 6, 0, 6, 6] if case == 'reset_control' else [1, 1, 0, 1, 1])
    assert not m.read32(STAGES+20)
    for i in (2, 4, 3, 5):
        if i == 3:
            event(0xE0040)
        take(i, PARENT if i < 4 else SECONDARY)
    assert not m.state()['source_aux'] and m.read32(0x30640390+12) & 0x100
    event(0x1000000)
    if case == 'late_cc1':
        change_cc1()
    if case == 'reset_control':
        assert m.call('nl_cancel', 1) == 1
    interrupt(m, 0x1359)
    assert len(m.records) == start+15
    epoch = 1
    record = 14
    if case != 'colour_preemption':
        assert m.state()['recovery_queued_epoch'] == 1
        assert m.read32(PUBLICATION+52) == 0 and m.selector() == m.gamma_selector() == 0
        take(14, PARENT)
        assert m.state()['epoch'] == 2 and m.state()['native_only'] == 1
        take(16, COLOUR)
        take(15, GAMMA)
        assert stages() == [6, 6, 0, 6, 6]
        interrupt(m, 0x135A)
        epoch = 2
        record = 17
    gamma = bytes(u.mem_read(INNER_BANK, INNER_BYTES))
    colour = m.bank(1)
    assert len(gamma) == 2708 and len(colour) == 6652
    take(record, COLLECTOR)
    assert m.read32(STAGES+228) == 3 and m.read32(PUBLICATION+52) == epoch
    assert m.selector() == m.gamma_selector()
    assert len(m.records) == start+record+2 and m.state()['source_lease'] == 1
    frame = j.first_frame
    m.kernel.call(0x749C94, frame+DST, OWNER, MODE, 0)
    expected = compact_expansion_oracle(cp, j.grids[5] if epoch == 1 else j.native)
    assert j.pool.call('nf_frame_epoch', frame+DST) == epoch
    assert j.pool.payload(frame) == expected
    event(0x8080)
    first = m.read32(0x1B2F930)
    tids = [m.read32(0xEA51A0+16*i) for i in range(7)]
    assert tids == [107, 168, 94, 166, 169, 85, 75]
    for tid in tids:
        task = first+(tid-1)*88
        m.kernel.put(0x1B2F930+(tid-1)*4, task)
        m.kernel.put(task+8, 0xEB0F00+(tid-1)*40)
        m.kernel.put(task+0x14, m.kernel.base)
        m.kernel.call(0x5E8BC0, task, thumb=False)
    take(record+1, POST)
    assert not m.state()['source_lease'] and not m.state()['epoch']
    observer = TransferObserver(m.kernel, bundle.images['ack'])
    j.frames.append((frame, epoch, expected, m.read32(frame+0x33F4)))
    _, _, _, snapshot = configure(j)
    for n, target in enumerate(TARGETS):
        m.write32(HANDLE+0x184, target)
        m.kernel.call(PRIMARY, frame, 6)
        row = observer.assert_success(expected, target)
        assert bool(row['ticket']) == (epoch == 1)
        assert m.read32(ACK+12*n) == (epoch if epoch == 1 else 0)
        assert row['payload'] == snapshot
    assert len(observer.transfers) == 4 and not observer.pending
    return dict(case=case, slot=m.fixture['slot']+1, initial_stages=initial,
                gamma_sha256=hashlib.sha256(gamma).hexdigest(),
                colour_sha256=hashlib.sha256(colour).hexdigest(),
                colour_paused_at=hex(stop), task_completion_order=queues,
                external_masks=events, request_epoch=1, published_epoch=epoch,
                published_stages=stages(), frame_sha256=hashlib.sha256(expected).hexdigest(),
                transfers=len(observer.transfers), hardware_latch_confirmed=False), (gamma, colour, expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cp = args.cp.read_bytes()
    if not __debug__ or hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Run with assertions and the pinned offline 2.53 component')
    bundle = build_bundle(cp, frames=True)
    with tempfile.TemporaryDirectory() as tmp:
        compiled = build(tmp)
        metadata = compiled[2]
        window = install_ap_window((cp, bundle), compiled, contract=3)
    cases = []
    buffers = []
    for case in ('colour_preemption', 'late_cc1', 'reset_control'):
        record, payload = scenario(cp, bundle, window, case)
        cases.append(record)
        buffers.append(payload)
        gc.collect()
    assert buffers[1] == buffers[2]
    assert all(a != b for a, b in zip(buffers[0], buffers[1], strict=True))
    result = dict(schema='a7cr-irq-colour/1', cp_sha256=CP_SHA256,
                  component_code_sha256={r['name']:r['sha256'] for r in bundle.report['code']},
                  ap_code_sha256=metadata['code_sha256'], cases=cases,
                  recovered_matches_control_without_mask=True,
                  boundaries=['single emulated CPU, private stacks', 'explicit input tick and event masks',
                              'synthetic AP files and capability', 'storage-backed transfer targets',
                              'three modeled peer responses and dormant task descriptors'],
                  hardware_latch_confirmed=False, camera_io=False, installable=False)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(result, out, indent=2)
        out.write('\n')


if __name__ == '__main__':
    main()

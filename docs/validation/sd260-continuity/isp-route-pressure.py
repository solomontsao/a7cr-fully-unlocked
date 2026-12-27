"""Route-1 stress comparison with the corrected CPU / receiver adapter.

One full CP publication per slot. Every receiver trial has a new private
identity and zeroed receiver state. The CP snapshot, pending-ticket checks
and serial history stay live. No unverified firmware or device output.
"""
from copy import deepcopy
import gc
import inspect
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if not __debug__:
    raise RuntimeError('Enable assertions for the instruction replay')

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT)]
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0

from sd260_boot_support import baseline
from sd260_continuity_joint import components, bridge
from sd260_continuity_isp_support import IMAGE, PORT, DeferredSink
from sd260_handoff import SUCCESS
from sd260_route1_oracle import retain
from sd260_route1_profile import PROFILE_SHA
from sd260_route1_support import parent, workers, alternate, collect, PUB, ROUTE, SAVED, busy
from sd260_session import sha
from test_sd260_continuity_sdk import BlockingWorker
from test_sd260_integrated import inputs, CP
from test_sd260_reservation_pipeline import direct
from test_sd_native_transaction import durable
from tools.native_recipe.continuity_isp_audit import CODES, PAYLOADS, SOURCE
from tools.native_recipe.cp_publication_ack_probe import (
    ACK, TARGETS, PRIMARY, HANDLE, DIRECT, PREPARE, CONDITIONAL, TransferObserver,
    configure, queue_callbacks, _dispatch,
)
from tools.native_recipe.cp_upload_receipt_probe import UploadTrace, check_trace

CASES = ('absent', 'stable', 'once', 'reset', 'every-loss', 'reset-edge')


def ap_output(session, built):
    raw, zero = inputs.__wrapped__()
    assert sha(raw) == SOURCE
    start = baseline.__wrapped__(session, (raw, zero), lambda *_: None)
    expected = durable(start)
    initial = deepcopy(start)
    initial[CP].data = session.expected(zero)
    app = BlockingWorker(built, initial, raw, expected)
    app.boot(0)
    assert app.publish_result()[0] == SUCCESS and app.frozen.files == expected
    assert not app.fds and not app.sd_handles and app.usr_ro and app.guard.returned
    actual = bytes(app.files[CP].data)
    assert expected[CP] == actual and actual != initial[CP].data
    session.verify(actual, raw)
    return raw, actual, app.code['sha256']


def publish(session, actual, raw, slot):
    j = session.start(actual, raw, route=1)
    m = j.machine
    # The route-only worker examples stop before a video upload. Register
    # the native video parameter table first, as in the six-slot baseline.
    j.pool.call(0xADB6A2)
    report, jobs = parent(j, slot=slot, parameter=21)
    assert report['complete_parent_returned'] and m.state()['epoch'] == 1
    assert workers(j, jobs) == [1, 1, 0, 1, 1]
    assert m.parameters[-16:] == [21] * 16
    assert m.call(j.commit['nc_generation_ready'], 1, 0) == 1
    assert alternate(j) == 0
    out = collect(j)
    assert out['actual_apply_return_bits'] == 3 and out['publication_words'][13] == 1
    assert m.read32(PUB + 52) == 1 and m.read32(ROUTE) == 1
    assert not m.read32(SAVED) and busy(m) == [0] * 13
    assert m.state()['epoch'] == m.state()['source_lease'] == 0
    assert retain(j, slot, 1)['sha256'] == PAYLOADS[slot]
    return j


def trial(j, s, observer, slot, case):
    m = j.machine
    frame, epoch, expected, src = configure(j)
    assert epoch == 1 and sha(expected) == PAYLOADS[slot]
    start = len(observer.consumers)
    initial_serial = m.read32(ACK + 48)
    assert not m.read32(ACK + 52)
    sink = DeferredSink(m.u, s, enabled=case != 'absent')
    if case != 'absent':
        sink.boot = 1000 + slot * len(CASES) + CASES.index(case)
        m.write32(PORT + 8, sink.boot)
    trace = UploadTrace(m.u)
    writes = []
    edge = []
    def on_positive(u, pc, size, arg):
        if len(writes) != 8:
            return
        if pc == s.client_entries['lab_choose'] & ~1:
            edge.append(u.reg_read(UC_ARM_REG_LR) & ~1)
        elif edge and pc == edge[0] and u.reg_read(UC_ARM_REG_R0):
            edge.append(pc)
            sink.reset_all()
            assert not sink.banks and not sink.hold
    hook = None
    if case == 'reset-edge':
        hook = m.u.hook_add(UC_HOOK_CODE, on_positive, begin=IMAGE, end=IMAGE + len(s.client)-1)
        m.u.ctl_flush_tb()

    def call(ch, operation):
        i = len(writes) + 1
        if (case == 'every-loss' and i > 4) or (case == 'once' and i == 9):
            sink.drop(ch)
        elif case == 'reset' and i == 9:
            sink.reset_all()
        target = TARGETS[ch]
        count = len(observer.transfers)
        ticket = m.read32(ACK + 48)
        trace.clear()
        operation()
        full = len(observer.transfers) > count
        assert len(observer.consumers) == start + i
        assert len(observer.transfers) == count + int(full)
        assert not observer.pending and not m.read32(ACK+52)
        assert not trace.reads and not m.read32(target + 0xAD40)
        assert m.read32(ACK + 48) == ticket + int(full)
        assert [m.read32(ACK + ch*12 + v) for v in (0,4,8)] == [epoch, src, target]
        if full:
            row = observer.transfers[-1]
            assert row['locks'] == row['unlocks'] == 1 and row['ticket'] == ticket + 1
            assert row['lock_result'] == row['status'] == 0 and row['gate_clear_before_finish']
            result = check_trace(trace, target=target, source=src, epoch=epoch,
                                 ticket=ticket + 1, payload=expected)
            assert result['cpu_lut_words'] == 405 and not result['hardware_latch_confirmed']
        else:
            assert trace.writes == [(target + 0xAD40, 4, 0)]
        assert sink.consume(ch, expected, full) == expected
        writes.append(full)

    try:
        for i, channel in enumerate(TARGETS):
            m.write32(HANDLE + 0x184, channel)
            call(i, lambda: m.kernel.call(PRIMARY, frame, 6))
        callbacks = queue_callbacks(j, frame)
        assert len(callbacks) == 10 and len(DIRECT) == 3
        for cb in callbacks:
            call(3, lambda: _dispatch(j, [cb]))
        for pc in DIRECT:
            call(3, lambda: direct(m, pc, frame))
        assert len(PREPARE) + len(CONDITIONAL) == 12
        for pc in (*PREPARE, *CONDITIONAL):
            trace.clear()
            direct(m, pc, frame)
            assert not trace.reads and not trace.writes and not observer.pending
        assert len(writes) == len(sink.consumed) == len(observer.consumers) - start == 17
        assert m.read32(ACK + 48) == initial_serial + sum(writes)
        assert bool(sink.retired()) == (case in ('absent', 'reset-edge'))
        assert len(edge) == (2 if case == 'reset-edge' else 0)
        stats = sink.counters()
        assert stats['uploads'] == sum(writes) == sink.loads
        assert stats['uploads'] + stats['holds'] == 17
        assert stats['write_bytes'] == 1620 * sum(writes)
        assert stats['service_bytes'] == (stats['queries'] * 60 +
            stats['completions'] * 32 + stats['readbacks'] * 1652)
        if case != 'absent':
            assert len(sink.queries) >= 4 and not any(q[6] for q in sink.queries[:4])
            assert all(q[0] == sink.boot and q[2] == k for k, q in enumerate(sink.queries, 1))
        at = [i + 1 for i, yes in enumerate(writes) if yes]
        initial = [1, 2, 3, 4]
        all_at = list(range(1, 18))
        assert at == {'absent': all_at, 'stable': initial, 'once': initial+[9],
                      'reset': initial+[9], 'every-loss': all_at,
                      'reset-edge': initial+list(range(9, 18))}[case]
        assert stats['total_bytes'] == {'absent': 27540, 'stable': 9280, 'once': 12584,
            'reset': 12584, 'every-loss': 28092, 'reset-edge': 23380}[case]
        j.verify_retained()
        return dict(uses=17, write_at=at, **stats)
    finally:
        if hook is not None:
            m.u.hook_del(hook)
        trace.close()
        sink.close()
        for n in range(3):
            m.u.mem_unmap(IMAGE + 4096*n, 4096)
        m.u.ctl_flush_tb()


def versions():
    names = ('tests/sd260_continuity_cpu.c', 'tests/sd260_continuity_judge.c',
             'tests/sd260_continuity_isp_client.c', 'tests/sd260_continuity_isp_support.py',
             'tools/native_recipe/continuity_isp.c', 'tools/native_recipe/continuity_isp.h',
             'tools/native_recipe/cp_publication_ack.c', 'tests/sd260_route1_support.py',
             'tests/sd260_route1_profile.py', 'tests/sd260_route1_oracle.py',
             'docs/validation/sd260-continuity/isp-route-pressure.py')
    return dict(source_sha256={k: sha((ROOT / k).read_bytes()) for k in names},
                function_sha256={f.__name__: sha(inspect.getsource(f).encode('utf-8'))
                                 for f in (bridge, components)})


def run(folder):
    original = versions()
    s, built = components(folder)
    raw, actual, ap_hash = ap_output(s, built)
    ack = s.bundle.images['ack']
    assert sha(s.client) == '59bd86d47a5227380dd1c0c62417e1c438fdfae98c5901f4671c8048848b63b6'
    assert sha(ack.code) == 'b9247b18bceb0ff531f3791e6decff64deab57f06b7f2d3a931237b0fb63858c'
    slots = []
    stats = {}
    for slot in (4, 0, 1, 2, 3, 5):
        j = publish(s, actual, raw, slot)
        observer = TransferObserver(j.machine.kernel, ack)
        result = {case: trial(j, s, observer, slot, case) for case in CASES}
        if stats:
            assert stats == result
        stats = result
        assert len(observer.transfers) == sum(r['uploads'] for r in result.values())
        slots.append(dict(slot=slot + 1, code=CODES[slot], payload_sha256=sha(j.frames[0][2]),
                          consumers=len(observer.consumers), transfers=len(observer.transfers)))
        print('Verified slot', slot + 1, file=sys.stderr, flush=True)
        del j, observer
        gc.collect()
    assert original == versions()
    totals = {case: {name: count*len(slots) for name, count in row.items()
                     if name != 'write_at'} for case, row in stats.items()}
    return dict(**original, route=1, parameter=21, revision=2, format=8,
                source_bin=sha(raw), profile_sha256=PROFILE_SHA, cp_source_sha256=sha(s.cp),
                ap_code_sha256=ap_hash, ap_output_sha256=sha(actual),
                ack_bytes=len(ack.code), ack_sha256=sha(ack.code),
                client_bytes=len(s.client), client_sha256=sha(s.client),
                slots=slots, per_slot=stats, totals=totals, host_controlled_schedule=True,
                fresh_private_receiver_each_trial=True, cpu_serial_continuous_within_slot=True,
                host_supplied_launch=True, synthetic_capability=True, hardware=False,
                camera_io=False, physical_isp_ack=False, physical_bandwidth=False,
                primary_junit=False, installable=False)


if __name__ == '__main__':
    with TemporaryDirectory() as directory:
        print(json.dumps(run(Path(directory)), sort_keys=True, indent=2))

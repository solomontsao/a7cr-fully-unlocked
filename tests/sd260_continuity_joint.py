"""Cross-component, interpreter-only exercise of the strict R2 colour path.

The only transport here is a local pair of nonblocking Unix datagram
sockets exchanging independently framed application packets. Host file and timing support and all incomplete services are explicit.
Neither the loaded image nor any per-interpreter service address is exported.
"""
import os
import struct
from pathlib import Path
from types import FunctionType
from unittest.mock import patch

import sd260_async_support as video
import sd260_consumers_support as receivers
import sd260_continuity_ipc as transport
from sd260_continuity_isp_support import linked, DeferredSink, cpu
from sd260_route1_profile import initialize
from sd260_route1_support import Route1Session, ROUTE, COMMIT, SAVED, PUB, stages, busy
from sd260_session import window, sha
from test_sd260_continuity_sdk import build
from test_native_cp_hot_init import START, cold_prefix
from test_sd_native_transaction import CP


def bridge(folder):
    """Build both sides of an explicitly interpreter-only receiver call.

    Keep the CP receipt core in its existing interval. Its immutable all-zero
    test still checks the full range, now in reverse word order. The optional
    service and its conditional reuse rules live on the separately budgeted
    laboratory processor page. Neither is placed into an application gap.
    """
    judge = Path(__file__).with_name('sd260_continuity_judge.c')
    code, _, entries = linked(folder, adapter=judge)
    assert len(code) <= 4096
    original = Path(cpu.__file__).with_suffix('.c').read_bytes()
    assert sha(original) == 'a46db13a748b819115c53058b0686ff18ef393c656edb73b49f5f7b9deae208c'
    fragment = original.decode('utf-8')
    for prev, new in (
        ('static volatile struct receipt *channel(', 'static __attribute__((noinline)) volatile struct receipt *channel('),
        ('for (u32 i=0;i<0x11280u/4;i++) if (p[i]) return 0;',
         'for (u32 i=0x11280u/4;i;i--) if (p[i-1]) return 0;')):
        assert fragment.count(prev) == 1
        fragment = fragment.replace(prev, new)
    wrapper = Path(__file__).with_name('sd260_continuity_cpu.c').read_text(encoding='utf-8')
    include = '#include "cp_publication_ack.c"'
    assert wrapper.count(include) == 1
    source = folder/'continuity_cpu.c'
    text = ('#define R2_RECEIVER_LAB 1\n#define LAB_REUSE %du\n#define LAB_FINISH %du\n' %
            (entries['lab_reuse'], entries['lab_finish']) + wrapper.replace(include, fragment))
    source.write_bytes(text.encode('utf-8'))
    return code, source, entries


def components(folder):
    folder.mkdir(exist_ok=True, parents=True)
    code, source, entries = bridge(folder)
    with patch.object(cpu, '__file__', str(source.with_suffix('.py'))):
        s = Route1Session(Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes())
    s.client, s.client_entries = code, entries
    ack = s.bundle.images['ack']
    assert ack.base + len(ack.code) <= s.bundle.images['route1_adapters'].base
    assert ack.source_sha256 == sha(source.read_bytes())
    assert s.bundle.report['upload_policy']['hardware_ack_source'] is None
    assert not s.bundle.report['installable']
    return s, build(folder/'ap')


def _bind(original, **replace):
    """Private globals only, preserving all the original function bodies."""
    local = FunctionType(original.__code__, dict(original.__globals__, **replace),
                        original.__name__, original.__defaults__, original.__closure__)
    local.__kwdefaults__ = original.__kwdefaults__
    return local


def _continue_prefix(m, site, stop):
    # The first guarded entry has already executed on THIS cpu from ho_enter.
    # A second cold prologue would be a forbidden duplicate startup.
    if site == 0x4B6E10:
        assert stop == 0x4B6E14 and m.read32(START) == 1
        assert m.ipc_receiver.state()[0] == transport.ENTERING
        assert m.ipc_receiver.calls.count('ho_enter') == 1
        return
    return cold_prefix(m, site, stop)


def load_route_controls(m):
    """Load the two UC2 records identified in the continuous reset trace.

    The compact harness supplies a single caller. The native BK4 decoder
    reads both complete records. The addresses and bytes of the resulting
    clock and lens-control fields are independently checked here.
    """
    from sd260_route1_profile import profile
    backup, old = profile(), m.read32(0x1A7D60C)
    src = 0x32000000
    assert m.u.mem_read(src, len(backup)) == backup
    assert m.kernel.call(0x55E1B4, src) == 0
    rows = []
    for key, start, offset in ((0x300AF, 0x1AC4268, 0x32E70),
                               (0x1250006, 0x1210300, 0x74F84)):
        data = backup[offset:offset+256]
        size, check = (256, 1) if key == 0x300AF else (0, 0)
        assert m.kernel.call(0xBE8F8A, key, start, size, check) == len(data)
        assert m.u.mem_read(start, len(data)) == data
        rows.append((key, start, len(data), sha(data)))
    assert m.kernel.call(0x55E1B4, old) == 0
    assert m.u.mem_read(0x1AC4290, 1)[0] == 60
    assert m.u.mem_read(0x1210390, 2) == b'\xff\xff'
    return rows


def _from_accepted(s, actual, raw, route, slot, parameter, loader, setup):
    # Follow sd260_async_support.start through the same native rings. The
    # route-three fixture's notification count does not apply to route one.
    prepare = _bind(video.prepare_comparator, cold_prefix=_continue_prefix)
    j = video.JointFrames(s.cp, s.bundle, sd_bin=raw, ap_window=window(actual),
                          machine_factory=loader, preloaded=True)
    m = j.machine
    m.extra_messages = []
    m.fixture['slot'] = slot
    setup(m)
    m.init_rings()
    assert not m.incoming and len(m.records) == 2
    if parameter == 21:
        video.install_profile21(m)
        video.profile_inputs(m, video.MASTER, video.SNAPSHOT)
    j.pool.call(0xADB6A2)
    request = prepare(m)
    receivers.tick(m, 0x1357)
    assert not m.read32(request) and m.state()['source_phase'] == 2
    assert len(m.sent) == 6
    m.run_task(video.PARENT)
    assert m.taken == m.sent[:1]
    assert len(m.sent) == 14 and m.state()['epoch'] == 1
    count = 5 if route == 1 else 4
    assert len({p for p, _ in m.extra_messages}) == len(m.extra_messages) == count
    assert all((tid, ident, lr, len(raw), state) == (147, 0x807A0020, 0xA48CEB, 20, 'queued')
               for tid, ident, lr, _, raw, state in m.notices)
    m.watch_messages()
    return j


def _workers(m, route, cancel):
    # Publication is a different event from worker completion. The second
    # comparator can send an extra message to the native task 99 on route 1.
    resume = m.run_task(video.GAMMA, stop=0x351788)
    assert m.state()['gamma'] == 3 and m.state()['colour'] == 2
    if cancel:
        assert m.call('nl_cancel', 1) == 1 and not m.call('nl_retire', 1)
    for i in range(3, 10):
        m.run_task(video.COLOUR if i == 5 else video.AUXILIARY[i][0])
        m.watch_messages()
    assert m.state()['gamma'] == 3 and m.state()['colour'] == 4
    resume()
    m.watch_messages()
    assert m.state()['gamma'] == m.state()['colour'] == 4
    for i in (1, 2, 4, 3, 5):
        if i == 3:
            video.external_event(m, 0xE0040)
        m.run_task(video.PARENT if i < 4 else video.SECONDARY)
    assert not m.state()['source_aux'] and m.read32(0x30640390+12) & 0x100
    video.external_event(m, 0x1000000)
    receivers.tick(m, 0x1359)
    assert len(m.sent) == 15 + (route == 1)
    if route == 1:
        obj = m.queue99
        assert obj == 0x18B6E48
        assert struct.unpack('<7I', m.sent[14][1]) == (
            0x870A91, 0, 0x3BC65D, 0, 0, 0x18BC110, 0)
        assert m.read32(obj+20) == 99 and m.read32(obj+24) == 34
        assert m.sent[14][0] == 34 and m.ring(34)[-1] == 1
        m.activate(99, obj)
        m.arm(99, obj)
        m.run_task(obj)
        assert m.taken[-1] == m.sent[14] and not m.ring(34)[-1]


def schedule(s, machine, *, route, parameter, slot, final_ack, cancel=False):
    assert parameter in (0, 21) and route in (1, 3) and 0 <= slot < 6
    actual = bytes(machine.files[CP].data)
    raw = machine.frozen.raw
    s.verify(actual, raw)
    report = dict(route=route, slot=slot+1, parameter=parameter,
                  final_ack=final_ack, ap_output=sha(actual), source=sha(raw),
                  cp_isp_controller=sha(s.client), ack=sha(s.bundle.images['ack'].code),
                  ap=machine.code['sha256'])
    from tools.native_recipe.continuity_video_notices import NotificationQueues

    class Ready(receivers.Consumers):
        ready = True
        notification_queues = None

        def _code(self, u, pc, width, arg):
            if pc == video.SEND and u.reg_read(self.a.UC_ARM_REG_R0) == 34:
                assert route == 1 and u.reg_read(self.a.UC_ARM_REG_LR) == 0x51016B
                self.queue99 = u.reg_read(self.a.UC_ARM_REG_R9)
            if self.notification_queues is not None:
                self.notification_queues.observe(pc)
            if pc == 0x4D7342:
                assert route == 1 and self.read32(0x1A695AC) == 12000
                report.setdefault('timing_after', []).append(self.read32(0x1A695AC))
            return super()._code(u, pc, width, arg)

    loader = transport.link_loader(s, machine, report, route=route, final_ack=final_ack, base=Ready)

    def setup(m):
        m.notification_queues = NotificationQueues(m)
        video._initialize(m)
        if route == 1:
            report['profile'] = initialize(m, s.cp)
            report['timing_inputs'] = load_route_controls(m)
        assert m.read32(ROUTE) == route

    j = _from_accepted(s, actual, raw, route, slot, parameter, loader, setup)
    m = j.machine
    assert m.read32(START) == 6
    assert m.ipc_receiver.state() == (transport.ENTERING, transport.FREE, transport.NONE, 12)
    assert m.read32(ROUTE) == route and m.state()['epoch'] == 1
    _workers(m, route, cancel)
    assert m.parameters[-16:] == [parameter]*16
    assert report.get('timing_after', []) == ([12000] if route == 1 else [])
    report.update(native_parent_notices=len(m.extra_messages),
                  task99_received=sum(1 for h, _ in m.taken if h == 34),
                  session_control=sha(bytes(m.u.mem_read(transport.STATE, transport.STATE_SIZE))))
    report['initial_stages'] = stages(m)
    report['first_epoch'] = m.state()['epoch']
    report['guard_steps'] = m.read32(START)
    return j, report


def video_cycle(j, s, report, *, condition, epoch=1, parked=True):
    """Consume the actual published frame, including the original POST return."""
    from unicorn import UC_HOOK_CODE
    from sd260_native_queue_support import DispatchTrace, descriptor, inventory, producers
    from test_native_cp_companions import POST
    from test_sd260_continuity_video import finish_post
    from tools.native_recipe.continuity_video import arm_receivers, REQUEST, ORDER, MigrationSchedule
    from tools.native_recipe.cp_publication_ack_probe import ACK, PRIMARY

    m = j.machine
    snapshot = receivers.collect(j, epoch=epoch)
    frame, published, payload, ptr = j.frames[-1]
    assert published == epoch and m.read32(PUB+52) == epoch
    assert bytes(m.u.mem_read(snapshot, len(payload))) == payload
    assert not m.read32(SAVED) and not any(busy(m))
    arm_receivers(m)
    assert len(m.starts) == len(set(m.starts)) == 17 + (report['route'] == 1)
    assert len(m.control) == len(m.activations) == len(m.starts)
    before = m.bindings()
    trace = DispatchTrace(j)
    sink = DeferredSink(m.u, s, enabled=condition != 'absent')
    scheduler = MigrationSchedule(m)
    uses, locations = [], []

    def received(u, pc, size, unused):
        if trace.entered[-1][2] != PRIMARY:
            return
        index = len(uses) + 1
        uploads = len(trace.observer.transfers)
        assert sum(uses) <= uploads <= sum(uses)+1
        sent = uploads != sum(uses)
        assert sink.consume(0, payload, sent) == payload
        uses.append(int(sent))
        if sent:
            locations.append(index)
        if condition == 'reset' and index == 5:
            sink.reset_all()
        elif condition == 'loss' and index == 5:
            sink.drop(0)
        elif condition == 'every-loss':
            sink.drop(0)

    hook = m.u.hook_add(UC_HOOK_CODE, received, begin=0xB29134, end=0xB29134)
    m.u.ctl_flush_tb()
    try:
        producers(m, frame)
        nodes, free = inventory(m)
        plan = [descriptor(m, n) for n in nodes]
        assert len(nodes) == 12
        m.run_task(POST, stop=REQUEST)
        assert m.state()['source_lease'] and m.read32(PUB+60)
        assert trace.entered == plan and len(trace.returned) == 12
        expected = {'stable': [1], 'loss': [1, 6], 'reset': [1, 6],
                    'absent': list(range(1, 11)), 'every-loss': list(range(1, 11))}[condition]
        if epoch > 1:
            expected = list(range(1, 11))
        assert locations == expected and len(uses) == 10, (condition, epoch, locations, sink.counters())
        assert sink.written == len(locations)*1620
        rows = scheduler.run(parked=parked)
        assert scheduler.blocks_observed == (list(ORDER) if parked else [])
        assert [row[0] for row in rows] == list(ORDER)
        assert [x[:3] for x in rows if x[1] != x[2]] == [(94, 1, 4), (168, 1, 4)]
        finish_post(m)
        assert len(trace.released) == 12 and inventory(m) == ([], nodes[::-1]+free)
        assert trace.affinity == [(tid, 0) for tid in ORDER]
        assert len(m.sent) == len(m.taken) == len(m.task_runs)
        assert not m.state()['source_lease'] and not m.read32(PUB+60) and not m.read32(ACK+52)
        assert m.u.mem_read(ptr, len(payload)) == payload
        assert not m.pending and not m.receiver and m.task is None
        assert len(m.records) == 2 and not m.incoming
        assert set(m.starts) == set(m.contexts)
        for q in video.QUEUES:
            h = m.read32(q+24)
            assert [r for r in m.sent if r[0] == h] == [r for r in m.taken if r[0] == h]
            m.poll_empty(q)
        assert not any(m.ring(h)[-1] for h in range(1, 91))
        assert not m.notification_accesses
        queues = m.notification_queues
        queues.verify()
        assert not queues.pending
        assert len(m.notices) == len(m.in_flight) == sum(map(len, queues.handles.values()))
        assert not m.after_handoff
        assert all(bytes(m.u.mem_read(p,len(b))) == b for _,_,_,p,b,_ in m.notices)
        j.verify_retained()
        report.update(isp_model=condition, isp_bytes=sink.counters(), write_at=locations,
                      endpoint_verified=False, external_notification_consumed=False,
                      external_pending=len(m.in_flight), external_bytes=sum(m.in_flight.values()),
                      native_queues=True, parked=parked, actual_services=False,
                      hardware_latch=False, physical_traffic=False, physical_multicore=False,
                      application_sends=len(m.sent), returned=len(m.task_runs),
                      guard_code_bytes=len(s.bundle.images['ack'].code),
                      isp_test_code_bytes=len(s.client), frame_sha256=sha(payload),
                      ready_receivers=len(m.starts), affinity=rows,
                      before=before, after=m.bindings(), consumer_count=len(uses),
                      post_nodes=len(nodes), list_returned=len(trace.released),
                      post_returned=True, source_lease=m.state()['source_lease'],
                      epoch=m.read32(PUB+52), busy=busy(m), saved=m.read32(SAVED))
        return report
    finally:
        m.u.hook_del(hook)
        sink.close()
        scheduler.close()
        trace.close()


def check_outputs(j, report, raw):
    """Original workers run with the same external comparator resource input."""
    from sd260_route1_oracle import compare, reference
    m = j.machine
    slot, parameter = report['slot']-1, report['parameter']
    oracle, _ = reference(j, slot)
    # Matches test_native_cp_irq_schedule.prepare_comparator. Zeroed
    # optional lens inputs are shared, never table selectors or outputs.
    assert m.read32(0x18BC1D0) == 0x31D00000
    assert not any(m.u.mem_read(0x31D00000, 4096))
    assert oracle.read32(0x18BC1D0) == 0
    oracle.u.mem_map(0x31D00000, 4096)
    oracle.write32(0x18BC1D0, 0x31D00000)
    result = compare(j, raw, slot, parameter)
    report.update(oracle=result, comparator_resource='zero-page')
    return result


def recover_native(j, report):
    """Drain a revoked generation and replay stale work through the real rings."""
    from tools.native_recipe.cp_publication_ack_probe import ACK
    m = j.machine
    prior = m.state()
    assert prior['epoch'] == prior['failed'] == prior['recovery_queued_epoch'] == 1
    assert not m.read32(PUB+52) and not m.read32(ACK)
    expected_base = len(m.sent)
    assert m.sent[-1][0] == m.read32(video.PARENT+24)
    m.run_task(video.PARENT)
    assert m.state()['native_only'] == 1 and m.state()['epoch'] == 2
    for i, (q, item, old) in enumerate(((video.GAMMA, 'gamma', 6), (video.COLOUR, 'colour', 9))):
        assert m.replay(q, old) == 1
        m.run_task(q)
        assert m.taken[-1] == m.sent[expected_base+i] and m.state()[item] == 4
        before = m.state()
        m.run_task(q)
        assert m.taken[-1] == m.sent[old]
        assert m.state() == dict(before, rejected_callbacks=i+1)
        assert not m.read32(PUB+52)
    assert stages(m) == [6, 6, 0, 6, 6] and not any(busy(m))
    video.external_event(m, 0x1000100)
    receivers.tick(m, 0x135A)
    assert m.sent[-1][0] == m.read32(video.COLLECTOR+24)
    report.update(retry_stages=stages(m), stale_callbacks=m.state()['rejected_callbacks'],
                  rejected_epoch=prior['epoch'], native_retry_epoch=m.state()['epoch'])

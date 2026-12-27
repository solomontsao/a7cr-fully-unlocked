"""Single-processor CP replay with command delivery after original startup.

The scheduler supplies CP services, task order, an external tick and empty
lens input. The CP selector comes exclusively from the received application
packet. It must pass the original dispatcher and reach the new snapshot.
"""
from copy import copy
import struct

import sd260_continuity_joint as joint
import sd260_firstframe_colour_joint as integrated
from sd260_firstframe_flow import Exchange
from sd260_firstframe_native import ColourMode, FIELD
from sd260_session import sha, window
from test_native_cp_irq_schedule import (CALLS, COMPARATOR, TIMER, OWNER, SNAPSHOT, cold_prefix)
from test_native_cp_hot_init import START
from test_sd_native_transaction import CP
from tools.native_recipe.continuity_video_notices import NotificationQueues
from tools.native_recipe.cp_pack import CP_BASE

video = joint.video


def _prepare(m):
    """Use the same comparator fixture, with the old forced marker removed."""
    from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_READ
    a, u = m.a, m.u
    stops = (0x4B6E14, 0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136)
    for site, stop in zip((0x4B6E10, *CALLS[0][:-1]), stops, strict=True):
        cold_prefix(m, site, stop)
    # Supply the usual initial unselected input. Only the original packet
    # dispatcher may produce the experimental marker in this run.
    upstream = bytes(u.mem_read(SNAPSHOT, 0xD64))
    u.mem_write(0x1659720, upstream)
    u.mem_write(0x1A51854, upstream[6:8]+upstream[10:12])
    request = m.read32(OWNER+4)
    assert m.read32(request) == 0x1357
    u.mem_write(request+0x38, bytes([m.read32(request+0x18)]))
    offsets = (4, 8, 12, 16, 32, 64, 0xB8, 0xBC, 0xC4, 0x110, 0x114, 0x118, 0x11C)
    m.mmio_registers.update({0xF4830000+i: 0 for i in offsets})
    m.mmio_registers[0xF5410800] = 0
    u.mem_map(0xF5411000, 4096)

    def storage(cpu, access, address, size, value, data):
        assert access == UC_MEM_READ and size == 4
        assert address in (0xF5411410, 0xF5411414, 0xF5411418)

    u.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, storage, begin=0xF5411000, end=0xF5411FFF)
    m.call(0x7A7532, COMPARATOR, 0, 0)
    u.reg_write(a.UC_ARM_REG_SP, 0x300FC000)
    u.reg_write(a.UC_ARM_REG_R4, 0)
    u.emu_start(0x4B7481, 0x4B74A6, count=20000)
    assert u.reg_read(a.UC_ARM_REG_PC) == 0x4B74A6
    m.call(0x7A7532, TIMER, 0, 1)
    # Zeroed input parameter page for the comparator's optional resource.
    u.mem_map(0x31D00000, 4096)
    m.write32(0x18BC1D0, 0x31D00000)
    assert m.read32(START) == 6
    # The old fixture can contain 249 as its previous selection, which
    # would make slot one indistinguishable from a no-op. Use an independent
    # ordinary command for the prior stock selection in all six cases.
    from sd260_firstframe_osal import ColourApp, inputs
    api, versions = inputs()
    stock = ColourApp(api)
    exchange = m.exchange
    try:
        stock.load_app(versions['253'].read_bytes())
        previous = stock.colour(0, 0, exchange.serial - 1)
    finally:
        stock.close()
    cp = ColourMode(u)
    try:
        assert cp.dispatch(previous) == 0
        m.before_selector = m.read32(FIELD)
        assert m.before_selector == 0
        message = exchange.offer_after_start(m.read32(START))
        marker = cp.dispatch(message)
        assert cp.history == [(exchange.serial-1, 0), (exchange.serial, 249 + m.fixture['slot'])]
        exchange.accepted(message, marker, cp.native_return)
    finally:
        cp.close()
    assert m.read32(FIELD) == marker
    return request



def schedule(parts, machine, *, route, slot, parameter, condition, cancel=False):
    s = parts[0]
    assert route in (1, 3) and 0 <= slot < 6 and parameter in (0, 21)
    actual, raw = bytes(machine.files[CP].data), machine.frozen.raw
    s.verify(actual, raw)
    report = dict(route=route, slot=slot+1, parameter=parameter, ap_output=sha(actual),
                  source=sha(raw), ap=machine.code['sha256'], cp_isp_controller=sha(s.client),
                  scheduler='controlled', camera_io=False, physical_completion=False,
                  continuous_reset=False, queue_transport='host-to-dispatch', installable=False)

    class Loaded(joint.receivers.Consumers):
        ready = True
        notification_queues = None

        def _load_initial(self, cp, lifecycle, parent_guard, patches):
            assert cp is s.cp and lifecycle is s.bundle.images['lifecycle']
            assert not any(self.u.mem_read(CP_BASE, 16))
            self.u.mem_write(CP_BASE, actual)
            assert not self.read32(START)
            self.exchange = Exchange(machine, self.u, slot=slot)
            self.write32(joint.ROUTE, route)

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

    j = video.JointFrames(s.cp, s.bundle, sd_bin=raw, ap_window=window(actual),
                          machine_factory=Loaded, preloaded=True)
    m = j.machine
    m.extra_messages = []
    m.fixture['slot'] = slot
    m.notification_queues = NotificationQueues(m)
    video._initialize(m)
    if route == 1:
        joint.initialize(m, s.cp)
        joint.load_route_controls(m)
    assert m.read32(joint.ROUTE) == route
    m.init_rings()
    assert not m.incoming and len(m.records) == 2
    if parameter == 21:
        video.install_profile21(m)
        video.profile_inputs(m, video.MASTER, video.SNAPSHOT)
    j.pool.call(0xADB6A2)
    request = _prepare(m)
    joint.receivers.tick(m, 0x1357)
    assert not m.read32(request) and m.state()['source_phase'] == 2
    assert len(m.sent) == 6
    m.run_task(video.PARENT)
    assert m.taken == m.sent[:1] and len(m.sent) == 14 and m.state()['epoch'] == 1
    assert len(m.extra_messages) == (5 if route == 1 else 4)
    assert m.read32(SNAPSHOT+0x964) == 249+slot
    assert m.read32(START) == 6
    report['marker'] = [m.before_selector, m.read32(FIELD), m.read32(SNAPSHOT+0x964)]
    m.watch_messages()
    joint._workers(m, route, cancel)
    assert m.parameters[-16:] == [parameter]*16
    report.update(initial_stages=joint.stages(m), guard_steps=m.read32(START))
    assert report.get('timing_after', []) == ([12000] if route == 1 else [])
    from sd260_firstframe_post import CLOSED, UNCERTAIN
    from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle
    policy = m.read32(joint.COMMIT+32)
    assert policy in (2,4) and policy == j.expected_modes[slot]
    report['policy'] = policy
    if cancel:
        joint.recover_native(j, report)
        assert m.exchange.receipt is None and m.state()['native_only']
        joint.video_cycle(j, s, report, condition='absent', epoch=2)
        assert report['epoch'] == 2 and report['post_returned'] and not report['source_lease']
        assert j.frames[-1][2] == compact_expansion_oracle(j.cp, j.native)
        assert m.exchange.rx.step(CLOSED, 6) == (CLOSED, None)
        assert m.exchange.tx.poll(None, 64) == UNCERTAIN
        report['exchange'] = m.exchange.close()
        return j, report
    if policy == 4:
        reference_bank = joint.check_outputs(j, report, raw)
        assert reference_bank['matrix_and_cc1_in_full_colour_bank']
        assert [reference_bank[k+'_bytes'] for k in ('gamma','colour','expanded','sealed')] == [
            2708,6652,1620,1620]
    # The older video fixture expects an active grid for every generation
    # except an automatic retry. An explicit RESET has its own policy (2).
    # Give the reference calculation its declared native input in that case.
    # This changes no CPU data, source BIN, expected output or sender packet.
    frame_reference = j
    if policy == 2:
        assert not any(j.grids[slot])
        frame_reference = copy(j)
        frame_reference.grids = [j.native for _ in j.grids]
    reference = compact_expansion_oracle(j.cp, j.native if policy == 2 else j.grids[slot])
    assert report['initial_stages'] == ([6,6,0,6,6] if policy == 2 else [1,1,0,1,1])
    result = integrated.video_cycle(frame_reference, s, report, condition=condition)
    assert j.pool.payload(j.first_frame) == j.frames[-1][2] == reference
    result['native_reference'] = policy == 2
    assert result['source_lease'] == 0 and result['epoch'] == 1
    assert result['post_returned'] and result['consumer_count'] == 10
    assert m.read32(joint.PUB+52) == j.frames[-1][1] == 1
    if route==1 and policy==4:
        from sd260_firstframe_progress import observe_paused
        evidence=observe_paused(m.exchange,s,action=4)
        assert evidence['actual_sha256']==sha(j.frames[-1][2])
        assert m.exchange.receipt is None and not evidence['final_completion']
        result['post_diagnostic']=evidence
    m.exchange.returned(m.read32(joint.PUB+52), j.frames[-1][1])
    result['exchange'] = m.exchange.close()
    return j, result

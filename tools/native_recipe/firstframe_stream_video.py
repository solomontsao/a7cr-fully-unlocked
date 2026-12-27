"""Read-only application fixture at the CP notification sender.

The original sender prepares a request. Stop before the platform routine.
Separately exercise its *caller* with declared return values and optional
software callback inputs. No hardware handler runs, no payload is sent,
and no peripheral response or remote ownership transfer is inferred.
"""
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE

from .continuity_video import SWITCH, TABLE, words
from .continuity_video_sender import run_sender, SUBMIT

PREPARE, BEFORE_CACHE, PLATFORM = 0xBEE462, 0xBEE4D2, 0x56D1DC
CALLBACK, SIGNAL, WAIT, KERNEL_WAIT = 0xBEE536, 0xBEF012, 0xBEEFB4, 0x5EA1B4
SCENARIOS = ("pending", "refused", "early-callback", "late-callback")


def inspect(schedule, response, external):
    if not __debug__ or response not in SCENARIOS:
        raise ValueError("An explicit software-only schedule and assertions are required")
    m, u, a = schedule.m, schedule.u, schedule.a
    k = m.kernel
    (head, queue), = m.notification_queues.handles.items()
    assert queue == [n[3] for n in m.notices] and len(queue) == 8
    assert m.read32(head) == queue[1]-64 and m.read32(head+4) == queue[-1]-64
    assert len(m.in_flight) == 8 and sum(m.in_flight.values()) == 536
    task = m.read32(TABLE + 4*(schedule.tid-1))
    assert schedule.tid == 195 and u.mem_read(task+12, 1) == b"\x01"
    args = words(m, u.reg_read(a.UC_ARM_REG_R0), 18)
    caller = u.reg_read(a.UC_ARM_REG_LR) & ~1
    assert args[:2] == (queue[0]-64, 0) and args[4::6] == (32, 4, 4)
    assert not any(args[5::6])
    for x in range(0, 18, 6):
        address, size = args[x], args[x+4]
        assert not any(address < p+n and p < address+size for p, n in m.in_flight.items())

    calls, touches, hooks = [], [], []
    def trace(cpu, pc, size, unused):
        calls.append((pc, cpu.reg_read(a.UC_ARM_REG_R0)))
    def body(cpu, kind, addr, size, value, unused):
        touches.append((kind, size))
    def callback():
        sender = u.context_save()
        try:
            if response == "late-callback":
                # A separate fixture context on the sender's logical CPU.
                # Never signal while retaining the parked task's CPU state.
                m.blocking = False
                u.context_restore(external)
            assert schedule.logical == 3 and k.call(callback_entry) == 0
        finally:
            u.context_restore(sender)

    previous = m.blocking
    try:
        for ptr, n in m.in_flight.items():
            hooks.append(u.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, body,
                                    begin=ptr, end=ptr+n-1))
        for pc in (CALLBACK, SIGNAL, WAIT, KERNEL_WAIT):
            hooks.append(u.hook_add(UC_HOOK_CODE, trace, begin=pc, end=pc))
        schedule.execute(SUBMIT | 1, PREPARE)
        table = schedule.execute(PREPARE | 1, BEFORE_CACHE)
        assert u.reg_read(a.UC_ARM_REG_R1) == 96
        descriptors = words(m, table, 24)
        for i, flag in enumerate((1, 1, 9)):
            row = args[i*6:i*6+6]
            assert descriptors[i*6:i*6+6] == (flag, row[4], *row[:4])
        assert descriptors[18:] == (6, 0, table, 0, 0, 0)
        request = schedule.execute(BEFORE_CACHE | 1, PLATFORM)
        callback_entry = m.read32(request+24)
        assert callback_entry == CALLBACK | 1
        assert words(m, request, 8) == (65536, 0, table, 0, 0, 0, callback_entry, 0)
        assert not calls and not touches

        # Model only the caller's branches, without executing the service.
        # A zero return is a declared unit-test input, never a receipt.
        returned = u.reg_read(a.UC_ARM_REG_LR)
        assert returned == 0xBEE517
        if response == "early-callback":
            callback()
        u.reg_write(a.UC_ARM_REG_R0, 0xFFFFFFFF if response == "refused" else 0)
        parked = response in ("pending", "late-callback")
        m.blocking = True
        schedule.execute(returned, SWITCH if parked else caller)
        if parked:
            assert u.mem_read(task+12, 1) != b"\x01"
        if response == "late-callback":
            callback()
            assert u.mem_read(task+12, 1) == b"\x01"
            schedule.select(schedule.logical, schedule.tid, task)
            schedule.execute(SWITCH, caller)
        flow = {
            "pending": [WAIT, KERNEL_WAIT],
            "refused": [SIGNAL, WAIT, KERNEL_WAIT],
            "early-callback": [CALLBACK, SIGNAL, WAIT, KERNEL_WAIT],
            "late-callback": [WAIT, KERNEL_WAIT, CALLBACK, SIGNAL],
        }
        assert [pc for pc, _ in calls] == flow[response], calls
        event = [v for pc, v in calls if pc == WAIT]
        assert len(event) == 1 and all(v == event[0] for pc, v in calls if pc == SIGNAL)
        assert m.read32(head) == queue[1]-64 and m.read32(head+4) == queue[-1]-64
        for addr, n in m.in_flight.items():
            assert m.allocations[addr]["state"] == "allocated"
            assert u.mem_read(addr, n) == next(item[4] for item in m.notices if item[3] == addr)
        assert len(m.in_flight) == 8 and not touches and not m.after_handoff
        labels = {WAIT:"wait", SIGNAL:"signal", KERNEL_WAIT:"kernel-wait", CALLBACK:"callback"}
        return dict(
            case=response, caller_input=-1 if response == "refused" else 0,
            logical_sender=schedule.tid, logical_cpu=schedule.logical,
            cross_cpu_callback=False, first_dequeued=1, remaining=7,
            body_sizes=[len(n[4]) for n in m.notices], body_accesses=len(touches),
            descriptor_bytes=len(descriptors)*4, segment_bytes=list(args[4::6]),
            events=[labels[pc] for pc, _ in calls], parked=parked,
            software_wait_returned=response != "pending", local_owners=len(m.in_flight),
            format=8, revision=2, callback_from_host="callback" in response,
            software_fixture=True, platform_service_executed=False,
            hardware_receipt=False, camera_io=False, peer_consumed=False,
            buffers_returned=False, installable=False)
    finally:
        m.blocking = previous
        for hook in hooks:
            u.hook_del(hook)

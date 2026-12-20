"""In-memory startup interleavings for the pinned v8 revision 2 colour worker.

The host chooses when a complete file is read and when to schedule the CP.
The six startup entry slices end at their original prologues or registration
target. Booting hardware and loading the file are outside this fixture.
"""
import gc
import json
import struct

from unicorn.arm64_const import UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0, UC_ARM64_REG_X30

from sd260_boot_support import TMP
from sd260_session import sha, window
from test_native_cp_hot_init import CALLS, REGISTER, START, check_restart, cold_prefix
from tools.native_recipe.cp_joint_frames_probe import DST
from tools.native_recipe.cp_publication import STATE_VA as PUB
from tools.native_recipe.cp_publication_ack import STATE as ACK, BYTES
from tools.native_recipe.cp_publication_ack_probe import (
    CHUNKS, HANDLE, PRIMARY, TARGETS, TransferObserver, configure,
)
from tools.native_recipe.cp_sd260_activation_probe import scheduled_slot
from tools.native_recipe.cp_upload_receipt_probe import GATE, UploadTrace, check_trace
from tools.sd_lut import diagnostics


def record(record_property, **details):
    details.update(camera_io=False, physical_isp=False, physical_boot_order=False,
                   host_scheduled=True, synthetic_capability=True)
    record_property('restart', json.dumps(details, sort_keys=True))


def native_reset_trace(trace, target, payload):
    """The native-only reset copies all words, without a managed ticket."""
    addresses = (target+off+i for off, length in CHUNKS for i in range(0, length, 4))
    writes = [(addr, 4, value) for addr, (value,) in
              zip(addresses, struct.iter_unpack('<I', payload), strict=True)]
    assert len(writes) == 405 and len(CHUNKS) == 8
    private = [e for e in trace.writes if ACK <= e[0] < ACK + BYTES]
    assert private == [(ACK+52, 4, 0), (ACK, 4, 0)]
    public = [e for e in trace.writes if not ACK <= e[0] < ACK + BYTES]
    assert public == [(target+GATE, 4, 0), (target+GATE, 4, 1), *writes, (target+GATE, 4, 0)]
    return dict(ticket=0, target=hex(target), cpu_lut_words=len(writes), cpu_lut_segments=len(CHUNKS),
                cpu_gate_values=[0, 1, 0], cpu_stores_match=True, payload_sha256=sha(payload),
                hardware_latch_confirmed=False, camera_io=False)


def first_frame(session, data, raw, *, parameter=21, after_load=None):
    """Load actual CP bytes before optional AP work, then drive the fifth slot."""
    j = session.start(data, raw)
    m = j.machine
    assert not m.read32(START)
    starts = (0x4B6E10, *CALLS[int(parameter == 0)])
    stops = (0x4B6E14, 0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136, REGISTER)
    for step, (entry, stop) in enumerate(zip(starts, stops, strict=True), 1):
        cold_prefix(m, entry, stop)
        assert m.read32(START) == step
        assert not m.read32(PUB+52) and not any(m.u.mem_read(ACK, BYTES))
        if step < 6:
            assert not m.admit()
    # The collector needs the actual table registration before invoking the
    # receiver. The fixture supplies unrelated service and peer responses.
    j.pool.call(0xADB6A2)
    if after_load:
        after_load()
    assert not m.read32(PUB+52) and not any(m.u.mem_read(ACK, BYTES))
    row = scheduled_slot(session.cp, session.bundle, 4, sd_bin=raw, ap_window=window(data),
                         parameter=parameter, joint=j, colour_first=parameter == 0)
    frame = j.first_frame
    epoch = j.pool.call('nf_frame_epoch', frame+DST)
    payload = j.pool.payload(frame)
    assert epoch == row['published_epoch'] == 1 and row['input_revision'] == 2
    assert row['apply_mask'] == 3 and row['first_error'] == 0
    assert row['frame_sha256'] == sha(payload) and not row['hardware_acceptance']
    j.frames.append((frame, epoch, payload, m.read32(frame+0x33F4)))
    _, _, _, snapshot = configure(j)
    observer = TransferObserver(m.kernel, session.bundle.images['ack'])
    trace = UploadTrace(m.u)
    target = TARGETS[0]
    receipts = []
    ack_epoch = 0 if row['full_reset'] else epoch
    try:
        m.write32(HANDLE+0x184, target)
        for attempt in (1, 2):
            if attempt == 2:
                # A duplicate startup must preserve the frame and the
                # prior receipt state, including a native-only reset.
                check_restart(j)
                assert m.read32(START) == 6 and m.read32(ACK) == ack_epoch
            trace.clear()
            m.kernel.call(PRIMARY, frame, 6)
            transfer = observer.assert_success(payload, target)
            assert transfer['payload'] == snapshot
            assert len(observer.transfers) == attempt and not observer.pending
            if row['full_reset']:
                assert transfer['ticket'] == 0 and not any(m.u.mem_read(ACK, BYTES))
                item = native_reset_trace(trace, target, payload)
            else:
                assert transfer['ticket'] == attempt
                item = check_trace(trace, target=target, source=snapshot, epoch=epoch,
                                   ticket=attempt, payload=payload)
            assert item['cpu_lut_words'] == 405 and item['cpu_lut_segments'] == 8
            assert item['payload_sha256'] == row['frame_sha256'] and not trace.reads
            assert not item['camera_io'] and not item['hardware_latch_confirmed']
            assert m.read32(ACK) == ack_epoch
            receipts.append(item)
        j.verify_retained()
    finally:
        trace.close()
    del j, m, trace, observer
    gc.collect()
    return dict(cp_sha256=sha(data), bin_sha256=sha(raw), slot=row['slot'],
                frame_sha256=row['frame_sha256'], parameter=parameter,
                full_reset=row['full_reset'], stages=row['stages'], receipts=receipts)


def reenter(m):
    """Both hooks return with original registers and without touching the worker."""
    assert m.state()['gate'] == 1 and m.created == [m.entry]
    before = m.state(), len(m.events), len(m.actions), dict(m.sd_handles), m.worker_runs
    for index in (0, 1):
        assert m.invoke_hook(index) == before[0]
        assert before == (m.state(), len(m.events), len(m.actions), m.sd_handles, m.worker_runs)
        assert m.created == [m.entry]


def park_sd(m, operation):
    """Withhold the SDK result at the first specified wrapper entry.

    Like FactoryMachine.run_created_worker, use the callback's separate stack.
    Only the hooks run during this pause. No synthetic timeout is delivered.
    """
    assert m.worker_runs == 0 and m.created == [m.entry] and m.paused is None
    assert not m.accelerate_crc
    m.worker_runs += 1
    cpu = m.uc
    cpu.reg_write(UC_ARM64_REG_X0, 0)
    cpu.reg_write(UC_ARM64_REG_SP, 0x24040000 - 16)
    cpu.reg_write(UC_ARM64_REG_X30, 0x30000000)
    address = m.symbols['a7cr_sd_'+operation] + m.slide
    cpu.emu_start(m.created[0], address, timeout=120_000_000)
    assert cpu.reg_read(UC_ARM64_REG_PC) == address and not m.crc_calls
    assert m.reg(0) == (1 if operation == 'read' else 2)
    parked = cpu.context_save()
    reenter(m)
    cpu.context_restore(parked)
    assert cpu.reg_read(UC_ARM64_REG_PC) == address
    return diagnostics.parse(m.files[TMP].data)


def resume_bin_read(m):
    """Let the same suspended callback finally receive the modeled SD result."""
    cpu = m.uc
    pc = cpu.reg_read(UC_ARM64_REG_PC)
    assert pc == m.symbols['a7cr_sd_read'] + m.slide
    cpu.emu_start(pc, 0x30000000, timeout=120_000_000)
    assert cpu.reg_read(UC_ARM64_REG_PC) == 0x30000000
    assert not m.crc_calls and not m.fds and not m.sd_handles
    assert m.usr_flags == m.initial_usr_flags
    assert m.worker_runs == 1
    reenter(m)
    return diagnostics.parse(m.files[TMP].data)

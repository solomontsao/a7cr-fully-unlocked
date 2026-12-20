"""By-value transport fixture between independent AP and CP emulators.

TEST_BASE, stack, end marker and buffers live only in the interpreter. The
host freezes the files, orders names, computes digests, observes fresh local
writes and supplies the boot identity. No shared RAM or platform IPC assumed.
"""
from dataclasses import dataclass
import gc
from hashlib import sha256
import json
import struct
from types import MappingProxyType
from zlib import crc32

import pytest
from unicorn import Uc, UC_ARCH_ARM, UC_ARCH_ARM64, UC_MODE_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn import arm_const as arm, arm64_const as a64

from sd260_boot_support import TMP
from sd260_session import sha, window
from test_native_cp_hot_init import START, REGISTER, CALLS, cold_prefix, check_restart
from test_sd_native_transaction import CP, durable
from tools.native_recipe.colour_handoff import TEST_BASE, build
from tools.native_recipe.cp_joint_frames_probe import DST, JointFrames
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_publication import STATE_VA as PUB
from tools.native_recipe.cp_publication_ack import BYTES
from tools.native_recipe.cp_publication_ack_probe import (
    ACK, CHUNKS, HANDLE, PRIMARY, TARGETS, TransferObserver, configure,
)
from tools.native_recipe.cp_sd260_activation_probe import scheduled_slot
from tools.native_recipe.cp_upload_receipt_probe import GATE, UploadTrace, check_trace
from tools.native_recipe.cp_workers_parent_probe import ParentMachine
from tools.sd_lut.runtime.factory_emulate import TRACE

STATE, KEY, PROOF, REF, MAIL, END = [TEST_BASE+i*4096 for i in (1, 2, 3, 4, 5, 6)]
STACK = TEST_BASE+0xfff0
MANIFEST_BYTES, OFFER_BYTES = 2676, 2688
WRONG_CALLER, SUCCESS, DECLINED, SPENT, PENDING = range(5)
RESULT = '/tmp/a7cr.sync2.result'


@pytest.fixture(scope='module')
def adapters(record_testsuite_property):
    ap, cp = build('AP'), build('CP')
    for name, obj in [('ap_handoff', ap), ('cp_handoff', cp)]:
        record_testsuite_property(name, json.dumps(obj.report(), sort_keys=True))
    return ap, cp


def evidence(record_property, **row):
    row.update(transport='host_copy', host_identity=True, host_manifest=True,
               camera_io=False, hardware_acceptance=False, full_os_boot=False,
               platform_ipc=False, installable=False)
    record_property('handoff', json.dumps(row, sort_keys=True))


@dataclass(frozen=True)
class Id:
    boot: int = 17
    owner: int = 3
    generation: int = 9

    def packed(self):
        return struct.pack('<3I', self.boot, self.owner, self.generation)


def names(m):
    table = m.languages
    languages = [table[i:i+42].split(b'\0')[0].decode('ascii') for i in range(0, len(table), 42)]
    icons = ['image_00_32_IPSX.uxc', 'image_01_32_IPSX.uxc']
    ordered = tuple('/usr/share/app/'+p for p in languages+icons)+(CP,)
    assert len(set(ordered)) == len(ordered) == 71
    return ordered


@dataclass(frozen=True, repr=False)
class Frozen:
    raw: bytes
    files: object
    paths: tuple

    def manifest(self, key):
        # The C checks use actual lengths, target count, BIN header and CRC.
        # A missing canonical name yields an empty item even if the count
        # stays 71 because an unrelated file appeared.
        items = [self.raw]+[self.files.get(p, b'') for p in self.paths]
        assert all(type(data) is bytes for data in items)
        result = key.packed()+struct.pack('<I64sI', len(self.files), self.raw[:64], crc32(self.raw))
        result += b''.join(struct.pack('<I', len(v))+sha256(v).digest() for v in items)
        assert len(result) == MANIFEST_BYTES
        return result

    @classmethod
    def freeze(cls, m, raw, files):
        return cls(raw, MappingProxyType(dict(files)), names(m))


def records(m, manifest):
    written = {e['path'] for e in m.events if e['op'] == 'after_write'}
    parts = []
    fresh = 0
    for i, (path, size) in enumerate(((TRACE, 64), (RESULT, 32), (TMP, 256))):
        raw = m.files[path].data if path in m.files else b''
        if path in written and len(raw) == size:
            fresh |= 1 << i
        parts.append(raw if len(raw) == size else bytes(size))
    data = struct.pack('<4I', fresh, len(m.fds)+len(m.sd_handles), m.initial_usr_flags, m.usr_flags)
    proof = data+b''.join(parts)+manifest
    assert len(proof) == 3044
    return proof


class Adapter:
    def __init__(self, image, key, cpu=None):
        self.image = image
        self.is_ap = 'ho_run' in image.entries
        if self.is_ap:
            self.u = cpu if cpu is not None else Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            self.r0, self.sp = a64.UC_ARM64_REG_X0, a64.UC_ARM64_REG_SP
            self.lr, self.pc = a64.UC_ARM64_REG_X30, a64.UC_ARM64_REG_PC
        else:
            self.u = cpu if cpu is not None else Uc(UC_ARCH_ARM, UC_MODE_THUMB)
            self.r0, self.sp = arm.UC_ARM_REG_R0, arm.UC_ARM_REG_SP
            self.lr, self.pc = arm.UC_ARM_REG_LR, arm.UC_ARM_REG_PC
        self.u.mem_map(TEST_BASE, 0x10000)
        self.u.mem_write(TEST_BASE, image.code)
        self.u.mem_write(STATE, key.packed())

    def flags(self):
        return struct.unpack('<3I', self.u.mem_read(STATE+12, 12))

    def call(self, name, key, *args, stop=END, stack=STACK):
        u = self.u
        u.mem_write(KEY, key.packed())
        for i, value in enumerate((STATE, KEY, *args)):
            u.reg_write(self.r0+i, value)
        u.reg_write(self.sp, stack)
        u.reg_write(self.lr, END+int(not self.is_ap))
        return self.drive(self.image.entries[name], stop, worker=name=='ho_run')

    def drive(self, start, stop=END, *, worker=False):
        if worker:
            self.u.emu_start(start, stop, timeout=120_000_000)
        else:
            self.u.emu_start(start, stop, count=1_000_000)
        assert self.u.reg_read(self.pc) == stop
        return self.u.reg_read(self.r0) if stop == END else None

    def publish(self, key, proof, reference):
        assert len(reference) == MANIFEST_BYTES and len(proof) == 3044
        self.u.mem_write(PROOF, proof)
        self.u.mem_write(REF, reference)
        self.u.mem_write(MAIL, bytes(OFFER_BYTES))
        status = self.call('ho_publish', key, PROOF, REF, MAIL)
        result = bytes(self.u.mem_read(MAIL, OFFER_BYTES))
        if status != SUCCESS:
            assert not any(result)
            return status, None
        return status, result

    def choose(self, key, packet, manifest):
        # A short/oversized read cannot supply the complete typed record.
        # Pass absence into C so the early decision is still consumed.
        incoming = packet is not None and len(packet) == OFFER_BYTES
        complete = manifest is not None and len(manifest) == MANIFEST_BYTES
        if incoming:
            self.u.mem_write(MAIL, packet)
        if complete:
            self.u.mem_write(REF, manifest)
        return self.call('ho_choose', key, MAIL if incoming else 0, REF if complete else 0)

    def enter(self, key, loaded, task, stop=END):
        assert len(loaded) == MANIFEST_BYTES
        self.u.mem_write(REF, loaded)
        return self.call('ho_enter', key, REF, task, stop=stop)


class Worker:
    """Run the callback the original AP factory actually queued."""
    def __init__(self, m, adapters, key=Id(), *, retry=False):
        self.m, self.key = m, key
        self.app = Adapter(adapters[0], key, m.uc)
        assert not m.accelerate_crc and not m.events and not m.worker_runs
        m.launch(retry=retry)
        self.worker, = m.created

        def observe(uc, pc, size, data):
            assert pc == self.worker and uc.reg_read(a64.UC_ARM64_REG_X0) == 0
            assert self.app.flags() == (1, 0, 0)
            m.worker_runs += 1
            assert m.worker_runs == 1

        m.uc.hook_add(UC_HOOK_CODE, observe, begin=self.worker, end=self.worker)

    def run(self, stop=END):
        result = self.app.call('ho_run', self.key, self.worker, stop=stop, stack=0x24040000-16)
        assert self.m.worker_runs == 1 and not self.m.crc_calls
        if stop == END:
            assert result == SUCCESS and self.app.flags() == (1, 1, 0)
        else:
            assert result is None and self.app.flags() == (1, 0, 0)

    def capture(self):
        frozen = Frozen.freeze(self.m, self.m.bin or b'', durable(self.m.files))
        proof = records(self.m, frozen.manifest(self.key))
        return frozen, proof


def reset_transfer(trace, target, payload):
    """Check the full native-only copy and the exact selected receipt slot."""
    slot = ACK+12*TARGETS.index(target)
    private = [e for e in trace.writes if ACK <= e[0] < ACK+BYTES]
    assert private == [(ACK+52, 4, 0), (slot, 4, 0)]
    public = [e for e in trace.writes if not ACK <= e[0] < ACK+BYTES]
    addresses = (target+off+i for off, size in CHUNKS for i in range(0, size, 4))
    stores = [(addr, 4, value) for addr, (value,) in
              zip(addresses, struct.iter_unpack('<I', payload), strict=True)]
    assert public == [(target+GATE, 4, 0), (target+GATE, 4, 1), *stores, (target+GATE, 4, 0)]
    return dict(ticket=0, target=hex(target), payload_sha256=sha(payload),
                cpu_lut_words=len(stores), cpu_lut_segments=len(CHUNKS), cpu_stores_match=True,
                cpu_gate_values=[0, 1, 0], hardware_latch_confirmed=False, camera_io=False)


def consume(session, adapters, key, packet, frozen, *, parameter=21):
    """Choose before loading, then run the original first entry via Thumb C.

    The loader, full-file readback and timing come from the host. No byte
    of the CP executable is supplied before the target decision succeeds.
    """
    actual = frozen.files[CP]
    raw = frozen.raw
    verified = frozen.manifest(key)

    class Loaded(ParentMachine):
        def _load_initial(self, cp, image, parent_guard, patches):
            assert cp is session.cp and image is session.bundle.images['lifecycle']
            self.reader = c = Adapter(adapters[1], key, self.u)
            assert not any(self.u.mem_read(CP_BASE, 16))
            assert c.choose(key, packet, verified) == SUCCESS
            assert c.flags() == (1, 1, 0)
            assert c.choose(key, None, None) == SPENT
            session.verify(actual, raw)
            self.u.mem_write(CP_BASE, actual)
            loaded = bytes(self.u.mem_read(CP_BASE, len(actual)))
            assert loaded == actual
            self.received = Frozen(raw, dict(frozen.files) | {CP: loaded},
                                   frozen.paths).manifest(key)

    j = JointFrames(session.cp, session.bundle, machine_factory=Loaded, sd_bin=raw,
                    ap_window=window(actual), preloaded=True)
    m = j.machine
    c = m.reader
    assert m.read32(START) == 0 and m.received == verified
    # This entry and its original prologue end are the two named boundaries
    # in test_native_cp_hot_init. No hardware initialization follows here.
    task = 0x4B6E10 | 1
    assert c.enter(key, m.received, task, stop=0x4B6E14) is None
    assert m.read32(START) == 1 and c.flags() == (1, 1, 1)
    assert c.enter(key, m.received, task) == SPENT
    stops = (0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136, REGISTER)
    for step, (site, stop) in enumerate(zip(CALLS[int(parameter == 0)], stops, strict=True), 2):
        assert not m.admit()
        cold_prefix(m, site, stop)
        assert m.read32(START) == step
        assert not m.read32(PUB+52) and not any(m.u.mem_read(ACK, BYTES))
    j.pool.call(0xADB6A2)
    row = scheduled_slot(session.cp, session.bundle, 4, sd_bin=raw, ap_window=window(actual),
                         parameter=parameter, joint=j)
    frame = j.first_frame
    epoch = j.pool.call('nf_frame_epoch', frame+DST)
    payload = j.pool.payload(frame)
    assert row['input_revision'] == 2 and epoch == row['published_epoch'] == 1
    assert row['apply_mask'] == 3 and not row['first_error']
    assert sha(payload) == row['frame_sha256'] and not row['hardware_acceptance']
    j.frames.append((frame, epoch, payload, m.read32(frame+0x33F4)))
    _, _, _, snapshot = configure(j)
    observer = TransferObserver(m.kernel, session.bundle.images['ack'])
    trace = UploadTrace(m.u)
    transfers = []
    try:
        for number, target in enumerate((*TARGETS, TARGETS[0]), 1):
            if number == 5:
                check_restart(j)
                assert m.read32(START) == 6 and c.flags() == (1, 1, 1)
            m.write32(HANDLE+0x184, target)
            trace.clear()
            m.kernel.call(PRIMARY, frame, 6)
            assert len(observer.transfers) == number and not observer.pending
            sent = observer.transfers[-1]
            assert sent['locks'] == sent['unlocks'] == 1 and not sent['status']
            assert sent['payload'] == snapshot and sent['target'] == target
            assert sent['gate_clear_before_finish'] and observer.payload(target) == payload
            if row['full_reset']:
                assert not sent['ticket'] and not any(m.u.mem_read(ACK, BYTES))
                item = reset_transfer(trace, target, payload)
            else:
                assert sent['ticket'] == number and m.read32(ACK+12*TARGETS.index(target)) == epoch
                item = check_trace(trace, target=target, source=snapshot, epoch=epoch,
                                   ticket=number, payload=payload)
            assert item['cpu_lut_words'] == 405 and item['cpu_lut_segments'] == 8
            assert item['payload_sha256'] == sha(payload) and not trace.reads
            transfers.append(item)
        j.verify_retained()
    finally:
        trace.close()
    del j, m, c, trace, observer
    gc.collect()
    return dict(slot=5, parameter=parameter, target_entry=True, cold_entry_slices=6,
                epoch=epoch, full_reset=row['full_reset'], stages=row['stages'],
                manifest_sha256=sha(verified), selected_sha256=sha(actual), bin_sha256=sha(raw),
                frame_sha256=sha(payload), uploads=transfers)

"""Drive one linked Thumb admission image on the same CPU as the route.

Events, identity, virtual file service, time and sender completion come from
the test. The C side implements dispatch, decision, expiry and cancellation.
"""
from functools import lru_cache
import socket
import struct
from types import FunctionType

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, arm_const as arm

from sd260_handoff import Frozen, MANIFEST_BYTES
from sd260_linked import BUFFER
from sd260_route1_support import Route1Session, ROUTE
from sd260_session import sha
from sd260_size_support import BoundTransport
from sd260_transport import BIND, WAIT, SEND, SENT, TIMEOUT, PARTS, SIZE
from test_native_cp_hot_init import CALLS, REGISTER, START, cold_prefix
from test_sd_native_transaction import CP
from tools.native_recipe.colour_handoff import TEST_BASE
from tools.native_recipe.continuity_ipc import build
from tools.native_recipe.cp_joint_frames_probe import JointFrames
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_publication_ack import BYTES
from tools.native_recipe.cp_publication_ack_probe import ACK

EMPTY, RX, TX, READY, LOADING, ENTERING, RETURNED, DRAINING, CLOSED, FOREIGN, SPENT = range(11)
FREE, ACK_LEASE, LOAD_LEASE = range(3)
NONE, PROTOCOL, EXPIRED, RESET, SEND_FAILED, MISMATCH = range(6)
STATE, EVENT, FRAME, REF, LOADED, END = (TEST_BASE + 4096 * i for i in (1, 3, 4, 5, 6, 7))
STACK = TEST_BASE + 0xfff0
TASK = 0x4B6E11
STATE_SIZE = 5456
CHOSEN, OUT = STATE + 44 + 24, STATE + 2768
MASK = (1 << 32) - 1
image = lru_cache(maxsize=1)(build)


class Endpoint:
    def __init__(self, key, cpu=None):
        self.key = key
        self.image = image()
        self.u = cpu if cpu is not None else Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.u.mem_map(TEST_BASE, 0x10000)
        self.u.mem_write(TEST_BASE, self.image.code)
        self.u.mem_write(STATE + STATE_SIZE, b'guard')
        self.calls = []
        self.hooks = []
        for name, address in self.image.entries.items():
            self.hooks.append(self.u.hook_add(UC_HOOK_CODE, self._observe, name,
                                             begin=address & ~1, end=address & ~1))

    def _observe(self, cpu, pc, size, name):
        self.calls.append(name)

    def close(self):
        for h in self.hooks:
            self.u.hook_del(h)
        self.hooks.clear()

    def state(self):
        return struct.unpack('<4I', self.u.mem_read(STATE, 16))

    @property
    def ack(self):
        assert self.state()[1] == ACK_LEASE
        return bytes(self.u.mem_read(OUT, 32))

    @property
    def chosen(self):
        assert self.state()[1] == LOAD_LEASE
        return bytes(self.u.mem_read(CHOSEN, MANIFEST_BYTES))

    def _call(self, name, now, *args, key=None, ordinal=0, stop=END):
        assert len(args) <= 2
        event = (key if key is not None else self.key).packed() + struct.pack('<2I', now & MASK, ordinal)
        u = self.u
        u.mem_write(EVENT, event)
        for i, value in enumerate((STATE, EVENT, *args)):
            u.reg_write(arm.UC_ARM_REG_R0 + i, value)
        u.reg_write(arm.UC_ARM_REG_SP, STACK)
        u.reg_write(arm.UC_ARM_REG_LR, END | 1)
        u.emu_start(self.image.entries['ci_' + name], stop, count=2000000)
        assert u.reg_read(arm.UC_ARM_REG_PC) == stop
        assert u.mem_read(STATE + STATE_SIZE, 5) == b'guard'
        if stop == END:
            assert u.reg_read(arm.UC_ARM_REG_SP) == STACK
            return u.reg_read(arm.UC_ARM_REG_R0)

    def begin(self, now, budget):
        return self._call('begin', now, budget)

    def tick(self, now, **kw):
        return self._call('tick', now, **kw)

    def stop(self, now, **kw):
        return self._call('stop', now, **kw)

    def receive(self, frame, now, **kw):
        assert len(frame) <= 4096
        if frame:
            self.u.mem_write(FRAME, frame)
        return self._call('receive', now, FRAME, len(frame), **kw)

    def sent(self, ordinal, now, accepted=1, **kw):
        return self._call('sent', now, accepted, ordinal=ordinal, **kw)

    def claim(self, frozen, now, task=TASK, **kw):
        if frozen is not None:
            assert len(frozen) == MANIFEST_BYTES
            self.u.mem_write(REF, frozen)
        return self._call('claim', now, REF if frozen is not None else 0, task, **kw)

    def loaded(self, loaded, now, ordinal=PARTS, **kw):
        if loaded is not None:
            assert len(loaded) == MANIFEST_BYTES
            self.u.mem_write(LOADED, loaded)
        return self._call('loaded', now, LOADED if loaded is not None else 0, ordinal=ordinal, **kw)


def transmit(machine, rx, *, final_ack):
    """Exercise the local completion contract over two nonblocking host sockets."""
    ap, cp = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with ap, cp:
        ap.setblocking(False)
        cp.setblocking(False)
        return _transfer(machine, rx, ap, cp, final_ack)


def _transfer(machine, rx, ap, cp, final_ack):
    assert final_ack in ('delivered', 'lost', 'late')
    assert machine.guard.returned and machine.frozen is not None
    tx = BoundTransport(machine)
    assert tx.u is machine.uc and rx.u is not tx.u
    assert tx.init(100, 60) == BIND and rx.begin(500, 60) == RX
    assert tx.call('bind', BUFFER + 5756, SIZE, 100) == SEND
    frames, acks = [], []
    for i in range(PARTS):
        status, frame = tx.emit(101 + i)
        assert status == WAIT and len(frame) == 256
        assert ap.send(frame) == len(frame)
        incoming = cp.recv(257)
        assert incoming == frame and rx.receive(incoming, 501 + i) == TX
        assert rx.state() == (TX, ACK_LEASE, NONE, i)
        ack = rx.ack
        frames.append(sha(frame))
        acks.append(sha(ack))
        final = i == PARTS - 1
        try:
            copied = cp.send(ack)
        except OSError:
            assert rx.sent(i, 501 + i, accepted=0) == CLOSED
            raise
        # Completion returns the local sender's buffer. Only ap.recv and
        # the AP entry's response count as the peer's observation.
        accepted = int(copied == len(ack) == 32)
        assert rx.sent(i, 501 + i, accepted=accepted) == (READY if final else RX)
        if final and final_ack != 'delivered':
            if final_ack == 'lost':
                # Drop after the successful local send, before AP input.
                assert ap.recv(33) == ack
            assert tx.call('tick', 160) == TIMEOUT
            if final_ack == 'late':
                from sd260_transport import SPENT as CT_SPENT
                delayed = ap.recv(33)
                assert delayed == ack and tx.feed(delayed, 161) == CT_SPENT
        else:
            received = ap.recv(33)
            assert received == ack and tx.feed(received, 101 + i) == (SENT if final else SEND)
    assert tx.state() == ((SENT, PARTS) if final_ack == 'delivered' else (TIMEOUT, PARTS - 1))
    assert rx.state() == (READY, FREE, NONE, PARTS)
    assert rx.calls.count('ct_take') == 1 and len(set(frames)) == len(set(acks)) == PARTS
    return dict(frames=frames, acks=acks, final_ack=final_ack,
                host_sockets='AF_UNIX/SOCK_DGRAM', nonblocking=True,
                local_tx_released=PARTS, ap_confirmed=tx.state()[1],
                ap_transport_status=tx.state()[0], ap_calls=tx.calls)


def link_loader(session, machine, report, *, route, final_ack, base):
    """Bind the same CP receiving and preloading path to a caller's machine.

    Pass route=None to leave the selected source route untouched. The first
    prologue is executed once. Callers supply the remaining cold slices.
    """
    assert route in (None, 1, 3)
    key, frozen = machine.identity, machine.frozen
    raw, actual = frozen.raw, bytes(machine.files[CP].data)
    assert actual == frozen.files[CP]
    report.update(cp_code=image().report(), cp_state_bytes=STATE_SIZE,
                  ap_output_sha256=sha(actual), bin_sha256=sha(raw), route=route,
                  cp_transport_reader_task_same_cpu=True,
                  same_ap_worker_publisher_transport_cpu=True, synthetic_capability=True,
                  host_transport=True, host_loader=True, host_clock=True, host_identity=True,
                  host_route=route is not None, platform_ipc=False, full_cold_boot=False,
                  task_returned=False, hardware_ack=False, camera_io=False, installable=False)

    class Linked(base):
        def _load_initial(self, cp, lifecycle, parent_guard, patches):
            assert cp is session.cp and lifecycle is session.bundle.images['lifecycle']
            c = self.ipc_receiver = Endpoint(key, self.u)
            assert not any(self.u.mem_read(CP_BASE, 16))
            report['transport'] = transmit(machine, c, final_ack=final_ack)
            manifest = frozen.manifest(key)
            assert c.claim(manifest, 513) == LOADING
            assert c.chosen == manifest and c.calls.count('ho_choose') == 1
            assert not any(self.u.mem_read(CP_BASE, 16))
            # Only the same local file service as the frozen baseline
            # loads executable memory. No queue event implies success.
            session.verify(actual, raw)
            self.u.mem_write(CP_BASE, actual)
            loaded = bytes(self.u.mem_read(CP_BASE, len(actual)))
            assert loaded == actual and self.read32(START) == 0
            checked = Frozen(raw, dict(frozen.files) | {CP: loaded}, frozen.paths)
            readback = checked.manifest(key)
            report['readback_sha256'] = sha(readback)
            assert c.loaded(readback, 514, stop=TASK & ~1) is None
            assert c.state() == (ENTERING, FREE, NONE, PARTS)
            assert c.calls.count('ho_enter') == 1 and self.read32(START) == 0
            self.ipc_pending = self.u.context_save()
            if route is not None:
                self.write32(ROUTE, route)
            report['route_at_entry'] = self.read32(ROUTE)

        def prepare_inner_route(self, **kwargs):
            if hasattr(self, 'ipc_pending'):
                c = self.ipc_receiver
                assert c.u is self.u and self.read32(START) == 0
                prior = self.u.context_save()
                self.u.context_restore(self.ipc_pending)
                del self.ipc_pending
                self.u.emu_start(TASK, 0x4B6E14, count=250000)
                assert self.u.reg_read(arm.UC_ARM_REG_PC) == 0x4B6E14
                assert self.read32(START) == 1
                assert c.loaded(None, 515) == SPENT
                assert c.claim(None, 515) == SPENT and c.begin(515, 60) == SPENT
                assert c.calls.count('ho_enter') == 1 and c.calls.count('ho_choose') == 1
                report['calls'] = list(c.calls)
                report['reader_phase'] = c.state()[0]
                c.close()
                self.u.context_restore(prior)
            return super().prepare_inner_route(**kwargs)

    return Linked


def start(session, machine, *, parameter=21, route=1, final_ack='delivered'):
    """Return a live Route1Session joint and evidence before the parent runs.

    The loaded program bytes are the AP transaction output. The existing
    fixture supplies the local file readback and an external route input.
    """
    assert parameter in (0, 21)
    raw, actual = machine.frozen.raw, bytes(machine.files[CP].data)
    report = dict(parameter=parameter)

    def frames(*args, machine_factory, **kw):
        linked = link_loader(session, machine, report, route=route,
                             final_ack=final_ack, base=machine_factory)
        return JointFrames(*args, machine_factory=linked, **kw)

    # Preserve the route fixture's actual service contracts in a private
    # namespace. No baseline module or global class is patched.
    original = Route1Session.start
    attach = FunctionType(original.__code__, dict(original.__globals__, JointFrames=frames),
                          original.__name__, original.__defaults__, original.__closure__)
    joint = attach(session, actual, raw, route=route)
    m = joint.machine
    assert m.read32(START) == 1
    sites = CALLS[int(parameter == 0)]
    stops = (0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136, REGISTER)
    for step, (site, stop) in enumerate(zip(sites, stops, strict=True), 2):
        assert not m.admit()
        cold_prefix(m, site, stop)
        assert m.read32(START) == step and not any(m.u.mem_read(ACK, BYTES))
    report['colour_entry_slices'] = m.read32(START)
    report['route_precondition'] = m.route_precondition
    report['reader_phase'] = m.ipc_receiver.state()[0]
    assert m.ipc_receiver.state() == (ENTERING, FREE, NONE, PARTS)
    return joint, report

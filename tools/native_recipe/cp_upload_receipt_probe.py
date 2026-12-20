"""Read-only trace of *issued CPU stores* in the offline R2 interpreter.

This checks a complete residual transfer against its source and CPU ticket.
The simulated destination is ordinary RAM. No reads are added to the camera
driver, and a matched trace is not independent evidence of an ISP latch.
"""
from collections import Counter
import hashlib
import struct

from .cp_frame_pool import PAYLOAD_BYTES, SNAPSHOT_VA
from .cp_publication_ack import STATE as ACK, BYTES
from .cp_publication_ack_probe import CHUNKS, TARGETS

GATE = 0xAD40
PENDING = ACK + 52


class UploadTrace:
    """Observe the four emulated LUT windows, gates and private receipts."""

    def __init__(self, u):
        from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
        self.u = u
        self.writes, self.reads = [], []
        self.hooks = [u.hook_add(UC_HOOK_MEM_WRITE, self._write,
                                 begin=ACK, end=ACK + BYTES - 1)]
        for target in TARGETS:
            for first, last in ((GATE, GATE + 3), (0xD000, 0xD87F)):
                for kind, hook in ((UC_HOOK_MEM_WRITE, self._write),
                                   (UC_HOOK_MEM_READ, self._read)):
                    self.hooks.append(u.hook_add(kind, hook, begin=target + first,
                                                 end=target + last))
        u.ctl_flush_tb()

    def _write(self, u, kind, address, size, value, _):
        self.writes.append((address, size, value))

    def _read(self, u, kind, address, size, value, _):
        self.reads.append((address, size))

    def clear(self):
        self.writes.clear()
        self.reads.clear()

    def close(self):
        for h in self.hooks:
            self.u.hook_del(h)
        self.hooks.clear()


def check_trace(trace, *, target, source, epoch, ticket, payload):
    """Match one transfer's stores to the expected frame and published epoch.

    The order inside the request struct and inside the two final address
    fields is compiler-dependent. The issue and retirement of the pending
    ticket bound those groups. Every CPU store to any observed LUT window
    must agree with the snapshot, including the zero-valued words.
    """
    def require(check, message):
        if not check:
            raise ValueError(message)

    require(target in TARGETS and source in (SNAPSHOT_VA, SNAPSHOT_VA + PAYLOAD_BYTES),
            'Unexpected target or snapshot')
    require(type(ticket) is int and 0 < ticket < 0xFFFFFFFF and
            type(epoch) is int and 0 < epoch <= 0xFFFFFFFF, 'Invalid transfer identity')
    require(len(payload) == PAYLOAD_BYTES, 'Unexpected LUT length')
    rows = list(trace.writes)
    require(all(size == 4 for _, size, _ in rows), 'Unexpected store width')
    marks = [(i, value) for i, (addr, _, value) in enumerate(rows) if addr == PENDING]
    require([v for _, v in marks] == [0, ticket, 0] and marks[-1][0] == len(rows)-1,
            'Ticket was not opened and retired exactly once')
    start = marks[1][0]
    base = ACK + 12 * TARGETS.index(target)
    # The native dispatcher explicitly drives the gate low before choosing
    # to either reuse a receipt or start a transfer. This is distinct from
    # the release following the eighth segment.
    require(rows[0] == (target+GATE, 4, 0), 'Missing initial gate clear')
    require(Counter(rows[1:start]) == Counter([
        (PENDING, 4, 0), (base, 4, 0), (ACK+48, 4, ticket),
        (ACK+56, 4, epoch), (ACK+60, 4, source), (ACK+64, 4, target)]),
        'Unexpected pending request or previous receipt')
    require(marks[0][0] == 1, 'Old request not cancelled before reuse')
    addresses = [target + offset + i for offset, n in CHUNKS for i in range(0, n, 4)]
    data = [(addr, 4, word[0]) for addr, word in zip(
        addresses, struct.iter_unpack('<I', payload), strict=True)]
    transfer = [(target+GATE, 4, 1), *data, (target+GATE, 4, 0)]
    end = start + 1 + len(transfer)
    require(rows[start+1:end] == transfer, 'Missing, reordered or different LUT or gate store')
    require(Counter(rows[end:-2]) == Counter([(base+4, 4, source), (base+8, 4, target)])
            and rows[-2] == (base, 4, epoch), 'Unexpected or premature CPU receipt')
    return dict(ticket=ticket, epoch=epoch, target=hex(target), snapshot=hex(source),
                payload_sha256=hashlib.sha256(payload).hexdigest(),
                cpu_lut_words=len(data), cpu_lut_segments=len(CHUNKS), cpu_gate_values=[0, 1, 0],
                emulated_window_reads=len(trace.reads), cpu_stores_match=True,
                hardware_latch_confirmed=False, camera_io=False)

"""One host-side experiment for admission of custom R2 colour data.

Use one gate per emulated boot. Only the host driver calls run_worker. A
reader can probe readiness, but only select_once returns data. A first
decision without a snapshot permanently declines custom colours for this
boot. The driver never schedules a retry on a reader's behalf.

The test supplies a trusted 71-file reference and the sole AP emulator. This
is a deterministic interleaving model. It supplies no on-camera handshake,
fallback implementation, physical boot order or native startup guarantee.
"""
from dataclasses import dataclass
from threading import Lock
from types import MappingProxyType
from typing import Mapping
from zlib import crc32

from tools.sd_lut import diagnostics
from tools.sd_lut.native_bin import NativeBIN


CP = '/cp/cpapp-b.bin'
TMP = '/tmp/a7cr.sd-diagnostic'
TRACE = '/tmp/a7cr.sync2.start'


@dataclass(frozen=True, slots=True, repr=False)
class ColourSnapshot:
    source_bin: bytes
    files: Mapping[str, bytes]


def _paths(machine):
    # Match the worker's own language inventory and the two fixed icon banks.
    table = machine.languages
    if len(table) != 68*42:
        raise ValueError('Missing language table')
    names = {table[i:i+42].split(b'\0', 1)[0].decode('ascii') for i in range(0, len(table), 42)}
    if len(names) != 68 or not all(n.startswith('string_') and '/' not in n for n in names):
        raise ValueError('Invalid language table')
    names.update(('image_00_32_IPSX.uxc', 'image_01_32_IPSX.uxc'))
    return {CP} | {'/usr/share/app/'+name for name in names}


class BootSnapshotGate:
    """Only the owner of this attempt may deliver its exact result, once."""

    def __init__(self, machine, source_bin, expected):
        if not __debug__:
            raise RuntimeError('Instruction replay needs assertions')
        if type(source_bin) is not bytes:
            raise ValueError('Immutable R2 source required')
        doc = NativeBIN.parse(source_bin)
        if doc.format_version != 8 or doc.native_contract != 2:
            raise ValueError('Only v8 revision 2 is accepted')
        reference = dict(expected)
        if reference.keys() != _paths(machine) or any(
                type(v) is not bytes or not v for v in reference.values()):
            raise ValueError('Expected exactly 71 immutable reference files')
        self._source = source_bin
        self._expected = reference
        self._machine = machine
        self._lock = Lock()
        # The first authorized CP choice consumes the only turn even when
        # the state lock is busy. Never wait, release or reset this latch.
        self._selected = Lock()
        self._owner = None
        self._started = False
        self._ready = None

    def claim(self):
        """Return a fresh opaque owner identity to the single AP driver."""
        if not self._lock.acquire(blocking=False):
            return None
        try:
            if self._owner is not None:
                return None
            self._owner = object()
            return self._owner
        finally:
            self._lock.release()

    def ready(self, owner):
        """Observation only. This returns no data and reserves nothing."""
        if not self._lock.acquire(blocking=False):
            return False
        try:
            return (owner is not None and owner is self._owner and self._ready is not None
                    and not self._selected.locked())
        finally:
            self._lock.release()

    def select_once(self, owner):
        """Make the sole CP decision without waiting for AP or card progress.

        The host claims the boot identity before launching either side.
        An unrelated identity cannot consume the legitimate reader's turn.
        """
        if owner is None or owner is not self._owner:
            return None
        if not self._selected.acquire(blocking=False):
            return None
        if not self._lock.acquire(blocking=False):
            return None
        try:
            snapshot, self._ready = self._ready, None
            return snapshot
        finally:
            self._lock.release()

    def run_worker(self, owner):
        """Host driver only. Return whether a candidate was offered to CP.

        A late successful callback can finish normally after CP has already
        declined custom data. Its worker result remains separate.
        """
        with self._lock:
            if owner is None or owner is not self._owner or self._started:
                return False
            self._started = True
        m = self._machine
        if (m.worker_runs or m.created or m.events or m.actions or m.accelerate_crc
                or m.state() != {'gate': 0, 'attempts': 0}):
            return False
        # No lock is held across calls into either the AP or its SD model.
        m.launch()
        result = m.run_created_worker()
        if (result.get('status') != 0 or result['camera_io'] or m.worker_runs != 1
                or m.created != [m.entry] or m.bin != self._source or m.sd_handles or m.fds
                or m.usr_flags != m.initial_usr_flags or m.crc_calls):
            return False
        # An earlier SD log is never input. Require fresh writes to both
        # local records even if valid records already exist in the model.
        written = {e['path'] for e in m.events if e['op'] == 'after_write'}
        if not {TRACE, TMP} <= written or not {TRACE, TMP} <= m.files.keys():
            return False
        try:
            launch = m.start_snapshot()
            d = diagnostics.parse(m.files[TMP].data)
        except diagnostics.DiagnosticError:
            return False
        if (not launch['thread_created'] or launch['firmware_version'] != '2.60'
                or d['firmware_version'] != '2.60' or not d['transaction_ok']
                or d['first_failure'] is not None or d['primary_status'] != 0
                or d['initial_recovery_status'] != 0 or d['changed_targets'] != result['changed']
                or d['mount']['original_flags'] != m.initial_usr_flags
                or d['mount']['final_flags'] != m.usr_flags or not d['bin']['validated']
                or d['bin']['format_version'] != 8
                or d['bin']['whole_crc32'] != f'{crc32(self._source):08x}'):
            return False
        # Copy keys and capture only immutable bytes. Compare that same
        # dictionary against the independent reference before publishing it.
        # Extra journal, backup or stage names also withhold the entire set.
        files = {p: f.data for p, f in m.files.items() if p.startswith(('/usr/', '/cp/'))}
        if any(type(v) is not bytes for v in files.values()) or files != self._expected:
            return False
        with self._lock:
            if self._selected.locked():
                return False
            self._ready = ColourSnapshot(self._source, MappingProxyType(files))
        return True

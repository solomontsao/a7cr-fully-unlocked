"""Single-card host reader with supervised file requests.

Only a host provider whose users run on the request thread or on threads
started by Request.defer is supported. A provider keeping references in
another process, hidden thread or device needs its own drain contract.
No SDK or device binding. poll(), start(), cancel() and take() belong to
one controller. The blocking joins run on the background owner.
"""
from __future__ import annotations

from dataclasses import dataclass
from threading import Event, Lock, Thread, current_thread

from ..native_bin import FILE_SIZE, NativeBIN
from ..a7cr6 import FormatError, MAGIC
from .firstframe_stream import Media, media_word

IDLE, READING, DRAINING = "idle", "reading", "draining"
READY, RETIRED, QUARANTINED = "ready", "retired", "quarantined"
OPEN, READ, EMPTY, CLOSE, VERIFY = "open", "read", "empty", "close", "verify"


def _tick(value):
    return type(value) is int and 0 <= value < 1 << 64


def _medium(value):
    return type(value) is Media and bool(media_word(value.identity, value))


@dataclass(frozen=True)
class Snapshot:
    """The owner supplies an immutable, complete baseline for this test scope."""
    files: tuple[tuple[str, bytes], ...]
    mount_flags: int
    journal: bytes | None = None

    @classmethod
    def freeze(cls, files, mount_flags, journal=None):
        return cls(tuple(sorted(files.items())), mount_flags, journal)


def _clean(s):
    return (type(s) is Snapshot and _tick(s.mount_flags) and bool(s.mount_flags & 1)
            and s.journal is None and type(s.files) is tuple and bool(s.files)
            and all(type(p) is tuple and len(p) == 2 and type(p[0]) is str and p[0]
                    and type(p[1]) is bytes for p in s.files)
            and all(a[0] < b[0] for a, b in zip(s.files, s.files[1:])))


@dataclass(frozen=True)
class Ticket:
    medium: Media
    sequence: int
    operation: str
    handle: int
    offset: int
    size: int


@dataclass(frozen=True)
class Reply:
    """An operation result. Only open returns a handle. Other operations
    carry the current handle in their exact ticket. A reply is never a join.
    """
    ticket: Ticket
    status: int = 0
    handle: int = 0
    data: bytes = b""
    snapshot: Snapshot | None = None


@dataclass(frozen=True)
class Receipt:
    ticket: Ticket
    status: int
    handle: int
    size: int
    joined: int


class _Uncertain(Exception):
    pass


def _matches(ticket, reply):
    if type(reply) is not Reply or type(reply.ticket) is not Ticket:
        return False
    actual = reply.ticket
    if (not _medium(actual.medium) or type(actual.operation) is not str
            or not all(_tick(x) for x in (actual.sequence, actual.handle,
                                          actual.offset, actual.size))
            or ticket != actual or type(reply.status) is not int
            or not _tick(reply.handle) or type(reply.data) is not bytes):
        return False
    if reply.status:
        return not reply.handle and not reply.data and reply.snapshot is None
    if ticket.operation == OPEN:
        return bool(reply.handle) and not reply.data and reply.snapshot is None
    if ticket.operation == READ:
        return not reply.handle and len(reply.data) <= ticket.size and reply.snapshot is None
    if ticket.operation == VERIFY:
        return not reply.handle and not reply.data and _clean(reply.snapshot)
    return (ticket.operation in (EMPTY, CLOSE) and not reply.handle
            and not reply.data and reply.snapshot is None)


class Request:
    """Provider entry point. Use defer(callback) for every asynchronous user,
    including callbacks of callbacks. Exactly one registered user must return
    a Reply or call notify(reply). All other functions return None.
    """
    def __init__(self, ticket, stop):
        self._ticket = ticket
        self._stop = stop
        self._lock = Lock()
        self._actors = []
        self._reply = None
        self._failed = self._sealed = False

    @property
    def ticket(self):
        return self._ticket

    @property
    def stop_requested(self):
        return self._stop.is_set()

    def _allowed(self):
        if self._sealed:
            return False
        if current_thread() not in self._actors:
            self._failed = True
            return False
        return True

    def notify(self, reply):
        with self._lock:
            if not self._allowed():
                return False
            if self._reply is not None or not _matches(self._ticket, reply):
                self._failed = True
                return False
            self._reply = reply
            return True

    def _run(self, function):
        try:
            result = function(self)
            if result is not None:
                self.notify(result)
        except BaseException:
            with self._lock:
                self._failed = True

    def _launch(self, function):
        actor = Thread(target=self._run, args=(function,), name="file-service", daemon=False)
        self._actors.append(actor)
        try:
            actor.start()
        except BaseException:
            self._failed = True
            if actor.ident is None:
                self._actors.pop()
            raise

    def defer(self, callback):
        with self._lock:
            if not self._allowed():
                return False
            if not callable(callback):
                self._failed = True
                return False
            self._launch(callback)
            return True

    def _drain(self, service):
        with self._lock:
            self._launch(service)
        joined = 0
        while True:
            with self._lock:
                if joined == len(self._actors):
                    self._sealed = True
                    if self._failed or self._reply is None:
                        raise _Uncertain("missing, duplicate or inconsistent completion")
                    return self._reply, joined
                actor = self._actors[joined]
            # The controller never waits here. Registrations by running
            # callbacks are collected as well, even after notification.
            actor.join()
            if actor.is_alive():
                raise _Uncertain("unfinished request owner")
            joined += 1


class _Job:
    def __init__(self, medium, baseline, service):
        self.medium, self.baseline, self.service = medium, baseline, service
        self.stop = Event()
        self.handle = 0
        self.ledger = []
        self.final = None
        self.current = None
        self.thread = Thread(target=self._run, name="single-card-owner", daemon=False)

    def _call(self, operation, offset=0, size=0):
        ticket = Ticket(self.medium, len(self.ledger) + 1, operation, self.handle, offset, size)
        self.current = Request(ticket, self.stop)
        reply, joined = self.current._drain(self.service)
        self.ledger.append(Receipt(ticket, reply.status, reply.handle, len(reply.data), joined))
        self.current = None
        return reply

    def _read(self):
        # Match the bounded single-card reader, including the EOF probe.
        data = bytearray()
        target, window = 64, 8192
        for _ in range(192):
            if self.stop.is_set():
                return None
            size = min(target - len(data), window)
            result = self._call(READ, len(data), size or 1)
            if self.stop.is_set() or result.status:
                return None
            if not size:
                if result.data:
                    return None
                try:
                    package = NativeBIN.parse(bytes(data))
                except FormatError:
                    return None
                return package.raw if package.native_contract == 2 else None
            if not result.data:
                return None
            if len(result.data) < size and size > 1024:
                window = max(1024, len(result.data))
            data.extend(result.data)
            if len(data) == 64 and target == 64:
                if (data[:8] != MAGIC or int.from_bytes(data[8:12], "little") != 8
                        or int.from_bytes(data[20:24], "little") != FILE_SIZE
                        or int.from_bytes(data[48:52], "little") != 2):
                    return None
                target = FILE_SIZE
        return None

    def _run(self):
        try:
            data = None
            if not self.stop.is_set():
                opened = self._call(OPEN)
                if not opened.status:
                    self.handle = opened.handle
                    data = self._read()
            # Stop suppresses new reads. It never fakes these confirmations.
            if self._call(EMPTY).status:
                return
            if self.handle:
                if self._call(CLOSE).status:
                    return
                self.handle = 0
            checked = self._call(VERIFY)
            if checked.status or checked.snapshot != self.baseline or self.handle:
                return
            self.final = (tuple(self.ledger), None if self.stop.is_set() else data)
        except BaseException:
            # Uncertain completion: do not force a second close or recycle.
            self.final = None


class FsysLease:
    """Controller for one boot. A successful take yields a checked R2 package
    exactly once. It does not perform a transaction or publish a frame.
    """
    def __init__(self):
        self._controller = current_thread()
        self._state = IDLE
        self._job = None
        self._now = self._deadline = 0
        self._receipts = ()
        self._candidate = None

    def _owner(self):
        if current_thread() is not self._controller:
            raise RuntimeError("only the file controller may dispatch")

    @property
    def state(self):
        return self._state

    @property
    def receipts(self):
        return self._receipts

    @property
    def stop_requested(self):
        return self._job is not None and self._job.stop.is_set()

    def start(self, medium, now, deadline, service, baseline):
        self._owner()
        if (self.state not in (IDLE, RETIRED) or not _medium(medium)
                or not (_tick(now) and _tick(deadline) and self._now <= now < deadline)
                or not callable(service) or not _clean(baseline)):
            return False
        if self._job is not None:
            old = self._job.medium
            if (medium.identity[:2] != old.identity[:2]
                    or medium.identity[2] <= old.identity[2]
                    or medium.generation <= old.generation):
                return False
        self._job = _Job(medium, baseline, service)
        self._state = READING
        self._now, self._deadline = now, deadline
        self._receipts, self._candidate = (), None
        try:
            self._job.thread.start()
        except BaseException:
            self._state = QUARANTINED
            raise
        return True

    def cancel(self, medium):
        self._owner()
        if (self.state not in (READING, READY) or not _medium(medium)
                or medium != self._job.medium):
            return False
        self._job.stop.set()
        self._candidate = None
        self._state = RETIRED if self.state == READY else DRAINING
        return True

    def poll(self, now, current):
        self._owner()
        if self.state not in (READING, DRAINING, READY):
            return self.state
        monotone = _tick(now) and self._now <= now
        if monotone:
            self._now = now
        job = self._job
        if (not monotone or now >= self._deadline
                or not _medium(current) or current != job.medium):
            self.cancel(job.medium)
        if self.state in (READING, DRAINING):
            job.thread.join(timeout=0)
            if job.thread.is_alive():
                return self.state
            if job.final is None or job.handle or job.current is not None:
                self._state = QUARANTINED
                return self.state
            self._receipts, data = job.final
            job.final = None
            self._candidate = None if job.stop.is_set() else data
            self._state = READY if self._candidate is not None else RETIRED
        return self.state

    def take(self, now, current):
        self._owner()
        if self.poll(now, current) != READY:
            return None
        data, self._candidate = self._candidate, None
        self._state = RETIRED
        return data

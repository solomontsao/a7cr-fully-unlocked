"""Two trusted, disposable host actors. No device or SDK resources allowed.

The caller supplies importable top-level functions and ordinary spawn arguments.
Use from a guarded entry point. The two actors share no Python interpreter.
"""
import math
import multiprocessing
import struct
import threading
import time
import zlib

MAX_BYTES = 1 << 20
_HEADER = struct.Struct("<4sIII")
_MARK = b"FFB1"
_MAX_SEQ = (1 << 32) - 1
_POLL = 0.005
_RETURNED, _FAILED, _BAD_RESULT, _BAD_CHANNEL, _BAD_THREAD = range(1, 6)


class IsolationError(RuntimeError):
    """The complete two-actor experiment could not be confirmed."""


def _check(data):
    if type(data) is not bytes or len(data) > MAX_BYTES:
        raise IsolationError("expected bytes up to 1 MiB")


class _Frame:
    """Single writer. Only read after its semaphore or process exit."""

    def __init__(self, ctx):
        self.storage = ctx.RawArray("B", _HEADER.size + MAX_BYTES)

    def write(self, seq, data):
        _check(data)
        if not 1 <= seq <= _MAX_SEQ:
            raise IsolationError("message sequence exhausted")
        view = memoryview(self.storage).cast("B")
        view[:4] = b"\0" * 4
        view[_HEADER.size:_HEADER.size + len(data)] = data
        _HEADER.pack_into(view, 0, _MARK, seq, len(data), zlib.crc32(data))

    def read(self, expected):
        view = memoryview(self.storage).cast("B")
        if len(view) < _HEADER.size:
            raise IsolationError("truncated header")
        mark, seq, length, check = _HEADER.unpack_from(view)
        if (mark != _MARK or not 1 <= expected <= _MAX_SEQ or seq != expected or
                length > MAX_BYTES or _HEADER.size + length > len(view)):
            raise IsolationError("invalid message boundary or sequence")
        data = bytes(view[_HEADER.size:_HEADER.size + length])
        if zlib.crc32(data) != check:
            raise IsolationError("incomplete or inconsistent message")
        return data


class _Lane:
    """One pending frame per direction. No monitor lock shared with a worker."""

    def __init__(self, ctx):
        self.frame = _Frame(ctx)
        self.vacant = ctx.Semaphore(1)
        self.ready = ctx.Semaphore(0)
        self.sent = ctx.RawValue("I", 0)
        self.received = ctx.RawValue("I", 0)

    def put(self, data):
        _check(data)
        self.vacant.acquire()
        seq = self.sent.value + 1
        self.frame.write(seq, data)
        self.sent.value = seq
        self.ready.release()

    def get(self):
        self.ready.acquire()
        seq = self.received.value + 1
        data = self.frame.read(seq)
        self.received.value = seq
        self.vacant.release()
        return data


class _Channel:
    """Synchronous actor-local operations. A caught framing error stays fatal."""

    def __init__(self, tx, rx, fault):
        self._tx, self._rx = tx, rx
        self._fault = fault
        self._owner = threading.get_ident()
        self._closed = False
        self._sent = self._received = self._frames = 0

    def _call(self, op, *args):
        try:
            if self._closed or self._fault.value or threading.get_ident() != self._owner:
                raise IsolationError("inactive or foreign channel")
            return op(*args)
        except BaseException:
            self._fault.value = _BAD_CHANNEL
            raise

    def send_bytes(self, data):
        self._call(self._tx.put, data)
        self._sent += len(data)
        self._frames += 1

    def recv_bytes(self):
        data = self._call(self._rx.get)
        self._received += len(data)
        self._frames += 1
        return data

    def traffic(self):
        """Body bytes in each direction and total bytes framed for this actor.

        Counts completed sends and receives including the header of each lane
        frame. Excludes local supervisor results and OS synchronization.
        """
        return (self._sent, self._received,
                self._sent + self._received + self._frames * _HEADER.size)


class _Output:
    def __init__(self, ctx):
        self.frame = _Frame(ctx)
        self.status = ctx.RawValue("B", 0)
        self.fault = ctx.RawValue("B", 0)


def _entry(fn, args, tx, rx, out, ready, go):
    def thread_failed(_):
        out.fault.value = _BAD_THREAD

    # This changes only the disposable actor. A background thread exception
    # otherwise leaves a successful callback and a zero process exit code.
    threading.excepthook = thread_failed
    channel = _Channel(tx, rx, out.fault)
    ready.release()
    go.acquire()
    try:
        result = fn(channel, *args)
    except BaseException:
        out.status.value = _FAILED
        return
    finally:
        channel._closed = True
    if out.fault.value:
        return
    try:
        out.frame.write(1, result)
    except BaseException:
        out.status.value = _BAD_RESULT
        return
    out.status.value = _RETURNED


def _check_exit(role, process, out):
    code = process.exitcode
    if code is None:
        return False
    process.join(timeout=0)
    if code != 0:
        raise IsolationError(f"{role} exited with code {code}")
    status = out.fault.value or out.status.value
    if status != _RETURNED:
        reason = {_FAILED: "callback failed", _BAD_RESULT: "invalid result",
                  _BAD_THREAD: "thread failed", _BAD_CHANNEL: "invalid channel operation"
                  }.get(status, "exited without a complete result")
        raise IsolationError(f"{role} {reason}")
    return True


def _watch(workers, ready, go, deadline):
    # Never receive a possibly partial frame or block on a worker-owned lock.
    waiting = len(workers)
    returned = set()
    while True:
        for role, process, out in workers:
            if role not in returned and _check_exit(role, process, out):
                returned.add(role)
        left = deadline - time.monotonic()
        if left <= 0:
            raise IsolationError("timeout before both processes exited")
        if len(returned) == len(workers):
            return
        while waiting and ready.acquire(block=False):
            waiting -= 1
            if not waiting:
                for _ in workers:
                    go.release()
        time.sleep(min(_POLL, left))


def _exited(process):
    try:
        return process.exitcode is not None
    except (OSError, ValueError):
        return False


def _cleanup(workers):
    """Bound the grace period per group. Never join an unconfirmed process."""
    for action, grace in (("terminate", 0.25), ("kill", 0.75)):
        active = [p for _, p, _ in workers if not _exited(p)]
        if not active:
            break
        for p in active:
            try:
                getattr(p, action)()
            except (OSError, ValueError):
                pass
        until = time.monotonic() + grace
        while any(not _exited(p) for p in active):
            left = until - time.monotonic()
            if left <= 0:
                break
            time.sleep(min(_POLL, left))
    pending, unclosed = [], []
    for role, p, _ in workers:
        if not _exited(p):
            pending.append(role)
            continue
        try:
            p.join(timeout=0)
            p.close()
        except (OSError, ValueError):
            unclosed.append(role)
    if pending:
        raise IsolationError("exit not proven for " + ", ".join(pending))
    if unclosed:
        raise IsolationError("process handles not closed for " + ", ".join(unclosed))


def run(ap, cp, ap_args=(), cp_args=(), *, timeout=10.0) -> tuple[bytes, bytes]:
    """Return both binary results only after clean, observed exits.

    Each callback receives its channel first. Both directions have one bounded
    slot. Use an explicit receive between successive sends to a busy peer.
    Only use trusted callbacks with disposable, process-local resources.
    """
    workers = []
    try:
        if (type(timeout) not in (int, float) or not math.isfinite(timeout)
                or timeout <= 0 or not callable(ap) or not callable(cp)):
            raise IsolationError("two callbacks and a finite positive timeout are required")
        deadline = time.monotonic() + timeout
        ap_args, cp_args = tuple(ap_args), tuple(cp_args)
        ctx = multiprocessing.get_context("spawn")
        ready, go = ctx.Semaphore(0), ctx.Semaphore(0)
        a, b = _Lane(ctx), _Lane(ctx)
        for role, fn, args, tx, rx in (("AP", ap, ap_args, a, b), ("CP", cp, cp_args, b, a)):
            out = _Output(ctx)
            if time.monotonic() >= deadline:
                raise IsolationError("timeout during startup")
            p = ctx.Process(name="firstframe-" + role, target=_entry, daemon=True,
                            args=(fn, args, tx, rx, out, ready, go))
            try:
                p.start()
            finally:
                # Startup itself can fail after the process has a real PID.
                if p.pid is not None:
                    workers.append((role, p, out))
        _watch(workers, ready, go, deadline)
        for lane in (a, b):
            if lane.sent.value != lane.received.value:
                raise IsolationError("unconsumed channel message")
        results = tuple(out.frame.read(1) for _, _, out in workers)
        if time.monotonic() >= deadline:
            raise IsolationError("timeout validating results")
        return results
    except IsolationError:
        raise
    except Exception as exc:
        raise IsolationError("cannot run both isolated actors") from exc
    finally:
        _cleanup(workers)

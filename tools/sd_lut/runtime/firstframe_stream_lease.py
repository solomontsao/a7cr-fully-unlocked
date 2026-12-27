"""Desktop supervisor for a single AP SD-read worker, including stuck close.

One controller polls without waiting on the SDK. A stop request is a latch,
not confirmation. The caller must forward it to the matching guard. No
emulated hardware timeout, asynchronous thread termination, or forced close.
"""
from dataclasses import dataclass
from threading import Event, Thread, current_thread

from .firstframe_stream import Media, media_word

IDLE, READING, DRAINING, RETIRED, QUARANTINED = (
    "idle", "reading", "draining", "retired", "quarantined"
)


def _sample(value):
    return type(value) is int and 0 <= value < 1 << 64


def _word(media):
    return media_word(media.identity, media) if type(media) is Media else 0


@dataclass(frozen=True)
class Exit:
    """Final observations sampled by the worker before leaving its wrapper."""
    medium: Media
    status: int
    raw_close: int
    guard_returned: bool
    stop_confirmed: bool
    operation_idle: bool
    resources_clear: bool
    durable_state_verified: bool


class ReadLease:
    """A boot-local controller. Only its creating thread can poll or admit.

    Covers successful opens with one required close. Unexpected exits,
    uncertain ownership and any nonzero close status remain quarantined.
    Poll has no callback, blocking join or retry path. Thread exit and
    matching observations are both required before another admission.
    """
    def __init__(self):
        self._controller = current_thread()
        self._thread = None
        self._proof = self._medium = None
        self._state = IDLE
        self._stop = Event()
        self._now = 0
        self._deadline = 0

    def _owner(self):
        if self._controller is not current_thread():
            raise RuntimeError("ReadLease is single-controller")

    @property
    def stop_requested(self):
        return self._stop.is_set()

    @property
    def state(self):
        return self._state

    def start(self, medium, now, deadline, read):
        self._owner()
        if (self._state not in (IDLE, RETIRED) or not _word(medium)
                or not (_sample(now) and _sample(deadline) and self._now <= now < deadline)
                or not callable(read)):
            return False
        old = self._medium
        if old is not None and (medium.identity[:2] != old.identity[:2]
                               or medium.identity[2] <= old.identity[2]
                               or medium.generation <= old.generation):
            return False
        self._now, self._deadline = now, deadline
        self._medium, self._proof = medium, None
        self._stop = Event()
        self._state = READING

        def launch():
            try:
                self._proof = read()
            except BaseException:
                # The worker cannot certify its own cleanup after an exception.
                # No re-throw across the thread boundary or release on failure.
                self._proof = None

        self._thread = Thread(target=launch, name="sd-read-lease", daemon=False)
        try:
            self._thread.start()
        except BaseException:
            self._state = QUARANTINED
            raise
        return True

    def _valid_exit(self):
        p = self._proof
        return (type(p) is Exit and _word(p.medium) and p.medium == self._medium
                and type(p.status) is int and type(p.raw_close) is int and p.raw_close == 0
                and p.guard_returned is True and p.operation_idle is True
                and p.resources_clear is True and p.durable_state_verified is True
                and p.stop_confirmed is self.stop_requested
                and p.status in ((-203, -131, -132) if self.stop_requested else (0,)))

    def poll(self, now, current):
        self._owner()
        if self._state not in (READING, DRAINING):
            return self._state
        if _sample(now) and self._now <= now:
            self._now = now
            valid_time = now < self._deadline
        else:
            valid_time = False
        if not valid_time or not _word(current) or current != self._medium:
            self._stop.set()
            self._state = DRAINING
        self._thread.join(timeout=0)
        if not self._thread.is_alive():
            self._state = RETIRED if self._valid_exit() else QUARANTINED
        return self._state

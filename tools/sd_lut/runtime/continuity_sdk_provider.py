"""One-session cooperative SDK adapter for the host laboratory.

A blocking read on a private host pipe is the service. Its wake path is
independent of the worker. This does not interrupt an arbitrary SDK call,
create an operating-system thread on the camera, or imply a bounded join.
"""
import os
from threading import Event, Lock

from .continuity_sdk import IO_NONE, IO_OPEN, IO_READ, IO_CLOSE


def valid(word):
    return type(word) is int and 0 < word < 2**32


class InterruptibleCall:
    """One use. The worker keeps the handle and buffers until wait returns.

    Registration and the stop check both serialize with dispatch.
    The caller must set the one-shot worker's stop decision
    before asking for interruption. Completion and interruption race for
    exactly one wake. Close must finish under ownership of the worker.
    """
    def __init__(self, key, stamp, stopped):
        if (type(key) is not tuple or len(key) != 3 or not all(map(valid, key))
                or not valid(stamp) or not stamp >> 2 or stamp & 3 == IO_NONE):
            raise ValueError('Exact fresh session and active operation required')
        self.key, self.stamp, self.stopped = key, stamp, stopped
        self.lock = Lock()
        self.registered, self.armed, self.done = Event(), Event(), Event()
        self.writer = None
        self.signalled = False

    def wait(self):
        with self.lock:
            if self.registered.is_set():
                raise RuntimeError('Call already registered')
            reader, self.writer = os.pipe()
            self.registered.set()
        try:
            # Handles both cancellation before registration and the race
            # between registration and entering the operating-system wait.
            with self.lock:
                if self.stamp & 3 != IO_CLOSE and not self.signalled and self.stopped():
                    self._wake(b'C')
                self.armed.set()
            while True:
                try:
                    result = os.read(reader, 1)
                    break
                except InterruptedError:
                    continue
            if result not in (b'C', b'R'):
                raise OSError('Incomplete service wake')
            return result == b'C'
        finally:
            with self.lock:
                writer, self.writer = self.writer, None
                try:
                    os.close(writer)
                finally:
                    os.close(reader)
                self.done.set()

    def _wake(self, value):
        if self.writer is None or self.signalled:
            return False
        if os.write(self.writer, value) != 1:
            raise OSError('Incomplete service signal')
        self.signalled = True
        return True

    def interrupt(self, key, stamp):
        if (type(key) is not tuple or not all(map(valid, key)) or key != self.key
                or not valid(stamp) or stamp != self.stamp or stamp & 3 not in (IO_OPEN, IO_READ)):
            return False
        with self.lock:
            if self.writer is None or self.signalled or not self.stopped():
                return False
            return self._wake(b'C')

    def complete(self):
        with self.lock:
            return self._wake(b'R')

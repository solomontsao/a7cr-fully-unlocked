"""One disposable desktop AP <-> CP <-> Peer experiment using spawn.

Use only trusted, importable functions and ordinary value arguments. No device,
external resource, shared business state or additional subprocess is allowed.
"""
import math
import multiprocessing
import time

from . import firstframe_isolate as _iso

IsolationError = _iso.IsolationError
MAX_BYTES = _iso.MAX_BYTES


def _middle(ap_channel, fn, args, to_peer, from_peer):
    # _entry supplies CP's AP link. The other link has its own directions
    # and traffic counters. A fault on either link invalidates this actor.
    peer_channel = _iso._Channel(to_peer, from_peer, ap_channel._fault)
    try:
        return fn(ap_channel, peer_channel, *args)
    finally:
        peer_channel._closed = True


def _observe(workers, ready, go, deadline):
    try:
        _iso._watch(workers, ready, go, deadline)
    except IsolationError as exc:
        if not str(exc).startswith("timeout"):
            raise
        pending = [role for role, p, _ in workers if not _iso._exited(p)]
        names = ", ".join(pending) or "AP, CP, Peer exit checks"
        raise IsolationError("timeout waiting for " + names) from None

    results = []
    for role, _, output in workers:
        try:
            results.append(output.frame.read(1))
        except IsolationError as exc:
            raise IsolationError(f"{role} {exc}") from exc
    return tuple(results)


def run(ap, cp, peer, ap_args=(), cp_args=(), peer_args=(), *,
        timeout=30.0) -> tuple[bytes, bytes, bytes]:
    """Return AP, CP, Peer results together after all three verified exits.

    AP and Peer each get one channel. CP gets (ap_channel, peer_channel).
    Each direction holds at most one message. Only use the callback thread.
    traffic() counts a link's completed sends, receives and framed total in
    bytes. Mirrored endpoint measurements describe the same traffic.
    """
    workers = []
    try:
        if type(timeout) not in (float, int) or not math.isfinite(timeout) or timeout <= 0:
            raise IsolationError("a finite positive timeout is required")
        deadline = time.monotonic() + timeout
        for role, fn in (("AP", ap), ("CP", cp), ("Peer", peer)):
            if not callable(fn):
                raise IsolationError(f"{role} callback is required")
        ap_args, cp_args, peer_args = tuple(ap_args), tuple(cp_args), tuple(peer_args)
        ctx = multiprocessing.get_context("spawn")
        ready, go = ctx.Semaphore(0), ctx.Semaphore(0)
        ac, ca, cr, rc = (_iso._Lane(ctx) for _ in range(4))
        routes = (("AP", ap, ap_args, ac, ca),
                  ("CP", _middle, (cp, cp_args, cr, rc), ca, ac),
                  ("Peer", peer, peer_args, rc, cr))
        for role, fn, args, tx, rx in routes:
            out = _iso._Output(ctx)
            if time.monotonic() >= deadline:
                raise IsolationError("timeout during startup of " + role)
            p = ctx.Process(name="firstframe-" + role, target=_iso._entry, daemon=True,
                            args=(fn, args, tx, rx, out, ready, go))
            try:
                p.start()
            except Exception as exc:
                raise IsolationError(f"{role} startup failed") from exc
            finally:
                if p.pid is not None:
                    workers.append((role, p, out))

        results = _observe(workers, ready, go, deadline)
        for label, lane in (("AP -> CP", ac), ("CP -> AP", ca),
                            ("CP -> Peer", cr), ("Peer -> CP", rc)):
            if lane.sent.value != lane.received.value:
                raise IsolationError("unconsumed channel message " + label)
        if time.monotonic() >= deadline:
            raise IsolationError("timeout validating AP, CP, Peer results")
        return results
    except IsolationError:
        raise
    except Exception as exc:
        raise IsolationError("cannot run AP, CP, Peer") from exc
    finally:
        _iso._cleanup(workers)

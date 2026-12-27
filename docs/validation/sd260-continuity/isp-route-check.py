"""Check the R2 route-1 adapter at the positive hold return boundary.

Build the same joint CPU adapter as the route tests. The receiver setup,
cancellation at an exact instruction boundary, reset and consumption are
software fixtures. No physical service, installation or image export.
"""
from contextlib import contextmanager
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

if not __debug__:
    raise RuntimeError('Assertions must be enabled')

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'tests'), str(ROOT)]

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0
from sd260_continuity_joint import bridge, components, Route1Session, cpu
from sd260_continuity_isp_support import IMAGE, STATE, PORT
from sd260_session import sha
from test_sd260_continuity_isp import connection, step, ACK


def build(folder):
    code, source, entries = bridge(folder)
    with patch.object(cpu, '__file__', str(source.with_suffix('.py'))):
        s = Route1Session(Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes())
    s.client, s.client_entries = code, entries
    ack = s.bundle.images['ack']
    assert ack.source_sha256 == sha(source.read_bytes())
    assert ack.base + len(ack.code) <= s.bundle.images['route1_adapters'].base
    assert s.bundle.report['upload_policy']['hardware_ack_source'] is None
    assert not s.bundle.report['installable']
    return s, sha(source.read_bytes())


@contextmanager
def interrupted(r):
    saved = r.u.context_save()
    r.m.stack -= 0x2000
    try:
        yield
    finally:
        r.m.stack += 0x2000
        r.u.context_restore(saved)


def edge_trial(s, case, ch):
    with connection(s, enabled=case != 'service-off') as (r, p):
        assert step(r, p, ch)
        exits = []
        def edge(u, pc, width, unused):
            if pc == (s.client_entries['lab_choose'] & ~1):
                exits.append(u.reg_read(UC_ARM_REG_LR) & ~1)
            elif exits and pc == exits[0] and u.reg_read(UC_ARM_REG_R0):
                exits.append(pc)
                if case == 'cpu-invalidate':
                    with interrupted(r):
                        r.m.call(r.entry['na_invalidate'])
                    assert not any(r.receipt(i)[0] for i in range(4))
                if case == 'provider-reset':
                    p.reset_all()
                    assert not p.hold and not p.banks
                if case == 'provider-stop':
                    with interrupted(r):
                        assert not r.m.call(s.client_entries['cisp_stop'], STATE)
                    assert p.retired()
                if case == 'provider-mode':
                    r.k.put(PORT + 4, 0)
                if case == 'next-use':
                    # Emulate an already consumed serial. No forged reply.
                    r.k.put(STATE + 8, r.k.read32(STATE + 8) + 1)
        hook = r.u.hook_add(UC_HOOK_CODE, edge, begin=IMAGE, end=IMAGE + len(s.client) - 1)
        r.u.ctl_flush_tb()
        try:
            r.transfer()
        finally:
            r.u.hook_del(hook)
        full = len(r.observer.transfers) == 2
        assert len(exits) == (1 if case == 'service-off' else 2)
        assert full == (case != 'normal') and not r.k.read32(ACK + 52)
        assert p.consume(ch, r.pattern, full) == r.pattern
        assert bool(p.retired()) == full
        assert r.receipt(ch)[0] == r.epoch
        successor = step(r, p, ch)
        assert successor == full
        return dict(channel=ch, case=case, positive_hold_return=len(exits) == 2,
                    uploaded=full, successor_uploaded=successor,
                    retired=bool(p.retired()), software_consumed=True)


def completion_trial(s, case):
    with connection(s) as (r, p):
        assert step(r, p)
        prior = r.k.read32(ACK + 48)
        p.drop(0)
        pending = r.pause_at(r.entry['na_finish'])
        assert pending != prior and pending == r.k.read32(ACK + 52)
        if case == 'reset-before-finish':
            p.reset_all()
        elif case == 'old-ticket':
            previous = bytes(r.u.mem_read(STATE, 1784))
            with interrupted(r):
                assert not r.m.call(r.entry['na_finish'], prior, 0, 0, 0)
            assert bytes(r.u.mem_read(STATE, 1784)) == previous
            assert r.k.read32(ACK + 52) == pending
        else:
            assert case == 'failed-ticket'
            with interrupted(r):
                assert not r.m.call(r.entry['na_finish'], pending, 0, 0, 14)
            assert not r.k.read32(ACK + 52) and p.retired()
        r.resume()
        assert not r.k.read32(ACK + 52)
        current_valid = p.consume(0, r.pattern, True) == r.pattern
        assert current_valid == (case != 'reset-before-finish')
        successor = step(r, p)
        assert successor == (case != 'old-ticket') == bool(p.retired())
        return dict(case=case, successor_uploaded=successor, current_payload_present=current_valid,
                    retired=bool(p.retired()), pending_after=0)


def after_return(s):
    with connection(s) as (r, p):
        assert step(r, p)
        r.transfer()
        assert p.hold and len(r.observer.transfers) == 1
        p.reset_all()
        assert not p.hold and not p.banks and len(p.consumed) == 1
        assert step(r, p) and not step(r, p)
        return dict(reset_after_cpu_decision=True, simulated_consumption_cancelled=True,
                    successor_uploaded=True, then_revalidated=True)


if __name__ == '__main__':
    names = ('tests/sd260_continuity_cpu.c', 'tests/sd260_continuity_judge.c',
             'tests/sd260_continuity_isp_client.c',
             'tests/sd260_continuity_isp_support.py', 'tools/native_recipe/continuity_isp.c',
             'tools/native_recipe/continuity_isp.h', 'tools/native_recipe/cp_publication_ack.c',
             'docs/validation/sd260-continuity/isp-route-check.py')
    initial = {name: sha((ROOT / name).read_bytes()) for name in names}
    def functions():
        return {fn.__name__: sha(inspect.getsource(fn).encode('utf-8'))
                for fn in (bridge, components)}
    dependency = functions()
    with tempfile.TemporaryDirectory() as folder:
        session, generated = build(Path(folder))
        ack = session.bundle.images['ack']
        results = [edge_trial(session, case, ch) for ch in range(4) for case in
                   ('normal', 'service-off', 'cpu-invalidate', 'provider-reset',
                    'provider-stop', 'provider-mode', 'next-use')]
        completed = [completion_trial(session, case) for case in
                     ('old-ticket', 'failed-ticket', 'reset-before-finish')]
        last = after_return(session)
        assert all(sha((ROOT / name).read_bytes()) == h for name, h in initial.items())
        assert functions() == dependency
        result = dict(source_sha256=initial, function_sha256=dependency,
                      generated_cpu_sha256=generated, cp_source_sha256=sha(session.cp),
                      ack_bytes=len(ack.code), ack_sha256=sha(ack.code),
                      client_bytes=len(session.client), client_sha256=sha(session.client),
                      edges=results, completions=completed, after_decision=last,
                      primary_junit=False, hardware=False, camera_io=False,
                      physical_isp_ack=False, hardware_cancellation_verified=False,
                      physical_reset_source_verified=False)
        print(json.dumps(result, sort_keys=True, indent=2))

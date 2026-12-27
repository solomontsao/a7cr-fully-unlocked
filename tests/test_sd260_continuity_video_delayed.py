"""Run one additional native comparator callback before task 99 picks up its record."""
import json
import os
import struct
from unittest.mock import patch

import pytest
from unicorn import UC_HOOK_MEM_WRITE

import sd260_continuity_start as start
import sd260_continuity_joint as joint
from sd260_session import sha
from tools.native_recipe.continuity_video_queue34 import QUEUE, TASK, OBJECT, BODY, DATA
from test_sd260_continuity_video_drive import FLAG


@pytest.mark.skipif(not all(os.environ.get(k) for k in (
    'A7CR_NATIVE_CP_SOURCE', 'A7CR_NATIVE_N15_SOURCE', 'A7CR_ROUTE1_PARAMETER_ARCHIVE')),
    reason='native CP and ordinary parameter fixtures required')
def test_delayed_drive_pickup(tmp_path, record_property):
    timings, snapshots, later_writes, activated, sources = [], {}, [], [], []

    class Delayed(joint.receivers.Consumers):
        def init_rings(self):
            super().init_rings()

            def track(u, kind, address, size, value, _):
                if 'before' in snapshots:
                    later_writes.append((u.reg_read(self.a.UC_ARM_REG_PC), self.task, address, size))

            self.u.hook_add(UC_HOOK_MEM_WRITE, track, begin=DATA, end=DATA+47)
            self.u.ctl_flush_tb()

        def _code(self, u, pc, size, unused):
            if pc in (0x7A775E, 0x3BC48C, 0x3BC4C2, 0x3BC506, 0x3BC66C, 0x3BC678, 0x3BC6C6):
                timings.append((pc, getattr(self, 'task', None), u.mem_read(FLAG, 1)[0]))
            if getattr(self, 'task', None) == TASK and pc == 0x3BC67E:
                snapshots['private'] = bytes(u.mem_read(u.reg_read(self.a.UC_ARM_REG_SP)+24, 48))
            return super()._code(u, pc, size, unused)

        def run_task(self, queue, *, stop=None):
            if queue == OBJECT:
                assert stop is None and not snapshots
                ring = self.ring(QUEUE)
                assert ring[-1] == 1
                record = self._read_slot(QUEUE, ring[2])
                assert record == struct.pack('<7I', *BODY)
                assert self.u.mem_read(FLAG, 1) == b'\x01'
                snapshots['before'] = bytes(self.u.mem_read(DATA, 48))
                sent = len(self.sent)
                before = self.state()
                joint.receivers.tick(self, 0x135A)
                after = self.state()
                assert before['source_lease'] == after['source_lease'] == 1
                assert after['source_pending'] == 1 and after['source_pending_tick'] == 0x135A
                assert after['source_denied'] == before['source_denied']+1
                sources.extend([[s[k] for k in ('source_lease','source_pending_tick','source_denied')]
                                for s in (before, after)])
                activated.extend(h for h, _ in self.sent[sent:])
                assert not activated and not later_writes
                snapshots['after'] = bytes(self.u.mem_read(DATA, 48))
                assert self.ring(QUEUE) == ring and self._read_slot(QUEUE, ring[2]) == record
                assert self.u.mem_read(FLAG, 1) == b'\x01'
            return super().run_task(queue, stop=stop)

    session, built = joint.components(tmp_path/'delayed')
    pair = start.inputs.__wrapped__()
    fs = start.baseline.__wrapped__(session, pair, lambda *_: None)
    app, header = start.make_case(session, fs, pair, built, 'activate', sdk=True)
    with patch.object(joint.receivers, 'Consumers', Delayed):
        j, report = joint.schedule(session, app, route=1, slot=4, parameter=21, final_ack='delivered')
    m = j.machine
    assert not m.ring(QUEUE)[-1] and m.u.mem_read(FLAG, 1) == b'\0'
    delta = [i for i, (x, y) in enumerate(zip(snapshots['before'], snapshots['after'])) if x != y]
    assert timings == [(0x7A775E,None,0), (0x3BC48C,147,0), (0x3BC4C2,147,0),
                       (0x3BC506,147,0), (0x7A775E,None,1), (0x7A775E,None,1),
                       (0x3BC66C,99,1), (0x3BC678,99,1), (0x3BC6C6,99,1)]
    assert snapshots['before'] == snapshots['after'] == snapshots['private']
    assert not delta and not later_writes
    assert joint.video_cycle(j, session, report, condition='stable')['post_returned']
    assert not m.state()['source_lease']
    record_property('continuity_delayed', json.dumps(dict(
        format=8, revision=2, route=1, slot=5, parameter=21, cp_sha256=header['cp_sha256'],
        source_sha256=header['input_sha256'], task=TASK, queue=QUEUE, record=BODY,
        snapshot_sha256={k:sha(v) for k,v in snapshots.items()},
        timing=timings, triggered=activated, later_writes=later_writes, delta=delta,
        source_states=sources, producer_reentered=False, post_returned=True, lease_after_post=0,
        callback_returned=True, queue_empty=True, flag_after=0,
        host_schedule=True, hardware_latch=False, lens_response=False, camera_io=False,
        installable=False, synthetic_capability=True,
    ), sort_keys=True))

"""Characterize the shared collector-busy risk on the strict 2.60 components.

The archived P0ABC experiment found native route 1 in regional parameter
templates.  This test supplies that route value explicitly, after real worker
results, so an unavailable stage cannot explain its separate refusal.  It is
a bounded offline consumer test, not the camera's startup or ISP validation.
"""
import gc
import json
import struct
from types import SimpleNamespace

import pytest

from test_sd260_integrated import inputs, session
from tools.native_recipe.cp_commit import STATE_VA as COMMIT
from tools.native_recipe.cp_commit_collector_probe import run_collector
from tools.native_recipe.cp_publication import STATE_VA as PUB
from tools.native_recipe.cp_workers_parent_probe import run_parent


def native_dispatch_gates(m, held):
    """Replay the two native branch blocks, without running a new parent.

    The first block loads the actual saved mask. The intervening unrelated
    branches are excluded explicitly; its unchanged R0 reaches the second
    gate. Stop before either dispatch producer, with no busy/state writes.
    """
    saved = m.u.context_save()
    before = bytes(m.u.mem_read(0x1A695CC, 52))
    try:
        m.u.reg_write(m.a.UC_ARM_REG_R5, 0x172EC00)
        m.u.reg_write(m.a.UC_ARM_REG_R4, 0x19AC)
        gamma_end = 0x4D9CE4 if held else 0x4D9CAA
        m.u.emu_start(0x4D9CA3, gamma_end, count=3)
        assert m.u.reg_read(m.a.UC_ARM_REG_PC) == gamma_end
        assert m.u.reg_read(m.a.UC_ARM_REG_R0) == m.read32(0x17305AC)
        colour_end = 0x4D9DAA if held else 0x4D9D6C
        m.u.emu_start(0x4D9D69, colour_end, count=2)
        assert m.u.reg_read(m.a.UC_ARM_REG_PC) == colour_end
        assert m.u.mem_read(0x1A695CC, 52) == before
        return dict(gamma_skipped=held, colour_skipped=held,
                    original_branch_instructions=True, complete_next_parent=False)
    finally:
        m.u.context_restore(saved)


@pytest.mark.parametrize('route', [3, 1], ids=['static-route-3', 'archived-route-1'])
def test_alternate_then_main_preserves_managed_busy(session, inputs, route, record_property):
    raw = inputs[0]
    j = session.start(session.expected(raw), raw)
    m = j.machine
    try:
        # The same authored upstream input and isolated six unrelated queues
        # as scheduled_slot. The queued native Gamma and Colour bodies run.
        m.fixture['slot'] = 4
        for offset in (0x14, 0x18):
            m.write32(0x1A694F8+offset, 12)
        parent = run_parent(m, SimpleNamespace(**j.images), {},
                            isolate_recipe=True, domain_match=True)
        assert parent['complete_parent_returned'] and not parent['error']
        jobs = [r for r in m.records[-parent['queue_records']:] if r[0] in (1, 2)]
        assert [r[0] for r in jobs] == [1, 2]
        for r in jobs:
            assert not m.receive(r)
        stages = list(struct.unpack('<5I', m.u.mem_read(COMMIT+92, 20)))
        assert stages == [1, 1, 0, 1, 1]
        epoch = m.state()['epoch']
        assert epoch == 1 and m.call(j.commit['nc_generation_ready'], epoch, 0) == 1
        assert not m.read32(PUB+52)
        assert [m.read32(0x1A695CC+4*i) for i in range(13)] == [0]*13

        # A declared route input, not an inferred camera boot. Do not change
        # worker results, prepared flags, busy words or any stage receipt.
        assert m.read32(0x1105CF0) == 3
        m.write32(0x1105CF0, route)
        assert m.call(0xA96C02) == route
        ready_before = m.call(j.commit['nc_generation_ready'], epoch, 0)
        assert ready_before == int(route != 1)
        request = m.read32(m.read32(0x173DD98+4))
        m.call(0x4DDB24, request, count=5000000)
        alternate = m.read32(0x17305AC)
        assert alternate == 4
        assert [m.read32(0x1A695CC+4*i) for i in range(13)] == [0]*13

        assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
        result = run_collector(m)
        assert result['original_collector_returned'] and result['error'] is None
        main = m.read32(0x17305AC)
        assert main == (12 if route == 1 else 0)
        assert result['actual_apply_return_bits'] == (0 if route == 1 else 3)
        assert result['publication_words'][13] == (0 if route == 1 else epoch)
        assert result['outer_selectors'] == ([0, 0] if route == 1 else [1, 1])
        assert [m.read32(0x1A695CC+4*i) for i in range(13)] == [0]*13
        gates = native_dispatch_gates(m, route == 1)
        record_property('shared_busy', json.dumps(dict(
            native_route_input=route, route_input_method='explicit test precondition',
            stages=stages, ready_without_native_busy=bool(ready_before),
            alternate_saved_mask=alternate, main_saved_mask=main,
            apply_return_bits=result['actual_apply_return_bits'],
            published_epoch=result['publication_words'][13],
            native_worker_bodies=True, original_alternate_collector=True,
            original_main_collector=True, parent_model='isolated recipe queues',
            next_dispatch_gates=gates,
            physical_boot=False, hardware_latch_confirmed=False, camera_io=False,
        ), sort_keys=True))
    finally:
        del j, m
        gc.collect()

"""Use the R2 AP result across startup, scheduled NC rendering and blocked restart.

The startup call sites run through their real entry prologues, not through
hardware initialization. A retry is explicitly scheduled by this test.
"""
import json

import pytest

from sd260_session import sha, window
from test_native_cp_hot_init import CALLS, REGISTER, START, check_restart, cold_prefix
from test_sd260_integrated import CP, session, worker, inputs
from test_sd260_start import LOCK, invoke_under_contention
from tools.native_recipe.cp_absolute_profile_probe import compare_profile21
from tools.native_recipe.cp_sd260_activation_probe import scheduled_slot
from tools.native_recipe.cp_publication_ack import STATE as ACK, BYTES
from tools.native_recipe.cp_publication import STATE_VA as PUB
from tools.sd_lut.native_bin import NativeBIN, build


def distinct(raw):
    doc = NativeBIN.parse(raw)
    for k, recipe in enumerate(doc.native_recipes, start=1):
        recipe['matrix'][2][15][5] += k
        recipe['cc1'][2][4] += k
        for curve in recipe['gamma']:
            curve['y'][1] += k
    out = build(doc.legacy.raw, doc.native_recipes, native_contract=2)
    assert out != raw
    assert len({json.dumps(r) for r in NativeBIN.parse(out).native_recipes}) == 6
    return out


@pytest.mark.parametrize('clear', [False, True])
def test_retry_substeps_then_enter_nc_and_deny_repeated_start(session, inputs, worker, clear,
                                                              record_property):
    custom = distinct(inputs[0])
    raw, previous = (inputs[1], custom) if clear else (custom, inputs[1])
    fs = worker(session.expected(previous), raw)
    data = fs[CP].data
    j = session.start(data, raw)
    m = j.machine
    assert m.read32(START) == 0
    cold_prefix(m, 0x4B6E10, 0x4B6E14)
    assert m.read32(START) == 1
    stops = (0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136, REGISTER)
    for step, (site, end) in enumerate(zip(CALLS[int(clear)], stops, strict=True), 2):
        assert not m.admit()
        result, reads = invoke_under_contention(m, 1, task=False, step=step, caller=site+5)
        assert result == 0 and 0 < reads <= 32
        assert m.read32(LOCK) == 1 and m.read32(START) == step-1
        m.write32(LOCK, 0)
        if step < 6:
            assert not m.call('nl_start_claim', step+1, CALLS[int(clear)][step-1]+5)
        cold_prefix(m, site, end)
        assert m.read32(START) == step
        assert not m.read32(PUB+52) and not any(m.u.mem_read(ACK, BYTES))
    row = scheduled_slot(session.cp, session.bundle, 4, sd_bin=raw, ap_window=window(data),
                         parameter=21, joint=j)
    assert row['full_reset'] == clear and row['published_epoch'] == 1
    check_restart(j)
    assert m.read32(START) == 6 and m.read32(PUB+52) == 1
    if not clear:
        ref = compare_profile21(session.cp, session.bundle, 4, colour_first=True,
                                sd_bin=raw, ap_window=window(data))
        assert ref['consumer_output_matches_native_reference']
        assert row['frame_sha256'] == ref['expanded_sha256']
    record_property('entry_control', json.dumps(dict(
        first_epoch=1, slot=5, parameter=21, zero=clear, bin_sha256=sha(raw),
        input_sha256=sha(data), stages=row['stages'], retained_after_duplicate=True,
        full_os_boot=False, scheduled_retries=5, hardware_ack=False), sort_keys=True))

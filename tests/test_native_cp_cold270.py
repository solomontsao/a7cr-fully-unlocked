"""Actual 2.70 initial bytes, native bootstrap and guarded startup boundaries.

Bootstrap/MMU executes original allocation and page-table instructions. Startup
entry slices do not simulate the hardware-dependent Gamma initializer or claim
an OS boot. Those boundaries stay distinct from worker/collector acceptance.
"""
import hashlib

import pytest

from test_native_cp_hot_init import CALLS, cold_prefix
from test_native_cp_sd270 import image270
from tools.native_recipe.cp_hot_start import REGISTER, STATE_VA as START
from tools.native_recipe.cp_lifecycle_probe import LifecycleMachine
from tools.native_recipe.cp_memory import replay_main_mmu
from tools.native_recipe.cp_pack import PROPOSED_VA, PACK_BYTES


def test_actual_candidate_survives_native_bootstrap_and_memory_initialization(image270):
    (cp, bundle), inputs = image270
    candidate = inputs['cp_image']
    result = replay_main_mmu(cp, executable_code=True, immutable=True, frames=True,
                             cp_image=candidate.raw)
    assert result['passed'] and result['returned']
    assert result['complete_image_sha256'] == candidate.report['cp_sha256']
    assert result['reserved_bytes_from_actual_image']
    for key in ('entire_reserved_window_preserved', 'ticket_preserved',
                'snapshots_preserved', 'frame_code_preserved', 'auxiliary_text_preserved'):
        assert result[key], key
    for key in ('memory_writes_to_reserved_window', 'memory_writes_to_ticket',
                'memory_writes_to_snapshots', 'memory_writes_to_frame_code',
                'memory_writes_to_auxiliary_text'):
        assert not result[key], key
    assert result['state_page']['shareable'] and result['state_page']['xn']
    assert not result['frame_code_page']['xn'] and not result['timer_code_page']['xn']
    assert not result['actual_hardware_mmu']


@pytest.mark.parametrize('verbose', [False, True])
def test_zero_receipts_require_real_ordered_startup_entries(image270, verbose):
    (cp, bundle), inputs = image270
    candidate = inputs['cp_image']
    life = bundle.images['lifecycle']
    m = LifecycleMachine(cp, life, cp_image=candidate.raw)
    native = LifecycleMachine(cp, life, patches={})
    assert m.loaded_cp_sha256 == candidate.report['cp_sha256']
    assert hashlib.sha256(m.loaded_protocol_state).hexdigest() == candidate.report['cold_state']['sha256']
    assert m.read32(START) == 0
    pack = bytes(m.u.mem_read(PROPOSED_VA, PACK_BYTES))
    before_stages = bytes(m.u.mem_read(0x111D80, 256))
    assert not any(before_stages) and not any(m.u.mem_read(0x111F80, 16))
    entries = (0x4B6E10, *CALLS[verbose])
    stops = (0x4B6E14, 0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136, REGISTER)
    for step, (entry, stop) in enumerate(zip(entries, stops, strict=True), 1):
        if step > 1:
            assert not m.call('nl_start_claim', step, 0x300CF001)
            assert not m.call('nl_start_claim', step+1, entries[min(step, 5)]+5)
        expected = cold_prefix(native, entry, stop)
        assert cold_prefix(m, entry, stop) == expected
        assert m.read32(START) == step
        if step < 6:
            assert not m.admit() and not m.call('nl_source_try', step)
        assert m.u.mem_read(0x111D80, 256) == before_stages
        assert not any(m.u.mem_read(0x111F80, 16))
        assert not m.state()['serial'] and not m.state()['source_serial']
    assert m.u.mem_read(PROPOSED_VA, PACK_BYTES) == pack
    # Admission becomes eligible after the last actual entry. This is not
    # a substitute for executing the hardware-dependent startup bodies.
    assert m.call('nl_source_try', 99) == 1
    assert m.call('nl_source_rejected_end', 1)
    assert m.admit() == 1
    assert not m.call(0x4B6E10)


def test_complete_master_colour_initializers_on_full_image(image270):
    from test_native_cp_hot_init import exercise_cold_master_colour
    from tools.native_recipe.cp_joint_frames_probe import JointFrames
    linked, inputs = image270
    exercise_cold_master_colour(JointFrames(*linked, **inputs))


def test_first_gamma_entry_resumes_the_unchanged_native_cold_body(image270):
    """Cover what the gate changes without inventing a hardware initializer reply."""
    (cp, bundle), inputs = image270
    raw = inputs['cp_image'].raw
    # The guard changes only the verified original prologue. The alias,
    # original initializer body and its top-level preparation call remain
    # byte-identical. The ordered-entry test executes through that prologue.
    for start, end in ((0x8C6FFA, 0x8C7034), (0x8C9A62, 0x8C9A66),
                       (0xA7D074, 0xA7D0EE)):
        assert raw[start-0x108000:end-0x108000] == cp[start-0x108000:end-0x108000]
        assert all(not (offset+0x108000 < end and offset+0x108000+len(data) > start)
                   for offset, data in bundle.fragments.items())

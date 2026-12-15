"""Independent original-image controls for display caller transition sequences.

This cross-review deliberately uses the same original-instruction replay
engine as the runtime tests, with independently chosen transitions and full
register/native-state comparisons against the unchanged CP.  It is not a
second emulator implementation or a physical display acceptance test.
"""
import os
from pathlib import Path

import pytest

from tools.display_calibration.consumer_replay import ConsumerReplay
from tools.display_calibration.native import NativeParameters


PARAMETERS = {'temperature_mired': 17, 'tint_duv': .004, 'saturation': 1.2,
              'hue_degrees': 20, 'gamma_relative': 1.2, 'contrast': -.1,
              'rgb_gain': [.89, .94, .86]}


@pytest.fixture(scope='module', params=('253', '270'))
def inputs(request):
    names = tuple('A7CR_DISPLAY_' + prefix + request.param for prefix in ('CP', 'AP'))
    if not all(os.environ.get(name) for name in names):
        raise RuntimeError('Display controls require both exact CP/AP inputs for ' + request.param)
    return tuple(Path(os.environ[name]).read_bytes() for name in names)


def _baseline(alternate=False):
    coefficients = ((248, -6, 3, 2, 253, -9, -5, 7, 245) if not alternate
                    else (217, 13, -8, -4, 233, 5, 11, -6, 261))
    return NativeParameters((137, 129, 123) if not alternate else (118, 143, 156),
        tuple(v & 65535 for v in coefficients) + (0xAB34, 0x1278, 0xFF9A),
        tuple(tuple(round(2047 * (i / 48) ** exponent) for i in range(49))
              for exponent in ((1.0, 1.1, .9) if not alternate else (.8, 1.3, 1.5))))


def _pair(inputs, parameters=PARAMETERS, *, enabled=True):
    return (ConsumerReplay(*inputs, parameters, enabled=enabled, original_control=True),
            ConsumerReplay(*inputs, parameters, enabled=enabled))


def _complete(replay, slot):
    replay.matrix_gamma(slot)
    replay.gains(slot)


@pytest.mark.parametrize('first', ['matrix_only', 'gamma_only', 'gains'])
@pytest.mark.parametrize('next_slot', [1, 2, 3, 4])
def test_shared_channel_each_first_stage_matches_whole_original_register_page(inputs, first, next_slot):
    original, candidate = _pair(inputs)
    for replay in (original, candidate):
        replay.set_native(0, _baseline())
        _complete(replay, 0)
        replay.set_native(next_slot, _baseline(True))
    assert candidate.state()['baseline_prepared']
    assert candidate.register_bytes() != original.register_bytes()
    getattr(original, first)(next_slot)
    getattr(candidate, first)(next_slot)
    # This compares every register bit, not only the fields decoded by the
    # consumer's mathematical oracle or the twelve/nine visible coefficients.
    assert candidate.register_bytes() == original.register_bytes()
    assert candidate.native_state_bytes() == original.native_state_bytes()
    assert not candidate.state()['baseline_prepared']
    for replay in (original, candidate):
        _complete(replay, next_slot)
    assert candidate.register_bytes() == original.register_bytes()
    assert candidate.native_state_bytes() == original.native_state_bytes()
    before = candidate.register_bytes()
    candidate.restore()
    assert candidate.register_bytes() == before


def test_overflow_after_active_panel_restores_then_uses_entire_fresh_original_baseline(inputs):
    original, candidate = _pair(inputs)
    initial = _baseline()
    for replay in (original, candidate):
        replay.set_native(0, initial)
        _complete(replay, 0)
    assert candidate.state()['baseline_prepared']
    excessive = NativeParameters(initial.rgb_gain, (511,) * 9 + initial.matrix2_words[9:], initial.gamma)
    for replay in (original, candidate):
        replay.set_native(0, excessive)
        _complete(replay, 0)
    assert not candidate.state()['baseline_prepared']
    assert candidate.register_bytes() == original.register_bytes()
    assert candidate.native_state_bytes() == original.native_state_bytes()


@pytest.mark.parametrize('enabled,parameters', [(False, PARAMETERS), (True, {})], ids=['disabled', 'identity'])
def test_disabled_and_identity_all_six_callers_equal_original_registers_and_bookkeeping(inputs, enabled, parameters):
    original, candidate = _pair(inputs, parameters, enabled=enabled)
    for replay in (original, candidate):
        replay.set_native(0, _baseline())
        replay.matrix_gamma(0)
    assert candidate.register_bytes() == original.register_bytes()
    for caller in ('main', 'a', 'b', 'c'):
        for replay in (original, candidate):
            replay.gains(0, caller=caller)
        assert candidate.register_bytes() == original.register_bytes()
        assert candidate.native_state_bytes() == original.native_state_bytes()
    assert not candidate.state()['baseline_prepared']

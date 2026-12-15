"""Actual fixed-image display caller replay; explicit native fixtures required."""
import os
from pathlib import Path

import pytest

from tools.display_calibration.config import compose_fixed
from tools.display_calibration.consumer_replay import ConsumerReplay
from tools.display_calibration.native import NativeParameters
from tests.test_display_runtime import native_fixture

PARAMETERS = {'temperature_mired': 20, 'tint_duv': -.003, 'saturation': 1.1,
              'hue_degrees': 3, 'gamma_relative': 1.3, 'contrast': .1,
              'rgb_gain': [.8, .9, 1]}


@pytest.fixture(scope='module', params=('253', '270'))
def inputs(request):
    names = ['A7CR_DISPLAY_' + prefix + request.param for prefix in ('CP', 'AP')]
    if not all(os.environ.get(name) for name in names):
        raise RuntimeError('Actual consumer test requires explicit CP/AP fixture paths')
    return tuple(Path(os.environ[name]).read_bytes() for name in names)


def other_fixture():
    base = native_fixture()
    return NativeParameters((147, 121, 109), (231, 7, 65531, 8, 244, 1, 2, 3, 260, 511, 299, 65500),
                            tuple(tuple(round(2047 * (i / 48) ** exponent) for i in range(49))
                                  for exponent in (.8, 1.0, 1.6)))


def applied(inputs):
    replay = ConsumerReplay(*inputs, PARAMETERS)
    baseline = native_fixture()
    replay.set_native(0, baseline)
    replay.matrix_gamma(0)
    replay.gains(0)
    replay.assert_parameters(compose_fixed(baseline, replay.config_bytes()))
    return replay, baseline


def test_complete_feature_reaches_all_actual_upload_call_sites_and_exact_restore(inputs):
    replay, baseline = applied(inputs)
    for caller in ('main', 'a', 'b', 'c'):
        replay.gains(0, caller=caller)
        replay.assert_parameters(compose_fixed(baseline, replay.config_bytes()))
    replay.restore()
    replay.assert_parameters(baseline)
    assert not replay.state()['baseline_prepared']
    report = replay.report()
    assert len(report['actual_caller_sites_executed']) == 6
    assert report['original_getter_executed'] and report['native_active_reader_executed']
    assert report['registers_simulated'] and not report['hardware_latch_confirmed']


@pytest.mark.parametrize('caller', ['main', 'a', 'b', 'c'])
@pytest.mark.parametrize('slot', range(5))
def test_all_gain_callers_preserve_original_getter_and_native_state_bookkeeping(inputs, caller, slot):
    native = ConsumerReplay(*inputs, PARAMETERS, original_control=True)
    candidate = ConsumerReplay(*inputs, PARAMETERS)
    baseline = native_fixture()
    for replay in (native, candidate):
        replay.set_native(slot, baseline)
        replay.matrix_gamma(slot)
        replay.gains(slot, caller=caller)
    assert candidate.native_state_bytes() == native.native_state_bytes()
    expected = compose_fixed(baseline, candidate.config_bytes()) if slot == 0 else baseline
    candidate.assert_parameters(expected)


def test_repeated_fresh_inputs_do_not_accumulate_or_change_native_state(inputs):
    replay, baseline = applied(inputs)
    expected = replay.register_bytes()
    expected_state = replay.native_state_bytes()
    for _ in range(4):
        replay.matrix_gamma(0)
        replay.gains(0)
        assert replay.register_bytes() == expected
        assert replay.native_state_bytes() == expected_state
    replacement = other_fixture()
    replay.set_native(0, replacement)
    replay.matrix_gamma(0)
    replay.gains(0)
    replay.assert_parameters(compose_fixed(replacement, replay.config_bytes()))
    replay.restore()
    replay.assert_parameters(replacement)


@pytest.mark.parametrize('slot', [1, 2, 3, 4])
@pytest.mark.parametrize('caller', ['main', 'a', 'b', 'c'])
def test_shared_channel_gain_first_handoff_restores_every_previous_stage(inputs, slot, caller):
    replay, baseline = applied(inputs)
    other = other_fixture()
    replay.set_native(slot, other, channel=1)
    replay.gains(slot, caller=caller)
    # The new original RGB value is applied after the complete previous native
    # snapshot is restored, even before a new Matrix/Gamma refresh arrives.
    replay.assert_parameters(NativeParameters(other.rgb_gain, baseline.matrix2_words, baseline.gamma))
    assert not replay.state()['baseline_prepared']
    replay.matrix_gamma(slot)
    replay.assert_parameters(other)


def test_non_lcd_other_channel_does_not_release_current_panel_channel(inputs):
    replay, _ = applied(inputs)
    expected = replay.register_bytes()
    replay.set_native(2, other_fixture(), channel=0)
    replay.matrix_gamma(2)
    replay.gains(2)
    assert replay.register_bytes() == expected
    assert replay.state()['baseline_prepared']


def test_panel_remap_restores_old_channel_before_native_noop_channel(inputs):
    replay, baseline = applied(inputs)
    replay.set_native(0, baseline, channel=0)
    replay.matrix_gamma(0)
    replay.gains(0)
    replay.assert_parameters(baseline)
    assert not replay.state()['baseline_prepared']


def test_inactive_panel_releases_complete_snapshot_and_passes_native_values(inputs):
    replay, baseline = applied(inputs)
    replay.set_native(0, baseline, active=False)
    replay.gains(0)
    replay.assert_parameters(baseline)
    replay.matrix_gamma(0)
    replay.assert_parameters(baseline)
    assert not replay.state()['baseline_prepared']


def test_late_gamma_does_not_reapply_custom_curve_after_handoff(inputs):
    replay, baseline = applied(inputs)
    other = other_fixture()
    replay.set_native(2, other)
    replay.matrix_gamma(2)
    replay.gains(2)
    replay.set_native(0, baseline, active=False)
    replay.gamma_only(0)
    replay.assert_parameters(NativeParameters(other.rgb_gain, other.matrix2_words, baseline.gamma))
    assert not replay.state()['baseline_prepared']


def test_gain_before_complete_native_baseline_is_available_passes_unchanged(inputs):
    replay = ConsumerReplay(*inputs, PARAMETERS)
    replay.set_native(0, native_fixture())
    replay.gains(0)
    assert replay.read_parameters()['rgb_gain'] == list(native_fixture().rgb_gain)
    assert not replay.state()['baseline_prepared']


@pytest.mark.parametrize('enabled,parameters', [(False, PARAMETERS), (True, {})])
def test_disabled_or_identity_configuration_preserves_full_original_outputs(inputs, enabled, parameters):
    replay = ConsumerReplay(*inputs, parameters, enabled=enabled)
    baseline = native_fixture()
    replay.set_native(0, baseline)
    replay.matrix_gamma(0)
    replay.gains(0)
    replay.assert_parameters(baseline)
    assert not replay.state()['baseline_prepared']


def test_matrix_overflow_falls_back_to_complete_native_parameters(inputs):
    baseline = native_fixture()
    excessive = NativeParameters(baseline.rgb_gain, (511,) * 9 + baseline.matrix2_words[9:], baseline.gamma)
    replay = ConsumerReplay(*inputs, dict(PARAMETERS, saturation=2, hue_degrees=30))
    replay.set_native(0, excessive)
    assert compose_fixed(excessive, replay.config_bytes()) == excessive
    replay.matrix_gamma(0)
    replay.gains(0)
    replay.assert_parameters(excessive)
    assert not replay.state()['baseline_prepared']


def test_mid_sequence_restore_uses_complete_unmodified_native_snapshot(inputs):
    replay = ConsumerReplay(*inputs, PARAMETERS)
    baseline = native_fixture()
    replay.set_native(0, baseline)
    replay.matrix_only(0)
    assert replay.state()['baseline_prepared']
    # Prepared means a complete recoverable snapshot.  Gamma and RGB have not
    # yet been applied; there is no assertion of a shared frame latch here.
    replay.restore()
    replay.assert_parameters(baseline)

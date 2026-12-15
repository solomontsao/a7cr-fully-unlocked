import copy

import numpy as np
import pytest

from display_studio.color import (DEFAULT_PARAMETERS, D65_XYZ, LUMA, apply_rgb, color_matrix,
    delta_e_2000, linear_to_srgb, normalize_parameters, rgb_to_xyz, srgb_to_linear,
    tone_curve, whitepoint_gains, xyz_to_lab)


def test_neutral_is_exact_identity_and_does_not_alias_input():
    samples = np.random.default_rng(1945).random((9, 11, 3))
    result = apply_rgb(samples)
    assert np.array_equal(result, samples)
    result[0, 0] = 0
    assert not np.array_equal(result, samples)
    assert normalize_parameters(normalize_parameters()) == DEFAULT_PARAMETERS
    fields = normalize_parameters(); fields['rgb_gain'][0] = .25
    assert normalize_parameters()['rgb_gain'] == [1, 1, 1]


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -float('inf'), True, '1'])
@pytest.mark.parametrize('field', ['temperature_mired', 'tint_duv', 'saturation', 'hue_degrees', 'gamma_relative', 'contrast'])
def test_bad_scalar_inputs_rejected(field, value):
    with pytest.raises(ValueError): normalize_parameters({field: value})


def test_unknown_fields_rgb_shapes_and_nonfinite_samples_rejected():
    for parameters in ({'factory_gamma': 2.6}, {'rgb_gain': [1, 1]}, {'rgb_gain': [1, True, 1]}, {'rgb_gain': [1, 1, 1.1]}):
        with pytest.raises(ValueError): normalize_parameters(parameters)
    for sample in ([1, 2, 3], [0, 0], [float('nan'), 0, 0], [True, 0, 0], ['.1', '.2', '.3'], []):
        with pytest.raises(ValueError): apply_rgb(sample)


def test_srgb_reference_transfer_and_cie_white():
    assert srgb_to_linear([0.04045])[0] == pytest.approx(0.00313080495356, abs=1e-14)
    values = np.linspace(0, 1, 65536)
    assert np.max(np.abs(linear_to_srgb(srgb_to_linear(values)) - values)) < 3e-8
    assert rgb_to_xyz([1, 1, 1]) == pytest.approx(D65_XYZ, abs=2e-5)
    assert xyz_to_lab(D65_XYZ) == pytest.approx([100, 0, 0], abs=1e-12)
    assert xyz_to_lab([0, 0, 0]) == pytest.approx([0, 0, 0], abs=1e-12)


def test_whitepoint_units_sign_and_headroom():
    assert np.array_equal(whitepoint_gains(), [1, 1, 1])
    warm, cool = whitepoint_gains(25, 0), whitepoint_gains(-25, 0)
    assert warm[0] > warm[2] and cool[2] > cool[0]
    green, magenta = whitepoint_gains(0, .01), whitepoint_gains(0, -.01)
    assert green[1] / (green[0] + green[2]) > .5
    assert magenta[1] / (magenta[0] + magenta[2]) < .5
    for temperature in (-50, -25, 0, 25, 50):
        for tint in (-.02, 0, .02):
            gains = whitepoint_gains(temperature, tint)
            assert np.all(np.isfinite(gains)) and np.all(gains > 0) and max(gains) == 1


def test_independent_chroma_basis_preserves_white_and_luminance():
    assert np.array_equal(color_matrix(), np.eye(3))
    for saturation in (0, .3, 1, 1.7, 2):
        for hue in (-30, -10, 0, 10, 30):
            matrix = color_matrix(saturation, hue)
            assert matrix @ np.ones(3) == pytest.approx(np.ones(3), abs=8e-16)
            assert LUMA @ matrix == pytest.approx(LUMA, abs=4e-16)
    assert color_matrix(1, 13) @ color_matrix(1, -13) == pytest.approx(np.eye(3), abs=1e-15)


def test_tone_is_dense_monotonic_with_fixed_endpoints_and_finite_preview():
    samples = np.linspace(0, 1, 65537)
    for exponent in (.5, .75, 1, 1.4, 2):
        for contrast in (-.5, -.2, 0, .2, .5):
            curve = tone_curve(samples, exponent, contrast)
            assert curve[0] == 0 and curve[-1] == 1
            assert np.all(np.diff(curve) >= 0) and np.all(np.isfinite(curve))
    parameters = normalize_parameters({'temperature_mired': 50, 'tint_duv': -.02, 'saturation': 2, 'hue_degrees': -30, 'gamma_relative': .5, 'contrast': .5})
    values = apply_rgb(np.random.default_rng(3).random((2048, 3)), parameters)
    assert np.all(np.isfinite(values)) and values.min() >= 0 and values.max() <= 1


# Published CIEDE2000 supplementary examples, Sharma/Wu/Dalal (2005).
# Source: https://hajim.rochester.edu/ece/sites/gsharma/ciede2000/
@pytest.mark.parametrize('first,second,expected', [
    ((50, 2.6772, -79.7751), (50, 0, -82.7485), 2.0425),
    ((50, 3.1571, -77.2803), (50, 0, -82.7485), 2.8615),
    ((50, 2.8361, -74.0200), (50, 0, -82.7485), 3.4412),
    ((50, -1.3802, -84.2814), (50, 0, -82.7485), 1.0000),
    ((50, -1.1848, -84.8006), (50, 0, -82.7485), 1.0000),
    ((50, -.9009, -85.5211), (50, 0, -82.7485), 1.0000),
    ((50, 0, 0), (50, -1, 2), 2.3669),
    ((50, -1, 2), (50, 0, 0), 2.3669),
    ((50, 2.49, -.001), (50, -2.49, .0009), 7.1792),
    ((50, 2.49, -.001), (50, -2.49, .0011), 7.2195),
])
def test_ciede2000_standard_examples_and_symmetry(first, second, expected):
    assert delta_e_2000(first, second) == pytest.approx(expected, abs=5e-5)
    assert delta_e_2000(second, first) == pytest.approx(expected, abs=5e-5)
    assert delta_e_2000(first, first) == 0

def test_exported_defaults_cannot_mutate_internal_neutral(monkeypatch):
    from display_studio import color
    expected = color.normalize_parameters()
    monkeypatch.setitem(color.DEFAULT_PARAMETERS, 'contrast', .5)
    assert color.normalize_parameters() == expected
    sample = np.array([[.25, .5, .75]])
    assert np.array_equal(color.apply_rgb(sample), sample)


"""Independent, device-free colour mathematics for relative display previews.

sRGB is the reference/preview encoding, not a measured A7CR panel model.  The
relative tone exponent acts on linear RGB; no factory panel gamma is assumed.
Matrices use column RGB vectors.  XYZ uses the relative Y=100 convention.
"""
from __future__ import annotations

import copy
import math

import numpy as np

D65_XYZ = (95.047, 100.0, 108.883)
LUMA = np.array((0.2126, 0.7152, 0.0722), dtype=np.float64)
RGB_TO_XYZ = np.array(((0.4124564, 0.3575761, 0.1804375),
                       (0.2126729, 0.7151522, 0.0721750),
                       (0.0193339, 0.1191920, 0.9503041)))
DEFAULT_PARAMETERS = {
    'temperature_mired': 0.0, 'tint_duv': 0.0, 'saturation': 1.0,
    'hue_degrees': 0.0, 'gamma_relative': 1.0, 'contrast': 0.0,
    'rgb_gain': [1.0, 1.0, 1.0],
}
_NEUTRAL_PARAMETERS = copy.deepcopy(DEFAULT_PARAMETERS)
PARAMETER_RANGES = {
    'temperature_mired': (-50.0, 50.0), 'tint_duv': (-0.02, 0.02),
    'saturation': (0.0, 2.0), 'hue_degrees': (-30.0, 30.0),
    'gamma_relative': (0.5, 2.0), 'contrast': (-0.5, 0.5),
}


def _number(value, name, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{name} must be finite and within [{low}, {high}]')
    value = float(value)
    return 0.0 if value == 0.0 else value


def normalize_parameters(mapping=None):
    """Fill omitted parameters; reject unknown fields, bools and non-finite data."""
    if mapping is None:
        mapping = {}
    if type(mapping) is not dict or set(mapping) - set(_NEUTRAL_PARAMETERS):
        raise ValueError('Unknown relative colour parameter or non-object input')
    result = copy.deepcopy(_NEUTRAL_PARAMETERS)
    result.update(copy.deepcopy(mapping))
    for name, (low, high) in PARAMETER_RANGES.items():
        result[name] = _number(result[name], name, low, high)
    gains = result['rgb_gain']
    if type(gains) not in (tuple, list) or len(gains) != 3:
        raise ValueError('rgb_gain must contain three RGB values')
    result['rgb_gain'] = [_number(g, 'rgb_gain', 0.25, 1.0) for g in gains]
    return result


def _array(value, *, triple=False, low=None, high=None):
    def reject_bool(item):
        if isinstance(item, (list, tuple)):
            for child in item:
                reject_bool(child)
        elif isinstance(item, (bool, np.bool_)):
            raise ValueError('Boolean values are not colour samples')
    reject_bool(value)
    raw = np.asarray(value)
    if raw.dtype.kind not in 'iuf' or raw.size == 0:
        raise ValueError('Colour samples must be a nonempty numeric array')
    result = np.asarray(raw, dtype=np.float64)
    if not np.all(np.isfinite(result)) or np.any(np.abs(result) > 1e6):
        raise ValueError('Non-finite or excessive colour sample')
    if triple and (result.ndim == 0 or result.shape[-1] != 3):
        raise ValueError('The last colour dimension must contain three channels')
    if low is not None and np.any(result < low):
        raise ValueError('Colour sample is below the supported range')
    if high is not None and np.any(result > high):
        raise ValueError('Colour sample is above the supported range')
    return result


def srgb_to_linear(rgb):
    values = _array(rgb, low=0.0, high=1.0)
    return np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(rgb):
    values = _array(rgb, low=0.0, high=1.0)
    return np.where(values <= 0.0031308, 12.92 * values, 1.055 * values ** (1.0 / 2.4) - 0.055)


def rgb_to_xyz(rgb):
    values = _array(rgb, triple=True, low=0.0, high=1.0)
    return (srgb_to_linear(values) @ RGB_TO_XYZ.T) * 100.0


srgb_to_xyz = rgb_to_xyz


def xyz_to_lab(xyz, white_xyz=D65_XYZ):
    values = _array(xyz, triple=True, low=0.0)
    white = _array(white_xyz, triple=True, low=0.0)
    if white.shape != (3,) or np.any(white <= 0.0):
        raise ValueError('The reference white must be three positive XYZ values')
    ratio = values / white
    delta = 6.0 / 29.0
    f = np.where(ratio > delta ** 3, np.cbrt(ratio), ratio / (3.0 * delta ** 2) + 4.0 / 29.0)
    return np.stack((116.0 * f[..., 1] - 16.0,
                     500.0 * (f[..., 0] - f[..., 1]),
                     200.0 * (f[..., 1] - f[..., 2])), axis=-1)


def delta_e_2000(lab1, lab2):
    """CIEDE2000, unit parametric factors, accepting matching/broadcast Lab arrays."""
    first, second = np.broadcast_arrays(_array(lab1, triple=True), _array(lab2, triple=True))
    l1, a1, b1 = np.moveaxis(first, -1, 0)
    l2, a2, b2 = np.moveaxis(second, -1, 0)
    cbar = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2.0
    g = (1.0 - np.sqrt(cbar ** 7 / (cbar ** 7 + 25.0 ** 7))) / 2.0
    ap1, ap2 = (1.0 + g) * a1, (1.0 + g) * a2
    cp1, cp2 = np.hypot(ap1, b1), np.hypot(ap2, b2)
    hp1, hp2 = np.degrees(np.arctan2(b1, ap1)) % 360.0, np.degrees(np.arctan2(b2, ap2)) % 360.0
    hp1, hp2 = np.where(cp1 == 0, 0.0, hp1), np.where(cp2 == 0, 0.0, hp2)
    dl, dc = l2 - l1, cp2 - cp1
    dh = hp2 - hp1
    zero_chroma = cp1 * cp2 == 0.0
    dh = np.where(zero_chroma, 0.0, np.where(dh > 180.0, dh - 360.0, np.where(dh < -180.0, dh + 360.0, dh)))
    d_h = 2.0 * np.sqrt(cp1 * cp2) * np.sin(np.radians(dh / 2.0))
    lm, cm = (l1 + l2) / 2.0, (cp1 + cp2) / 2.0
    hsum = hp1 + hp2
    hm = np.where(zero_chroma, hsum,
                  np.where(np.abs(hp1 - hp2) <= 180.0, hsum / 2.0,
                           np.where(hsum < 360.0, (hsum + 360.0) / 2.0, (hsum - 360.0) / 2.0)))
    cos = lambda angle: np.cos(np.radians(angle))
    t = 1.0 - 0.17 * cos(hm - 30.0) + 0.24 * cos(2.0 * hm) + 0.32 * cos(3.0 * hm + 6.0) - 0.20 * cos(4.0 * hm - 63.0)
    sl = 1.0 + 0.015 * (lm - 50.0) ** 2 / np.sqrt(20.0 + (lm - 50.0) ** 2)
    sc, sh = 1.0 + 0.045 * cm, 1.0 + 0.015 * cm * t
    rt = -2.0 * np.sqrt(cm ** 7 / (cm ** 7 + 25.0 ** 7)) * np.sin(np.radians(60.0 * np.exp(-((hm - 275.0) / 25.0) ** 2)))
    light, chroma, hue = dl / sl, dc / sc, d_h / sh
    return np.sqrt(np.maximum(0.0, light ** 2 + chroma ** 2 + hue ** 2 + rt * chroma * hue))


def _daylight_xy(kelvin):
    # Standard CIE daylight chromaticity approximation, valid 4000..25000 K.
    if not 4000.0 <= kelvin <= 25000.0:
        raise ValueError('White point outside the CIE daylight approximation')
    if kelvin <= 7000.0:
        coefficients = (-4.6070e9, 2.9678e6, 99.11, 0.244063)
    else:
        coefficients = (-2.0064e9, 1.9018e6, 247.48, 0.237040)
    reciprocal = 1.0 / kelvin
    x = np.polyval(coefficients, reciprocal)
    return float(x), float(-3.0 * x * x + 2.87 * x - 0.275)


def _daylight_uv(mired):
    x, y = _daylight_xy(1e6 / mired)
    denominator = -2.0 * x + 12.0 * y + 3.0
    return np.array((4.0 * x / denominator, 6.0 * y / denominator))


def whitepoint_gains(temperature_mired=0.0, tint_duv=0.0):
    """Relative RGB gains. Positive temperature warms; positive Duv is greener.

    A CIE daylight reference near D65 and linear sRGB primaries are used only as
    a mathematical reference.  This does not estimate an actual panel white.
    """
    temperature = _number(temperature_mired, 'temperature_mired', -50.0, 50.0)
    tint = _number(tint_duv, 'tint_duv', -0.02, 0.02)
    if temperature == 0.0 and tint == 0.0:
        return np.ones(3)
    reference = 1e6 / 6504.0
    at = reference + temperature
    tangent = _daylight_uv(at + 0.1) - _daylight_uv(at - 0.1)
    normal = np.array((-tangent[1], tangent[0]))
    normal /= np.linalg.norm(normal)
    if normal[1] < 0.0:
        normal *= -1.0

    def to_rgb(uv):
        u, v = uv
        denominator = 2.0 * u - 8.0 * v + 4.0
        x, y = 3.0 * u / denominator, 2.0 * v / denominator
        return np.linalg.solve(RGB_TO_XYZ, np.array((x / y, 1.0, (1.0 - x - y) / y)))

    ratio = to_rgb(_daylight_uv(at) + tint * normal) / to_rgb(_daylight_uv(reference))
    if not np.all(np.isfinite(ratio)) or np.any(ratio <= 0.0):
        raise ValueError('Requested white point is outside positive RGB gains')
    return ratio / np.max(ratio)


def color_matrix(saturation=1.0, hue_degrees=0.0):
    """Rotate two chroma coordinates while exactly retaining the luma coordinate."""
    saturation = _number(saturation, 'saturation', 0.0, 2.0)
    degrees = _number(hue_degrees, 'hue_degrees', -30.0, 30.0)
    if saturation == 1.0 and degrees == 0.0:
        return np.eye(3)
    basis = np.array((LUMA, (1.0, 0.0, -1.0), (-0.5, 1.0, -0.5)))
    angle = math.radians(degrees)
    cosine, sine = saturation * math.cos(angle), saturation * math.sin(angle)
    rotation = np.array(((1.0, 0.0, 0.0), (0.0, cosine, -sine), (0.0, sine, cosine)))
    return np.linalg.solve(basis, rotation @ basis)


def tone_curve(values, gamma_relative=1.0, contrast=0.0):
    values = _array(values, low=0.0, high=1.0)
    gamma = _number(gamma_relative, 'gamma_relative', 0.5, 2.0)
    contrast = _number(contrast, 'contrast', -0.5, 0.5)
    if gamma == 1.0 and contrast == 0.0:
        return values.copy()
    powered = values ** gamma
    return powered + contrast * powered * (1.0 - powered) * (2.0 * powered - 1.0)


def apply_rgb(rgb, parameters=None):
    """Apply the offline preview: decode, gain, matrix, clip, tone, encode.

    Out-of-gamut matrix results are clipped for preview.  Identity returns an
    exact copy, with no transfer-function round trip and no assumed panel gamma.
    """
    values = _array(rgb, triple=True, low=0.0, high=1.0)
    parameters = normalize_parameters(parameters)
    if parameters == _NEUTRAL_PARAMETERS:
        return values.copy()
    gains = whitepoint_gains(parameters['temperature_mired'], parameters['tint_duv']) * parameters['rgb_gain']
    linear = srgb_to_linear(values) * gains
    linear = linear @ color_matrix(parameters['saturation'], parameters['hue_degrees']).T
    linear = np.clip(linear, 0.0, 1.0)
    return np.clip(linear_to_srgb(tone_curve(linear, parameters['gamma_relative'], parameters['contrast'])), 0.0, 1.0)

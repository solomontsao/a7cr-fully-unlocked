"""Fixed, bounded configuration for the independent display consumer.

The desktop evaluates standard colour maths once.  The CP consumer only uses
integer products and an exact 2048-entry native-code transfer table.  This is
not the six-slot creative-look SD BIN and is not a device import format.
"""
from __future__ import annotations

import hashlib
import json
import struct

from .native import NativeParameters, _round

CONFIG_BYTES = 4176
CONFIG_MAGIC = b'DCL1'
CONFIG_VERSION = 1
CONFIG_SCHEMA = 'a7cr-display-immutable-config/1'
ABI_DESCRIPTION = {
    'schema': CONFIG_SCHEMA, 'bytes': CONFIG_BYTES, 'little_endian': True,
    'header': ['magic', 'version', 'bytes', 'enabled', 'panel_slot', 'curve_points', 'reserved0', 'reserved1'],
    'rgb_gain': '3 uint32 Q16 multipliers, 0..65536',
    'matrix': '9 int32 Q16 multipliers, -262144..262144, native precomposition',
    'curve': '2048 uint16 native-output-code entries, monotone 0..2047',
    'panel_slot': 0, 'supported_display_channel': 1,
    'original_channel_routing_preserved': True,
}
ABI_SHA256 = hashlib.sha256(json.dumps(ABI_DESCRIPTION, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def make_config(parameters=None, *, enabled=True):
    from display_studio.color import DEFAULT_PARAMETERS, color_matrix, normalize_parameters, tone_curve, whitepoint_gains
    if type(enabled) is not bool:
        raise ValueError('enabled must be a boolean')
    parameters = normalize_parameters(parameters)
    effectful = enabled and parameters != DEFAULT_PARAMETERS
    gains = tuple(_round(float(value) * 65536) for value in
                  whitepoint_gains(parameters['temperature_mired'], parameters['tint_duv']) * parameters['rgb_gain'])
    matrix = tuple(_round(float(value) * 65536) for row in color_matrix(parameters['saturation'], parameters['hue_degrees']) for value in row)
    curve = tuple(_round(float(value) * 2047) for value in tone_curve(
        [i / 2047 for i in range(2048)], parameters['gamma_relative'], parameters['contrast']))
    raw = CONFIG_MAGIC + struct.pack('<7I', CONFIG_VERSION, CONFIG_BYTES, int(effectful), 0, 2048, 0, 0)
    raw += struct.pack('<3I9i2048H', *gains, *matrix, *curve)
    parsed = parse_config(raw)
    canonical = json.dumps(parameters, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return raw, dict(schema=CONFIG_SCHEMA, abi_sha256=ABI_SHA256, bytes=CONFIG_BYTES,
                     sha256=hashlib.sha256(raw).hexdigest(), parameters=parameters,
                     parameters_sha256=hashlib.sha256(canonical).hexdigest(),
                     requested_enabled=enabled, effectful=parsed['enabled'],
                     mapping='native code-domain; physical preview equivalence pending')


def parse_config(raw):
    if type(raw) is not bytes or len(raw) != CONFIG_BYTES or raw[:4] != CONFIG_MAGIC:
        raise ValueError('Unknown or truncated immutable display configuration')
    version, size, enabled, slot, points, r0, r1 = struct.unpack_from('<7I', raw, 4)
    if (version, size, slot, points, r0, r1) != (1, CONFIG_BYTES, 0, 2048, 0, 0) or enabled not in (0, 1):
        raise ValueError('Immutable display configuration header differs')
    values = struct.unpack_from('<3I9i2048H', raw, 32)
    gains, matrix, curve = values[:3], values[3:12], values[12:]
    if any(value > 65536 for value in gains) or any(not -262144 <= value <= 262144 for value in matrix):
        raise ValueError('Immutable fixed-point multiplier exceeds its bound')
    if curve[0] != 0 or curve[-1] != 2047 or any(v > 2047 for v in curve) or any(a > b for a, b in zip(curve, curve[1:])):
        raise ValueError('Immutable native transfer table is invalid')
    return dict(enabled=bool(enabled), gains=gains, matrix=matrix, curve=curve)


def compose_fixed(baseline, raw):
    """Independent integer reference for consumer verification, with full fallback."""
    if not isinstance(baseline, NativeParameters):
        raise TypeError('A validated native baseline is required')
    config = parse_config(raw)
    if not config['enabled']:
        return baseline
    def rounded(value):
        return -((-value + 32768) >> 16) if value < 0 else ((value + 32768) >> 16)
    coefficients = []
    for row in range(3):
        for col in range(3):
            value = rounded(sum(baseline.signed_matrix[row][k] * config['matrix'][k * 3 + col] for k in range(3)))
            if not -512 <= value <= 511:
                return baseline
            coefficients.append(value & 65535)
    gains = tuple((value * factor + 32768) >> 16 for value, factor in zip(baseline.rgb_gain, config['gains']))
    curves = tuple(tuple(config['curve'][value] for value in channel) for channel in baseline.gamma)
    return NativeParameters(gains, tuple(coefficients) + baseline.matrix2_words[9:], curves)

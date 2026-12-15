"""Preserving, non-accumulating display parameter composition for offline study.

Native Matrix2 contains nine signed 10-bit Q8 coefficients followed by three
offset words.  Their complete 16-bit input words are retained in snapshots.
The relative matrix is applied before the native matrix, leaving native offsets
unchanged.  The relative curve acts on normalized native output codes.  This is
an explicit experimental mapping, not a measured panel transfer model and not
an assertion of equivalence with the desktop sRGB/linear-light preview.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import struct


def _integers(values, length, maximum, name):
    if type(values) not in (tuple, list) or len(values) != length:
        raise ValueError(f'{name} must contain {length} integers')
    if any(type(value) is not int or not 0 <= value <= maximum for value in values):
        raise ValueError(f'{name} values must be integers in 0..{maximum}')
    return tuple(values)


@dataclass(frozen=True)
class NativeParameters:
    rgb_gain: tuple[int, int, int]
    matrix2_words: tuple[int, ...]
    gamma: tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]]

    def __post_init__(self):
        object.__setattr__(self, 'rgb_gain', _integers(self.rgb_gain, 3, 255, 'RGB gain'))
        object.__setattr__(self, 'matrix2_words', _integers(self.matrix2_words, 12, 65535, 'Matrix2'))
        if type(self.gamma) not in (tuple, list) or len(self.gamma) != 3:
            raise ValueError('Gamma must contain three 49-point channels')
        channels = tuple(_integers(channel, 49, 2047, 'Gamma channel') for channel in self.gamma)
        if any(any(a > b for a, b in zip(channel, channel[1:])) for channel in channels):
            raise ValueError('Gamma channels must be nondecreasing')
        object.__setattr__(self, 'gamma', channels)

    def to_bytes(self):
        """A canonical 321-byte research snapshot, not a firmware or SD format."""
        return bytes(self.rgb_gain) + struct.pack('<12H', *self.matrix2_words) + struct.pack('<147H', *(v for row in self.gamma for v in row))

    @classmethod
    def from_bytes(cls, data):
        if type(data) is not bytes or len(data) != 321:
            raise ValueError('A native display snapshot is exactly 321 bytes')
        gamma = struct.unpack_from('<147H', data, 27)
        return cls(tuple(data[:3]), struct.unpack_from('<12H', data, 3), tuple(tuple(gamma[i:i + 49]) for i in (0, 49, 98)))

    @property
    def sha256(self):
        return hashlib.sha256(self.to_bytes()).hexdigest()

    @property
    def signed_matrix(self):
        def signed(word):
            word &= 1023
            return word - 1024 if word >= 512 else word
        return tuple(tuple(signed(self.matrix2_words[row * 3 + col]) for col in range(3)) for row in range(3))

    def to_dict(self):
        return dict(rgb_gain=list(self.rgb_gain), matrix2_words=list(self.matrix2_words),
                    gamma=[list(channel) for channel in self.gamma], sha256=self.sha256)


def _round(value):
    return math.floor(value + 0.5) if value >= 0 else math.ceil(value - 0.5)


def compose_parameters(baseline, parameters=None):
    """Compose from the captured baseline; never reuse an adjusted snapshot.

    Range overflow is rejected instead of silently clipping signed native
    coefficients.  Three complete offset words remain bit-for-bit unchanged.
    A no-op returns the exact baseline, including unused upper matrix bits.
    """
    from display_studio.color import DEFAULT_PARAMETERS, color_matrix, normalize_parameters, tone_curve, whitepoint_gains
    if not isinstance(baseline, NativeParameters):
        raise TypeError('A validated native baseline is required')
    parameters = normalize_parameters(parameters)
    if parameters == DEFAULT_PARAMETERS:
        return baseline
    gains = whitepoint_gains(parameters['temperature_mired'], parameters['tint_duv']) * parameters['rgb_gain']
    rgb = tuple(_round(value * float(gain)) for value, gain in zip(baseline.rgb_gain, gains))
    correction = color_matrix(parameters['saturation'], parameters['hue_degrees'])
    coefficients = []
    if parameters['saturation'] == 1.0 and parameters['hue_degrees'] == 0.0:
        coefficients = list(baseline.matrix2_words[:9])
    else:
        native = baseline.signed_matrix
        for row in range(3):
            for col in range(3):
                value = _round(sum(native[row][k] * float(correction[k, col]) for k in range(3)))
                if not -512 <= value <= 511:
                    raise ValueError('Relative matrix exceeds signed 10-bit native range')
                coefficients.append(value & 65535)
    gamma = baseline.gamma
    if parameters['gamma_relative'] != 1.0 or parameters['contrast'] != 0.0:
        gamma = tuple(tuple(_round(float(value) * 2047) for value in tone_curve(
            [v / 2047 for v in channel], parameters['gamma_relative'], parameters['contrast'])) for channel in gamma)
    return NativeParameters(rgb, tuple(coefficients) + baseline.matrix2_words[9:], gamma)


class NativeTransaction:
    """Offline whole-parameter transaction, with one immutable source snapshot.

    This models a candidate publication transaction.  It is not an on-camera
    frame fence, register latch, persistent recovery journal or device writer.
    """
    def __init__(self, baseline):
        if not isinstance(baseline, NativeParameters):
            raise TypeError('A validated native baseline is required')
        self._baseline = baseline
        self._current = baseline
        self._generation = 0

    @property
    def baseline(self):
        return self._baseline

    @property
    def current(self):
        return self._current

    @property
    def generation(self):
        return self._generation

    def apply(self, parameters):
        candidate = compose_parameters(self._baseline, parameters)
        self._current = candidate
        self._generation += 1
        return candidate

    def restore(self):
        self._current = self._baseline
        self._generation += 1
        return self._current

    def replace_baseline(self, baseline):
        if self._current != self._baseline:
            raise ValueError('Restore the current baseline before replacing its provenance')
        if not isinstance(baseline, NativeParameters):
            raise TypeError('A validated native baseline is required')
        self._baseline = self._current = baseline
        self._generation += 1

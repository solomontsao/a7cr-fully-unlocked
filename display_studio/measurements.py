"""Explicitly labelled colour measurements and reference-space error reports.

CSV XYZ values are relative tristimulus values with reference Y=100, not raw
cd/m² readings. 'measured' is an operator declaration, never hardware approval.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
import io
import json
import math
from pathlib import Path
import re
from types import MappingProxyType

import numpy as np

from .color import D65_XYZ, delta_e_2000, rgb_to_xyz, xyz_to_lab
from .project import atomic_write, canonical_bytes, read_bytes, sha256

REPORT_SCHEMA = 'a7cr-display-measurement-report/1'
CSV_COLUMNS = ('patch_id', 'r', 'g', 'b', 'X', 'Y', 'Z')
VERIFICATION = {'hardware_verified': False, 'display_calibration_verified': False, 'camera_io': False}
MAX_PATCHES = 10000


def _label(value, name, maximum=256, *, required=False):
    if type(value) is not str or len(value) > maximum or any(ord(ch) < 32 for ch in value):
        raise ValueError(f'Invalid {name}')
    if required and not value.strip():
        raise ValueError(f'{name} is required')
    return value


def _finite(value, name, low=0.0, high=10000.0):
    if type(value) not in (float, int) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{name} must be a finite number within [{low}, {high}]')
    return float(value)


@dataclass(frozen=True)
class MeasurementSet:
    rows: tuple
    source_kind: str
    instrument: str = ''
    white_xyz: tuple = D65_XYZ
    source_sha256: str = ''
    source_name: str = 'memory'
    notes: str = ''

    def __post_init__(self):
        if self.source_kind not in ('synthetic', 'measured'):
            raise ValueError('source_kind must explicitly be synthetic or measured')
        _label(self.instrument, 'instrument', required=self.source_kind == 'measured')
        _label(self.notes, 'notes', 4096)
        name = _label(self.source_name, 'source_name')
        object.__setattr__(self, 'source_name', name.replace('\\', '/').rsplit('/', 1)[-1])
        if type(self.source_sha256) is not str or (self.source_sha256 and re.fullmatch('[0-9a-f]{64}', self.source_sha256) is None):
            raise ValueError('Invalid source SHA-256')
        if type(self.white_xyz) not in (tuple, list) or len(self.white_xyz) != 3:
            raise ValueError('white_xyz requires three positive relative XYZ values')
        white = tuple(_finite(x, 'white_xyz', 1e-9, 10000.0) for x in self.white_xyz)
        if abs(white[1] - 100.0) > 1e-9:
            raise ValueError('CSV reference white Y must equal 100')
        object.__setattr__(self, 'white_xyz', white)
        if type(self.rows) not in (tuple, list) or not 1 <= len(self.rows) <= MAX_PATCHES:
            raise ValueError('Measurement set must contain 1–10000 patches')
        seen, checked = set(), []
        for row in self.rows:
            if not isinstance(row, (dict, MappingProxyType)) or set(row) != {'id', 'rgb', 'xyz'}:
                raise ValueError('Each measurement needs id, rgb and xyz')
            identity = _label(row['id'], 'patch_id', 80, required=True)
            if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}', identity) is None or identity in seen:
                raise ValueError('Duplicate or invalid patch_id')
            seen.add(identity)
            rgb, xyz = row['rgb'], row['xyz']
            if type(rgb) not in (tuple, list) or len(rgb) != 3 or any(type(x) is not int or not 0 <= x <= 255 for x in rgb):
                raise ValueError('Patch RGB must be three integers in [0, 255]')
            if type(xyz) not in (tuple, list) or len(xyz) != 3:
                raise ValueError('Patch XYZ must contain three values')
            checked.append(MappingProxyType({'id': identity, 'rgb': tuple(rgb),
                                            'xyz': tuple(_finite(x, 'XYZ') for x in xyz)}))
        object.__setattr__(self, 'rows', tuple(checked))

    def to_dict(self):
        return {'source_kind': self.source_kind, 'instrument': self.instrument,
                'white_xyz': list(self.white_xyz), 'xyz_units': 'relative_Y100',
                'source_sha256': self.source_sha256, 'source_name': self.source_name,
                'notes': self.notes,
                'rows': [{'id': r['id'], 'rgb': list(r['rgb']), 'xyz': list(r['xyz'])} for r in self.rows]}


def load_csv(path, *, source_kind, instrument='', white_xyz=D65_XYZ, notes=''):
    raw = read_bytes(path)
    try:
        reader = csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
        header = next(reader)
        if len(header) != len(set(header)) or set(header) != set(CSV_COLUMNS):
            raise ValueError('CSV requires exactly patch_id,r,g,b,X,Y,Z without duplicate columns')
        rows = []
        for line in reader:
            if len(line) != len(header):
                raise ValueError('CSV row has missing or extra cells')
            fields = dict(zip(header, line))
            rgb = []
            for channel in ('r', 'g', 'b'):
                if re.fullmatch(r'(0|[1-9][0-9]{0,2})', fields[channel]) is None:
                    raise ValueError('CSV RGB values must be decimal integers')
                rgb.append(int(fields[channel]))
            rows.append({'id': fields['patch_id'], 'rgb': rgb,
                         'xyz': [float(fields[c]) for c in ('X', 'Y', 'Z')]})
            if len(rows) > MAX_PATCHES:
                raise ValueError('Too many measurement rows')
    except (UnicodeError, csv.Error, StopIteration) as exc:
        raise ValueError('Invalid UTF-8 measurement CSV') from exc
    return MeasurementSet(tuple(rows), source_kind, instrument, tuple(white_xyz),
                          sha256(raw), Path(path).name, notes)


def evaluate_measurements(measurements):
    if not isinstance(measurements, MeasurementSet):
        raise ValueError('Expected a validated MeasurementSet')
    target = rgb_to_xyz(np.array([r['rgb'] for r in measurements.rows], dtype=float) / 255.0)
    observed = np.array([r['xyz'] for r in measurements.rows])
    target_lab = xyz_to_lab(target, measurements.white_xyz)
    observed_lab = xyz_to_lab(observed, measurements.white_xyz)
    errors = delta_e_2000(target_lab, observed_lab)
    errors76 = np.linalg.norm(target_lab - observed_lab, axis=-1)
    result = {'schema': REPORT_SCHEMA, 'report_type': 'single',
              'source_kind': measurements.source_kind, 'instrument': measurements.instrument,
              'source_declaration': 'operator-declared measurement' if measurements.source_kind == 'measured' else 'synthetic reference exercise',
              'source_name': measurements.source_name, 'source_sha256': measurements.source_sha256,
              'white_xyz': list(measurements.white_xyz), 'xyz_units': 'relative_Y100',
              'notes': measurements.notes,
              'summary': {'count': len(errors), 'mean_delta_e_2000': float(np.mean(errors)),
                          'max_delta_e_2000': float(np.max(errors)),
                          'mean_delta_e_76': float(np.mean(errors76)), 'max_delta_e_76': float(np.max(errors76))},
              'patches': [], 'verification': dict(VERIFICATION)}
    for index, row in enumerate(measurements.rows):
        result['patches'].append({'id': row['id'], 'rgb': list(row['rgb']),
                                  'reference_xyz': target[index].tolist(), 'observed_xyz': observed[index].tolist(),
                                  'reference_lab': target_lab[index].tolist(), 'observed_lab': observed_lab[index].tolist(),
                                  'delta_e_2000': float(errors[index]), 'delta_e_76': float(errors76[index])})
    canonical_bytes(result)
    return result


def compare_measurements(before, after):
    if not isinstance(before, MeasurementSet) or not isinstance(after, MeasurementSet):
        raise ValueError('Comparison requires two validated measurement sets')
    targets = lambda m: {r['id']: r['rgb'] for r in m.rows}
    if before.source_kind != after.source_kind or before.white_xyz != after.white_xyz or targets(before) != targets(after):
        raise ValueError('Comparison requires the same source kind, reference white, patch IDs and RGB values')
    previous, current = evaluate_measurements(before), evaluate_measurements(after)
    first, last = previous['summary']['mean_delta_e_2000'], current['summary']['mean_delta_e_2000']
    return {'schema': REPORT_SCHEMA, 'report_type': 'comparison', 'source_kind': before.source_kind,
            'before': previous, 'after': current,
            'summary': {'count': len(before.rows), 'before_mean_delta_e_2000': first,
                        'after_mean_delta_e_2000': last, 'change_mean_delta_e_2000': last - first},
            'verification': dict(VERIFICATION)}


def save_report(report, path, *, overwrite=False, expected_sha256=None):
    if type(report) is not dict or report.get('schema') != REPORT_SCHEMA or report.get('report_type') not in ('single', 'comparison'):
        raise ValueError('Unknown display measurement report')
    if canonical_bytes(report.get('verification')) != canonical_bytes(VERIFICATION):
        raise ValueError('Offline reports cannot assert device or calibration verification')
    if report['report_type'] == 'comparison':
        for key in ('before', 'after'):
            if type(report.get(key)) is not dict or canonical_bytes(report[key].get('verification')) != canonical_bytes(VERIFICATION):
                raise ValueError('Invalid comparison verification boundary')
    if 'display_studio_context' in report:
        context = report['display_studio_context']
        if type(context) is not dict or context.get('scope') != 'offline_preview' or context.get('applied_to_device') is not False:
            raise ValueError('Display Studio context must remain an unapplied offline preview')
    canonical_bytes(report)
    raw = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf-8')
    return atomic_write(path, raw, overwrite=overwrite, expected_sha256=expected_sha256)

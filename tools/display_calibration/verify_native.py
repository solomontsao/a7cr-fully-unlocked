"""Generate evidence from four exact, existing local firmware images.

Run as ``python -m tools.display_calibration.verify_native --help``.  The sole
output is a newly created JSON report.  Inputs and device state are untouched.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .evidence import compare_firmware, sha256
from .native import NativeParameters, compose_parameters
from .native_replay import replay_restore


def representative_baseline():
    """Asymmetric synthetic values, explicitly not a measured camera baseline."""
    return NativeParameters((126, 130, 132),
                            (256, 4, 65532, 65533, 257, 2, 1, 65534, 256, 65535, 17, 64000),
                            tuple(tuple(round(2047 * (i / 48) ** exponent) for i in range(49))
                                  for exponent in (1.1, 1.2, 1.3)))


def verify(cp253, ap253, cp270, ap270):
    import unicorn
    comparison = compare_firmware(cp253, ap253, cp270, ap270)
    baseline = representative_baseline()
    parameters = dict(temperature_mired=20, hue_degrees=4, saturation=1.1,
                      gamma_relative=1.3, contrast=.2)
    adjusted = compose_parameters(baseline, parameters)
    replays = {version: replay_restore(cp, baseline, adjusted)
               for version, cp in (('2.53', cp253), ('2.70', cp270))}
    if replays['2.53']['adjusted']['register_after_sha256'] != replays['2.70']['adjusted']['register_after_sha256']:
        raise ValueError('The two baselines consume the same display parameters differently')
    root = Path(__file__).resolve().parents[2]
    source_names = ('tools/display_calibration/__init__.py', 'tools/display_calibration/evidence.py',
                    'tools/display_calibration/native.py', 'tools/display_calibration/native_replay.py',
                    'tools/display_calibration/verify_native.py', 'display_studio/color.py')
    source_hashes = {name: sha256((root / name).read_bytes()) for name in source_names}
    return dict(schema='a7cr-display-native-research-verification/1',
                source_sha256=source_hashes, python_version=sys.version.split()[0],
                emulator_version=unicorn.__version__,
                original_instruction_replay_passed=True, comparison=comparison,
                baseline_origin='synthetic asymmetric test vector, not camera readback',
                parameter_mapping='native-code-domain experimental mapping; not desktop preview equivalence',
                relative_parameters=parameters, baseline=baseline.to_dict(), adjusted=adjusted.to_dict(),
                replays=replays, camera_io=False, inputs_modified=False,
                firmware_adapter_installed=False, lcd_identity_established=False,
                lcd_identity_scope='physical output binding; software logical panel slot is separately confirmed',
                software_logical_panel_slot_confirmed=True, logical_panel_slot=0,
                hardware_acceptance='pending')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('cp253', 'ap253', 'cp270', 'ap270'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True, help='New JSON file; existing files are not overwritten')
    args = parser.parse_args(argv)
    paths = [getattr(args, name) for name in ('cp253', 'ap253', 'cp270', 'ap270')]
    if args.report.resolve() in {path.resolve() for path in paths}:
        raise ValueError('The report must not replace an input image')
    inputs = [path.read_bytes() for path in paths]
    report = verify(*inputs)
    if any(path.read_bytes() != content for path, content in zip(paths, inputs)):
        raise ValueError('An input changed during verification')
    with args.report.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report_sha256=sha256(args.report.read_bytes()),
                          original_instruction_replay_passed=True, camera_io=False,
                          firmware_adapter_installed=False), sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

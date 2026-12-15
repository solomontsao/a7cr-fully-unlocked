"""Create source-bound evidence for the assembled ordinary-display consumer.

Four exact local firmware files are required.  Output is a new JSON file only;
no image is transmitted, installed, signed or written over an input.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .config import compose_fixed
from .consumer_replay import ConsumerReplay
from .evidence import sha256
from .native import NativeParameters
from .verify_native import representative_baseline


def verify(cp253, ap253, cp270, ap270):
    import unicorn
    baseline = representative_baseline()
    parameters = dict(temperature_mired=20, tint_duv=-.003, saturation=1.1,
                      hue_degrees=3, gamma_relative=1.3, contrast=.1, rgb_gain=[.8, .9, 1])
    other = NativeParameters((147, 121, 109), baseline.matrix2_words, baseline.gamma)
    versions = {}
    for version, cp, ap in (('2.53', cp253, ap253), ('2.70', cp270, ap270)):
        replay = ConsumerReplay(cp, ap, parameters)
        control = ConsumerReplay(cp, ap, parameters, original_control=True)
        for runner in (replay, control):
            runner.set_native(0, baseline)
            runner.matrix_gamma(0)
        expected = compose_fixed(baseline, replay.config_bytes())
        checks = []
        for caller in ('main', 'a', 'b', 'c'):
            for runner in (replay, control):
                runner.gains(0, caller=caller)
            replay.assert_parameters(expected)
            if replay.native_state_bytes() != control.native_state_bytes():
                raise ValueError('Native RGB bookkeeping changed')
            checks.append('actual_' + caller + '_caller_and_native_state_preserved')
        adjusted_page = replay.register_bytes()
        replay.matrix_gamma(0)
        replay.gains(0)
        if replay.register_bytes() != adjusted_page:
            raise ValueError('Repeated fresh input accumulated adjustment')
        checks.append('repeat_fresh_baseline_no_accumulation')
        for slot in (1, 2, 3, 4):
            replay.set_native(slot, other)
            replay.gains(slot)
            replay.assert_parameters(other)
            if replay.state()['baseline_prepared']:
                raise ValueError('A non-panel shared-channel event retained custom ownership')
            checks.append('shared_channel_slot_' + str(slot) + '_gain_first_full_restore')
            replay.matrix_gamma(0)
            replay.gains(0)
            replay.assert_parameters(expected)
        replay.restore()
        replay.assert_parameters(baseline)
        control.assert_parameters(baseline)
        if replay.register_bytes() != control.register_bytes():
            raise ValueError('The entire original display register page was not restored')
        checks.append('complete_register_page_exact_restore')
        replay.set_native(0, baseline, active=False)
        replay.matrix_gamma(0)
        replay.gains(0)
        replay.assert_parameters(baseline)
        checks.append('inactive_panel_native_passthrough')
        versions[version] = dict(checks=checks, replay=replay.report(),
                                 candidate=replay.candidate['report'])
    root = Path(__file__).resolve().parents[2]
    paths = list((root / 'tools/display_calibration').glob('*.py'))
    paths += [root / 'tools/display_calibration/consumer.c', root / 'tools/display_calibration/consumer_entries.S']
    paths += list((root / 'tools/display_calibration/resources').glob('*'))
    paths += [root / 'display_studio/color.py', root / 'tests/research/test_display_consumer.py']
    source = {path.relative_to(root).as_posix(): sha256(path.read_bytes()) for path in sorted(paths) if path.is_file()}
    return dict(schema='a7cr-display-consumer-verification/1', source_sha256=source,
                python_version=sys.version.split()[0], unicorn_version=unicorn.__version__, versions=versions,
                ordinary_display_adapter_connected=True, actual_upload_callers=6,
                actual_original_getter_and_native_bookkeeping_preserved=True,
                software_logical_panel_slot_confirmed=True, logical_panel_slot=0,
                synthetic_baselines_and_active_records=True, actual_bk4_observed=False,
                complete_rtos_replayed=False, physical_output_isolation_verified=False,
                hardware_latch_confirmed=False, camera_io=False, dat_created=False,
                firmware_installed=False, hardware_acceptance='pending')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('cp253', 'ap253', 'cp270', 'ap270'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    paths = [getattr(args, key) for key in ('cp253', 'ap253', 'cp270', 'ap270')]
    if args.report.resolve() in {path.resolve() for path in paths}:
        raise ValueError('The report must not replace an input')
    images = [path.read_bytes() for path in paths]
    report = verify(*images)
    if any(path.read_bytes() != raw for path, raw in zip(paths, images)):
        raise ValueError('An input changed during verification')
    with args.report.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report_sha256=sha256(args.report.read_bytes()),
                          ordinary_display_adapter_connected=True, camera_io=False,
                          firmware_installed=False), sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

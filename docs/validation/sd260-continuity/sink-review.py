"""Build an independent desktop-only check of the serialized software gate.

Run with --check to compare all three local C builds with the saved numeric
result and its source bindings. Only the three use paths per channel and
bank, clock boundaries and callback ordering of this fixture are tested.
The arbiter's external drain and device observations remain assumptions.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
NATIVE = HERE.parents[2]/'tools/native_recipe'
PROBE = HERE/'sink-review.c'
SOURCE = NATIVE/'continuity_sink.c'
CASES = 4 * 2 * 3  # channels, banks and initial / first repeat / further repeat
EXPECTED = dict(termination_before_use=4*CASES, termination_after_use=3*CASES,
                late_cancel_rejected=CASES, deadline_checks=3*CASES,
                implicit_expiry_stopped=CASES, explicit_expiry_rearmed_consumed=CASES)


def collect(cc):
    sources = (SOURCE, SOURCE.with_suffix('.h'), PROBE, Path(__file__))
    bindings = {p.name: sha256(p.read_bytes()).hexdigest() for p in sources}
    runs = {}
    with TemporaryDirectory(prefix='sink-review-') as tmp:
        for mode in ('O0', 'O2', 'Os'):
            exe = Path(tmp)/('probe-' + mode)
            subprocess.run([cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-' + mode, '-UNDEBUG',
                            '-I', str(NATIVE), str(PROBE), str(SOURCE), '-o', str(exe)], check=True)
            result = json.loads(subprocess.check_output([str(exe)]))
            if result != EXPECTED or any(type(v) is not int for v in result.values()):
                raise ValueError('Unexpected receiver outcomes at ' + mode)
            runs[mode] = result
    return dict(scope=dict(software_only=True, serialized=True, synthetic_events=True,
                           platform_drain_verified=False, camera_io=False,
                           hardware_completion=False, hardware_reset=False,
                           skip_authorized=False, installable=False, format=8, revision=2),
                initial_and_retained_paths=3, channels=4, banks=2, cases_per_build=sum(EXPECTED.values()),
                sources=bindings, runs=runs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cc', default='cc')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    report = json.dumps(collect(args.cc), indent=2, sort_keys=True)
    if args.check and (HERE/'sink-review.json').read_text(encoding='ascii').strip() != report:
        raise ValueError('Archived results or reviewed sources differ')
    print(report)

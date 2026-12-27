"""Reconcile the standalone host colour budget with its C11 experiment.

No proprietary input, camera component, provider, binary or network is needed
for review. The optional compiler runs only the desktop test in a temporary
directory. All costs refer to model messages, never elapsed time or bus bytes.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
RECORD = ROOT / 'docs/validation/sd260-firstframe/colour-budget.json'
SOURCES = (
    'tools/native_recipe/firstframe_budget.c',
    'tools/native_recipe/firstframe_colour.c',
    'tools/native_recipe/continuity_isp.c',
    'tools/native_recipe/continuity_sink.c',
    'tests/sd260_firstframe_budget.c',
)
BINDINGS = (
    *SOURCES,
    'tools/native_recipe/firstframe_budget.h',
    'tools/native_recipe/firstframe_colour.h',
    'tools/native_recipe/continuity_isp.h',
    'tools/native_recipe/continuity_sink.h',
    'tools/native_recipe/colour_receipt.h',
    'tests/sd260_firstframe_colour.c',
)
BUILDS = ('O0', 'O2', 'Os')
CASES = (
    'stable', 'unavailable', 'early', 'paid', 'two', 'loss', 'long',
    'long-unavailable', 'long-storm', 'long-recovered', 'long-checked', 'long-cycles',
)
ORDER = (
    'publications', 'width', 'writes', 'holds', 'retries', 'queries', 'completions',
    'readbacks', 'terminals', 'fences', 'resets', 'confirmation_bytes', 'end_state',
    'consumed', 'modeled_bytes',
)


def require(valid, message):
    if not valid:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(data):
    return json.dumps(data, indent=2, sort_keys=True, allow_nan=False)+'\n'


def plan(name, enabled):
    """Count complete publication classes independently of the C state."""
    require(name in CASES and type(enabled) is bool, 'Unknown policy or workload')
    count = 256 if name.startswith('long-') and name != 'long-unavailable' else 1
    width = 4096 if name in ('long', 'long-unavailable') else 17
    provider = name not in ('unavailable', 'long-unavailable')
    classes = Counter()
    fences = resets = checks = 0
    mode = 2 if provider else 1
    if not provider:
        classes['ordinary'] = 1
    elif name == 'loss':
        classes['loss'] = 1
    elif name == 'paid':
        classes['paid'] = 1
        fences = resets = 1
    elif name in ('stable', 'long'):
        classes['stable'] = 1
    elif name == 'long-cycles':
        classes['early'] = classes['stable'] = count//2
        resets = fences = count//2
        checks = count if enabled else 0
    else:
        classes['early'] = 1
        checks = int(enabled)
        resets = 2*count if name in ('two','long-storm') else 1
        fences = 1 if enabled else min(2, resets)
        if name == 'long-storm' or (enabled and name == 'long-recovered'):
            classes['ordinary'] = count-1
            mode = 3
        elif name in ('long-recovered', 'long-checked'):
            classes['stable'] = count-1
            checks *= 2
        else:
            mode = 5
    require(sum(classes.values()) == count, 'Publication count')
    return classes, count, width, provider, fences, resets, checks, (mode if enabled else 0)


def scenario(name, enabled):
    """Rebuild the full bill from an independent count of N, U and H actions."""
    classes, count, width, provider, fences, resets, checks, mode = plan(name, enabled)
    # Number of ordinary uploads, monitored uploads, holds and full readbacks
    # per publication. A cancelled first readback still costs 1652 bytes.
    definitions = {
        'ordinary': (width, 0, 0, 0),
        'stable': (3, 1, width-4, 1),
        'early': (width-1, 1, 0, 1),
        'paid': (3, 2, width-5, 2),
        'loss': (width-2, 2, 0, 0),
    }
    ordinary, uploaded, holds, reads = [
        sum(n*definitions[k][i] for k,n in classes.items()) for i in range(4)
    ]
    retries = classes['early'] + classes['paid']
    consumed = uploaded+holds
    writes = uploaded+ordinary
    require(writes+holds == count*width, 'Use count')
    total = (1620*ordinary + 1780*uploaded + 128*holds + 1652*reads +
             60*retries + 36*fences + 4*provider + 12*checks)
    return dict(publications=count, width=width, writes=writes, holds=holds, retries=retries,
                queries=consumed+retries, completions=uploaded, readbacks=reads,
                terminals=consumed, fences=fences, resets=resets, confirmation_bytes=12*checks,
                end_state=mode, consumed=consumed, modeled_bytes=total)


def controls():
    segment = 32 + 405*4
    rejected = dict(split=6*segment, format_or_order=8, retry=14,
                    missing_or_late=2+32*3+1, ambiguous_after_action=36*3+1,
                    checked_reentry=18)
    return dict(split_boundaries=segment, split_attempts=7*segment,
                split_success=segment, rejects=rejected, stops=sum(rejected.values()))


def expected():
    rows = []
    cases = {}
    for enabled in (False, True):
        for name in CASES:
            values = scenario(name, enabled)
            rows.append(' '.join(map(str, (name,int(enabled),*(values[k] for k in ORDER)))))
            cases.setdefault(name, {})['optional' if enabled else 'controller'] = values
    ctl = controls()
    counts = ctl['rejects']
    rows.append(' '.join(map(str, (
        'controls',ctl['split_attempts'],counts['retry'],counts['missing_or_late'],
        counts['ambiguous_after_action'],counts['checked_reentry'],ctl['stops'],
    ))))
    return cases,ctl,('\n'.join(rows)+'\n').encode('ascii')


def reference():
    cases,ctl,lines = expected()
    return dict(schema='sd260-r2-colour-budget-1', format=8, revision=2,
                source_sha256={p:digest((ROOT/p).read_bytes()) for p in BINDINGS},
                compiler_outputs={level:digest(lines) for level in BUILDS},
                cases=cases, controls=ctl,
                mode_codes=dict(controller=0, ordinary=1, delegated=2, contained=3, stopped=4, paused=5),
                confirmation_sample_bytes=12, scheduled_by_host=True, table='synthetic',
                camera_io=False, firmware_modified=False, platform_provider=False,
                hardware_bandwidth=False, physical_completion=False, physical_reset=False,
                physical_consumption=False, authorized_to_skip_upload=False,
                timing_bound=False, installable=False)


def validate(raw):
    data = reference()
    require(dump(data).encode('ascii') == raw, 'Host policy evidence differs')
    return data


def review():
    return validate(RECORD.read_bytes())


def rebuild(cc):
    raw = expected()[2]
    hashes = {}
    with TemporaryDirectory(prefix='colour-budget-') as temp:
        executable = Path(temp)/'budget'
        for level in BUILDS:
            subprocess.run([cc, '-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic',
                            '-'+level, *(str(ROOT/s) for s in SOURCES), '-o', str(executable)],
                           check=True, timeout=90)
            actual = subprocess.check_output([str(executable)], timeout=120)
            require(actual == raw, 'C11 records differ from the independent budget at '+level)
            hashes[level] = digest(actual)
    return hashes


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument('--cc', help='Also compile and run all C11 comparisons with this compiler')
    args = cli.parse_args()
    report = review()
    if args.cc:
        require(rebuild(args.cc) == report['compiler_outputs'], 'Compiler output differs')
    print(dump(report), end='')

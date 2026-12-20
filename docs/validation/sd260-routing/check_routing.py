"""Verify recorded offline evidence and portable tools; never access a camera."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent / 'sd260-platform'), str(ROOT)]
import check_platform as old
from scripts.package_sd_260_routing import contents, NAME, FOLDER

BASE = '630bee855a68bacd366a7ac44b27c531cbfbd592'
COUNTS = {'sd260_size': 90}
FILES = ['tests/test_' + name + '.py' for name in COUNTS]
FLAGS = dict(old.FLAGS)
CANDIDATE = 'b200b3677ce524e787912432439ce8ab62088848fee6be51aac20b9640321d34'
OLD_BINDINGS = {
    'README.md': 'd6606fb3ed3e64395bb97c6f58b96a71097e72234a08ce9d498636a0db8b4d60',
    'docs/validation/sd260-stream/manifest.json':
        'e9a4279470d64be36de2f9afdadf2dfc1f86274f6824863e538e79cdff832499',
    'docs/validation/sd260-handoff/manifest.json':
        '6b5ec7faf110669964c1ca314302ca9810907f115c1aa3437b80ae8bc0a96268',
}

def read(name):
    return json.loads((HERE / name).read_bytes())

def results(paths):
    rows = {}
    baseline = old.results(old.HERE / 'tests.xml')
    del baseline  # The archived older suite is checked, not re-executed.
    known = old.old.old.baseline.read('boot.json')
    identities = old.old.identities(old.old.HERE / 'tests.xml')
    required = {'cp_source_sha256', 'ui_inventory_sha256', 'synthetic_cp_descriptor'}
    for path in paths:
        raw = path.read_bytes()
        if path.suffix == '.gz':
            raw = gzip.decompress(raw)
        root = ET.fromstring(raw)
        groups = root.findall('testsuite')
        assert root.tag == 'testsuites' and groups
        assert len(groups) == len(list(root.iter('testsuite')))
        for group in groups:
            assert all(group.get(k) == '0' for k in ('errors', 'failures', 'skipped'))
            assert all(ch.tag in ('properties', 'testcase') for ch in group)
            cases = group.findall('testcase')
            assert int(group.get('tests')) == len(cases) > 0
            pairs = [(p.attrib['name'], p.attrib['value'])
                     for p in group.findall('properties/property')]
            props = dict(pairs)
            assert len(props) == len(pairs) and set(props) == required | set(identities)
            for key in required:
                assert props[key] == str(known[key]), key
            for key, value in identities.items():
                assert json.loads(props[key]) == value, key
            for case in cases:
                key = (case.attrib['classname'], case.attrib['name'])
                assert key not in rows and all(ch.tag == 'properties' for ch in case)
                values = [(p.attrib['name'], p.attrib['value']) for p in case.iter('property')]
                rows[key] = dict(values)
                assert len(rows[key]) == len(values)
        assert len(list(root.iter('testcase'))) == sum(len(g.findall('testcase')) for g in groups)
    assert Counter(k[0] for k in rows) == {'tests.test_' + k: v for k, v in COUNTS.items()}
    return rows

def objects(rows, key):
    return [json.loads(p[key]) for p in rows.values() if key in p]

def summarize(rows):
    inventory, = objects(rows, 'size_inventory')
    complete = inventory['complete']
    assert complete == read('size-plain.json')
    assert inventory['baseline'] == read('baseline-plain.json')
    assert inventory['lto'] == read('size-lto.json')
    assert complete['code_bytes'] == 32344 and complete['margin'] == 424
    assert complete['sha256'] == CANDIDATE
    assert len(complete['retained_entries']) == 15
    assert complete['extra_allocated_bytes'] == complete['bss_bytes'] == 0
    assert not complete['installable'] and not complete['camera_bindings_verified']
    paths, = objects(rows, 'compact_paths')
    assert paths['count'] == 213 and paths['saved_bytes'] == 1160
    assert paths['compact']['sha256'] == CANDIDATE
    assert paths['flat']['code_bytes'] == 33504
    compact = objects(rows, 'compact')
    size = objects(rows, 'size')
    assert len(compact) == 17 and len(size) == 71
    for t in compact + size:
        assert t['code']['sha256'] == CANDIDATE and not t['installable']
        assert not t['camera_io'] and not t['platform_ipc']
    assert all(not t['hardware_ack'] and t['sd_log_calls'] == 0 for t in compact)
    assert all(t['same_cpu'] and t['same_elf'] and not t['copy_of_ap_code_mapped'] for t in size)
    cases = Counter(t['case'] for t in size)
    assert cases == {'complete-transport': 1, 'bad-frame': 24, 'bad-envelope': 14,
        'cancel': 4, 'deadline': 4, 'lost-final-ack': 1,
        'sent-before-consumer-timeout': 1, 'complete-offer-refused': 3,
        'new-generation': 4, 'identity-order': 10, 'unaligned': 5}
    full, = [t for t in size if t['case'] == 'complete-transport']
    assert full['frame_count'] == full['receipt_count'] == 12
    assert full['offer_bytes'] == 2688
    assert full['transaction_mapping_bytes'] == 33812912
    assert full['observed_worker_stack_written_bytes'] == 17480
    assert full['configured_worker_stack_bytes'] == 262144
    assert full['platform_stack_bound'] is None
    return dict(schema='a7cr-routing-offline-1', base=BASE, counts=COUNTS,
        current_cases=len(rows), historical_cases={'platform': 184, 'handoff': 565},
        historical_suites_rerun=False, flags=FLAGS,
        application=dict(code_bytes=32344, spare_bytes=424, sha256=CANDIDATE,
            saved_same_configuration_bytes=1160, entries=15, paths=213,
            protocol_cases=dict(cases), worker_mapping_bytes=33812912,
            observed_worker_stack_bytes=17480, platform_stack_bound=None),
        independent_review=dict(placements=128, frames=1536, acknowledgements=1536,
            counted_as_pytest_cases=False))

def check(junit=None):
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    meta = read('manifest.json')
    assert meta['base'] == BASE and meta['counts'] == COUNTS and meta['flags'] == FLAGS
    assert meta['tests'] == sum(COUNTS.values())
    assert meta['errors'] == meta['failures'] == meta['skipped'] == 0
    for path, digest in meta['files'].items():
        assert sha256((ROOT / path).read_bytes()).hexdigest() == digest, path
    previous = old.read('manifest.json')
    previous['files'].update(OLD_BINDINGS)
    raw = (json.dumps(previous, sort_keys=True, indent=2) + '\n').encode()
    assert sha256(raw).hexdigest() == '40e5d19e2226333eed96ef756306c9e1568fc586c1f09c9137f58ededd7935c6'
    old.check()
    freeze = read('size-freeze.json')
    assert freeze['reference_revision'] == BASE
    for key in ('created_files', 'original_sources_unchanged'):
        for path, digest in freeze[key].items():
            assert sha256((ROOT / path).read_bytes()).hexdigest() == digest, path
    rows = results([HERE / 'tests-size.xml.gz'])
    assert summarize(rows) == read('summary.json')
    review = read('review-size.json')
    assert (review['total_placements'], review['total_frames'],
            review['total_acknowledgements']) == (128, 1536, 1536)
    assert not any(review[key] for key in ('camera_io', 'hardware_ack', 'installable', 'platform_ipc'))
    for path in FILES:
        assert path in meta['files']
    with ZipFile(FOLDER / (NAME + '.zip')) as z:
        expected = contents()
        assert z.namelist() == [NAME + '/' + n for n in sorted(expected)]
        assert all(z.read(NAME + '/' + n) == data for n, data in expected.items())
    if junit:
        assert results(junit) == rows, 'Changed cases or evidence'
    return dict(offline_consistency=True, current_cases=len(rows),
        historical_suites_rerun=False, fresh_junit=bool(junit), **FLAGS)

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument('--list', action='store_true')
    group.add_argument('--junit', type=Path, nargs='+')
    args = p.parse_args()
    if args.list:
        print(*FILES, sep='\n')
    else:
        print(json.dumps(check(args.junit), sort_keys=True))

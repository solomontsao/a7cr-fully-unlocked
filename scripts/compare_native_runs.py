"""Compare downloaded Mac and Windows component verification ZIPs offline.

Each input is read in place. No archive member is extracted. Match the archive
SHA-256 values against the Actions run before relying on the comparison.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return digest(json.dumps(value, sort_keys=True, separators=(',', ':')).encode())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def review(path):
    with zipfile.ZipFile(path) as archive:
        sizes = {f.filename: f.file_size for f in archive.infolist()}
        require(len(sizes) == len(archive.infolist()) and sum(sizes.values()) < 64 << 20,
                'Duplicate member or oversized evidence')
        result = json.loads(archive.read('verification.json'))
        raw = archive.read('layout.json')
        layout = json.loads(raw)
        inputs = json.loads(archive.read('inputs/inputs.json'))
        tests = ET.fromstring(archive.read('tests.xml'))
        err = archive.read('tests.stderr.txt')
        trial = result.get('windows_comparison', False)
        pair = json.loads(archive.read('probe-comparison.json')) if trial else None

    require(result['passed'] and result['source_stable_during_verification']
            and not result['working_tree_dirty'], 'Unverified source state')
    require(layout['passed'] and digest(raw) == result['layout_report_sha256']
            and layout['frame_storage_linked'] and layout['source_adapters_linked']
            and layout['publication_component_linked'], 'Incomplete linked layout')
    require(not any(result[k] for k in ('camera_io', 'dat_built', 'capability_descriptor_issued',
                                        'joint_runtime_accepted')) and not layout['installable'],
            'Unexpected device or release scope')
    for key in ('cp_sha256', 'ap_sha256'):
        require(inputs[key] == result[key], 'Input mismatch')
    codes = {record['name']: record['sha256'] for record in layout['code']}
    require(len(codes) == len(layout['code']) and codes == result['component_code_sha256'],
            'Code receipt mismatch')
    cases = sorted((row.get('classname'), row.get('name')) for row in tests.iter('testcase'))
    require(cases and len(cases) == len(set(cases)), 'Missing or duplicated test IDs')
    require(not any(next(tests.iter(tag), None) is not None for tag in ('failure','error','skipped')),
            'Unsuccessful test case')
    counts = {key: sum(int(suite.get(key, 0)) for suite in tests.iter('testsuite'))
              for key in ('tests','failures','errors','skipped')}
    require(counts == result['counts'] == dict(tests=len(cases), failures=0, errors=0, skipped=0),
            'Test counts disagree')
    require({name for name, _ in cases} == set(result['required_test_modules_observed']),
            'Test module set differs')
    lines = err.decode('utf-8').splitlines()
    markers = [i for i, line in enumerate(lines) if line.lower().startswith(
        'windows fatal exception: access violation')]
    tops = Counter()
    for start in markers:
        frame = next((s for s in lines[start+1:start+7] if s.strip().startswith('File ')), '')
        tops[frame.rpartition(' in ')[-1] if ' in ' in frame else 'unknown'] += 1
    if 'stderr_access_violation_count' in result:
        require(len(markers) == result['stderr_access_violation_count'], 'Diagnostic count differs')
    role = result['platform'] + ('-comparison' if trial else '')
    if pair:
        require(role == 'Windows-comparison' and not err and pair['identical_emulated_results'],
                'Windows comparison differs')
        on, off = (pair['children'][mode] for mode in ('on','off'))
        for key in ('registers_sha256','memory_sha256','invalid_emulated_access','program_sha256'):
            require(on['result'][key] == off['result'][key], 'Control program result differs')
        require(on['result']['invalid_emulated_access']['exception'] == 'UcError',
                'Emulated error control missing')
    receipt = dict(host=role, machine=result['machine'], archive_sha256=digest(path.read_bytes()),
                   layout_file_sha256=digest(raw), stderr_bytes=len(err), stderr_sha256=digest(err),
                   access_violation_blocks=len(markers), first_functions=dict(tops))
    if pair:
        receipt['controlled_probe'] = {
            mode: pair['children'][mode]['process']['stderr_access_violation_count']
            for mode in ('on','off')}
        receipt['same_results_and_guest_error'] = True
    shared = dict(commit=result['git_head'], case_count=len(cases), case_ids_sha256=canonical(cases),
                  module_count=len(result['test_files']), source_count=len(result['source_sha256']),
                  source_manifest_sha256=canonical(result['source_sha256']),
                  component_code_sha256=codes, layout_json_sha256=canonical(layout),
                  input_json_sha256=canonical(inputs), python=result['python'],
                  dependencies=result['dependencies'], cp_sha256=inputs['cp_sha256'],
                  ap_sha256=inputs['ap_sha256'], dat_sha256=inputs['dat_sha256'])
    if 'tests/test_native_cp_sd260.py' in result['test_files']:
        require(layout.get('sd_input') == dict(target='2.60', format=8, native_contract=2,
                accepts_legacy=False, parameter21=False), 'Inconsistent 2.60 policy')
        worker = layout['sd_worker']
        require(worker['native_transaction']['native_contracts'] == [2]
                and worker['native_transaction']['accepted_bin_versions'] == [8]
                and not worker['native_transaction']['consumer_installation_proven_by_this_build'],
                'Inconsistent 2.60 worker')
        require(worker['diagnostics'] == dict(firmware_version='2.60', firmware_bcd='0x00000260',
                startup_schema=1, sd_schema=3), 'Unexpected startup or SD diagnostic identity')
        shared['diagnostics'] = worker['diagnostics']
        shared['sd_input'] = layout['sd_input']
        shared['sd_worker_sha256'] = worker['code_sha256']
    return shared, receipt


def compare(files):
    rows = [review(path) for path in files]
    hosts = {r['host']: r for _, r in rows}
    require(len(hosts) == len(rows) and {'Darwin','Windows'} <= set(hosts),
            'Supply one regular Mac and one regular Windows archive')
    require(hosts['Darwin']['machine'].lower() == 'arm64'
            and all(v['machine'].lower() in ('amd64','x86_64') for k,v in hosts.items()
                    if k.startswith('Windows')), 'Unexpected host architecture')
    common = rows[0][0]
    for candidate, _ in rows[1:]:
        mismatch = [k for k in common if common[k] != candidate[k]]
        require(not mismatch, 'Host differences in ' + ', '.join(mismatch))
    return dict(schema='a7cr-offline-cross-platform/1', common=common, hosts=hosts,
                matching_test_cases_and_code=True, camera_io=False, dat_built=False,
                hardware_acceptance='pending', windows_events_individually_attributed=False)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('files', nargs='+', type=Path)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    result = compare(args.files)
    with args.output.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write('\n')
    print(result['common']['commit'], result['common']['case_count'], sorted(result['hosts']))

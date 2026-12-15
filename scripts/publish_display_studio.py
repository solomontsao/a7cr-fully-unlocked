"""Publish reviewed Display Studio artifacts unchanged, with independent project, measurement and patch checks."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from display_studio_release import (
    APP_NAME, VERSION, TAG, REPOSITORY, ROOT, REQUIRED_GUI_CHECKS, REQUIRED_NATIVE_CHECKS,
    digest, native_fixtures, require, save, included_source, source_test_files, source_manifest, source_identity,
    checked_research_cases,
)

sys.path.insert(0, str(ROOT))


def checked_source_snapshot(git_tree):
    expected = {name: blob for name, blob in git_tree.items() if included_source(name)}
    current = source_manifest()
    require(set(current) == set(expected), 'Publication checkout source file set differs from the native build')
    require('docs/DISPLAY-STUDIO-RELEASE.zh-CN.md' in current,
            'Release notes were not part of the native tested source')
    require(all(current[name]['git_blob'] == blob for name, blob in expected.items()),
            'Publication checkout bytes differ from the native tested source')
    return current


def verify_tested_asset(record, path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink()
            and record == {'bytes': path.stat().st_size, 'sha256': digest(path)},
            'Published package bytes differ from the exact package exercised on its native host')


def checked_junit(raw, expected_tests):
    junit = ET.fromstring(raw)
    suites = list(junit.iter('testsuite'))
    cases = list(junit.iter('testcase'))
    counts = {key: sum(int(s.get(key, '0')) for s in suites)
              for key in ('tests', 'failures', 'errors', 'skipped')}
    actual = {'tests': len(cases),
              'failures': len(list(junit.iter('failure'))),
              'errors': len(list(junit.iter('error'))),
              'skipped': len(list(junit.iter('skipped')))}
    identities = [(case.get('classname'), case.get('name')) for case in cases]
    require(suites and cases and counts == actual and not any(actual[k] for k in ('failures', 'errors', 'skipped'))
            and len(identities) == len(set(identities))
            and all(classname and name for classname, name in identities),
            'JUnit nodes, counts or unique test identities differ')
    def matches(module, filename):
        stem = Path(filename).stem
        dotted = str(Path(filename).with_suffix('')).replace('/', '.')
        return any(module == prefix or module.startswith(prefix + '.') for prefix in (stem, 'tests.' + stem, dotted))
    modules = {classname for classname, _ in identities}
    require(all(any(matches(module, filename) for filename in expected_tests) for module in modules)
            and all(any(matches(module, filename) for module in modules) for filename in expected_tests),
            'JUnit contains missing or extra test modules')
    return counts


def api(path, *args):
    return json.loads(subprocess.check_output(['gh', 'api', f'repos/{REPOSITORY}/'+path, *args]))


def records(path):
    output = []
    for page in range(1, 101):
        batch = api(path+('&' if '?' in path else '?')+f'per_page=100&page={page}')
        require(type(batch) is list, 'Expected a paginated GitHub collection')
        output.extend(batch)
        if len(batch) < 100:
            return output
    raise ValueError('GitHub collection exceeds the explicit page limit')


def safe_members(archive, *, top_level=False):
    names = archive.namelist()
    require(len(names) == len(set(names)) and len(names) <= 20000,
            'Duplicate or excessive archive members')
    require(sum(entry.file_size for entry in archive.infolist()) <= 2*1024**3,
            'Archive contents exceed the publication size limit')
    for entry in archive.infolist():
        p = PurePosixPath(entry.filename)
        require(entry.orig_filename == entry.filename and entry.filename == p.as_posix()
                and not p.is_absolute() and '..' not in p.parts and '\\' not in entry.filename
                and (not top_level or len(p.parts) == 1)
                and not entry.is_dir()
                and (entry.external_attr >> 16 & 0o170000) != 0o120000,
                'Unsafe or normalized archive member')
    return set(names)


def read_member(archive, name, limit, *, exact=False):
    size = archive.getinfo(name).file_size
    require(size == limit if exact else 0 < size <= limit, 'Archive payload size differs: '+name)
    return archive.read(name)


def json_member(archive, name, limit=16*1024**2):
    from display_studio.project import strict_json_loads
    return strict_json_loads(read_member(archive, name, limit))


def unpack_distribution(archive, output, label):
    prefix = f'A7CR-Display-Studio-{VERSION}-{label}'
    expected = {prefix+'-validation.zip', f'A7CR-Display-Studio-{VERSION}-source.zip',
                f'A7CR-Display-Studio-{VERSION}-inputs-2.70.zip',
                'DISPLAY-STUDIO-USAGE.zh-CN.txt', 'SHA256SUMS.txt'}
    expected |= {prefix+'.dmg'} if label == 'macOS-arm64' else {prefix+'-portable.zip', prefix+'-Setup.exe'}
    output.mkdir()
    with zipfile.ZipFile(archive) as z:
        require(safe_members(z, top_level=True) == expected and z.testzip() is None,
                'Distribution contents differ')
        z.extractall(output)
    checksums = {}
    for line in (output/'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
        match = re.fullmatch(r'([0-9a-f]{64})  ([^/\\]+)', line)
        require(match is not None and match[2] not in checksums, 'Invalid checksum entry')
        checksums[match[2]] = match[1]
    require(set(checksums) == expected-{'SHA256SUMS.txt'}, 'Incomplete checksum file')
    for name, value in checksums.items():
        require(digest(output/name) == value, 'Distribution digest differs: '+name)
    return checksums


def _same_numbers(left, right):
    import math
    if type(left) is float and type(right) in (float, int):
        return math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-10)
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return set(left) == set(right) and all(_same_numbers(left[k], right[k]) for k in left)
    if type(left) is list:
        return len(left) == len(right) and all(_same_numbers(a, b) for a, b in zip(left, right))
    return left == right


def verify_measurement_report(computed, archived):
    require(archived.get('display_studio_context') == computed.get('display_studio_context'),
            'Measurement report changed its exact project context')
    require(_same_numbers(computed, archived),
            'Measurement report differs from independent CSV evaluation')


def inspect_payload(archive, frozen, *, prefix='package/frozen/中文 self-test output/'):
    from display_studio.project import Project
    from display_studio.measurements import load_csv, compare_measurements
    from display_studio.patches import verify_patch_manifest
    names = ('project.a7crdisplay', 'before.csv', 'after.csv', 'comparison.json')
    with tempfile.TemporaryDirectory(prefix='display-publication-payload-') as temporary:
        base = Path(temporary)
        for name in names:
            (base/name).write_bytes(read_member(archive, prefix+name, 4*1024**2))
        patch_names = [name for name in archive.namelist() if name.startswith(prefix+'patches/')]
        require(len(patch_names) == 62, 'Patch bundle must include sixty images, a profile and a manifest')
        (base/'patches').mkdir()
        for full in patch_names:
            name = full.removeprefix(prefix+'patches/')
            require(PurePosixPath(name).name == name, 'Unexpected nested patch path')
            (base/'patches'/name).write_bytes(read_member(archive, full, 64*1024**2))
        project = Project.load(base/'project.a7crdisplay')
        before = load_csv(base/'before.csv', source_kind='synthetic')
        after = load_csv(base/'after.csv', source_kind='synthetic')
        computed = compare_measurements(before, after)
        computed['display_studio_context'] = {
            'title': project.title, 'parameters': project.parameters,
            'scope': 'offline_preview', 'applied_to_device': False,
            'display_target': 'rear-lcd', 'actual_camera_accuracy_verified': False,
            'hardware_acceptance': 'pending',
        }
        archived = json_member(archive, prefix+'comparison.json')
        verify_measurement_report(computed, archived)
        manifest = verify_patch_manifest(base/'patches')
        require(len(manifest['patches']) == 30 and manifest['preset'] == 'standard30',
                'Patch set differs from the native GUI workflow')
        hashes = {name: digest(base/name) for name in names}
        expected = dict(project_sha256=hashes['project.a7crdisplay'], before_sha256=hashes['before.csv'],
                        after_sha256=hashes['after.csv'], comparison_sha256=hashes['comparison.json'],
                        patch_manifest_sha256=digest(base/'patches/manifest.json'))
        require(all(frozen.get(key) == value for key, value in expected.items()),
                'Frozen output identities differ from archived payload bytes')
    return dict(independently_reparsed=True, sha256=hashes,
                patch_count=30, project=project.to_dict(),
                patch_colors=[dict(id=p['id'], rgb=p['rgb']) for p in manifest['patches']],
                measurements=archived, actual_camera_accuracy_verified=False)


def verify_frozen(record, label, commit):
    require(record.get('ok') is True and record.get('frozen') is True
            and record.get('source_commit') == commit and record.get('camera_io') is False
            and record.get('hardware_acceptance') == 'pending'
            and record.get('camera_accuracy_verified') is False
            and record.get('qt_platform') == ('cocoa' if label == 'macOS-arm64' else 'windows')
            and record.get('patch_count') == 30,
            'Native frozen identity or evidence scope differs')
    checks = record.get('gui_checks', {})
    require(REQUIRED_GUI_CHECKS <= set(checks) and all(value is True for value in checks.values()),
            'Required real GUI checks are absent or failed')
    require(all(record.get(key) is True for key in ('project_roundtrip_verified',
                'measurements_independently_recomputed', 'existing_output_preserved',
                'empty_cwd_and_clean_environment'))
            and record.get('existing_output_exit_code') == 2, 'Frozen workflow preservation checks failed')
    info = record.get('build_info', {})
    require(info.get('source_commit') == commit and info.get('source_dirty') is False
            and info.get('app_version') == VERSION and info.get('platform') == label
            and info.get('camera_io') is False and info.get('target_model') == 'ILCE-7CR'
            and info.get('target_display') == 'rear-lcd' and info.get('research_build') is True,
            'Bundled source identity differs from the reviewed build')


def verify_native_frozen(record, label, commit):
    require(record.get('ok') is True and record.get('frozen') is True
            and record.get('source_commit') == commit and record.get('camera_io') is False
            and record.get('hardware_acceptance') == 'pending'
            and record.get('actual_camera_accuracy_verified') is False
            and record.get('qt_platform') == ('cocoa' if label == 'macOS-arm64' else 'windows'),
            'Native candidate workflow identity or scope differs')
    checks = record.get('native_checks', {})
    require(set(checks) == REQUIRED_NATIVE_CHECKS and all(value is True for value in checks.values())
            and all(record.get(key) is True for key in ('independently_rebuilt', 'restored_cp_byte_exact',
                'existing_output_preserved', 'empty_cwd_and_clean_environment'))
            and record.get('existing_output_exit_code') == 2,
            'Real candidate export and exact restoration GUI checks are incomplete')
    identity = record.get('build_info', {})
    require(identity.get('source_commit') == commit and identity.get('source_dirty') is False
            and identity.get('platform') == label and identity.get('app_version') == VERSION
            and identity.get('target_model') == 'ILCE-7CR' and identity.get('target_display') == 'rear-lcd'
            and identity.get('camera_io') is False and identity.get('research_build') is True,
            'Native candidate executable identity differs')


def inspect_inputs(folder, destination):
    prefix = 'A7CR-display-inputs-2.70/'
    limits = {'cpapp-b.bin': 18_085_024, 'appFw.so': 99_960_744, 'fixtures.json': 1024*1024}
    with zipfile.ZipFile(folder/f'A7CR-Display-Studio-{VERSION}-inputs-2.70.zip') as archive:
        require(safe_members(archive) == {prefix+name for name in limits} and archive.testzip() is None,
                'Native input bundle file set or CRC differs')
        for name, limit in limits.items():
            (destination/name).write_bytes(read_member(archive, prefix+name, limit,
                                                       exact=name != 'fixtures.json'))
    return native_fixtures(destination)


def inspect_candidate_payload(archive, record, fixtures, *, prefix='package/native/中文 native output/'):
    from verify_display_studio_package import NATIVE_OUTPUT_PATHS, verify_native_outputs
    with tempfile.TemporaryDirectory(prefix='display-publication-native-') as temporary:
        base = Path(temporary)
        for name in (*NATIVE_OUTPUT_PATHS.values(), 'result.native.json'):
            path = base/name; path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(read_member(archive, prefix+name, 20*1024**2))
        checked = verify_native_outputs(base, fixtures)
        require(all(record.get(key) == value for key, value in checked.items()),
                'Archived candidate or restoration differs from independent reconstruction')
        self_report = json_member(archive, prefix+'result.native.json')
        require(self_report.get('ok') is True and self_report.get('frozen') is True
                and self_report.get('native_checks') == record['native_checks']
                and self_report.get('build_info') == record['build_info']
                and self_report.get('qt_platform') == record['qt_platform']
                and self_report.get('camera_io') is False
                and self_report.get('hardware_acceptance') == 'pending'
                and self_report.get('actual_camera_accuracy_verified') is False,
                'Actual native GUI self-report differs from its verifier')
        screenshot = read_member(archive, prefix+'gui-native.png', 32*1024**2)
        require(screenshot[:8] == b'\x89PNG\r\n\x1a\n' and screenshot[12:16] == b'IHDR'
                and struct.unpack('>II', screenshot[16:24]) == tuple(record['screenshot_dimensions'])
                and record['screenshot_dimensions'][0] >= 900 and record['screenshot_dimensions'][1] >= 500,
                'Native candidate GUI screenshot is missing or incomplete')
    return checked


def inspect_native(folder, label, commit, git_tree):
    with tempfile.TemporaryDirectory(prefix='display-publication-inputs-') as temporary:
        fixtures = Path(temporary)
        inputs = inspect_inputs(folder, fixtures)
        result = _inspect_native(folder, label, commit, git_tree, fixtures=fixtures)
        result['native_fixtures'] = inputs
        return result


def _inspect_native(folder, label, commit, git_tree, *, fixtures):
    prefix = f'A7CR-Display-Studio-{VERSION}-{label}'
    with zipfile.ZipFile(folder/(prefix+'-validation.zip')) as z:
        safe_members(z)
        require(z.testzip() is None, 'Validation archive CRC differs')
        provenance = json_member(z, 'provenance.json')
        result = json_member(z, 'result.json')
        for item in (provenance, result):
            require(item.get('source_commit') == commit and item.get('source_dirty') is False
                    and item.get('app_version') == VERSION and item.get('platform') == label
                    and item.get('target_model') == 'ILCE-7CR'
                    and item.get('target_display') == 'rear-lcd' and item.get('research_build') is True
                    and item.get('camera_io') is False and item.get('hardware_acceptance') == 'pending',
                    'Native build provenance differs')
        require(result.get('ok') is True, 'Native build did not pass')
        expected_tests = source_test_files(git_tree)
        counts = checked_junit(read_member(z, 'pytest.xml', 16*1024**2), expected_tests)
        require(all(provenance['tests'][key] == result['tests'][key] == counts[key] for key in counts),
                'Native source test summaries disagree with their JUnit evidence')
        consumer_audit = checked_junit(read_member(z, 'consumer-audit.xml', 16*1024**2),
                                      ['tests/research/test_display_consumer_audit.py'])
        require(consumer_audit['tests'] == 4
                and all(provenance['consumer_audit'][key] == result['consumer_audit'][key] == value
                        for key, value in consumer_audit.items())
                and provenance.get('consumer_audit_scope') == result.get('consumer_audit_scope') == 'exact 2.70 CP/AP only',
                'Independent fixed-input consumer audit is incomplete')
        checked_research_cases(read_member(z, 'consumer-audit.xml', 16*1024**2), 'audit')
        consumer_files = ['tests/research/test_display_consumer.py',
                          'tests/research/test_display_consumer_controls.py']
        consumer_replay = checked_junit(read_member(z, 'consumer-replay.xml', 16*1024**2), consumer_files)
        require(consumer_replay['tests'] == 62
                and all(provenance['consumer_replay'][key] == result['consumer_replay'][key] == value
                        for key, value in consumer_replay.items())
                and provenance.get('consumer_replay_files') == result.get('consumer_replay_files') == consumer_files,
                'Native consumer replay and independent negative controls are incomplete')
        checked_research_cases(read_member(z, 'consumer-replay.xml', 16*1024**2), 'replay')
        require(len(expected_tests) >= 5 and 'tests/test_display_color.py' in expected_tests
                and provenance.get('test_files') == expected_tests
                and all(provenance.get(key) is True for key in ('source_stable', 'source_test_scope_verified',
                            'external_pytest_plugins_disabled')), 'Native test scope or source stability is incomplete')
        package = json_member(z, 'package/result.json')
        frozen = json_member(z, 'package/frozen/result.json')
        require(result.get('package_verification') == package and package.get('frozen_workflow') == frozen
                and package.get('ok') is True and package.get('source_commit') == commit
                and package.get('source_dirty') is False and package.get('platform') == label
                and all(package.get(key) is False for key in ('developer_id_signed', 'apple_notarized', 'authenticode_signed')),
                'Package evidence or unsigned release identity differs')
        verify_frozen(frozen, label, commit)
        self_report = json_member(z, 'package/frozen/中文 self-test output/result.json')
        require(self_report.get('ok') is True and self_report.get('frozen') is True
                and self_report.get('checks') == frozen['gui_checks']
                and self_report.get('build_info') == frozen['build_info']
                and self_report.get('actual_camera_accuracy_verified') is False,
                'Actual application output differs from independent native verification')
        screenshot = read_member(z, 'package/frozen/中文 self-test output/gui.png', 32*1024**2)
        require(screenshot[:8] == b'\x89PNG\r\n\x1a\n' and screenshot[12:16] == b'IHDR'
                and struct.unpack('>II', screenshot[16:24]) == tuple(frozen['screenshot_dimensions'])
                and frozen['screenshot_dimensions'][0] >= 900 and frozen['screenshot_dimensions'][1] >= 500,
                'Native GUI screenshot is absent or has incorrect dimensions')
        payload = inspect_payload(z, frozen)
        native = json_member(z, 'package/native/result.json')
        require(package.get('native_candidate_workflow') == native
                and json_member(z, 'native-fixtures.json') == native_fixtures(fixtures),
                'Packaged native candidate verification or input provenance differs')
        verify_native_frozen(native, label, commit)
        native_payload = inspect_candidate_payload(z, native, fixtures)
        package_files = json_member(z, 'package/package-manifest.json', 32*1024**2)
        binaries = json_member(z, 'package/host-binaries.json')
        require(len(binaries) == package.get('native_runtime_files') and len(binaries) >= 10
                and len({row['path'] for row in binaries}) == len(binaries)
                and all(row['architecture'] == ('arm64' if label == 'macOS-arm64' else 'AMD64')
                        and package_files[row['path']]['sha256'] == row['sha256'] for row in binaries),
                'Native runtime architecture evidence differs from tested payloads')
        if label == 'macOS-arm64':
            require(package.get('dmg_verified') is True and package.get('dmg_application_byte_exact') is True
                    and result.get('installer_verification') is None,
                    'DMG was not verified against the tested native application')
            verify_tested_asset(package.get('tested_dmg'), folder/(prefix+'.dmg'))
        else:
            installed = json_member(z, 'installer/result.json')
            verify_tested_asset(installed.get('tested_installer'), folder/(prefix+'-Setup.exe'))
            require(result.get('installer_verification') == installed and installed.get('ok') is True
                    and installed.get('source_commit') == commit
                    and all(installed.get(key) is True for key in ('installed_payload_byte_exact',
                        'existing_destination_rejected', 'user_file_preserved', 'registry_and_shortcuts_removed',
                        'actual_uninstaller_process_waited', 'registered_installation_elsewhere_rejected',
                        'existing_installation_records_preserved')), 'Windows installation preservation checks failed')
            for identity in (package['windows_identity'], installed['setup_identity']):
                require(identity.get('file_version') == VERSION and identity.get('product_name') == APP_NAME
                        and identity.get('authenticode_status') == 'NotSigned' and identity.get('signer_present') is False,
                        'Windows application or installer signing identity differs')
            installed_frozen = json_member(z, 'installer/installed-frozen/result.json')
            verify_frozen(installed_frozen, label, commit)
            require(installed.get('installed_frozen_workflow') == installed_frozen
                    and _same_numbers(inspect_payload(z, installed_frozen, prefix='installer/installed-frozen/中文 self-test output/')['measurements'], payload['measurements']),
                    'Installed native output differs from the portable package')
            installed_native = json_member(z, 'installer/installed-native/result.json')
            verify_native_frozen(installed_native, label, commit)
            require(installed.get('installed_native_candidate_workflow') == installed_native
                    and inspect_candidate_payload(z, installed_native, fixtures,
                        prefix='installer/installed-native/中文 native output/') == native_payload,
                    'Installed candidate output differs from the portable application')
            with zipfile.ZipFile(folder/(prefix+'-portable.zip')) as portable:
                require(safe_members(portable) == {APP_NAME+'/'+name for name in package_files},
                        'Portable payload file set differs')
                for name, meta in package_files.items():
                    raw = portable.read(APP_NAME+'/'+name)
                    require(meta['type'] == 'file' and len(raw) == meta['bytes']
                            and hashlib.sha256(raw).hexdigest() == meta['sha256'],
                            'Portable bytes differ from native tested files: '+name)
        source_tree = provenance['source_tree']
        require(set(source_tree) == {name for name in git_tree if included_source(name)}, 'Incomplete source snapshot')
        with zipfile.ZipFile(folder/f'A7CR-Display-Studio-{VERSION}-source.zip') as source:
            require(safe_members(source) == {'A7CR-Display-Studio-source/'+name for name in source_tree},
                    'Source archive file set differs')
            for name, meta in source_tree.items():
                raw = source.read('A7CR-Display-Studio-source/'+name)
                blob = hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
                require(blob == git_tree[name] == meta['git_blob'] and len(raw) == meta['bytes']
                        and hashlib.sha256(raw).hexdigest() == meta['sha256'],
                        'Source bytes differ from the reviewed native build: '+name)
    return {'source_tree': source_tree, 'tests': counts, 'test_files': expected_tests,
            'consumer_audit': consumer_audit,
            'consumer_replay': consumer_replay,
            'payload_verification': payload, 'package': package, 'frozen': frozen,
            'native_payload_verification': native_payload}


def release_identity(release):
    refs = api('git/matching-refs/tags/'+release['tag_name'])
    matches = [ref['object'] for ref in refs if ref['ref'] == 'refs/tags/'+release['tag_name']]
    require(len(matches) <= 1, 'Ambiguous existing tag')
    return {'id': release['id'], 'tag_name': release['tag_name'], 'tag_object': matches[0] if matches else None,
            'draft': release['draft'], 'prerelease': release['prerelease'],
            'assets': sorted([{key: asset[key] for key in ('id', 'name', 'size', 'digest', 'state')}
                              for asset in release['assets']], key=lambda item: item['id'])}


def publish(request, output):
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Wrong publication repository')
    require(sys.flags.optimize == 0, 'Publication checks cannot run with Python optimization')
    publication_identity = source_identity()
    review = json.loads(Path(request).read_text(encoding='utf-8'))
    require(review.get('schema') == 'a7cr-display-studio-publication-request-v1'
            and review.get('version') == VERSION and review.get('tag') == TAG,
            'Publication request identity differs')
    commit, run_id = review['source_commit'], review['build_run_id']
    require(type(commit) is str and re.fullmatch('[0-9a-f]{40}', commit)
            and type(run_id) is int and run_id > 0, 'Invalid exact source commit or build run')
    reviewers = review['reviewers']
    require(type(reviewers) is list and len(reviewers) == len(set(reviewers)) == 3
            and all(type(value) is str and value for value in reviewers), 'Three independent reviewers are required')
    require(set(review['artifacts']) == {'macos', 'windows'} and set(review['review_records']) == set(reviewers),
            'Both native artifacts and all exact review records are required')
    reviews = {}
    for reviewer, item in review['review_records'].items():
        path = PurePosixPath(item['path']); source = ROOT/path
        require(not path.is_absolute() and '..' not in path.parts and path.as_posix() == item['path']
                and '\\' not in item['path'] and path.suffix == '.json'
                and source.is_file() and not source.is_symlink() and source.resolve().is_relative_to(ROOT.resolve())
                and digest(source) == item['sha256'], 'Review record path or digest differs')
        record = json.loads(source.read_text(encoding='utf-8'))
        require(record.get('reviewer') == reviewer and record.get('source_commit') == commit
                and record.get('build_run_id') == run_id and record.get('ok') is True
                and record.get('artifacts') == review['artifacts'] and record.get('camera_io') is False
                and record.get('hardware_acceptance') == 'pending', 'Review did not accept these precise native artifacts')
        reviews[reviewer] = {'path': path.as_posix(), 'sha256': item['sha256'], 'record': record}
    run = api(f'actions/runs/{run_id}')
    require(run['head_sha'] == commit and run['status'] == 'completed' and run['conclusion'] == 'success'
            and run['path'] == '.github/workflows/display-studio.yml', 'Exact native build run has not passed')
    jobs = api(f'actions/runs/{run_id}/jobs?per_page=100')['jobs']
    for name, runner in (('macos', 'macos-15'), ('windows', 'windows-2022')):
        require(any(job['name'] == name and job['conclusion'] == 'success' and runner in job.get('labels', [])
                    for job in jobs), 'Native job or runner did not pass: '+name)
    git = api(f'git/trees/{commit}?recursive=1')
    require(git.get('truncated') is False, 'Complete source tree is required')
    git_tree = {row['path']: row['sha'] for row in git['tree'] if row['type'] == 'blob'}
    source_before = checked_source_snapshot(git_tree)
    artifacts = api(f'actions/runs/{run_id}/artifacts?per_page=100')['artifacts']
    releases = records('releases')
    require(not any(item['tag_name'] == TAG for item in releases)
            and not any(ref['ref'] == 'refs/tags/'+TAG for ref in api('git/matching-refs/tags/'+TAG)),
            'Existing tag or release is preserved; publication will not overwrite or resume it')
    previous = {str(item['id']): release_identity(item) for item in releases}
    output = Path(output).resolve(); output.mkdir(parents=True, exist_ok=False)
    combined = output/'release'; combined.mkdir(); native = {}; trees = []
    for key, label in (('macos', 'macOS-arm64'), ('windows', 'Windows-x64')):
        expected = review['artifacts'][key]
        require(type(expected['id']) is int and expected['id'] > 0
                and expected['name'] == f'display-studio-{key}-{commit}'
                and re.fullmatch(r'sha256:[0-9a-f]{64}', expected['digest']), 'Invalid native artifact identity')
        matches = [item for item in artifacts if item['id'] == expected['id'] and item['name'] == expected['name']]
        require(len(matches) == 1 and matches[0]['expired'] is False and matches[0]['digest'] == expected['digest'],
                'Reviewed artifact changed or expired')
        archive = output/(key+'.zip')
        with archive.open('xb') as stream:
            subprocess.run(['gh', 'api', f'repos/{REPOSITORY}/actions/artifacts/{expected["id"]}/zip'],
                           stdout=stream, check=True)
        require('sha256:'+digest(archive) == expected['digest'], 'Downloaded artifact hash differs')
        folder = output/key; checksums = unpack_distribution(archive, folder, label)
        inspected = inspect_native(folder, label, commit, git_tree)
        trees.append(inspected.pop('source_tree')); native[key] = inspected
        for name in checksums:
            target = combined/name
            if target.exists():
                if name.endswith(('-source.zip', '-inputs-2.70.zip')):
                    continue  # ZIP metadata may differ; each member is independently verified.
                require(digest(target) == digest(folder/name), 'Shared document bytes differ')
            else:
                shutil.copyfile(folder/name, target)
    require(trees[0] == trees[1], 'Two platforms did not build identical source bytes')
    require(native['macos']['native_fixtures'] == native['windows']['native_fixtures']
            and native['macos']['native_payload_verification'] == native['windows']['native_payload_verification'],
            'Two platforms produced different native candidates, projects or restoration records')
    left, right = (native[key]['payload_verification'] for key in ('macos', 'windows'))
    require(left['sha256']['project.a7crdisplay'] == right['sha256']['project.a7crdisplay']
            and left['project'] == right['project'] and left['patch_colors'] == right['patch_colors']
            and _same_numbers(left['measurements'], right['measurements']),
            'Two platforms produced different projects, reference colors or measurement results')
    receipt = {'schema': 'a7cr-display-studio-publication-v1', 'version': VERSION, 'tag': TAG,
               'source_commit': commit, 'build_run_id': run_id, 'reviewers': reviewers,
               'artifact_inputs': review['artifacts'], 'reviews': reviews, 'native': native,
               'previous_releases': previous, 'camera_io': False, 'hardware_acceptance': 'pending',
               'actual_camera_accuracy_verified': False,
               'assets': [{'name': path.name, 'bytes': path.stat().st_size, 'sha256': digest(path)}
                          for path in sorted(combined.iterdir())]}
    save(combined/'PUBLICATION.json', receipt)
    (combined/'SHA256SUMS.txt').write_text(''.join(f'{digest(path)}  {path.name}\n'
                for path in sorted(combined.iterdir())), encoding='utf-8')
    files = sorted(combined.iterdir())
    expected_assets = {path.name: (path.stat().st_size, 'sha256:'+digest(path), 'uploaded') for path in files}
    notes = ROOT/'docs/DISPLAY-STUDIO-RELEASE.zh-CN.md'
    require(notes.is_file(), 'Reviewed usage notes are missing')
    require(checked_source_snapshot(git_tree) == source_before,
            'Publication source changed while native evidence was being inspected')
    require(source_identity() == publication_identity,
            'Publication checkout identity or cleanliness changed during verification')
    for item in reviews.values():
        require(digest(ROOT/item['path']) == item['sha256'], 'Review record changed during publication checks')
    # The following is the first external mutation. All evidence has been checked.
    api('git/refs', '--method', 'POST', '-f', 'ref=refs/tags/'+TAG, '-f', 'sha='+commit)
    require(api('git/ref/tags/'+TAG)['object']['sha'] == commit, 'New tag points elsewhere')
    subprocess.run(['gh', 'release', 'create', TAG, *map(str, files), '--repo', REPOSITORY, '--verify-tag',
                    '--draft', '--prerelease', '--latest=false', '--title', APP_NAME+' '+VERSION+' — macOS + Windows',
                    '--notes-file', str(notes)], check=True)
    matches = [item for item in records('releases') if item['tag_name'] == TAG]
    require(len(matches) == 1, 'Expected one newly created release draft')
    draft = api(f'releases/{matches[0]["id"]}')
    require(draft['draft'] is True and draft['prerelease'] is True and draft['tag_name'] == TAG
            and {item['name']: (item['size'], item['digest'], item['state']) for item in draft['assets']} == expected_assets,
            'Uploaded draft differs from the verified unchanged artifacts')
    api(f'releases/{draft["id"]}', '--method', 'PATCH', '-F', 'draft=false', '-F', 'prerelease=true', '-f', 'make_latest=false')
    final = api('releases/tags/'+TAG)
    require(final['id'] == draft['id'] and final['draft'] is False and final['prerelease'] is True
            and {item['name']: (item['size'], item['digest'], item['state']) for item in final['assets']} == expected_assets
            and api('git/ref/tags/'+TAG)['object']['sha'] == commit, 'Final release differs from its inspected draft')
    require({key: release_identity(api('releases/'+key)) for key in previous} == previous,
            'An existing firmware or application release changed')
    save(output/'published-assets.json', {'ok': True, 'release_id': final['id'], 'html_url': final['html_url'],
            'source_commit': commit, 'build_run_id': run_id, 'previous_releases_unchanged': True,
            'assets': [{key: item[key] for key in ('id', 'name', 'size', 'digest', 'state', 'browser_download_url')}
                       for item in final['assets']]})
    print(json.dumps({'ok': True, 'url': final['html_url'], 'source_commit': commit, 'asset_count': len(final['assets'])}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    publish(args.request, args.output)

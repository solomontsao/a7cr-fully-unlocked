"""Publish reviewed Recipe Studio artifacts unchanged, with independent v9 payload checks."""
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

from recipe_studio_release import (
    APP_NAME, VERSION, TAG, REPOSITORY, ROOT, REQUIRED_GUI_CHECKS,
    TARGET_FIRMWARE, BIN_VERSION, NATIVE_CONTRACT,
    digest, require, save, included_source, source_test_files,
)

sys.path.insert(0, str(ROOT))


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
    from bin_studio.project import _no_duplicate_keys
    return json.loads(read_member(archive, name, limit), object_pairs_hook=_no_duplicate_keys,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite JSON: '+value)))


def unpack_distribution(archive, output, label):
    prefix = f'A7CR-Recipe-Studio-{VERSION}-{label}'
    expected = {prefix+'-validation.zip', f'A7CR-Recipe-Studio-{VERSION}-source.zip',
                'RECIPE-STUDIO-USAGE.zh-CN.txt', 'SHA256SUMS.txt'}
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


def inspect_payload(archive, frozen, *, prefix='package/frozen/中文 self-test output/'):
    """Rebuild real archived projects and CP data using only standard-library modules."""
    from recipe_studio.project import Project, MAX_PROJECT_BYTES
    from tools.native_recipe.cp_pack import compile_pack_records, PACK_BYTES
    from tools.sd_lut.native_bin_v9 import NativeBIN9, FILE_SIZE
    data = {}
    with tempfile.TemporaryDirectory(prefix='recipe-publication-payload-') as temporary:
        base = Path(temporary)
        projects = {}
        for name in ('project.a7crrecipe', 'reset-project.a7crrecipe', 'experimental-project.a7crrecipe'):
            raw = read_member(archive, prefix+name, MAX_PROJECT_BYTES)
            (base/name).write_bytes(raw)
            projects[name] = Project.load(base/name)
            data[name] = raw
        for name in ('A7CR6.BIN', 'reset-A7CR6.BIN', 'restored-A7CR6.BIN', 'experimental-A7CR6.BIN'):
            data[name] = read_member(archive, prefix+name, FILE_SIZE, exact=True)
        full = NativeBIN9.parse(data['A7CR6.BIN'])
        require(full.native_contract == NATIVE_CONTRACT and full.format_version == BIN_VERSION
                and full.active_mask == 63 and len(full.icons) == 24,
                'New BIN lacks six full recipes or four icon views')
        original = projects['project.a7crrecipe']
        require(original.to_bin() == full.raw, 'Archived project does not reproduce the complete BIN')
        reset = projects['reset-project.a7crrecipe']
        expected_reset = copy.deepcopy(original)
        expected_reset.set_strength(0, 0)
        require(reset.slots == expected_reset.slots and reset.to_bin() == data['reset-A7CR6.BIN'],
                'Reset project did not preserve its original whole-recipe baseline')
        parsed_reset = NativeBIN9.parse(data['reset-A7CR6.BIN'])
        require(parsed_reset.active_mask == 62 and parsed_reset.native_recipes[0] is None
                and parsed_reset.residuals[0] == bytes(1215), 'Reset left an active stage or residual')
        reset.set_strength(0, original.slots[0]['strength'])
        require(reset.to_bin() == data['restored-A7CR6.BIN'] == full.raw,
                'Project reopening did not restore original native integers and residual bytes')
        experimental = projects['experimental-project.a7crrecipe']
        experimental_bin = NativeBIN9.parse(data['experimental-A7CR6.BIN'])
        require(experimental.to_bin() == experimental_bin.raw and experimental_bin.active_mask == 63,
                'Experimental fitted project does not reproduce its complete new BIN')
        report = experimental.slots[0]['fit_report']
        model_data = read_member(archive, prefix+'synthetic-model.json', 32*1024**2)
        model = json_member(archive, prefix+'synthetic-model.json', 32*1024**2)
        require(report.get('export_class') == 'experimental-recipe'
                and report.get('native_fit_export_eligible') is False
                and report.get('actual_camera_accuracy_verified') is False
                and report.get('model_intake', {}).get('model_validated') is False
                and report['model_intake'].get('model_sha256') == hashlib.sha256(model_data).hexdigest()
                and model.get('provenance', {}).get('kind') == 'synthetic-fixture'
                and report['model_intake'].get('provenance') == model['provenance']
                and set(report.get('metrics_by_split', {})) == {'train', 'selection', 'holdout'}
                and report.get('fit', {}).get('holdout_used_for_selection') is False
                and report['fit'].get('global_optimum_proven') is False,
                'Experimental fit was promoted to a validated model or lost its independent evaluation')
        fixture = json.loads((ROOT/'tests/fixtures/native-source.json').read_text(encoding='utf-8'))
        pack, pack_report = compile_pack_records(
            [bytes.fromhex(row['raw_hex']) for row in fixture['templates']],
            bytes.fromhex(fixture['table_routes']['raw_hex']), full.native_recipes,
            full.residuals, contract=NATIVE_CONTRACT)
        require(pack[:8] == b'A7NRRUN4'
                and read_member(archive, prefix+'verified-native-pack.bin', PACK_BYTES, exact=True) == pack
                and json_member(archive, prefix+'verified-native-pack.json') == pack_report,
                'Archived new CP data pack differs from independently compiled native values')
        hashes = {key: hashlib.sha256(raw).hexdigest() for key, raw in data.items()}
        require(frozen.get('export_sha256') == hashes['A7CR6.BIN']
                and frozen.get('reset_sha256') == hashes['reset-A7CR6.BIN']
                and frozen.get('restored_sha256') == hashes['restored-A7CR6.BIN']
                and frozen.get('experimental_bin_sha256') == hashes['experimental-A7CR6.BIN']
                and frozen.get('compiled_pack_sha256') == hashlib.sha256(pack).hexdigest(),
                'Frozen output identities differ from archived payload bytes')
    return {'independently_reparsed': True, 'bin_version': BIN_VERSION, 'native_contract': NATIVE_CONTRACT,
            'target_firmware': TARGET_FIRMWARE, 'sha256': hashes,
            'cp_pack_sha256': hashlib.sha256(pack).hexdigest(), 'project_roundtrip_byte_exact': True,
            'whole_recipe_reset_restore': True, 'experimental_project_roundtrip_byte_exact': True,
            'actual_camera_accuracy_verified': False}


def verify_frozen(record, label, commit):
    require(record.get('ok') is True and record.get('frozen') is True
            and record.get('source_commit') == commit and record.get('camera_io') is False
            and record.get('hardware_acceptance') == 'pending'
            and record.get('camera_accuracy_verified') is False
            and record.get('qt_platform') == ('cocoa' if label == 'macOS-arm64' else 'windows')
            and record.get('bin_version') == BIN_VERSION and record.get('native_contract') == NATIVE_CONTRACT
            and record.get('target_firmware') == TARGET_FIRMWARE and record.get('export_bytes') == 190684
            and record.get('native_active_mask') == 63,
            'Native frozen identity, format or camera scope differs')
    checks = record.get('gui_checks', {})
    require(REQUIRED_GUI_CHECKS <= set(checks) and all(value is True for value in checks.values()),
            'Required real GUI checks are absent or failed')
    require(all(record.get(key) is True for key in ('project_roundtrip_byte_exact',
                'whole_recipe_reset_restore', 'experimental_project_roundtrip_byte_exact',
                'existing_output_preserved', 'empty_cwd_and_clean_environment'))
            and record.get('existing_output_exit_code') == 2, 'Frozen workflow preservation checks failed')
    info = record.get('build_info', {})
    require(info.get('source_commit') == commit and info.get('source_dirty') is False
            and info.get('app_version') == VERSION and info.get('platform') == label
            and info.get('camera_io') is False and info.get('target_firmware') == TARGET_FIRMWARE
            and info.get('bin_version') == BIN_VERSION and info.get('native_contract') == NATIVE_CONTRACT,
            'Bundled source identity differs from the reviewed build')


def inspect_native(folder, label, commit, git_tree):
    prefix = f'A7CR-Recipe-Studio-{VERSION}-{label}'
    with zipfile.ZipFile(folder/(prefix+'-validation.zip')) as z:
        safe_members(z)
        require(z.testzip() is None, 'Validation archive CRC differs')
        provenance = json_member(z, 'provenance.json')
        result = json_member(z, 'result.json')
        for item in (provenance, result):
            require(item.get('source_commit') == commit and item.get('source_dirty') is False
                    and item.get('app_version') == VERSION and item.get('platform') == label
                    and item.get('target_firmware') == TARGET_FIRMWARE
                    and item.get('bin_version') == BIN_VERSION and item.get('native_contract') == NATIVE_CONTRACT
                    and item.get('camera_io') is False and item.get('hardware_acceptance') == 'pending',
                    'Native build provenance differs')
        require(result.get('ok') is True, 'Native build did not pass')
        junit = ET.fromstring(read_member(z, 'pytest.xml', 16*1024**2))
        suites = list(junit.iter('testsuite')); cases = list(junit.iter('testcase'))
        counts = {key: sum(int(s.get(key, '0')) for s in suites) for key in ('tests', 'failures', 'errors', 'skipped')}
        require(suites and cases and counts['tests'] == len(cases)
                and not any(counts[key] for key in ('failures', 'errors', 'skipped'))
                and all(provenance['tests'][key] == result['tests'][key] == counts[key] for key in counts),
                'Native source tests failed, skipped or disagree with their JUnit evidence')
        expected_tests = source_test_files(git_tree)
        modules = {str(case.get('classname', '')) for case in cases}
        require(len(expected_tests) >= 4 and 'tests/test_bin_native_joint_fit.py' in expected_tests
                and provenance.get('test_files') == expected_tests
                and all(any(value == Path(name).stem or value.startswith(Path(name).stem+'.')
                            or value == 'tests.'+Path(name).stem or value.startswith('tests.'+Path(name).stem+'.')
                            for value in modules) for name in expected_tests)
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
        else:
            installed = json_member(z, 'installer/result.json')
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
                    and inspect_payload(z, installed_frozen, prefix='installer/installed-frozen/中文 self-test output/') == payload,
                    'Installed native output differs from the portable package')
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
        with zipfile.ZipFile(folder/f'A7CR-Recipe-Studio-{VERSION}-source.zip') as source:
            require(safe_members(source) == {'A7CR-Recipe-Studio-source/'+name for name in source_tree},
                    'Source archive file set differs')
            for name, meta in source_tree.items():
                raw = source.read('A7CR-Recipe-Studio-source/'+name)
                blob = hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
                require(blob == git_tree[name] == meta['git_blob'] and len(raw) == meta['bytes']
                        and hashlib.sha256(raw).hexdigest() == meta['sha256'],
                        'Source bytes differ from the reviewed native build: '+name)
    return {'source_tree': source_tree, 'tests': counts, 'test_files': expected_tests,
            'payload_verification': payload, 'package': package, 'frozen': frozen}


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
    review = json.loads(Path(request).read_text(encoding='utf-8'))
    require(review.get('schema') == 'a7cr-recipe-studio-publication-request-v1'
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
            and run['path'] == '.github/workflows/recipe-studio.yml', 'Exact native build run has not passed')
    jobs = api(f'actions/runs/{run_id}/jobs?per_page=100')['jobs']
    for name, runner in (('macos', 'macos-15'), ('windows', 'windows-2022')):
        require(any(job['name'] == name and job['conclusion'] == 'success' and runner in job.get('labels', [])
                    for job in jobs), 'Native job or runner did not pass: '+name)
    git = api(f'git/trees/{commit}?recursive=1')
    require(git.get('truncated') is False, 'Complete source tree is required')
    git_tree = {row['path']: row['sha'] for row in git['tree'] if row['type'] == 'blob'}
    for name, blob in git_tree.items():
        if included_source(name):
            path = ROOT/name
            require(path.is_file() and not path.is_symlink(), 'Missing native tested source: '+name)
            raw = path.read_bytes()
            require(hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest() == blob,
                    'Publication checkout changed native tested source: '+name)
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
                and expected['name'] == f'recipe-studio-{key}-{commit}'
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
                if name.endswith('-source.zip'):
                    continue  # OS ZIP metadata can differ; every source byte is compared below.
                require(digest(target) == digest(folder/name), 'Shared document bytes differ')
            else:
                shutil.copyfile(folder/name, target)
    require(trees[0] == trees[1], 'Two platforms did not build identical source bytes')
    left, right = (native[key]['payload_verification'] for key in ('macos', 'windows'))
    require(left['cp_pack_sha256'] == right['cp_pack_sha256']
            and all(left['sha256'][name] == right['sha256'][name] for name in (
                'A7CR6.BIN', 'reset-A7CR6.BIN', 'restored-A7CR6.BIN', 'experimental-A7CR6.BIN',
                'project.a7crrecipe', 'reset-project.a7crrecipe')),
            'Two platforms produced different native recipe, residual, reset or CP data bytes')
    receipt = {'schema': 'a7cr-recipe-studio-publication-v1', 'version': VERSION, 'tag': TAG,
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
    notes = ROOT/'docs/RECIPE-STUDIO-RELEASE.zh-CN.md'
    require(notes.is_file(), 'Reviewed usage notes are missing')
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

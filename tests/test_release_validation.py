"""Synthetic release-gate fixtures; no native acceptance, GitHub call or publish."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import publish_verified_release as P

COMMIT = 'a' * 40
PASS_XML = ('<testsuites><testsuite tests="2" failures="0" errors="0" skipped="1">'
            '<testcase name="synthetic-pass"/><testcase name="platform-skip"><skipped/>'
            '</testcase></testsuite></testsuites>')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git_blob(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


@pytest.fixture
def native(tmp_path, monkeypatch):
    # Tiny fixture assets are not physical/native acceptance evidence.
    project = tmp_path / 'fixture-project'
    (project / 'docs').mkdir(parents=True)
    restored = {'AppIcon.icns': b'synthetic-icon',
                'assets/nflasha1.factory.bin': b'synthetic-factory',
                'assets/nflasha1.pin.bin': b'synthetic-pin'}
    (project / 'docs/RELEASE-SOURCE-MANIFEST.json').write_text(
        json.dumps({name: sha(data) for name, data in restored.items()}), encoding='utf-8')
    monkeypatch.setattr(P, '__file__', str(project / 'scripts/publish_verified_release.py'))
    tracked = {'README.md': b'Synthetic fixture only.\n',
               'engine/device.py': b'# Synthetic device source.\n',
               'engine/updater_image.py': b'# Synthetic timestamp policy.\n'}
    source_data = dict(tracked, **restored)
    git_tree = {name: git_blob(data) for name, data in tracked.items()}
    git_tree['build/temporary.txt'] = git_blob(b'excluded build output')
    folder = tmp_path / 'distribution'
    folder.mkdir()

    def prepare(*, platform='macOS-arm64', xml=PASS_XML, omitted=(),
                altered=None, update_manifest=False, duplicate_validation=False,
                invalid_validation_path=None, duplicate_source=False,
                summary_changes=None):
        prefix = f'A7CR-Firmware-Studio-{P.VERSION}-{platform}'
        chosen = {name: data for name, data in source_data.items() if name not in omitted}
        content = dict(chosen)
        if altered:
            content.update(altered)
        provenance = {'source_commit': COMMIT, 'platform': platform, 'camera_io': False,
                      'hardware_acceptance': 'pending',
                      'source_tree': {name: sha(data) for name, data in
                                      (content if update_manifest else chosen).items()}}
        with zipfile.ZipFile(folder / (prefix + '-source.zip'), 'w') as archive:
            for name, data in content.items():
                archive.writestr('A7CR-Firmware-Studio-source/' + name, data)
            if duplicate_source:
                with pytest.warns(UserWarning, match='Duplicate name'):
                    archive.writestr('A7CR-Firmware-Studio-source/README.md', content['README.md'])
        summary = {'ok': True, 'camera_io': False, 'version': P.VERSION,
                   'dmg_verified': True, 'dmg_mounted_files_match': True}
        summary.update(summary_changes or {})
        records = {'provenance.json': json.dumps(provenance), 'result.json': json.dumps(summary), 'pytest.xml': xml}
        required = (['installer/result.json', 'frozen-entrypoints/result.json', 'windows-permissions/result.json']
                    if platform == 'Windows-x64' else ['terminal-protocol/result.json'])
        records.update({name: json.dumps({'ok': True, 'camera_io': False}) for name in required})
        with zipfile.ZipFile(folder / (prefix + '-validation.zip'), 'w') as archive:
            for name, data in records.items():
                archive.writestr(name, data)
            if duplicate_validation:
                with pytest.warns(UserWarning, match='Duplicate name'):
                    archive.writestr('result.json', records['result.json'])
            if invalid_validation_path:
                # ZipInfo's constructor normalizes Windows separators. Preserve
                # the malicious archive spelling so both native readers see it.
                member = zipfile.ZipInfo('synthetic-invalid-name')
                member.filename = invalid_validation_path
                member.orig_filename = invalid_validation_path
                archive.writestr(member, 'unexpected')
        if invalid_validation_path:
            with zipfile.ZipFile(folder / (prefix + '-validation.zip')) as archive:
                assert any(member.orig_filename == invalid_validation_path
                           for member in archive.infolist())
        return folder, prefix, platform, provenance['source_tree']

    def inspect(prepared):
        folder, prefix, platform, _ = prepared
        return P.inspect_native(folder, prefix, COMMIT, platform, git_tree)

    return prepare, inspect, source_data


@pytest.mark.parametrize('platform', ['macOS-arm64', 'Windows-x64'])
def test_complete_synthetic_source_and_passing_tests_are_accepted(native, platform):
    prepare, inspect, _ = native
    prepared = prepare(platform=platform)
    assert inspect(prepared) == prepared[3]


@pytest.mark.parametrize('xml', [
    '<testsuites/>',
    '<testsuites><testsuite tests="0" failures="0" errors="0"/></testsuites>',
    '<testsuites><testsuite tests="1" failures="0" errors="0"><testcase><skipped/></testcase></testsuite></testsuites>',
    '<testsuites><testsuite tests="1" failures="1" errors="0"><testcase/></testsuite></testsuites>',
    '<testsuites><testsuite tests="1" failures="0" errors="1"><testcase/></testsuite></testsuites>',
    '<testsuites><testsuite tests="1" failures="0" errors="0"><testcase><failure>failure</failure></testcase></testsuite></testsuites>',
    '<testsuites><testsuite tests="1" failures="0" errors="0"><testcase><error>error</error></testcase></testsuite></testsuites>',
    '<not-a-test-report><testsuite tests="1" failures="0" errors="0"><testcase/></testsuite></not-a-test-report>',
    '<testsuites><testsuite',
])
def test_missing_failed_errored_or_invalid_junit_is_rejected(native, xml):
    prepare, inspect, _ = native
    with pytest.raises((ValueError, ET.ParseError)):
        inspect(prepare(xml=xml))


def test_empty_source_and_self_consistent_empty_provenance_are_rejected(native):
    prepare, inspect, source_data = native
    with pytest.raises(ValueError, match='complete pinned source tree'):
        inspect(prepare(omitted=source_data))


@pytest.mark.parametrize('missing', ['engine/device.py', 'engine/updater_image.py',
                                   'assets/nflasha1.factory.bin', 'assets/nflasha1.pin.bin', 'AppIcon.icns'])
def test_missing_core_source_or_fixed_asset_is_rejected_even_when_zip_matches_provenance(native, missing):
    prepare, inspect, _ = native
    with pytest.raises(ValueError, match='complete pinned source tree'):
        inspect(prepare(omitted=(missing,)))


def test_source_content_cannot_differ_from_provenance(native):
    prepare, inspect, _ = native
    with pytest.raises(ValueError, match='Source archive digest differs'):
        inspect(prepare(altered={'engine/device.py': b'changed synthetic source'}))


def test_self_consistent_changed_source_still_must_match_the_pinned_git_commit(native):
    prepare, inspect, _ = native
    with pytest.raises(ValueError, match='Source file differs from pinned Git commit'):
        inspect(prepare(altered={'engine/device.py': b'changed synthetic source'}, update_manifest=True))


def test_self_consistent_changed_ignored_asset_still_must_match_fixed_asset_reference(native):
    prepare, inspect, _ = native
    with pytest.raises(ValueError, match='Restored fixed source asset differs'):
        inspect(prepare(altered={'assets/nflasha1.factory.bin': b'changed synthetic asset'}, update_manifest=True))


@pytest.mark.parametrize('duplicate', ['validation', 'source'])
def test_duplicate_zip_members_are_rejected(native, duplicate):
    prepare, inspect, _ = native
    prepared = prepare(duplicate_validation=duplicate == 'validation', duplicate_source=duplicate == 'source')
    with pytest.raises(ValueError, match='Duplicate'):
        inspect(prepared)


@pytest.mark.parametrize('name', ['../unexpected', '/unexpected', 'nested/../../unexpected', 'nested\\unexpected'])
def test_invalid_validation_archive_paths_are_rejected(native, name):
    prepare, inspect, _ = native
    with pytest.raises(ValueError, match='invalid validation archive'):
        inspect(prepare(invalid_validation_path=name))


@pytest.mark.parametrize('change', [{'version': 'wrong-version'}, {'camera_io': True},
                                  {'ok': False}, {'dmg_mounted_files_match': False}])
def test_native_failure_camera_activity_wrong_version_or_missing_dmg_acceptance_is_rejected(native, change):
    prepare, inspect, _ = native
    with pytest.raises(ValueError):
        inspect(prepare(summary_changes=change))


def test_distribution_set_and_checksums_are_checked_before_payload_use(tmp_path):
    payload = b'Synthetic release payload; not an executable.'
    expected = {'payload.zip', 'SHA256SUMS.txt'}
    archive = tmp_path / 'distribution.zip'
    with zipfile.ZipFile(archive, 'w') as output:
        output.writestr('payload.zip', payload)
        output.writestr('SHA256SUMS.txt', '0' * 64 + '  payload.zip\n')
    folder = tmp_path / 'extract'
    folder.mkdir()
    with pytest.raises(ValueError, match='Payload checksum differs'):
        P.unzip_distribution(archive, folder, expected)
    with pytest.raises(ValueError, match='file set differs'):
        P.unzip_distribution(archive, folder, expected | {'missing.exe'})

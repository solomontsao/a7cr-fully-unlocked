"""Independent publication controls: refuse altered evidence and unsafe bundles."""
import io
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from publish_display_studio import (_same_numbers, checked_junit, checked_source_snapshot,
                                    json_member, safe_members, verify_frozen, verify_tested_asset,
                                    verify_measurement_report)
from display_studio_release import REQUIRED_GUI_CHECKS, VERSION


def archive(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as output:
        for name, raw in entries:
            # Preserve the deliberately invalid raw name even on Windows,
            # whose ZipInfo constructor normally normalizes backslashes.
            member = zipfile.ZipInfo(name)
            member.filename = name
            member.orig_filename = name
            output.writestr(member, raw)
    stream.seek(0)
    return zipfile.ZipFile(stream)


@pytest.mark.parametrize('name', ['../outside', '/absolute', 'nested/../outside', 'x\\outside', 'a//b'])
def test_refuses_noncanonical_archive_paths(name):
    with archive([(name, b'x')]) as data, pytest.raises(ValueError):
        safe_members(data)


@pytest.mark.parametrize('raw', [b'{"ok": true, "ok": false}', b'{"value": NaN}', b'{"value": 1e400}'])
def test_refuses_ambiguous_or_nonfinite_evidence(raw):
    with archive([('result.json', raw)]) as data, pytest.raises(ValueError):
        json_member(data, 'result.json')


def frozen_record():
    commit = 'a' * 40
    return commit, dict(ok=True, frozen=True, source_commit=commit, camera_io=False,
        hardware_acceptance='pending', camera_accuracy_verified=False, qt_platform='windows',
        patch_count=30, gui_checks={name: True for name in REQUIRED_GUI_CHECKS},
        project_roundtrip_verified=True, measurements_independently_recomputed=True,
        existing_output_preserved=True, empty_cwd_and_clean_environment=True, existing_output_exit_code=2,
        build_info=dict(source_commit=commit, source_dirty=False, app_version=VERSION,
            platform='Windows-x64', camera_io=False, target_model='ILCE-7CR', target_display='rear-lcd',
            research_build=True))


@pytest.mark.parametrize('key,value', [('qt_platform', 'offscreen'), ('camera_accuracy_verified', True),
    ('hardware_acceptance', 'passed'), ('frozen', False), ('existing_output_exit_code', 0),
    ('measurements_independently_recomputed', False)])
def test_rejects_invalid_native_claims(key, value):
    commit, record = frozen_record()
    verify_frozen(record, 'Windows-x64', commit)
    record[key] = value
    with pytest.raises(ValueError):
        verify_frozen(record, 'Windows-x64', commit)


def test_every_required_gui_check_must_be_present_and_pass():
    commit, record = frozen_record()
    for name in REQUIRED_GUI_CHECKS:
        edited = json.loads(json.dumps(record))
        del edited['gui_checks'][name]
        with pytest.raises(ValueError):
            verify_frozen(edited, 'Windows-x64', commit)


def test_cross_platform_tolerance_does_not_hide_changed_semantics():
    left = {'errors': [0.4, 2.7], 'source_kind': 'synthetic', 'applied_to_device': False}
    assert _same_numbers(left, {**left, 'errors': [0.4 + 1e-12, 2.7 - 1e-12]})
    assert not _same_numbers(left, {**left, 'errors': [0.41, 2.7]})
    assert not _same_numbers(left, {**left, 'source_kind': 'measured'})
    assert not _same_numbers(left, {**left, 'applied_to_device': True})
    assert not _same_numbers(left, {**left, 'errors': [float('nan'), 2.7]})


def test_measurement_tolerance_never_changes_project_precision():
    computed = {'display_studio_context': {'parameters': {'gamma_relative': 1.123456789012}},
                'delta_e': 2.0}
    verify_measurement_report(computed, {**computed, 'delta_e': 2.0 + 1e-12})
    changed = {**computed, 'display_studio_context': {'parameters': {'gamma_relative': 1.123456789013}}}
    with pytest.raises(ValueError, match='exact project context'):
        verify_measurement_report(computed, changed)


def test_checked_in_native_evidence_is_bound_to_its_executed_sources():
    root = Path(__file__).resolve().parents[1]
    report = json.loads((root/'research/display-calibration/native-replay.json').read_bytes())
    for name, expected in report['source_sha256'].items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest() == expected
    assert report['original_instruction_replay_passed'] is True
    assert report['firmware_adapter_installed'] is False
    assert report['lcd_identity_established'] is False
    assert report['hardware_acceptance'] == 'pending'


@pytest.mark.parametrize('cases', [
    '<testcase classname="tests.test_display_color" name="a"><failure/></testcase>',
    '<testcase classname="tests.test_display_color" name="a"><error/></testcase>',
    '<testcase classname="tests.test_display_color" name="a"><skipped/></testcase>',
    '<testcase classname="tests.unrelated" name="a"/>',
])
def test_junit_zero_summary_cannot_hide_failed_or_unrelated_cases(cases):
    raw = f'<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0">{cases}</testsuite></testsuites>'
    with pytest.raises(ValueError):
        checked_junit(raw, ['tests/test_display_color.py'])


def test_junit_duplicate_cases_do_not_increase_valid_test_count():
    case = '<testcase classname="tests.test_display_color" name="a"/>'
    raw = f'<testsuites><testsuite tests="2" failures="0" errors="0" skipped="0">{case}{case}</testsuite></testsuites>'
    with pytest.raises(ValueError):
        checked_junit(raw, ['tests/test_display_color.py'])


def test_package_changed_after_native_verification_is_rejected(tmp_path):
    path = tmp_path/'candidate.dmg'
    path.write_bytes(b'original tested package')
    record = {'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    verify_tested_asset(record, path)
    path.write_bytes(b'changed untested bytes!')
    with pytest.raises(ValueError):
        verify_tested_asset(record, path)


def test_publication_rejects_new_source_files_or_unbound_notes(monkeypatch):
    import publish_display_studio as publication
    name = 'docs/DISPLAY-STUDIO-RELEASE.zh-CN.md'
    frozen = {name: {'bytes': 1, 'sha256': 'a'*64, 'git_blob': 'b'*40}}
    monkeypatch.setattr(publication, 'source_manifest', lambda: frozen)
    assert checked_source_snapshot({name: 'b'*40}) == frozen
    with pytest.raises(ValueError):
        checked_source_snapshot({})
    frozen['display_studio/unreviewed.py'] = dict(frozen[name])
    with pytest.raises(ValueError):
        checked_source_snapshot({name: 'b'*40})

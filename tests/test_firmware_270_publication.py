"""Publication-only regressions; synthetic reports never attest firmware or hardware."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import publish_firmware_270 as pub

FILES = ['tests/test_publication_fixture.py']
IDENTITIES = [('tests.test_publication_fixture', 'test_first'),
              ('tests.test_publication_fixture', 'test_second')]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def file_bytes(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in folder.rglob('*') if p.is_file()}


def update_report(folder, report):
    report['evidence_sha256'] = {name: sha(raw) for name, raw in file_bytes(folder).items()
                                if name not in {'verification.json', 'inputs/inputs.json'}}
    (folder/'verification.json').write_bytes(json.dumps(report, sort_keys=True).encode()+b'\r\n')


@pytest.fixture
def native_evidence(tmp_path, monkeypatch):
    folder = tmp_path/'native'; folder.mkdir()
    (folder/'inputs').mkdir(); (folder/'inputs/inputs.json').write_bytes(b'{"fixture":true}\r\n')
    xml = (b'<?xml version="1.0" encoding="utf-8"?>\r\n'
           b'<testsuites><testsuite tests="2" failures="0" errors="0" skipped="0" hostname="native-host">'
           b'<testcase classname="tests.test_publication_fixture" name="test_first" />'
           b'<testcase classname="tests.test_publication_fixture" name="test_second" />'
           b'</testsuite></testsuites>')
    (folder/'tests.xml').write_bytes(xml)
    (folder/'tests.stdout.txt').write_bytes(b'2 passed\r\n')
    (folder/'tests.stderr.txt').write_bytes(b'')
    (folder/'layout.json').write_bytes(b'{"synthetic":true}\r\n')
    report = dict(schema='a7cr-firmware-270-software-verification/1', passed=True,
        source_commit=pub.NATIVE_SOURCE_COMMIT, source_dirty=False, source_stable=True,
        camera_io=False, physical_sd_io=False, hardware_acceptance='pending', platform='Windows',
        machine='AMD64', windows_comparison=False, firmware_target='2.70', bin_version=9,
        native_contract=4, test_returncode=0, full_source_scope_executed=True,
        linked_image_verified=True, test_files=FILES,
        counts=dict(tests=2, failures=0, errors=0, skipped=0),
        test_identity_sha256=sha(json.dumps(IDENTITIES, separators=(',', ':')).encode()),
        stderr_bytes=0, stderr_sha256=sha(b''), source_sha256={},
        cp_image_sha256='a'*64, ap_image_sha256='b'*64, ap_worker_code_sha256='c'*64,
        reference={'files': {'A7CR6.BIN': {'sha256': 'd'*64}}})
    build = dict(cp_sha256='a'*64, appFw_sha256='b'*64,
                 worker_code_sha256='c'*64, companion_bin_sha256='d'*64)
    update_report(folder, report)
    monkeypatch.setattr(pub, 'test_scope', lambda: FILES)
    # These fixtures isolate evidence handling. Real source equality is tested below.
    monkeypatch.setattr(pub, 'check_source', lambda unused: None)
    return folder, report, build


def inspect(fixture):
    folder, report, build = fixture
    return pub.inspect_native(folder, 'windows', pub.NATIVE_SOURCE_COMMIT, build)


def test_windows_original_xml_and_every_archived_evidence_byte_survive_inspection(native_evidence, tmp_path):
    folder, report, build = native_evidence
    before = file_bytes(folder)
    archive = tmp_path/'original.zip'
    pub.zip_files(archive, [(folder/name, name) for name in before])
    archive_sha = pub.digest(archive)
    assert inspect(native_evidence) == report
    assert file_bytes(folder) == before
    assert b'?>\r\n' in (folder/'tests.xml').read_bytes()
    assert b'hostname="native-host"' in (folder/'tests.xml').read_bytes()
    assert pub.digest(archive) == archive_sha
    release = tmp_path/'validation.zip'
    pub.zip_files(release, [(folder/name, name) for name in before])
    with zipfile.ZipFile(archive) as original, zipfile.ZipFile(release) as packaged:
        assert set(original.namelist()) == set(packaged.namelist()) == set(before)
        for name in before:
            assert original.read(name) == packaged.read(name) == before[name]
        for name, expected in report['evidence_sha256'].items():
            assert sha(packaged.read(name)) == expected


@pytest.mark.parametrize('problem', ['missing', 'malformed', 'missing_module', 'skipped', 'count_mismatch'])
def test_missing_or_wrong_junit_is_rejected_without_rewriting_original(native_evidence, problem):
    folder, report, unused = native_evidence
    path = folder/'tests.xml'
    if problem == 'missing':
        path.unlink()
    elif problem == 'malformed':
        path.write_bytes(b'<?xml\r\n<broken>')
    else:
        raw = path.read_bytes()
        if problem == 'missing_module':
            raw = raw.replace(b'tests.test_publication_fixture', b'tests.other_module')
        elif problem == 'skipped':
            raw = raw.replace(b'name="test_second" />', b'name="test_second"><skipped /></testcase>')
        else:
            raw = raw.replace(b'tests="2"', b'tests="3"')
        path.write_bytes(raw)
    update_report(folder, report)
    before = file_bytes(folder)
    with pytest.raises((ValueError, ET.ParseError)):
        inspect(native_evidence)
    assert file_bytes(folder) == before


@pytest.mark.parametrize('problem', ['changed_xml', 'changed_other_evidence', 'missing_hash', 'extra_hash'])
def test_original_evidence_digest_and_membership_are_mandatory(native_evidence, problem):
    folder, report, unused = native_evidence
    if problem == 'changed_xml':
        path = folder/'tests.xml'; path.write_bytes(path.read_bytes().replace(b'\r\n', b'\n'))
    elif problem == 'changed_other_evidence':
        (folder/'layout.json').write_bytes(b'{"different":true}')
    else:
        if problem == 'missing_hash':
            report['evidence_sha256'].pop('layout.json')
        else:
            report['evidence_sha256']['absent.json'] = '0'*64
        (folder/'verification.json').write_text(json.dumps(report))
    before = file_bytes(folder)
    with pytest.raises(ValueError, match='evidence membership or digest'):
        inspect(native_evidence)
    assert file_bytes(folder) == before


@pytest.mark.parametrize('member', ['tests.stdout.txt', 'verification.json', 'inputs/inputs.json'])
def test_inputs_are_rechecked_after_validation(native_evidence, monkeypatch, member):
    folder, unused, unused_build = native_evidence
    original = pub.inspect_junit
    def altered(path, files):
        result = original(path, files)
        target = folder/member
        target.write_bytes(target.read_bytes()+b' ')
        return result
    monkeypatch.setattr(pub, 'inspect_junit', altered)
    with pytest.raises(ValueError, match='evidence.*(differs|changed)'):
        inspect(native_evidence)


@pytest.fixture
def source_tree(tmp_path, monkeypatch):
    files = {
        'tools/native_recipe/cp_runtime.c': b'native',
        'scripts/verify_firmware_270.py': b'fixed verifier',
        'scripts/audit_firmware_270.py': b'fixed audit',
        'scripts/reconstruct_firmware_270.py': b'fixed reconstruction',
        'tests/test_native_cp_fixture.py': b'fixed native test',
        '.github/workflows/firmware-270.yml': b'fixed native workflow',
        'scripts/publish_firmware_270.py': b'previous publication script',
        '.github/workflows/publish-firmware-270.yml': b'previous publication workflow',
    }
    native = {name: sha(raw) for name, raw in files.items()}
    for name in pub.PUBLICATION_ONLY:
        files[name] = b'reviewed publication-only '+name.encode()
    for name, raw in files.items():
        path = tmp_path/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)
    monkeypatch.setattr(pub, 'ROOT', tmp_path)
    monkeypatch.setattr(pub, 'tracked_snapshot', lambda: {
        name: sha(raw) for name, raw in file_bytes(tmp_path).items()})
    publication = {name: pub.digest(tmp_path/name) for name in pub.PUBLICATION_ONLY}
    return tmp_path, native, publication


def test_exact_three_publication_files_have_a_separate_reviewed_identity(source_tree):
    unused, native, publication = source_tree
    pub.check_source(native)
    assert pub.check_publication_sources(publication) == publication
    pub.check_review_publication_sources({'publication_source_sha256': publication}, publication)


@pytest.mark.parametrize('problem', ['missing_file', 'extra_file', 'wrong_hash', 'invalid_hash'])
def test_publication_hash_and_exact_three_file_set_are_required(source_tree, problem):
    unused, native, publication = source_tree
    expected = dict(publication)
    if problem == 'missing_file':
        expected.pop('tests/test_firmware_270_publication.py')
    elif problem == 'extra_file':
        expected['tools/native_recipe/cp_runtime.c'] = native['tools/native_recipe/cp_runtime.c']
    elif problem == 'wrong_hash':
        expected['scripts/publish_firmware_270.py'] = '0'*64
    else:
        expected['scripts/publish_firmware_270.py'] = True
    with pytest.raises(ValueError, match='publication source'):
        pub.check_publication_sources(expected)


@pytest.mark.parametrize('problem', ['missing', 'wrong_hash', 'extra_file'])
def test_each_independent_review_must_bind_the_same_publication_sources(source_tree, problem):
    unused, unused_native, publication = source_tree
    record = {'publication_source_sha256': copy.deepcopy(publication)}
    if problem == 'missing':
        record.clear()
    elif problem == 'wrong_hash':
        record['publication_source_sha256']['scripts/publish_firmware_270.py'] = '0'*64
    else:
        record['publication_source_sha256']['other.py'] = '0'*64
    with pytest.raises(ValueError, match='Review is not bound'):
        pub.check_review_publication_sources(record, publication)


@pytest.mark.parametrize('name', ['tools/native_recipe/cp_runtime.c',
    'scripts/verify_firmware_270.py', 'scripts/audit_firmware_270.py',
    'scripts/reconstruct_firmware_270.py', 'tests/test_native_cp_fixture.py',
    '.github/workflows/firmware-270.yml'])
def test_other_native_and_validation_sources_cannot_change(source_tree, name):
    folder, native, unused = source_tree
    (folder/name).write_bytes(b'changed')
    with pytest.raises(ValueError, match='Previously verified software changed'):
        pub.check_source(native)


@pytest.mark.parametrize('name', ['scripts/extra_helper.py', 'scripts/extra.sh', 'scripts/extra.ps1',
    'tools/native_recipe/extra.c', 'tests/test_native_cp_extra.py'])
def test_extra_software_cannot_hide_in_the_publication_exception(source_tree, name):
    folder, native, unused = source_tree
    path = folder/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'new software')
    with pytest.raises(ValueError, match='Unexpected software files'):
        pub.check_source(native)


def test_deleted_native_source_is_rejected(source_tree):
    folder, native, unused = source_tree
    (folder/'tools/native_recipe/cp_runtime.c').unlink()
    with pytest.raises(ValueError, match='Previously verified software changed'):
        pub.check_source(native)


def test_publication_source_must_be_tracked(source_tree, monkeypatch):
    folder, unused, publication = source_tree
    snapshot = {name: sha(raw) for name, raw in file_bytes(folder).items()
                if name != 'tests/test_firmware_270_publication.py'}
    monkeypatch.setattr(pub, 'tracked_snapshot', lambda: snapshot)
    with pytest.raises(ValueError, match='publication source files must be tracked'):
        pub.check_publication_sources(publication)

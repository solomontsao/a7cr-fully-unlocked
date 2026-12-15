"""The release gate must reject incomplete or misleading test evidence."""
import xml.etree.ElementTree as ET

import pytest

from scripts import verify_firmware_270 as verifier

FILES = ('tests/test_one.py', 'tests/test_two.py')


def report(path, problem=None):
    root = ET.Element('testsuites')
    suite = ET.SubElement(root, 'testsuite', tests='2', failures='0', errors='0',
                          skipped='0', hostname='original-host')
    first = ET.SubElement(suite, 'testcase', classname='tests.test_one', name='test_a')
    second = ET.SubElement(suite, 'testcase', classname='tests.test_two', name='test_b')
    if problem == 'missing_module':
        second.set('classname', 'tests.test_one')
    elif problem == 'duplicate':
        second.attrib.update(first.attrib)
    elif problem == 'count_mismatch':
        suite.set('tests', '3')
    elif problem == 'empty':
        suite.remove(first)
        suite.remove(second)
        suite.set('tests', '0')
    elif problem in ('failures', 'errors', 'skipped'):
        suite.set(problem, '1')
    elif problem in ('failure', 'error', 'skipped_element'):
        ET.SubElement(second, 'skipped' if problem == 'skipped_element' else problem)
    ET.ElementTree(root).write(path)


def test_complete_unique_junit_is_accepted_and_host_is_redacted(tmp_path):
    path = tmp_path/'tests.xml'
    report(path)
    counts, identities = verifier.inspect_junit(path, FILES)
    assert counts == dict(tests=2, failures=0, errors=0, skipped=0)
    assert identities == [('tests.test_one', 'test_a'), ('tests.test_two', 'test_b')]
    assert ET.parse(path).getroot().find('testsuite').get('hostname') == 'offline-verification-host'


@pytest.mark.parametrize('problem', ['missing_module', 'duplicate', 'count_mismatch',
    'empty', 'failures', 'errors', 'skipped', 'failure', 'error', 'skipped_element'])
def test_bad_junit_cannot_be_reported_as_passed(tmp_path, problem):
    path = tmp_path/'tests.xml'
    report(path, problem)
    with pytest.raises(ValueError, match='required unique test'):
        verifier.inspect_junit(path, FILES)


def test_fixed_scope_keeps_direct_ap_regressions_and_every_native_cp_module():
    files = verifier.test_scope()
    assert len(files) == len(set(files))
    assert set(verifier.AP_REGRESSION + verifier.NEW_AP + verifier.VERIFIER_TESTS) <= set(files)
    assert {p.relative_to(verifier.ROOT).as_posix()
            for p in (verifier.ROOT/'tests').glob('test_native_cp_*.py')} <= set(files)
    assert all((verifier.ROOT/path).is_file() for path in files)


@pytest.mark.parametrize('change', ['source_bytes', 'head_same_tree', 'dirty_state', 'none'])
def test_source_and_git_identity_are_both_required_at_completion(monkeypatch, change):
    before = {'module.py': 'original-sha256'}
    identity = ('a'*40, False)
    current = {'module.py': 'changed-sha256'} if change == 'source_bytes' else before
    after = ('b'*40, False) if change == 'head_same_tree' else ('a'*40, True) if change == 'dirty_state' else identity
    monkeypatch.setattr(verifier, 'manifest', lambda: current)
    monkeypatch.setattr(verifier, 'source_identity', lambda unused: after)
    if change == 'none':
        verifier.require_source_unchanged(before, identity)
    else:
        with pytest.raises(ValueError, match='Source or Git identity changed'):
            verifier.require_source_unchanged(before, identity)

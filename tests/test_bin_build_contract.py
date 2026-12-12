"""Build-gate controls; synthetic pytest runs are not frozen-app evidence."""
import os
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from bin_studio_release import junit_result, source_test_environment


def test_inherited_selection_and_plugins_cannot_shrink_source_test_run(tmp_path):
    modules = ['test_first.py', 'test_second.py']
    for name in modules:
        (tmp_path / name).write_text('def test_required_case():\n    assert True\n', encoding='utf-8')
    inherited = dict(os.environ, PYTEST_ADDOPTS='-k absent --ignore=test_second.py',
                     PYTEST_PLUGINS='missing_external_plugin_for_build_negative',
                     PYTHONOPTIMIZE='2', PYTHONPATH=str(tmp_path/'untrusted-imports'))
    report = tmp_path/'junit.xml'
    run = subprocess.run([sys.executable, '-m', 'pytest', '-q', *modules,
                          '--junitxml', str(report)], cwd=tmp_path,
                         env=source_test_environment(inherited), capture_output=True, timeout=60)
    assert run.returncode == 0, (run.stdout + run.stderr).decode(errors='replace')
    result = junit_result(report, expected_test_files=modules)
    assert result['tests'] == result['xml_testcase_elements'] == 2
    assert 'PYTEST_PLUGINS' in inherited  # The caller's environment is not mutated.


@pytest.mark.parametrize('alteration', ['missing_module', 'false_total', 'skipped', 'failed'])
def test_partial_or_false_junit_cannot_certify_source_scope(tmp_path, alteration):
    attrs = 'tests="2" failures="0" errors="0" skipped="0"'
    second = 'test_second'
    if alteration == 'missing_module':
        second = 'test_first'
    elif alteration == 'false_total':
        attrs = 'tests="200" failures="0" errors="0" skipped="0"'
    elif alteration == 'skipped':
        attrs = 'tests="2" failures="0" errors="0" skipped="1"'
    elif alteration == 'failed':
        attrs = 'tests="2" failures="1" errors="0" skipped="0"'
    report = tmp_path/'junit.xml'
    report.write_text('<testsuites><testsuite '+attrs+'>'
                      '<testcase classname="test_first" name="required"/>'
                      '<testcase classname="'+second+'" name="required"/>'
                      '</testsuite></testsuites>', encoding='utf-8')
    with pytest.raises(ValueError):
        junit_result(report, expected_test_files=['tests/test_first.py', 'tests/test_second.py'])


@pytest.mark.parametrize('alteration', [None, 'missing_receipt', 'changed_receipt', 'old_contract',
                                       'wrong_reset', 'wrong_full', 'other_project', 'claimed_hash'])
def test_publisher_recomputes_actual_revision2_archive_even_with_success_flags(tmp_path, alteration):
    from bin_studio.project import Project
    from tools.native_recipe.schema import neutral_recipe
    from verify_bin_studio_package import verify_absolute_outputs
    from publish_bin_studio import inspect_absolute_payload
    project = Project.new_neutral()
    recipe = neutral_recipe()
    recipe['matrix'][0][2][0] += 8
    project.apply_native_recipe(0, recipe, residual_table=bytes([3])*1215)
    project.set_strength(0, .5)
    project.save(tmp_path/'native-project.a7crproject')
    old = project.to_bin()
    (tmp_path/'native-A7CR6.BIN').write_bytes(old)
    receipt = project.migrate_native_contract()
    project.save(tmp_path/'absolute-project.a7crproject')
    (tmp_path/'absolute-A7CR6.BIN').write_bytes(project.to_bin())
    (tmp_path/'native-migration.json').write_text(json.dumps(receipt), encoding='utf-8')
    for label, strength in (('reset', 0), ('full', 1)):
        changed = copy.deepcopy(project)
        changed.set_strength(0, strength)
        (tmp_path/('absolute-'+label+'-A7CR6.BIN')).write_bytes(changed.to_bin())
    frozen = verify_absolute_outputs(tmp_path)
    if alteration == 'missing_receipt':
        (tmp_path/'native-migration.json').unlink()
    elif alteration == 'changed_receipt':
        (tmp_path/'native-migration.json').write_text('{}', encoding='utf-8')
    elif alteration == 'old_contract':
        (tmp_path/'absolute-A7CR6.BIN').write_bytes(old)
        frozen['absolute_export_sha256'] = hashlib.sha256(old).hexdigest()
    elif alteration in ('wrong_reset', 'wrong_full'):
        label = alteration.split('_')[1]
        raw = project.to_bin()
        (tmp_path/('absolute-'+label+'-A7CR6.BIN')).write_bytes(raw)
        frozen['absolute_endpoint_sha256'][label] = hashlib.sha256(raw).hexdigest()
    elif alteration == 'other_project':
        project.set_strength(0, .25)
        project.save(tmp_path/'absolute-project.a7crproject', overwrite=True)
    elif alteration == 'claimed_hash':
        frozen['absolute_export_sha256'] = '0'*64
    archive = tmp_path/'validation.zip'
    with zipfile.ZipFile(archive, 'w') as target:
        for path in sorted(tmp_path.iterdir()):
            if path != archive:
                target.write(path, 'package/frozen/中文 self-test output/'+path.name)
    with zipfile.ZipFile(archive) as source:
        if alteration:
            with pytest.raises((ValueError, KeyError)):
                inspect_absolute_payload(source, frozen)
        else:
            result = inspect_absolute_payload(source, frozen)
            assert result['independently_reparsed'] and result['migration_receipt_exact']
            assert result['native_contract'] == 2 and not result['capability_descriptor_issued']

"""Negative controls for verification bookkeeping, not firmware stage stubs.

The child pytest process is deliberately replaced with malformed JUnit inputs.
Every such case must fail before a success receipt or bundle build. This does
not add any camera instruction, component-completion or runtime success claim.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from scripts import verify_native_firmware as runner
from tools.native_recipe.cp_pack import CP_SHA256


def review(cp):
    if hashlib.sha256(cp.read_bytes()).hexdigest() != CP_SHA256:
        raise ValueError('Exact pinned CP is required')
    cases, observed_environment = [], []
    scenarios = ('one_module_only', 'one_required_module_missing', 'one_skip',
                 'child_nonzero', 'no_xml', 'zero_tests', 'source_changed')
    with tempfile.TemporaryDirectory() as temporary:
        for scenario in scenarios:
            output = Path(temporary)/scenario
            def child(command, **kwargs):
                assert command[-len(runner.TEST_FILES):] == list(runner.TEST_FILES)
                environment = kwargs['env']
                assert all(name not in environment for name in
                           ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONOPTIMIZE'))
                assert environment['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] == '1'
                observed_environment.append(True)
                if scenario != 'no_xml':
                    modules = [name.removesuffix('.py').replace('/', '.') for name in runner.TEST_FILES]
                    if scenario == 'one_module_only': modules = modules[-1:]
                    if scenario == 'one_required_module_missing': modules = modules[:-1]
                    if scenario == 'zero_tests': modules = []
                    root = ET.Element('testsuites')
                    suite = ET.SubElement(root, 'testsuite', name='negative-control',
                        tests=str(len(modules)), failures='0', errors='0',
                        skipped=str(int(scenario == 'one_skip')))
                    for module in modules:
                        ET.SubElement(suite, 'testcase', classname=module, name='synthetic-negative-input')
                    if scenario == 'one_skip': ET.SubElement(suite[0], 'skipped')
                    ET.ElementTree(root).write(output/'tests.xml', encoding='utf-8')
                return SimpleNamespace(returncode=int(scenario == 'child_nonzero'),
                    stdout='Synthetic JUnit negative input; no actual firmware tests executed.\n', stderr='')
            with ExitStack() as stack:
                stack.enter_context(patch.dict(os.environ, {'PYTEST_ADDOPTS': '-k never_run',
                    'PYTEST_PLUGINS': 'missing_native_review_plugin', 'PYTHONOPTIMIZE': '1'}))
                stack.enter_context(patch.object(runner.subprocess, 'run', side_effect=child))
                if scenario == 'source_changed':
                    initial = runner.source_manifest()
                    changed = {**initial, 'tools/native_recipe/cp_commit.c': '0'*64}
                    stack.enter_context(patch.object(runner, 'source_manifest', side_effect=(initial, changed)))
                    # This sole malformed-bookkeeping control must reach the
                    # manifest guard. No component code or stage is executed.
                    stack.enter_context(patch('tools.native_recipe.cp_bundle.build_bundle',
                        return_value=SimpleNamespace(report={'schema': 'negative-input', 'code': []})))
                try:
                    runner.verify(output, cp)
                except ValueError as error:
                    assert not (output/'verification.json').exists()
                    assert (output/'layout.json').exists() == (scenario == 'source_changed')
                    cases.append(dict(scenario=scenario, rejected=True, reason=str(error)))
                else:
                    raise AssertionError('Malformed verification was accepted: '+scenario)
    return dict(schema='a7cr-verifier-rejection-probe/1', passed=True,
        source_cp_sha256=CP_SHA256,
        verifier_source_sha256=hashlib.sha256(Path(runner.__file__).read_bytes()).hexdigest(),
        negative_controls=cases, sanitized_child_environments=len(observed_environment),
        actual_firmware_tests_executed=False, actual_success_receipt_emitted=False,
        test_process_substitution='malformed JUnit rejection controls only',
        source_change_control='two explicit manifest snapshots and a non-runtime dummy layout; no file mutation',
        joint_runtime_accepted=False, camera_io=False)


def main():
    if not __debug__:
        raise SystemExit('Run without -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--json', type=Path, required=True)
    args = parser.parse_args()
    report = review(args.cp)
    with args.json.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2)
        output.write('\n')
    print(json.dumps({'passed': report['passed'], 'rejected': len(report['negative_controls'])}))


if __name__ == '__main__':
    main()

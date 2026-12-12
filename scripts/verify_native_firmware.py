"""Reproduce firmware-side component tests on macOS or Windows, without devices.

This runner does not install patches, emit a capability, sign a DAT, or claim
that the complete camera transaction has been accepted. A missing pinned CP
can be reconstructed from the already published, hash-checked 2.52 DAT using
the existing 2.53 preparation script.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.native_recipe.cp_pack import CP_SHA256

TEST_FILES = tuple('tests/test_native_cp_'+name+'.py' for name in (
    'runtime', 'memory', 'protection', 'policy', 'gamma', 'absolute',
    'lifecycle', 'commit', 'residual', 'bundle',
))
VERSIONS = {'pytest': '9.2.0', 'unicorn': '2.1.4', 'capstone': '5.0.6',
            'pyelftools': '0.32', 'ziglang': '0.13.0'}


def source_manifest():
    paths = set(TEST_FILES)
    paths.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'tools/native_recipe').rglob('*')
                 if p.is_file() and p.suffix in ('.py', '.c', '.h', '.json'))
    paths.update(('scripts/verify_native_firmware.py', 'requirements-sd-lut.txt',
                  'scripts/prepare_video_native_253.py', 'tools/video_lut/clang_thumb.py',
                  'tests/fixtures/native-source.json',
                  '.github/workflows/native-firmware-components.yml'))
    return {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in sorted(paths)}


def verify(output: Path, cp: Path | None = None):
    if not __debug__:
        raise ValueError('Run without -O: instruction assertions must remain enabled')
    for name, expected in VERSIONS.items():
        if importlib.metadata.version(name) != expected:
            raise ValueError(f'{name} must be {expected}')
    for name in TEST_FILES:
        if not (ROOT/name).is_file():
            raise ValueError(f'Required firmware test file is absent: {name}')
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    if cp is None:
        from prepare_video_native_253 import prepare
        prepare(output/'inputs')
        cp = output/'inputs'/'target-cp.bin'
    cp = cp.resolve()
    if hashlib.sha256(cp.read_bytes()).hexdigest() != CP_SHA256:
        raise ValueError('Expected the exact pinned A7CR 2.53 CP')

    manifest = source_manifest()
    env = dict(os.environ, A7CR_NATIVE_CP_SOURCE=str(cp), A7CR_THUMB_ASSEMBLER='zig',
               PYTHONUTF8='1', PYTHONIOENCODING='utf-8', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    for name in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONOPTIMIZE'):
        env.pop(name, None)
    xml = output/'tests.xml'
    result = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--tb=short',
        '--junitxml='+str(xml), *TEST_FILES], cwd=ROOT, env=env, capture_output=True,
        text=True, encoding='utf-8', timeout=1800)
    (output/'tests.stdout.txt').write_text(result.stdout, encoding='utf-8')
    (output/'tests.stderr.txt').write_text(result.stderr, encoding='utf-8')
    if not xml.is_file():
        raise ValueError('Required test report was not produced; inspect tests.stderr.txt')
    report = ET.parse(xml)
    suites = list(report.getroot().iter('testsuite'))
    counts = {name: sum(int(s.get(name, '0')) for s in suites)
              for name in ('tests', 'failures', 'errors', 'skipped')}
    modules = {case.get('classname') for case in report.getroot().iter('testcase')}
    required_modules = {name.removesuffix('.py').replace('/', '.') for name in TEST_FILES}
    for suite in suites:
        suite.set('hostname', 'offline-verification-host')
    report.write(xml, encoding='utf-8', xml_declaration=True)
    if (result.returncode or counts['tests'] == 0 or modules != required_modules
            or any(counts[x] for x in ('failures', 'errors', 'skipped'))):
        raise ValueError(f'Firmware component tests did not all execute successfully: {counts}')

    # Record the exact linked machine-code identities as well as source tests.
    # This produces only JSON; no binary image or installable patch is saved.
    os.environ['A7CR_THUMB_ASSEMBLER'] = 'zig'
    from tools.native_recipe.cp_bundle import build_bundle
    layout = build_bundle(cp.read_bytes()).report
    (output/'layout.json').write_text(json.dumps(layout, indent=2)+'\n', encoding='utf-8')

    if source_manifest() != manifest:
        raise ValueError('Source changed during verification; rerun against a fixed checkout')
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=normal'],
                                       cwd=ROOT, text=True).strip())
    summary = dict(schema='a7cr-native-firmware-components/1', passed=True,
        git_head=head, working_tree_dirty=dirty, source_sha256=manifest,
        cp_sha256=CP_SHA256, platform=platform.system(), machine=platform.machine(),
        python=platform.python_version(), dependencies=VERSIONS, counts=counts,
        component_code_sha256={row['name']:row['sha256'] for row in layout['code']},
        layout_report_sha256=hashlib.sha256((output/'layout.json').read_bytes()).hexdigest(),
        test_files=list(TEST_FILES), camera_io=False, dat_built=False,
        required_test_modules_observed=sorted(modules), source_stable_during_verification=True,
        capability_descriptor_issued=False, joint_runtime_accepted=False,
        hardware_acceptance='pending')
    (output/'verification.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf-8')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, help='Optional exact 2.53 cpapp-b.bin; otherwise reconstruct from public DAT')
    parser.add_argument('--output', type=Path, required=True, help='New output directory')
    args = parser.parse_args()
    result = verify(args.output, args.cp)
    print(json.dumps({name: result[name] for name in (
        'passed', 'platform', 'machine', 'counts', 'cp_sha256', 'dat_built', 'joint_runtime_accepted')}, indent=2))


if __name__ == '__main__':
    main()

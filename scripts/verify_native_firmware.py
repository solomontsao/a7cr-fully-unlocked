"""Reproduce firmware-side component tests on macOS or Windows, without devices.

This runner does not install patches, emit a capability, sign a DAT, or claim
that the complete camera transaction has been accepted. The default input is
the already published, hash-checked 2.53 DAT. No extracted data is uploaded.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.native_recipe.cp_pack import CP_SHA256

MINIMUM = tuple('tests/test_native_cp_'+name+'.py' for name in (
    'runtime', 'memory', 'protection', 'policy', 'gamma', 'absolute',
    'lifecycle', 'commit', 'residual', 'bundle',
    'kernel', 'workers', 'workers_services', 'workers_schedule',
    'gamma_worker', 'publication', 'gamma_dirty', 'joint_workers', 'joint_frames',
    'source_adapters', 'workers_recovery', 'frame_pool', 'workers_timer', 'workers_parent',
    'workers_late_recovery', 'companions', 'workers_post', 'hot_init',
    'absolute_profile', 'publication_ack', 'irq_schedule', 'sd260',
))
TEST_FILES = tuple(sorted({*MINIMUM, *(p.relative_to(ROOT).as_posix()
                       for p in (ROOT/'tests').glob('test_native_cp_*.py'))}))
AP_FILES = tuple('tests/test_sd_native_'+name+'.py' for name in
                 ('format','pack','transaction','contract','ap_patch')) + (
                     'tests/test_sd_260.py', 'tests/test_sd_260_example.py',
                     'tests/test_sd_260_check.py')
VERSIONS = {'pytest': '9.2.0', 'unicorn': '2.1.4', 'capstone': '5.0.6',
            'pyelftools': '0.32', 'ziglang': '0.13.0'}


def source_manifest():
    paths = set(TEST_FILES+AP_FILES)
    paths.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'tests').glob('test_native_cp_*.py'))
    paths.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'tools/native_recipe').rglob('*')
                 if p.is_file() and p.suffix in ('.py', '.c', '.h', '.json'))
    paths.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'tools/sd_lut').rglob('*')
                 if p.is_file() and p.suffix in ('.py', '.c', '.h', '.ld', '.S'))
    paths.update(p.relative_to(ROOT).as_posix() for p in (ROOT/'bin_studio').rglob('*.py'))
    paths.update(('docs/examples/recipe-v8-r2.json', 'docs/examples/sd260/A7CR6.BIN',
                  'docs/examples/sd260/six-slot-r2.a7crproject',
                  'scripts/make_sd_260_example.py', 'scripts/check_sd_260.py',
                  'docs/examples/sd260/six-reset-r2.BIN', 'scripts/package_sd_260.py',
                  'scripts/verify_sd_260_studio.py', 'docs/tools/A7CR-2.60-check.html',
                  '.github/workflows/sd260-studio.yml',
                  'research/sd-lut/2.53/sd/A7CR6.BIN'))
    paths.update(('tests/conftest.py','scripts/extract_sd_firmware.py',
                  'scripts/audit_sd_firmware_251.py','scripts/audit_sd_firmware_253.py'))
    paths.update(('tests/test_sd_diagnostics_252.py', 'tests/test_sd_diagnostics_format.py'))
    paths.update(('tests/test_sd_runtime.py','bin_studio/assets/default-A7CR6.BIN',
                  'research/sd-lut/2.47/sd/A7CR6.BIN','research/sd-lut/2.49/sd/A7CR6.BIN'))
    paths.update(('scripts/verify_native_firmware.py', 'scripts/diagnose_native_windows.py',
                  'requirements-sd-lut.txt',
                  'scripts/prepare_video_native_253.py', 'tools/video_lut/clang_thumb.py',
                  'tests/fixtures/native-source.json',
                  '.github/workflows/native-firmware-components.yml'))
    return {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in sorted(paths)}


def public_inputs(folder, source_dat, *, include_n15=False):
    from audit_sd_firmware_253 import files, members, readFat, readExt2
    from tools.native_recipe.cp_frame_pool_capacity import audit
    from extract_sd_firmware import extract, PINNED
    from tools.sd_lut.runtime.patch_ap_native import BASE_SHA
    folder.mkdir()
    with tempfile.TemporaryDirectory(dir=folder) as cache:
        temp = Path(cache)
        if source_dat is None:
            source_dat = temp/'BODYDATA.DAT'
            url = 'https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/firmware-v2.53/BODYDATA.DAT'
            with urlopen(url, timeout=180) as response, source_dat.open('xb') as dest:
                shutil.copyfileobj(response,dest,4<<20)
        with source_dat.open('rb') as stream:
            if hashlib.file_digest(stream,'sha256').hexdigest() != PINNED['2.53'][0]:
                raise ValueError('Only the exact published 2.53 DAT is supported')
        plain = temp/'plain.fdat'
        if extract(source_dat, plain)['version'] != '2.53':
            raise ValueError('Unexpected firmware version')
        members(plain, temp)
        capacity = audit((temp/'nflasha8').read_bytes())
        fat, cp_files, _ = files(temp/'nflasha8',readFat)
        _, _, ap = files(temp/'nflasha15',readExt2)
        cp = cp_files['/cp/cpapp-b.bin']
        cfg = fat['/DmmCfg.bin']['sha256']
        if (hashlib.sha256(cp).hexdigest()!=CP_SHA256 or hashlib.sha256(ap).hexdigest()!=BASE_SHA
                or cfg!='a89728ffe892f5113a6c598f13302b6b3f33229a944116427caf518c2b378bf0'):
            raise ValueError('Unexpected 2.53 component or allocation table')
        (folder/'target-cp.bin').write_bytes(cp)
        (folder/'appFw.so').write_bytes(ap)
        (temp/'nflasha8').replace(folder/'n8.img')
        if include_n15:
            (temp/'nflasha15').replace(folder/'n15.img')
        (folder/'inputs.json').write_text(json.dumps(dict(release='firmware-v2.53',
            dat_sha256=PINNED['2.53'][0], cp_sha256=CP_SHA256, ap_sha256=BASE_SHA,
            dmmcfg_sha256=cfg, capacity=capacity, camera_io=False), indent=2)+'\n', encoding='utf-8')
    return folder/'target-cp.bin', folder/'appFw.so'


def verify(output: Path, cp: Path | None = None, *, ap=None, n8=None, source_dat=None,
           windows_comparison=False):
    if not __debug__:
        raise ValueError('Run without -O: instruction assertions must remain enabled')
    if windows_comparison and sys.platform != 'win32':
        raise ValueError('The separate Windows comparison requires a Windows host')
    for name, expected in VERSIONS.items():
        if importlib.metadata.version(name) != expected:
            raise ValueError(f'{name} must be {expected}')
    if ((ap or n8) and not cp) or (source_dat and cp):
        raise ValueError('Supply --cp with --n8 and optional --ap, or a single --source-dat')
    for name in TEST_FILES+AP_FILES:
        if not (ROOT/name).is_file():
            raise ValueError(f'Required firmware test file is absent: {name}')
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    if cp is None:
        cp,ap = public_inputs(output/'inputs', source_dat)
    cp = cp.resolve()
    n8 = n8.resolve() if n8 is not None else cp.with_name('n8.img')
    if not n8.is_file():
        raise ValueError('Supply the 2.53 --n8 image to verify real pool capacity')
    if hashlib.sha256(cp.read_bytes()).hexdigest() != CP_SHA256:
        raise ValueError('Expected the exact pinned A7CR 2.53 CP')

    manifest = source_manifest()
    env = dict(os.environ, A7CR_NATIVE_CP_SOURCE=str(cp), A7CR_THUMB_ASSEMBLER='zig',
               PYTHONUTF8='1', PYTHONIOENCODING='utf-8', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    files = TEST_FILES
    env['A7CR_NATIVE_N8_SOURCE'] = str(n8)
    if ap is not None:
        from tools.sd_lut.runtime.patch_ap_native import BASE_SHA
        if hashlib.sha256(ap.read_bytes()).hexdigest()!=BASE_SHA:
            raise ValueError('Expected the exact pinned A7CR 2.53 AP')
        env['A7CR_NATIVE_AP_SOURCE']=str(ap.resolve())
        files += AP_FILES
    for name in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONOPTIMIZE'):
        env.pop(name, None)
    comparison = []
    if windows_comparison:
        # The regular Windows job always retains the original diagnostics.
        # Compare a fresh process and preserve the emulator error control.
        from scripts.diagnose_native_windows import probe_pair
        probe_pair(output)
        env.pop('PYTHONFAULTHANDLER', None)
        comparison = ['-p', 'no:faulthandler']
    xml = output/'tests.xml'
    result = subprocess.run([sys.executable, '-m', 'pytest', *comparison, '-q', '--tb=short',
        '--junitxml='+str(xml), *files], cwd=ROOT, env=env, capture_output=True,
        text=True, encoding='utf-8', timeout=6000)
    (output/'tests.stdout.txt').write_text(result.stdout, encoding='utf-8')
    (output/'tests.stderr.txt').write_text(result.stderr, encoding='utf-8')
    if windows_comparison and result.stderr.strip():
        raise ValueError('Unexpected stderr in Windows comparison. Inspect tests.stderr.txt')
    if not xml.is_file():
        raise ValueError('Required test report was not produced; inspect tests.stderr.txt')
    report = ET.parse(xml)
    suites = list(report.getroot().iter('testsuite'))
    counts = {name: sum(int(s.get(name, '0')) for s in suites)
              for name in ('tests', 'failures', 'errors', 'skipped')}
    modules = {case.get('classname') for case in report.getroot().iter('testcase')}
    required_modules = {name.removesuffix('.py').replace('/', '.') for name in files}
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
    layout = build_bundle(cp.read_bytes(), frames=True, sd260=True).report
    if layout.get('sd_input') != dict(target='2.60', format=8, native_contract=2,
                                      accepts_legacy=False, parameter21=False):
        raise ValueError('The strict consumer must be built with the matching input policy')
    from tools.sd_lut.runtime.build import build as build_ap
    with tempfile.TemporaryDirectory() as temp:
        _, _, worker = build_ap(temp, sd260=True)
        if not worker.get('sd260') or worker['native_transaction']['native_contracts'] != [2]:
            raise ValueError('Inconsistent AP admission policy')
        layout['sd_worker'] = {k:worker[k] for k in ('code_sha256', 'code_bytes', 'native_transaction', 'diagnostics')}
    if not (layout['source_adapters_linked'] and layout['frame_storage_linked']
            and {'timer','workspace','frame_pool','source','recovery','ack','startup'} <= {r['name'] for r in layout['code']}
            and layout['publication_component_linked'] and not layout['installable']):
        raise ValueError('Incomplete candidate layout')
    (output/'layout.json').write_text(json.dumps(layout, indent=2)+'\n', encoding='utf-8')

    if source_manifest() != manifest:
        raise ValueError('Source changed during verification; rerun against a fixed checkout')
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=normal'],
                                       cwd=ROOT, text=True).strip())
    summary = dict(schema='a7cr-native-firmware-components/1', passed=True,
        git_head=head, working_tree_dirty=dirty, source_sha256=manifest,
        windows_comparison=windows_comparison,
        stderr_access_violation_count=result.stderr.lower().count('windows fatal exception: access violation'),
        cp_sha256=CP_SHA256, platform=platform.system(), machine=platform.machine(),
        python=platform.python_version(), dependencies=VERSIONS, counts=counts,
        component_code_sha256={row['name']:row['sha256'] for row in layout['code']},
        layout_report_sha256=hashlib.sha256((output/'layout.json').read_bytes()).hexdigest(),
        test_files=list(files), ap_sha256=BASE_SHA if ap is not None else None,
        camera_io=False, dat_built=False,
        required_test_modules_observed=sorted(modules), source_stable_during_verification=True,
        capability_descriptor_issued=False, joint_runtime_accepted=False,
        hardware_acceptance='pending')
    (output/'verification.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf-8')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, help='Use a pinned 2.53 CP for CP-only tests unless --ap is supplied')
    parser.add_argument('--ap', type=Path, help='Also verify the pinned 2.53 appFw.so with --cp')
    parser.add_argument('--n8',type=Path,help='2.53 FAT image, defaults to n8.img next to --cp')
    parser.add_argument('--source-dat', type=Path, help='Use a local 2.53 DAT instead of the published download')
    parser.add_argument('--windows-comparison',action='store_true',
                        help='Separate control run on Windows, following the default run')
    parser.add_argument('--output', type=Path, required=True, help='New output directory')
    args = parser.parse_args()
    result = verify(args.output, args.cp, ap=args.ap, n8=args.n8, source_dat=args.source_dat,
                    windows_comparison=args.windows_comparison)
    print(json.dumps({name: result[name] for name in (
        'passed', 'platform', 'machine', 'counts', 'cp_sha256', 'dat_built', 'joint_runtime_accepted')}, indent=2))


if __name__ == '__main__':
    main()

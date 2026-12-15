"""Verify the 2.70 software candidate on a native host without camera I/O.

This executes every native CP module, the fixed native/2.60 and new 2.70 AP
modules, and the direct generic AP core/transaction/staging/factory/diagnostic
regressions. Historical release/signature-chain tests and desktop application
tests have separate runners. It then binds the strict v9 package, complete CP
image and AP worker to the same source checkout. Raw process streams are kept;
this runner does not sign or publish a DAT.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.verify_native_firmware import MINIMUM, AP_FILES, VERSIONS, public_inputs
from scripts.bin_studio_release import source_identity

NEW_CP = ('tests/test_native_cp_sd270.py', 'tests/test_native_cp_cold270.py')
NEW_AP = ('tests/test_sd_270.py', 'tests/test_sd_270_image_transaction.py')
AP_REGRESSION = tuple('tests/test_sd_'+name+'.py' for name in (
    'runtime', 'cp_staging', 'core_v7', 'factory', 'factory_integration',
    'diagnostics', 'diagnostics_252', 'diagnostics_253', 'diagnostics_format',
    'startup', 'startup_252', 'startup_format',
))
VERIFIER_TESTS = ('tests/test_firmware_270_verifier.py',)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=True)+'\n', encoding='utf-8')


def manifest():
    paths = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
    result = {}
    for name in sorted(p for p in paths if p):
        p = ROOT/name
        if not p.is_file() or p.is_symlink():
            raise ValueError('Verification requires regular tracked files: '+name)
        result[name] = sha(p.read_bytes())
    return result


def test_scope():
    cp = {p.relative_to(ROOT).as_posix() for p in (ROOT/'tests').glob('test_native_cp_*.py')}
    other = AP_FILES + NEW_AP + AP_REGRESSION + VERIFIER_TESTS
    if not set(MINIMUM+NEW_CP) <= cp or any(not (ROOT/p).is_file() for p in other):
        raise ValueError('Historical and 2.70-specific CP/AP modules must all be present')
    return sorted(cp | set(other))


def require_source_unchanged(before, identity, *, allow_dirty=False):
    if manifest() != before or source_identity(allow_dirty) != identity:
        raise ValueError('Source or Git identity changed during verification')


def inspect_junit(path, files):
    xml = ET.parse(path)
    suites = list(xml.getroot().iter('testsuite'))
    cases = list(xml.getroot().iter('testcase'))
    counts = {key: sum(int(s.get(key, '0')) for s in suites)
              for key in ('tests', 'failures', 'errors', 'skipped')}
    identities = sorted((c.get('classname'), c.get('name')) for c in cases)
    modules = {x[0] for x in identities}
    required = {name.removesuffix('.py').replace('/', '.') for name in files}
    if (not cases or counts['tests'] != len(cases) or len(set(identities)) != len(cases)
            or modules != required or any(counts[x] for x in ('failures', 'errors', 'skipped'))
            or any(c.find(x) is not None for c in cases for x in ('failure', 'error', 'skipped'))):
        raise ValueError('Not every required unique test executed successfully: '+str(counts))
    for suite in suites:
        suite.set('hostname', 'offline-verification-host')
    xml.write(path, encoding='utf-8', xml_declaration=True)
    return counts, identities


def verify(args):
    if not __debug__:
        raise ValueError('Python -O is forbidden; instruction assertions are required')
    if args.windows_comparison and sys.platform != 'win32':
        raise ValueError('The Windows comparison must execute on Windows')
    for name, version in VERSIONS.items():
        if importlib.metadata.version(name) != version:
            raise ValueError(name+' must remain '+version)
    source_commit, source_dirty = source_identity(args.allow_dirty)
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=False)
    summary = dict(schema='a7cr-firmware-270-software-verification/1', passed=False,
        source_commit=source_commit, source_dirty=source_dirty,
        platform=platform.system(), machine=platform.machine(), python=platform.python_version(),
        firmware_target='2.70', bin_version=9, native_contract=4,
        windows_comparison=args.windows_comparison, dependencies=VERSIONS,
        camera_io=False, physical_sd_io=False, hardware_acceptance='pending', dat_built=False,
        started_utc=datetime.now(timezone.utc).isoformat())
    before = None
    try:
        files = test_scope()
        before = manifest()
        if not set(files) <= set(before):
            raise ValueError('Every test must belong to the tracked source snapshot')
        summary.update(source_sha256=before, test_files=files)
        if args.cp is None:
            if args.ap is not None or args.n8 is not None or args.n15 is not None:
                raise ValueError('Provide CP, AP, n8 and n15 together, or the exact source DAT')
            cp, ap = public_inputs(output/'inputs', args.source_dat, include_n15=True)
            n8 = cp.with_name('n8.img')
            n15 = cp.with_name('n15.img')
        else:
            if args.ap is None or args.n8 is None or args.n15 is None or args.source_dat is not None:
                raise ValueError('Complete explicit CP, AP, n8 and n15 inputs are required')
            cp, ap, n8, n15 = args.cp.resolve(), args.ap.resolve(), args.n8.resolve(), args.n15.resolve()
        from tools.native_recipe.cp_pack import CP_SHA256
        from tools.sd_lut.runtime.patch_ap_native import BASE_SHA
        cp_raw, ap_raw = cp.read_bytes(), ap.read_bytes()
        if sha(cp_raw) != CP_SHA256 or sha(ap_raw) != BASE_SHA:
            raise ValueError('Only the exact published 2.53 CP/AP sources are supported')
        from tools.native_recipe.cp_frame_pool_capacity import audit
        capacity = audit(n8.read_bytes())
        save(output/'capacity.json', capacity)
        summary.update(source_cp_sha256=CP_SHA256, source_ap_sha256=BASE_SHA,
                       source_n8_sha256=sha(n8.read_bytes()), source_n15_sha256=sha(n15.read_bytes()))
        partition_pins = json.loads((ROOT/'research/sd-lut/2.53/build-report.json').read_text())['partitions']
        if (summary['source_n8_sha256'] != partition_pins['n8.img']
                or summary['source_n15_sha256'] != partition_pins['n15.img']):
            raise ValueError('Partition images differ from the exact published 2.53 input')
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith('PYTEST_')
               and k.upper() not in {'PYTHONOPTIMIZE', 'PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP'}}
        env.update(A7CR_NATIVE_CP_SOURCE=str(cp), A7CR_NATIVE_AP_SOURCE=str(ap),
            A7CR_NATIVE_N8_SOURCE=str(n8), A7CR_NATIVE_N15_SOURCE=str(n15),
            A7CR_THUMB_ASSEMBLER='zig', PYTHONUTF8='1',
            PYTHONIOENCODING='utf-8', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
        options = []
        if args.windows_comparison:
            from scripts.diagnose_native_windows import probe_pair
            summary['probe_comparison'] = probe_pair(output)
            env.pop('PYTHONFAULTHANDLER', None)
            options = ['-p', 'no:faulthandler']
        xml = output/'tests.xml'
        argv = [sys.executable, '-m', 'pytest', *options, '-q', '--tb=short',
                '--junitxml='+str(xml), *files]
        try:
            process = subprocess.run(argv, cwd=ROOT, env=env, capture_output=True, timeout=6000)
        except subprocess.TimeoutExpired as error:
            (output/'tests.stdout.txt').write_bytes(error.stdout or b'')
            (output/'tests.stderr.txt').write_bytes(error.stderr or b'')
            raise ValueError('Complete firmware test run timed out; partial streams were retained') from error
        (output/'tests.stdout.txt').write_bytes(process.stdout)
        (output/'tests.stderr.txt').write_bytes(process.stderr)
        summary.update(test_returncode=process.returncode,
            stderr_bytes=len(process.stderr), stderr_sha256=sha(process.stderr),
            stderr_access_violation_count=process.stderr.lower().count(b'windows fatal exception: access violation'))
        if process.returncode != 0 or not xml.is_file():
            raise ValueError('Firmware tests did not finish successfully; inspect raw streams')
        if args.windows_comparison and process.stderr:
            raise ValueError('The independent Windows comparison produced unexpected stderr')
        counts, identities = inspect_junit(xml, files)
        summary.update(counts=counts, test_identity_sha256=sha(json.dumps(identities,separators=(',',':')).encode()),
                       required_test_modules_observed=sorted({x[0] for x in identities}))
        from scripts.make_sd_270_example import make
        reference = make(output/'reference')
        package = (output/'reference/A7CR6.BIN').read_bytes()
        os.environ['A7CR_THUMB_ASSEMBLER'] = 'zig'
        from tools.native_recipe.cp_bundle import build_bundle
        from tools.native_recipe.cp_image_270 import build_image, verify_image
        bundle = build_bundle(cp_raw, frames=True, sd270=True)
        image = build_image(cp_raw, package, bundle=bundle)
        verify_image(cp_raw, bundle, package, image)
        save(output/'cp-image.json', image.report)
        save(output/'layout.json', bundle.report)
        from tools.sd_lut.runtime.build import build
        from tools.sd_lut.runtime.patch_ap_native import patch
        with tempfile.TemporaryDirectory(prefix='a7cr-270-worker-') as temporary:
            elf, unused, worker = build(temporary, sd270=True)
            policy = worker['native_transaction']
            if (worker.get('sd270') is not True or policy['native_contracts'] != [4]
                    or policy['accepted_bin_versions'] != [9]
                    or policy.get('full_recipe_or_reset_only') is not True
                    or worker['diagnostics']['firmware_version'] != '2.70'):
                raise ValueError('AP worker and v9 consumer contract differ')
            ap_candidate, ap_report = patch(ap_raw, elf.with_suffix('.bin').read_bytes(),
                worker, worker_elf=elf.read_bytes())
            if sha(ap_candidate) != ap_report['appFw_sha256']:
                raise ValueError('Patched AP identity does not match its verified bytes')
        save(output/'ap-worker.json', worker)
        save(output/'ap-image.json', ap_report)
        summary.update(component_code_sha256={r['name']:r['sha256'] for r in bundle.report['code']},
            cp_image_sha256=image.report['cp_sha256'], ap_image_sha256=ap_report['appFw_sha256'],
            ap_worker_code_sha256=worker['code_sha256'], reference=reference,
            linked_image_verified=True, full_source_scope_executed=True)
        require_source_unchanged(before, (source_commit, source_dirty), allow_dirty=args.allow_dirty)
        summary.update(source_stable=True, passed=True)
    except Exception as error:
        summary['error'] = type(error).__name__+': '+str(error)
        raise
    finally:
        if before is not None:
            try:
                summary['source_stable'] = manifest() == before
            except Exception as error:
                summary['source_stable'] = False
                summary['source_manifest_error'] = type(error).__name__+': '+str(error)
        summary['finished_utc'] = datetime.now(timezone.utc).isoformat()
        summary['evidence_sha256'] = {p.relative_to(output).as_posix():sha(p.read_bytes())
            for p in output.rglob('*') if p.is_file() and p.name != 'verification.json'
            and 'inputs' not in p.relative_to(output).parts}
        save(output/'verification.json', summary)
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--source-dat', type=Path)
    p.add_argument('--cp', type=Path)
    p.add_argument('--ap', type=Path)
    p.add_argument('--n8', type=Path)
    p.add_argument('--n15', type=Path)
    p.add_argument('--windows-comparison', action='store_true')
    p.add_argument('--allow-dirty', action='store_true', help='Local development only; not publication evidence')
    result = verify(p.parse_args())
    print(json.dumps({k:result[k] for k in ('passed','source_commit','counts','platform','firmware_target')},indent=2))


if __name__ == '__main__':
    main()

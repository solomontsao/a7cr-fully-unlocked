"""Controlled Windows Unicorn/faulthandler diagnosis, separate from verification.

The 43 tested files must match the recorded 535e6e commit byte for byte. This
runner never changes the default verifier, the Unicorn version, or the original
CI evidence. Probe-only mode is a portable development smoke, not Windows or
firmware acceptance. Full diagnosis requires real Windows x64 / Python 3.12.10.
"""
from __future__ import annotations

import argparse
import faulthandler
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SOURCE_COMMIT = '535e6e309440bea3d90076238e61ee8eb582fbe9'
RECEIPT = 'research/native-bin/firmware/absolute/verifier-final/verification.json'
DIAGNOSTIC_FILES = ('scripts/diagnose_native_windows.py',
                    '.github/workflows/native-windows-diagnostics.yml')
EXPECTED_MODULES = tuple('tests.test_native_cp_'+name for name in (
    'runtime', 'memory', 'protection', 'policy', 'gamma', 'absolute',
    'lifecycle', 'commit', 'residual', 'bundle',
))
EXPECTED_CODE = {'runtime', 'policy', 'absolute', 'gamma', 'lifecycle', 'commit', 'residual'}
PROGRAM = bytes.fromhex('0720092142181a6005325a607047')
INVALID_PROGRAM = bytes.fromhex('08687047')
AV_TEXT = b'windows fatal exception: access violation'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True)+'\n', encoding='utf-8')


def git_bytes(*arguments):
    return subprocess.check_output(['git', *arguments], cwd=ROOT)


def clean_environment(cp=None):
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith('PYTEST_') and key.upper() not in {
               'PYTHONOPTIMIZE', 'PYTHONFAULTHANDLER', 'PYTHONPATH',
               'PYTHONHOME', 'PYTHONSTARTUP', 'PYTHONWARNINGS',
           }}
    env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8', PYTHONNOUSERSITE='1',
               PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', A7CR_THUMB_ASSEMBLER='zig')
    if cp is not None:
        env['A7CR_NATIVE_CP_SOURCE'] = str(cp)
    else:
        env.pop('A7CR_NATIVE_CP_SOURCE', None)
    return env


def run_logged(command, output, prefix, env, timeout):
    timed_out = False
    try:
        process = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                 timeout=timeout)
        stdout, stderr, returncode = process.stdout, process.stderr, process.returncode
    except subprocess.TimeoutExpired as error:
        stdout, stderr, returncode = error.stdout or b'', error.stderr or b'', None
        timed_out = True
    # Preserve the original byte streams, including any handled AV diagnostics.
    (output/(prefix+'.stdout.txt')).write_bytes(stdout)
    (output/(prefix+'.stderr.txt')).write_bytes(stderr)
    result = dict(command=command, returncode=returncode, timed_out=timed_out,
        stdout_bytes=len(stdout), stderr_bytes=len(stderr), stdout_sha256=sha(stdout),
        stderr_sha256=sha(stderr), stderr_access_violation_count=stderr.lower().count(AV_TEXT))
    write_json(output/(prefix+'.process.json'), result)
    return result, stdout


def child_probe(mode):
    """Exactly one real ARM Thumb Uc instance, shared by positive and negative."""
    if mode == 'on':
        faulthandler.enable()
    else:
        faulthandler.disable()
    if faulthandler.is_enabled() != (mode == 'on'):
        raise ValueError('faulthandler did not enter the requested state')
    from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_ERR_READ_UNMAPPED
    from unicorn import arm_const as registers

    names = tuple('R'+str(index) for index in range(13))+('SP', 'LR', 'PC', 'CPSR')
    ids = {name: getattr(registers, 'UC_ARM_REG_'+name) for name in names}
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x1000, 0x1000)
    cpu.mem_map(0x2000, 0x1000)
    cpu.mem_write(0x1000, PROGRAM)
    cpu.mem_write(0x1080, INVALID_PROGRAM)
    cpu.mem_write(0x2000, b'\xA5'*64)
    cpu.reg_write(ids['CPSR'], 0xD3)
    for index in range(13):
        cpu.reg_write(ids['R'+str(index)], 0x12340000+index)
    cpu.reg_write(ids['R3'], 0x2000)
    cpu.reg_write(ids['SP'], 0x2F00)
    cpu.reg_write(ids['LR'], 0x1101)
    cpu.emu_start(0x1001, 0x1100, count=32)
    observed = {name: cpu.reg_read(identifier) for name, identifier in ids.items()}
    memory = bytes(cpu.mem_read(0x2000, 64))
    expected_memory = struct.pack('<II', 16, 21)+b'\xA5'*56
    expected = dict(R0=7, R1=9, R2=21, R3=0x2000, SP=0x2F00, LR=0x1101, PC=0x1100)
    expected.update({'R'+str(index): 0x12340000+index for index in range(4, 13)})
    if any(observed[key] != value for key, value in expected.items()) or memory != expected_memory:
        raise ValueError('Fixed Thumb program did not produce its exact expected result')
    cpu.reg_write(ids['R1'], 0x400000)
    try:
        cpu.emu_start(0x1081, 0x1100, count=8)
    except UcError as error:
        if error.errno != UC_ERR_READ_UNMAPPED:
            raise ValueError('Invalid emulated access raised the wrong UcError') from error
        invalid = dict(exception='UcError', errno=error.errno, message=str(error))
    else:
        raise ValueError('Invalid emulated memory access was incorrectly accepted')
    register_bytes = b''.join(struct.pack('<I', observed[name]) for name in names)
    return dict(schema='a7cr-unicorn-faulthandler-child/1', mode=mode,
        faulthandler_enabled=faulthandler.is_enabled(), instances=1,
        unicorn=importlib.metadata.version('unicorn'), program_hex=PROGRAM.hex(),
        program_sha256=sha(PROGRAM), registers=observed, registers_sha256=sha(register_bytes),
        memory_hex=memory.hex(), memory_sha256=sha(memory),
        invalid_program_hex=INVALID_PROGRAM.hex(), invalid_emulated_access=invalid)


def probe_pair(output):
    children = {}
    for mode in ('on', 'off'):
        process, stdout = run_logged([sys.executable, str(Path(__file__).resolve()),
            '--child-probe', mode], output, 'probe-'+mode, clean_environment(), 120)
        children[mode] = dict(process=process)
        if process['returncode'] != 0 or process['timed_out']:
            raise ValueError(f'Fresh {mode} probe child did not finish; raw streams were saved')
        payload = json.loads(stdout)
        if payload['mode'] != mode or payload['faulthandler_enabled'] != (mode == 'on'):
            raise ValueError('Fresh child did not use its requested faulthandler state')
        if payload['instances'] != 1 or payload['unicorn'] != '2.1.4':
            raise ValueError('Probe requires one instance of unchanged Unicorn 2.1.4')
        children[mode]['result'] = payload
        write_json(output/('probe-'+mode+'.json'), payload)
    a, b = (children[mode]['result'] for mode in ('on', 'off'))
    comparison_keys = ('program_hex', 'program_sha256', 'registers', 'registers_sha256',
                       'memory_hex', 'memory_sha256', 'invalid_program_hex', 'invalid_emulated_access')
    equal = all(a[key] == b[key] for key in comparison_keys)
    result = dict(children=children, identical_emulated_results=equal,
        controlled_av_reproduced=(children['on']['process']['stderr_access_violation_count'] > 0
                                  and children['off']['process']['stderr_access_violation_count'] == 0),
        original_461_events_individually_attributed=False)
    write_json(output/'probe-comparison.json', result)
    if not equal:
        raise ValueError('faulthandler on/off changed an emulated result or invalid-access error')
    return result


def pinned_sources(output):
    raw = git_bytes('show', SOURCE_COMMIT+':'+RECEIPT)
    receipt = json.loads(raw)
    if (not receipt['passed'] or len(receipt['source_sha256']) != 43
            or receipt['counts'] != dict(tests=207, failures=0, errors=0, skipped=0)
            or set(receipt['component_code_sha256']) != EXPECTED_CODE):
        raise ValueError('Baseline receipt does not describe the fixed 43-file / 207-case scope')
    for name, digest in receipt['source_sha256'].items():
        baseline = git_bytes('show', SOURCE_COMMIT+':'+name)
        if sha(baseline) != digest or (ROOT/name).read_bytes() != baseline:
            raise ValueError('Tested source differs from exact baseline commit: '+name)
    # The existing verifier also detects added files in the production source tree.
    from scripts.verify_native_firmware import source_manifest, TEST_FILES, VERSIONS
    manifest = source_manifest()
    expected_files = tuple(name.replace('.', '/')+'.py' for name in EXPECTED_MODULES)
    if (manifest != receipt['source_sha256'] or tuple(TEST_FILES) != expected_files
            or receipt['test_files'] != list(expected_files) or receipt['dependencies'] != VERSIONS):
        raise ValueError('Current test/source/dependency scope differs from the baseline receipt')
    (output/'baseline-verification.json').write_bytes(raw)
    write_json(output/'source-before.json', manifest)
    return receipt, manifest, source_manifest


def parse_tests(xml):
    report = ET.parse(xml)
    suites = list(report.getroot().iter('testsuite'))
    counts = {name: sum(int(s.get(name, '0')) for s in suites)
              for name in ('tests', 'failures', 'errors', 'skipped')}
    cases = list(report.getroot().iter('testcase'))
    modules = {case.get('classname') for case in cases}
    identities = {(case.get('classname'), case.get('name')) for case in cases}
    forbidden = any(case.find(name) is not None for case in cases for name in ('failure', 'error', 'skipped'))
    for suite in suites:
        suite.set('hostname', 'offline-verification-host')
    report.write(xml, encoding='utf-8', xml_declaration=True)
    if (counts != dict(tests=207, failures=0, errors=0, skipped=0)
            or modules != set(EXPECTED_MODULES) or len(cases) != 207
            or len(identities) != 207 or forbidden):
        raise ValueError(f'Diagnostic suite did not execute all 207 cases and ten modules: {counts}')
    return counts, sorted(modules)


def diagnose(output):
    if not __debug__:
        raise ValueError('Python optimization is forbidden; all instruction assertions are required')
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    summary = dict(schema='a7cr-native-windows-diagnostic/1', passed=False,
        source_commit=SOURCE_COMMIT, diagnostic_head=None,
        diagnostic_sources_stable=False,
        platform=platform.system(), machine=platform.machine(), python=platform.python_version(),
        diagnostic_only=True, default_verifier_changed=False, original_artifact_replaced=False,
        camera_io=False, physical_sd_io=False, dat_built=False,
        capability_descriptor_issued=False, joint_runtime_accepted=False, hardware_acceptance='pending')
    manifest = manifest_fn = None
    try:
        if (platform.system() != 'Windows' or platform.machine().lower() not in ('amd64', 'x86_64')
                or struct.calcsize('P') != 8 or platform.python_version() != '3.12.10'):
            raise ValueError('Full diagnosis requires real Windows x64 and Python 3.12.10')
        summary['diagnostic_head'] = git_bytes('rev-parse', 'HEAD').decode().strip()
        diagnostic_sources = {}
        for name in DIAGNOSTIC_FILES:
            raw = (ROOT/name).read_bytes()
            if git_bytes('show', 'HEAD:'+name) != raw:
                raise ValueError('Diagnostic script/workflow differs from diagnostic HEAD: '+name)
            diagnostic_sources[name] = sha(raw)
        summary['diagnostic_source_sha256'] = diagnostic_sources
        receipt, manifest, manifest_fn = pinned_sources(output)
        summary['source_sha256'] = manifest
        summary['baseline_receipt_sha256'] = sha((output/'baseline-verification.json').read_bytes())
        for name, expected in receipt['dependencies'].items():
            if importlib.metadata.version(name) != expected:
                raise ValueError(f'{name} must remain {expected}')
        summary['dependencies'] = receipt['dependencies']
        summary['probe_comparison'] = probe_pair(output)
        # Keep the controlled result separate from the 207-case regression.
        # The full suite is still run if this small probe does not reproduce AVs.
        with tempfile.TemporaryDirectory(prefix='native-windows-inputs-', dir=output.parent) as temporary:
            from prepare_video_native_253 import prepare
            inputs = Path(temporary)/'inputs'
            prepare(inputs)
            (output/'inputs.json').write_bytes((inputs/'inputs.json').read_bytes())
            cp = inputs/'target-cp.bin'
            if sha(cp.read_bytes()) != receipt['cp_sha256']:
                raise ValueError('Reconstructed CP differs from the validated 2.53 input')
            summary['cp_sha256'] = receipt['cp_sha256']
            xml = output/'tests.xml'
            test_files = [name.replace('.', '/')+'.py' for name in EXPECTED_MODULES]
            process, unused = run_logged([sys.executable, '-m', 'pytest', '-p', 'no:faulthandler',
                '-q', '--tb=short', '--junitxml='+str(xml), *test_files], output,
                'tests', clean_environment(cp), 1800)
            summary['pytest_process'] = process
            if not xml.is_file():
                raise ValueError('Diagnostic pytest did not produce XML; inspect saved raw streams')
            counts, modules = parse_tests(xml)
            summary.update(counts=counts, required_test_modules_observed=modules, test_files=test_files)
            if process['returncode'] != 0 or process['timed_out']:
                raise ValueError('Diagnostic pytest child did not exit successfully')
            # The build step uses the same frozen implementation and only saves JSON.
            os.environ['A7CR_THUMB_ASSEMBLER'] = 'zig'
            from tools.native_recipe.cp_bundle import build_bundle
            layout = build_bundle(cp.read_bytes()).report
            write_json(output/'layout.json', layout)
            codes = {row['name']: row['sha256'] for row in layout['code']}
            summary['component_code_sha256'] = codes
            if codes != receipt['component_code_sha256']:
                raise ValueError('A linked component differs from the seven validated code hashes')
        after = manifest_fn()
        write_json(output/'source-after.json', after)
        if after != manifest:
            raise ValueError('Tested source changed during diagnostic execution')
        summary['source_stable_during_diagnosis'] = True
        if not summary['probe_comparison']['controlled_av_reproduced']:
            raise ValueError('Controlled on/off probe did not reproduce the Windows AV-log difference')
        if process['stderr_access_violation_count']:
            raise ValueError('Diagnostic pytest still emitted Windows AV diagnostics')
        summary['passed'] = True
    except Exception as error:
        summary['failure'] = dict(type=type(error).__name__, message=str(error))
        raise
    finally:
        if 'diagnostic_source_sha256' in summary:
            try:
                final_head = git_bytes('rev-parse', 'HEAD').decode().strip()
                current_diagnostic = {name: sha((ROOT/name).read_bytes()) for name in DIAGNOSTIC_FILES}
                matches_head = all(git_bytes('show', 'HEAD:'+name) == (ROOT/name).read_bytes()
                                   for name in DIAGNOSTIC_FILES)
                summary['diagnostic_source_sha256_after'] = current_diagnostic
                summary['diagnostic_sources_stable'] = (
                    final_head == summary['diagnostic_head'] and matches_head
                    and current_diagnostic == summary['diagnostic_source_sha256'])
            except Exception as error:
                summary['diagnostic_source_error'] = dict(type=type(error).__name__, message=str(error))
            if not summary['diagnostic_sources_stable']:
                summary['passed'] = False
        if manifest_fn is not None:
            try:
                after = manifest_fn()
                write_json(output/'source-after.json', after)
                summary['source_stable_during_diagnosis'] = after == manifest
            except Exception as error:
                summary['source_stable_during_diagnosis'] = False
                summary['final_source_error'] = dict(type=type(error).__name__, message=str(error))
            if not summary['source_stable_during_diagnosis']:
                summary['passed'] = False
        summary['evidence_files'] = {p.name: dict(bytes=p.stat().st_size, sha256=sha(p.read_bytes()))
            for p in sorted(output.iterdir()) if p.is_file() and p.name != 'diagnostic.json'}
        write_json(output/'diagnostic.json', summary)
    if not summary['passed']:
        raise ValueError('Final diagnostic state did not pass; inspect diagnostic.json')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='New evidence directory; never includes CP/DAT files')
    parser.add_argument('--child-probe', choices=('on', 'off'), help=argparse.SUPPRESS)
    parser.add_argument('--probe-only', action='store_true', help='Portable smoke only; does not run or accept the firmware suite')
    args = parser.parse_args()
    if args.child_probe:
        if args.output or args.probe_only:
            parser.error('Internal child mode cannot be combined with a runner mode')
        print(json.dumps(child_probe(args.child_probe), sort_keys=True))
        return
    if args.output is None:
        parser.error('--output is required')
    if args.probe_only:
        args.output.mkdir(parents=True, exist_ok=False)
        result = dict(schema='a7cr-native-windows-probe-smoke/1', platform=platform.system(),
            python=platform.python_version(), probe=probe_pair(args.output),
            full_suite_executed=False, windows_acceptance=False, joint_runtime_accepted=False)
        write_json(args.output/'probe-smoke.json', result)
        print(json.dumps({key: result[key] for key in ('platform', 'full_suite_executed', 'windows_acceptance')}))
        return
    result = diagnose(args.output)
    print(json.dumps({name: result[name] for name in (
        'passed', 'source_commit', 'diagnostic_head', 'counts', 'diagnostic_only',
        'dat_built', 'joint_runtime_accepted')}, indent=2))


if __name__ == '__main__':
    main()

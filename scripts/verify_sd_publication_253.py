"""2.53 preflight: exact final DAT, original historical workers and real CP code.

Archived native-reference and independent-Clang receipts remain corroborating
history; this run re-executes production 76 and public-input independent 74 CP
checks on the CP extracted from the newly reconstructed, fully validated DAT.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from reconstruct_firmware_247 import ROOT
from reconstruct_firmware_249 import reconstruct as reconstruct_249
from reconstruct_firmware_250 import reconstruct as reconstruct_250
from reconstruct_firmware_251 import reconstruct as reconstruct_251
from reconstruct_firmware_252 import reconstruct as reconstruct_252
from reconstruct_firmware_253 import reconstruct as reconstruct_253
from extract_sd_firmware import extract
from audit_sd_firmware_253 import audit,LEGACY_ELF,LEGACY_ELF_SHA,LEGACY_CODE_SHA
from verify_sd_runtime_fixtures import verify,read_fixture
from verify_sd_diagnostics import verify as verify_diagnostics
from verify_sd_historical_253 import verify as verify_compatibility,HISTORICAL
from verify_sd_loader_253 import verify as verify_loader
from verify_sd_startup import verify as verify_retry
from tools.video_lut.verify_runtime import verify as verify_video
from publish_firmware_253 import (TARGET_AP_SHA,TARGET_WORKER_SHA,validate_ext2,
    validate_diagnostics,validate_previous_compatibility,validate_startup,validate_retry,
    validate_cp_staging,validate_packaging_readiness,validate_video_reports,validate_clang_archive)

REPO='solomontsao/a7cr-fully-unlocked'


def write(output,name,report):
    (output/name).write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')


def export_video_inputs(source_fixture,target_fixture,output):
    """Export actual read_fixture File payloads, never the wrapper objects."""
    source_files,_,_,_=read_fixture(source_fixture)
    target_files,_,_,_=read_fixture(target_fixture)
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    source_cp=output/'source-cp.bin';target_cp=output/'target-cp.bin'
    source_cp.write_bytes(source_files['/cp/cpapp-b.bin'].data)
    target_cp.write_bytes(target_files['/cp/cpapp-b.bin'].data)
    return source_cp,target_cp


def main(output,base=None,ext2_result=None):
    # Fail on missing, stale or untracked material before downloads or expensive tests.
    packaging=validate_packaging_readiness()
    output=Path(output).resolve()
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    source_dirty=bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip())
    if os.environ.get('GITHUB_ACTIONS')=='true':
        if os.environ.get('GITHUB_REPOSITORY')!=REPO or os.environ.get('GITHUB_SHA')!=commit or source_dirty:
            raise ValueError('CI source identity differs')
    if ext2_result is None:raise ValueError('Same-commit isolated Linux Ext2 evidence is required')
    ext2=json.loads(Path(ext2_result).read_text(encoding='utf-8'));validate_ext2(ext2,commit)
    output.mkdir(parents=True,exist_ok=False);write(output,'ext2-transactions.json',ext2)
    if base is None:
        inputs=output/'inputs';inputs.mkdir()
        subprocess.run(['gh','release','download','firmware-v2.30','--repo',REPO,
                        '--pattern','BODYDATA.DAT','--dir',str(inputs)],check=True)
        base=inputs/'BODYDATA.DAT'
    report={'ok':False,'version':'2.53','source_commit':commit,'source_dirty':source_dirty,
            'reconstruction':{},'extraction':{},'ext2':ext2,'packaging_readiness':packaging,
            'camera_io':False,'hardware_acceptance':'pending'}
    for version,fn in [('2.49',reconstruct_249),('2.50',reconstruct_250),('2.51',reconstruct_251),
                       ('2.52',reconstruct_252),('2.53',reconstruct_253)]:
        folder=output/('firmware-'+version);folder.mkdir()
        report['reconstruction'][version]=fn(Path(base),folder/'BODYDATA.DAT')
        report['extraction'][version]=extract(folder/'BODYDATA.DAT',folder/'plaintext.fdat')
        if version!='2.53':(folder/'BODYDATA.DAT').unlink()
    report['content_audit']=audit(output/'firmware-2.52/plaintext.fdat',output/'firmware-2.53/plaintext.fdat',output/'audit',
        legacy_plain=output/'firmware-2.49/plaintext.fdat',previous_plain=output/'firmware-2.50/plaintext.fdat',
        previous_251_plain=output/'firmware-2.51/plaintext.fdat')
    source_cp,target_cp=export_video_inputs(output/'audit/legacy-252-fixtures',
                                            output/'audit/target-fixtures',output/'video-inputs')
    # Both actual CPs are extracted from fully validated DATs; no freshly patched
    # candidate substitutes for the final artifact in Linux publication preflight.
    test_files=sorted({p.relative_to(ROOT).as_posix() for p in (ROOT/'tests').glob('test_sd_*.py')}
                      |{p.relative_to(ROOT).as_posix() for p in (ROOT/'tests').glob('test_video_*.py')}
                      |{'tests/test_firmware.py'})
    env={**os.environ,'A7CR_RUNTIME_BUILD':str(output/'pytest-runtime-build'),
         'A7CR_VIDEO_CP_SOURCE':str(source_cp),'A7CR_VIDEO_CP_TARGET':str(target_cp),'A7CR_THUMB_ASSEMBLER':'zig'}
    tested=subprocess.run([sys.executable,'-m','pytest',*test_files,'-q','--junitxml',str(output/'pytest.xml')],
                          cwd=ROOT,env=env,capture_output=True,text=True)
    (output/'pytest.stdout.txt').write_text(tested.stdout,encoding='utf-8')
    (output/'pytest.stderr.txt').write_text(tested.stderr,encoding='utf-8')
    print(tested.stdout);tested.check_returncode()
    suites=list(ET.parse(output/'pytest.xml').getroot().iter('testsuite'))
    if not suites or any(any(int(s.get(k,0)) for k in ('failures','errors','skipped')) for s in suites):
        raise ValueError('Preflight regression failed or skipped required checks')
    report['regression']={'test_files':test_files,'test_count_source':'JUnit testsuite aggregate attributes, including subtests',
        'pytest_summary':next((line.strip() for line in reversed(tested.stdout.splitlines()) if ' passed' in line),''),
        'tests':{k:sum(int(s.get(k,0)) for s in suites) for k in ('tests','failures','errors','skipped')}}
    os.environ['A7CR_THUMB_ASSEMBLER']='zig'
    video=verify_video(source_cp.read_bytes(),target_cp.read_bytes(),assemble=True)
    write(output,'cp-video-validation.json',video)
    subprocess.run([sys.executable,str(ROOT/'research/sd-lut/2.53/validation/verify_a7cr_candidate_contract.py'),
                    '--source',str(source_cp),'--candidate',str(target_cp),'--output',str(output/'entry-candidate-contract.json')],
                   cwd=ROOT,check=True)
    independent=json.loads((output/'entry-candidate-contract.json').read_text(encoding='utf-8'))
    baseline=json.loads((ROOT/'research/sd-lut/2.53/validation/native-consumer-contract.json').read_text(encoding='utf-8'))
    clang=json.loads((ROOT/'research/sd-lut/2.53/validation/entry-clang-assembly.json').read_text(encoding='utf-8'))
    validate_video_reports(video,independent,baseline);validate_clang_archive(clang)
    write(output,'native-consumer-contract.json',baseline);write(output,'entry-clang-assembly.json',clang)
    report.update(video_validation=video,independent_video_validation=independent,native_video_baseline=baseline,
                  independent_clang_archive=clang,native_baseline_reexecuted=False,independent_clang_archive_reexecuted=False)
    source_cp.unlink();target_cp.unlink()
    verify(output/'audit/runtime-fixtures',output/'runtime',target_fixtures=output/'audit/target-fixtures',legacy_worker=LEGACY_ELF)
    runtime=json.loads((output/'runtime/runtime-validation.json').read_text(encoding='utf-8'))
    if not runtime['ok'] or runtime['camera_io'] is not False or runtime['hardware_acceptance']!='pending':
        raise ValueError('Runtime validation did not pass')
    expected=report['content_audit']['compiled_worker']['code_sha256']
    if expected!=TARGET_WORKER_SHA or runtime['build']['code_sha256']!=expected:
        raise ValueError('Runtime-tested code differs from DAT worker')
    binding=runtime['legacy_249_binding']
    if (len(runtime['cases'])!=33 or binding['elf_sha256']!=LEGACY_ELF_SHA
        or binding['published_249_code_sha256']!=LEGACY_CODE_SHA or binding['journal_compatibility_cases']!=5
        or runtime['source_ap_sha256']!=TARGET_AP_SHA or runtime['crc_acceleration'] is not False):
        raise ValueError('Real-resource runtime or archived 2.49 compatibility evidence is incomplete')
    worker=output/'runtime/build/sync-worker.elf'
    diagnostics=verify_diagnostics(output/'audit/runtime-fixtures',output/'diagnostics',
        target_fixtures=output/'audit/target-fixtures',worker=worker)
    validate_diagnostics(diagnostics,expected,TARGET_AP_SHA);write(output,'diagnostics-validation.json',diagnostics)
    report['diagnostics_validation']=diagnostics
    for version in HISTORICAL:
        number=version.replace('.','')
        compatibility=verify_compatibility(output/f'audit/legacy-{number}-fixtures',worker,output/f'compatibility-{number}',version)
        validate_previous_compatibility(compatibility,expected,version)
        write(output,f'compatibility-{number}-253.json',compatibility)
        report[f'previous_{number}_compatibility']=compatibility
    startup,cp=verify_loader(output/'audit/runtime-fixtures',output/'loader',output/'audit/legacy-251-fixtures',worker)
    validate_startup(startup,expected,TARGET_AP_SHA);validate_cp_staging(cp,expected,TARGET_AP_SHA)
    write(output,'startup-validation.json',startup);write(output,'cp-staging-validation.json',cp)
    retry=verify_retry(output/'audit/runtime-fixtures',output/'retry',target_fixtures=output/'audit/target-fixtures',worker=worker)
    validate_retry(retry,expected,TARGET_AP_SHA);write(output,'retry-validation.json',retry)
    report.update(startup_validation=startup,cp_staging_validation=cp,retry_validation=retry,
                  legacy_249_binding=binding,runtime_target_binding=runtime['target_binding'],
                  runtime_code_sha256=expected,runtime_case_count=len(runtime['cases']),
                  runtime_source_appFw_sha256=runtime['source_ap_sha256'],runtime_crc_acceleration=runtime['crc_acceleration'])
    report['source_dirty']=source_dirty or bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip())
    report['ok']=True;write(output,'preflight.json',report)
    print(json.dumps(report,indent=2));return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--base-230',type=Path,help='Verified local 2.30 DAT; omitted in CI to download immutable release input')
    p.add_argument('--ext2-result',type=Path,required=True,help='Same-commit isolated Linux Ext2 test JSON')
    a=p.parse_args();main(a.output,a.base_230,a.ext2_result)

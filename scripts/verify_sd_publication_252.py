"""2.52 release preflight; archived 2.49 is reconstructed, never recompiled."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
from reconstruct_firmware_247 import ROOT
from reconstruct_firmware_249 import reconstruct as reconstruct_249
from reconstruct_firmware_250 import reconstruct as reconstruct_250
from reconstruct_firmware_251 import reconstruct as reconstruct_251
from reconstruct_firmware_252 import reconstruct as reconstruct_252
from extract_sd_firmware import extract
from audit_sd_firmware_252 import audit,LEGACY_ELF,LEGACY_ELF_SHA,LEGACY_CODE_SHA,BASE_AP
from verify_sd_runtime_fixtures import verify
from verify_sd_diagnostics import verify as verify_diagnostics
from verify_sd_250_252_compatibility import verify as verify_250_compatibility
from verify_sd_251_252_compatibility import verify as verify_251_compatibility
from verify_sd_startup_252 import verify as verify_startup
from verify_sd_startup import verify as verify_retry
from verify_sd_cp_staging import verify as verify_cp_staging
from publish_firmware_252 import validate_ext2,validate_diagnostics,validate_previous_compatibility,validate_startup,validate_retry,validate_cp_staging,validate_packaging_readiness

REPO='solomontsao/a7cr-fully-unlocked'

def main(output,base=None,ext2_result=None):
    packaging=validate_packaging_readiness()
    output=Path(output).resolve()
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    source_dirty=bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip())
    if os.environ.get('GITHUB_ACTIONS')=='true':
        if os.environ.get('GITHUB_REPOSITORY')!=REPO or os.environ.get('GITHUB_SHA')!=commit or source_dirty:
            raise ValueError('CI source identity differs')
    if ext2_result is None:raise ValueError('Same-commit isolated Linux Ext2 evidence is required')
    ext2=json.loads(Path(ext2_result).read_text(encoding='utf-8'))
    validate_ext2(ext2,commit)
    output.mkdir(parents=True,exist_ok=False)
    (output/'ext2-transactions.json').write_text(json.dumps(ext2,indent=2)+'\n',encoding='utf-8')
    if base is None:
        inputs=output/'inputs';inputs.mkdir()
        subprocess.run(['gh','release','download','firmware-v2.30','--repo',REPO,'--pattern','BODYDATA.DAT','--dir',str(inputs)],check=True)
        base=inputs/'BODYDATA.DAT'
    report={'ok':False,'version':'2.52','source_commit':commit,'source_dirty':source_dirty,'reconstruction':{},'extraction':{},'ext2':ext2,'packaging_readiness':packaging,'camera_io':False,'hardware_acceptance':'pending'}
    test_files=sorted({p.relative_to(ROOT).as_posix() for p in (ROOT/'tests').glob('test_sd_*.py')}|{'tests/test_firmware.py'})
    env={**os.environ,'A7CR_RUNTIME_BUILD':str(output/'pytest-runtime-build')}
    tested=subprocess.run([sys.executable,'-m','pytest',*test_files,'-q','--junitxml',str(output/'pytest.xml')],cwd=ROOT,env=env,capture_output=True,text=True)
    (output/'pytest.stdout.txt').write_text(tested.stdout,encoding='utf-8');(output/'pytest.stderr.txt').write_text(tested.stderr,encoding='utf-8')
    print(tested.stdout);tested.check_returncode()
    suites=list(ET.parse(output/'pytest.xml').getroot().iter('testsuite'))
    if not suites or any(any(int(s.get(k,0)) for k in ('failures','errors','skipped')) for s in suites):raise ValueError('Preflight regression failed or skipped required checks')
    report['regression']={'test_files':test_files,'test_count_source':'JUnit testsuite aggregate attributes, including subtests',
                          'pytest_summary':next((line.strip() for line in reversed(tested.stdout.splitlines()) if ' passed' in line),''),'tests':{k:sum(int(s.get(k,0)) for s in suites) for k in ('tests','failures','errors','skipped')}}
    for version,fn in [('2.49',reconstruct_249),('2.50',reconstruct_250),('2.51',reconstruct_251),('2.52',reconstruct_252)]:
        folder=output/('firmware-'+version);folder.mkdir()
        report['reconstruction'][version]=fn(Path(base),folder/'BODYDATA.DAT')
        report['extraction'][version]=extract(folder/'BODYDATA.DAT',folder/'plaintext.fdat')
        # Preserve receipts, but release CI does not need duplicate 1.1 GB historical DATs.
        if version!='2.52':(folder/'BODYDATA.DAT').unlink()
    report['content_audit']=audit(output/'firmware-2.51/plaintext.fdat',output/'firmware-2.52/plaintext.fdat',output/'audit',
                                  legacy_plain=output/'firmware-2.49/plaintext.fdat',
                                  previous_plain=output/'firmware-2.50/plaintext.fdat')
    verify(output/'audit/runtime-fixtures',output/'runtime',target_fixtures=output/'audit/target-fixtures',legacy_worker=LEGACY_ELF)
    runtime=json.loads((output/'runtime/runtime-validation.json').read_text(encoding='utf-8'))
    if not runtime['ok'] or runtime['camera_io'] is not False or runtime['hardware_acceptance']!='pending':raise ValueError('Runtime validation did not pass')
    expected=report['content_audit']['compiled_worker']['code_sha256']
    if runtime['build']['code_sha256']!=expected:raise ValueError('Runtime-tested code differs from DAT worker')
    binding=runtime['legacy_249_binding']
    if (len(runtime['cases'])!=33 or binding['elf_sha256']!=LEGACY_ELF_SHA
            or binding['published_249_code_sha256']!=LEGACY_CODE_SHA or binding['journal_compatibility_cases']!=5
            or runtime['source_ap_sha256']!=BASE_AP or runtime['crc_acceleration'] is not False):
        raise ValueError('Real-resource runtime or archived 2.49 compatibility evidence is incomplete')
    report['runtime_case_count']=len(runtime['cases'])
    report['runtime_source_appFw_sha256']=runtime['source_ap_sha256']
    report['runtime_crc_acceleration']=runtime['crc_acceleration']
    diagnostics=verify_diagnostics(output/'audit/runtime-fixtures',output/'diagnostics',
                                   target_fixtures=output/'audit/target-fixtures',
                                   worker=output/'runtime/build/sync-worker.elf')
    validate_diagnostics(diagnostics,expected)
    (output/'diagnostics-validation.json').write_text(json.dumps(diagnostics,indent=2)+'\n',encoding='utf-8')
    report['diagnostics_validation']=diagnostics
    for number,fn,source in [('250',verify_250_compatibility,'legacy-250-fixtures'),
                             ('251',verify_251_compatibility,'runtime-fixtures')]:
        compatibility=fn(output/('audit/'+source),output/'runtime/build/sync-worker.elf',
                         output/('compatibility-'+number))
        validate_previous_compatibility(compatibility,expected,'2.'+number[1:])
        (output/('compatibility-'+number+'-252.json')).write_text(json.dumps(compatibility,indent=2)+'\n',encoding='utf-8')
        report['previous_'+number+'_compatibility']=compatibility
    startup=verify_startup(output/'audit/runtime-fixtures',output/'startup',
                           target_fixtures=output/'audit/target-fixtures',
                           worker=output/'runtime/build/sync-worker.elf')
    validate_startup(startup,expected,report['content_audit']['target_appFw_sha256'])
    (output/'startup-validation.json').write_text(json.dumps(startup,indent=2)+'\n',encoding='utf-8')
    report['startup_validation']=startup
    retry=verify_retry(output/'audit/runtime-fixtures',output/'retry',
                       target_fixtures=output/'audit/target-fixtures',
                       worker=output/'runtime/build/sync-worker.elf')
    validate_retry(retry,expected,report['content_audit']['target_appFw_sha256'])
    (output/'retry-validation.json').write_text(json.dumps(retry,indent=2)+'\n',encoding='utf-8')
    report['retry_validation']=retry
    cp=verify_cp_staging(output/'audit/runtime-fixtures',output/'cp-staging',
                         target_fixtures=output/'audit/target-fixtures',
                         worker=output/'runtime/build/sync-worker.elf')
    validate_cp_staging(cp,expected,report['content_audit']['target_appFw_sha256'])
    (output/'cp-staging-validation.json').write_text(json.dumps(cp,indent=2)+'\n',encoding='utf-8')
    report['cp_staging_validation']=cp
    report['legacy_249_binding']=binding
    report['runtime_target_binding']=runtime['target_binding']
    report['runtime_code_sha256']=expected;report['ok']=True
    (output/'preflight.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--base-230',type=Path,help='Verified local 2.30 DAT; omitted in CI to download immutable release input')
    p.add_argument('--ext2-result',type=Path,required=True,help='Same-commit isolated Linux Ext2 test JSON')
    a=p.parse_args();main(a.output,a.base_230,a.ext2_result)

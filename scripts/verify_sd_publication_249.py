"""2.49 release preflight; archived 2.48 is reconstructed, never recompiled."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
from reconstruct_firmware_247 import ROOT
from reconstruct_firmware_248 import reconstruct as reconstruct_248
from reconstruct_firmware_249 import reconstruct as reconstruct_249
from extract_sd_firmware import extract
from audit_sd_firmware_249 import audit
from verify_sd_runtime_fixtures import verify

REPO='solomontsao/a7cr-fully-unlocked'

def main(output,base=None):
    output=Path(output).resolve()
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    source_dirty=bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip())
    if os.environ.get('GITHUB_ACTIONS')=='true':
        if os.environ.get('GITHUB_REPOSITORY')!=REPO or os.environ.get('GITHUB_SHA')!=commit or source_dirty:
            raise ValueError('CI source identity differs')
    output.mkdir(parents=True,exist_ok=False)
    if base is None:
        inputs=output/'inputs';inputs.mkdir()
        subprocess.run(['gh','release','download','firmware-v2.30','--repo',REPO,'--pattern','BODYDATA.DAT','--dir',str(inputs)],check=True)
        base=inputs/'BODYDATA.DAT'
    report={'ok':False,'version':'2.49','source_commit':commit,'source_dirty':source_dirty,'reconstruction':{},'extraction':{},'camera_io':False,'hardware_acceptance':'pending'}
    test_files=sorted({p.relative_to(ROOT).as_posix() for p in (ROOT/'tests').glob('test_sd_*.py')}|{'tests/test_firmware.py'})
    env={**os.environ,'A7CR_RUNTIME_BUILD':str(output/'pytest-runtime-build')}
    tested=subprocess.run([sys.executable,'-m','pytest',*test_files,'-q','--junitxml',str(output/'pytest.xml')],cwd=ROOT,env=env,capture_output=True,text=True)
    (output/'pytest.stdout.txt').write_text(tested.stdout,encoding='utf-8');(output/'pytest.stderr.txt').write_text(tested.stderr,encoding='utf-8')
    print(tested.stdout);tested.check_returncode()
    suites=list(ET.parse(output/'pytest.xml').getroot().iter('testsuite'))
    if not suites or any(int(s.get('failures',0)) or int(s.get('errors',0)) for s in suites):raise ValueError('Preflight regression failed')
    report['regression']={'test_files':test_files,'test_count_source':'JUnit testcase records, including subtests',
                          'pytest_summary':next((line.strip() for line in reversed(tested.stdout.splitlines()) if ' passed' in line),''),'tests':{k:sum(int(s.get(k,0)) for s in suites) for k in ('tests','failures','errors','skipped')}}
    for version,fn in [('2.48',reconstruct_248),('2.49',reconstruct_249)]:
        folder=output/('firmware-'+version);folder.mkdir()
        report['reconstruction'][version]=fn(Path(base),folder/'BODYDATA.DAT')
        report['extraction'][version]=extract(folder/'BODYDATA.DAT',folder/'plaintext.fdat')
    report['content_audit']=audit(output/'firmware-2.48/plaintext.fdat',output/'firmware-2.49/plaintext.fdat',output/'audit')
    verify(output/'audit/runtime-fixtures',output/'runtime',target_fixtures=output/'audit/target-fixtures')
    runtime=json.loads((output/'runtime/runtime-validation.json').read_text(encoding='utf-8'))
    if not runtime['ok'] or runtime['camera_io'] is not False or runtime['hardware_acceptance']!='pending':raise ValueError('Runtime validation did not pass')
    expected=report['content_audit']['compiled_worker']['code_sha256']
    if runtime['build']['code_sha256']!=expected:raise ValueError('Runtime-tested code differs from DAT worker')
    report['runtime_code_sha256']=expected;report['ok']=True
    (output/'preflight.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--base-230',type=Path,help='Verified local 2.30 DAT; omitted in CI to download immutable release input')
    a=p.parse_args();main(a.output,a.base_230)

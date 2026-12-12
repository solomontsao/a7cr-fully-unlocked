"""Repeat the collector/residual peer review against a stable source manifest.

No source or firmware mutation is performed. Only new JSON/JUnit reports are
written; each report records the component boundary, not installation success.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
from scripts.verify_native_firmware import source_manifest,VERSIONS
from tools.native_recipe.cp_pack import CP_SHA256

TESTS=('tests/test_native_cp_commit.py','tests/test_native_cp_residual.py')


def manifest():
    values=source_manifest()
    script=Path(__file__).resolve()
    values[script.relative_to(ROOT).as_posix()]=hashlib.sha256(script.read_bytes()).hexdigest()
    return values


def review(cp,junit,output):
    if not __debug__:
        raise ValueError('Run without -O')
    if hashlib.sha256(cp.read_bytes()).hexdigest()!=CP_SHA256:
        raise ValueError('Exact pinned CP source required')
    if junit.exists() or output.exists():
        raise ValueError('Reports must be new files')
    for name,version in VERSIONS.items():
        if importlib.metadata.version(name)!=version:
            raise ValueError(f'{name} must be {version}')
    for path in (junit,output):path.parent.mkdir(parents=True,exist_ok=True)
    before=manifest()
    env=dict(os.environ,A7CR_NATIVE_CP_SOURCE=str(cp.resolve()),A7CR_THUMB_ASSEMBLER='zig',
             PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHONUTF8='1',PYTHONIOENCODING='utf-8')
    for name in ('PYTEST_ADDOPTS','PYTEST_PLUGINS','PYTHONOPTIMIZE'):env.pop(name,None)
    result=subprocess.run([sys.executable,'-m','pytest','-q','--tb=short',
        '--junitxml='+str(junit.resolve()),*TESTS],cwd=ROOT,env=env,
        capture_output=True,text=True,encoding='utf-8',timeout=900)
    if not junit.is_file():raise RuntimeError(result.stderr)
    xml=ET.parse(junit);suites=list(xml.getroot().iter('testsuite'))
    counts={key:sum(int(suite.get(key,'0')) for suite in suites)
            for key in ('tests','failures','errors','skipped')}
    modules={case.get('classname') for case in xml.getroot().iter('testcase')}
    for suite in suites:suite.set('hostname','offline-review-host')
    xml.write(junit,encoding='utf-8',xml_declaration=True)
    if result.returncode or counts['tests']!=82 or any(counts[key] for key in ('failures','errors','skipped')):
        raise RuntimeError(result.stdout+result.stderr)
    if modules!={test.removesuffix('.py').replace('/','.') for test in TESTS}:
        raise ValueError('Both required peer test modules must execute')
    os.environ['A7CR_THUMB_ASSEMBLER']='zig'
    from tools.native_recipe.cp_commit_probe import build_images
    images=build_images()
    code={name:dict(bytes=len(getattr(images,name).code),
                   sha256=hashlib.sha256(getattr(images,name).code).hexdigest())
          for name in ('lifecycle','commit','residual')}
    if manifest()!=before:raise ValueError('Source changed during peer review')
    report=dict(schema='a7cr-native-collector-peer-review/1',passed=True,
        reviewer='format_runtime',cp_sha256=CP_SHA256,counts=counts,
        required_modules=sorted(modules),source_stable_before_and_after=True,
        source_sha256=before,code=code,dependencies=VERSIONS,
        junit_hostname='offline-review-host',junit_sha256=hashlib.sha256(junit.read_bytes()).hexdigest(),
        api_initialization_and_epoch_aba_negative_controls_passed=True,
        full_worker_returns_proven=False,collector_reader_exclusion_proven=False,
        forced_native_recovery_proven=False,capability_descriptor_issued=False,
        camera_io=False,dat_built=False,joint_runtime_accepted=False)
    with output.open('x') as stream:json.dump(report,stream,indent=2);stream.write('\n')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp',type=Path,default=os.environ.get('A7CR_NATIVE_CP_SOURCE'))
    parser.add_argument('--junit',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.cp is None:parser.error('Provide --cp or A7CR_NATIVE_CP_SOURCE')
    result=review(args.cp,args.junit,args.output)
    print(json.dumps({key:result[key] for key in ('passed','counts','code','source_stable_before_and_after')}))


if __name__=='__main__':main()

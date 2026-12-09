"""Run native OS offline tests and record their actual platform provenance."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET
from inspect_sd_lut import inspect, ROOT

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--firmware-version', choices=['2.48','2.49','2.50','2.51','2.52'], default='2.48',
                    help='Compile only the checked-out version; historical workers require their original tags')
args = parser.parse_args()
args.output = args.output.resolve()
packaging = None
if args.firmware_version == '2.52':
    from publish_firmware_252 import validate_packaging_readiness
    packaging = validate_packaging_readiness()
source_dirty_before = bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip())
args.output.mkdir(parents=True, exist_ok=False)
expected = {'Darwin': 'arm64', 'Windows': 'amd64'}
assert platform.machine().lower() == expected.get(platform.system()), 'Native platform/architecture differs'
os.environ['A7CR_RUNTIME_BUILD'] = str((args.output/'runtime-build').resolve())
test_files = sorted({p.relative_to(ROOT).as_posix() for p in (ROOT/'tests').glob('test_sd_*.py')} | {'tests/test_firmware.py'})
result = subprocess.run([sys.executable, '-m', 'pytest', *test_files, '-q',
                         '--junitxml', str(args.output/'pytest.xml')], cwd=ROOT, capture_output=True, text=True)
(args.output/'pytest.stdout.txt').write_text(result.stdout, encoding='utf-8')
(args.output/'pytest.stderr.txt').write_text(result.stderr, encoding='utf-8')
print(result.stdout)
result.check_returncode()
suites = list(ET.parse(args.output/'pytest.xml').getroot().iter('testsuite'))
assert suites and all(int(s.get('failures', 0)) == int(s.get('errors', 0)) == int(s.get('skipped', 0)) == 0 for s in suites), 'Required native checks failed or were skipped'
counts = {field: sum(int(s.get(field, 0)) for s in suites) for field in ('tests','failures','errors','skipped')}
report = {'ok': True, 'os': platform.system(), 'release': platform.release(), 'architecture': platform.machine(),
          'python': platform.python_version(), 'source_commit': subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
          'source_dirty': source_dirty_before or bool(subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],cwd=ROOT,text=True).strip()),
          'runtime_build': json.loads((args.output/'runtime-build/build.json').read_text(encoding='utf-8')),
          'tests': counts, 'test_count_source': 'JUnit testsuite aggregate attributes, including subtests',
          'pytest_summary': next((line.strip() for line in reversed(result.stdout.splitlines()) if ' passed' in line),''),
          'test_files': test_files, 'firmware_version': args.firmware_version,
          'sd': inspect(ROOT/('research/sd-lut/'+(args.firmware_version if args.firmware_version in ('2.49','2.50','2.51','2.52') else '2.47')+'/sd/A7CR6.BIN'),require_release=True),
          'camera_io': False, 'hardware_acceptance': 'pending', 'packaging_readiness': packaging}
expected_code = json.loads((ROOT/('research/sd-lut/'+args.firmware_version+'/build-report.json')).read_text(encoding='utf-8'))['worker']['code_sha256']
assert report['runtime_build']['code_sha256'] == expected_code, 'Compiled worker differs from published DAT'

assert report['sd']['sha256'] == ('56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3' if args.firmware_version in ('2.49','2.50','2.51','2.52') else '731a2abbb051ef4cfda484183799b22a2347c4ae3ae6102a6abb5870b50245f7'), 'Companion BIN differs from fixed release'
(args.output/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

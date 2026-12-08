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
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=False)
expected = {'Darwin': 'arm64', 'Windows': 'amd64'}
assert platform.machine().lower() == expected.get(platform.system()), 'Native platform/architecture differs'
os.environ['A7CR_RUNTIME_BUILD'] = str((args.output/'runtime-build').resolve())
result = subprocess.run([sys.executable, '-m', 'pytest', 'tests/test_sd_lut.py', 'tests/test_firmware.py', 'tests/test_sd_runtime.py', '-q',
                         '--junitxml', str(args.output/'pytest.xml')], cwd=ROOT, capture_output=True, text=True)
(args.output/'pytest.stdout.txt').write_text(result.stdout, encoding='utf-8')
(args.output/'pytest.stderr.txt').write_text(result.stderr, encoding='utf-8')
print(result.stdout)
result.check_returncode()
suites = list(ET.parse(args.output/'pytest.xml').getroot().iter('testsuite'))
assert suites and all(int(s.get('failures', 0)) == int(s.get('errors', 0)) == 0 for s in suites)
counts = {field: sum(int(s.get(field, 0)) for s in suites) for field in ('tests','failures','errors','skipped')}
report = {'ok': True, 'os': platform.system(), 'release': platform.release(), 'architecture': platform.machine(),
          'python': platform.python_version(), 'source_commit': subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
          'runtime_build': json.loads((args.output/'runtime-build/build.json').read_text(encoding='utf-8')),
          'tests': counts, 'sd': inspect(ROOT/'research/sd-lut/2.47/sd/A7CR6.BIN',require_release=True),
          'camera_io': False, 'hardware_acceptance': 'pending'}
(args.output/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
expected_code = json.loads((ROOT/'research/sd-lut/2.48/build-report.json').read_text(encoding='utf-8'))['worker']['code_sha256']
assert report['runtime_build']['code_sha256'] == expected_code, 'Compiled worker differs from published DAT'

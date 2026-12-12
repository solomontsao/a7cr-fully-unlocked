"""Offline replay: actual extracted resources, synthetic native capability only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

parser = argparse.ArgumentParser()
parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
parser.add_argument('--build', type=Path, required=True)
parser.add_argument('--fixture-source', '--fixtures', dest='fixtures', type=Path,
                    default=os.environ.get('A7CR_NATIVE_FIXTURE_SOURCE'))
parser.add_argument('--cp', type=Path, default=os.environ.get('A7CR_NATIVE_CP_SOURCE'))
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
if args.fixtures is None or args.cp is None:
    parser.error('Provide --fixture-source and --cp, or A7CR_NATIVE_FIXTURE_SOURCE / A7CR_NATIVE_CP_SOURCE')
if args.output.exists():
    parser.error('Use a new output report path')
FIXTURE_MANIFEST_SHA256 = '2096bb1193efcdbeaf81758fc0ba21173f1a20f007acbf17fdc7bb087df9b4fe'
FIXTURE_AP_SHA256 = '6594310363c5f5c9131075b713e1a5bf5e25943cfe0a7bbaefad3666c94ed93a'
assert hashlib.sha256((args.fixtures / 'files.json').read_bytes()).hexdigest() == FIXTURE_MANIFEST_SHA256

sys.path[:0] = [str(args.repo), str(args.repo/'scripts'), str(args.repo/'tests')]
from verify_sd_runtime_fixtures import read_fixture
from tools.native_recipe import cp_pack
from tools.sd_lut import diagnostics
from tools.sd_lut.runtime.emulate import Machine, PowerCut, elf_languages
from test_sd_native_transaction import (CAPABILITY, DESCRIPTOR, CP, JOURNAL,
    native_bin, assert_installed, assert_clean, transaction_events, raw, BIN7)

files, manifest, _, ap_hash = read_fixture(args.fixtures)
assert ap_hash == FIXTURE_AP_SHA256
cp = args.cp.read_bytes()
assert hashlib.sha256(cp).hexdigest() == cp_pack.CP_SHA256
assert not any(cp[0xa000:0xa000+cp_pack.PACK_BYTES])
assert not any(cp[CAPABILITY:CAPABILITY+64])
files[CP].data = cp
worker = args.build/'sync-worker.elf'
languages = elf_languages(worker)
targets = tuple(files)
source = raw(files, targets)
candidate = native_bin(21, True)
runs = []

# Absence of installed consumers is a hard failure on the untouched real CP.
m = Machine(worker, languages, files, candidate, accelerate_crc=False)
result = m.run()
assert result['status'] == -88 and not transaction_events(m)
assert raw(m.files, targets) == source
runs.append(dict(case='unmodified_real_CP_rejects_v8_without_writes', result=result))

# Explicit test precondition only. Never write this fabricated descriptor to
# a CP file: it does not install executable consumers or prove activation.
modified = bytearray(cp)
modified[CAPABILITY:CAPABILITY+64] = DESCRIPTOR
files[CP].data = bytes(modified)
baseline = raw(files, targets)
m = Machine(worker, languages, files, candidate, accelerate_crc=False)
result = m.run()
assert result['status'] == 0
assert_installed(baseline, raw(m.files, targets), candidate)
assert_clean(m)
runs.append(dict(case='synthetic_capability_real_resources_v8_transaction', result=result,
                 diagnostic=diagnostics.parse(m.files['/tmp/a7cr.sd-diagnostic'].data)))
installed = m.files

for boot in (2, 3):
    m = Machine(worker, languages, installed, candidate, accelerate_crc=False)
    result = m.run()
    assert result['status'] == 0 and result['changed'] == 0
    assert not transaction_events(m)
    assert_clean(m)
    runs.append(dict(case=f'real_resources_cold_start_{boot}_idempotent', result=result))
    installed = m.files

# Full native erase and residual reset share the same durable CP target.
before = raw(installed, targets)
m = Machine(worker, languages, installed, BIN7, accelerate_crc=False)
result = m.run()
assert result['status'] == 0
assert_installed(before, raw(m.files, targets), BIN7)
assert_clean(m)
runs.append(dict(case='real_resources_v8_to_v7_clears_native', result=result))

def cut(machine, event):
    if event['op'] == 'pwrite':
        return 40000
    if event['op'] == 'after_pwrite':
        raise PowerCut()

interrupted = Machine(worker, languages, files, candidate, fault=cut, accelerate_crc=False)
assert interrupted.run()['power_cut'] and JOURNAL in interrupted.files
recovery = Machine(worker, languages, interrupted.files, None,
                   sd_present=False, accelerate_crc=False)
result = recovery.run()
assert result['status'] == -130
assert raw(recovery.files, targets) == baseline
assert_clean(recovery)
runs.append(dict(case='real_resources_partial_native_pwrite_recovery_without_card', result=result))

build = json.loads((args.build/'build.json').read_text())
report = dict(schema='a7cr-native-ap-real-resource-replay/1', ok=True,
              worker=build, fixture_directory="<fixture-source>",
              fixture_manifest_sha256=hashlib.sha256((args.fixtures/'files.json').read_bytes()).hexdigest(),
              fixture_ap_sha256=ap_hash, pinned_cp_sha256=cp_pack.CP_SHA256,
              resource_count=len(targets), cases=runs,
              native_capability='synthetic in-memory test precondition only',
              actual_native_consumers_installed=False, actual_runtime_activation_verified=False,
              physical_flash_durability_verified=False, camera_io=False)
args.output.write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps(dict(ok=True, cases=len(runs), worker_bytes=build['code_bytes'],
                     output=str(args.output), camera_io=False)))

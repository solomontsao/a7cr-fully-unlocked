"""Run the unchanged factory and CP-staging case sets on final 2.53 resources.

The old 2.52 verifier remains pinned to its historical AP/CP. Here the 70 UI
resources and patched complete CP all come from the independently audited final
2.53 fixture; original 2.51 instructions are separately bound for negative cases.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

from verify_sd_runtime_fixtures import ROOT, read_fixture
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import elf_code
from tools.sd_lut.runtime.oracle import Core
from verify_sd_startup_252 import exercise as factory_cases, SCHEMA as FACTORY_SCHEMA, SLIDES
from verify_sd_cp_staging import exercise as cp_cases, LEGACY, LEGACY_CODE, LEGACY_ELF as LEGACY_ELF_SHA, SOURCE_AP


def verify(fixtures, output, legacy_251_fixtures, worker=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    elf, library, compiled = build(output / 'build')
    _, address, code, _ = elf_code(elf)
    if worker is not None:assert elf_code(worker)[2] == code
    files, _, ap, ap_sha = read_fixture(fixtures)
    metadata = json.loads((ROOT / 'research/sd-lut/2.53/build-report.json').read_text())
    assert metadata['appFw_sha256'] == ap_sha and metadata['worker']['code_sha256'] == hashlib.sha256(code).hexdigest()
    assert ap[address:address + len(code)] == code
    _, _, legacy_ap, legacy_sha = read_fixture(legacy_251_fixtures)
    _, old_address, old_code, _ = elf_code(LEGACY)
    assert legacy_sha == SOURCE_AP and hashlib.sha256(LEGACY.read_bytes()).hexdigest() == LEGACY_ELF_SHA
    assert hashlib.sha256(old_code).hexdigest() == LEGACY_CODE and legacy_ap[old_address:old_address + len(old_code)] == old_code
    factory = factory_cases(elf, files, ap=ap, accelerate_crc=False)
    common = {'ok': True, 'code_sha256': compiled['code_sha256'], 'source_appFw_sha256': ap_sha,
              'camera_io': False, 'crc_acceleration': False, 'hardware_acceptance': 'pending'}
    startup = dict(common, schema=FACTORY_SCHEMA, target_appFw_sha256=ap_sha,
                   actual_hook_bytes_match_target=True, hook_count=2, slides=list(SLIDES),
                   case_count=len(factory), cases=factory)
    cases = cp_cases(elf, files, Core(library), legacy_worker=LEGACY, accelerate_crc=False, output=output)
    cp = dict(common, schema='a7cr-cp-staging-validation-v1',
              target_binding={'appFw_sha256': ap_sha, 'worker_byte_match': True, 'all_71_resources_match': True},
              legacy_251_code_sha256=LEGACY_CODE, legacy_251_elf_sha256=LEGACY_ELF_SHA,
              legacy_251_AP_sha256=legacy_sha, legacy_recompiled=False,
              code_matches_published_AP=True, case_count=len(cases), cases=cases)
    for name, report in [('startup-validation.json', startup), ('cp-staging-validation.json', cp)]:
        report['limits'] = ['Final 2.53 full CP and 70 UI resources with actual ARM64 loader instructions.',
                            'Original 2.51 ELF is separately bound to its published AP; it is never recompiled.',
                            'All filesystem, timing, pthread and Sony APIs remain modeled; no physical camera acceptance.']
        (output / name).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return startup, cp


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('fixtures', 'output', 'legacy-251-fixtures'):p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--worker', type=Path)
    a = p.parse_args();startup, cp = verify(a.fixtures, a.output, a.legacy_251_fixtures, a.worker)
    print(json.dumps({'ok': True, 'factory_cases': len(startup['cases']), 'CP_staging_cases': len(cp['cases'])}))

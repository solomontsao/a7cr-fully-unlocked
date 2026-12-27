"""Check the frozen independent review artifacts without CPU replay or private inputs."""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, default=HERE / 'review-route1-final-binding.json')
args = parser.parse_args()
if not __debug__:
    raise RuntimeError('Assertions must be enabled')
sha = lambda raw: hashlib.sha256(raw).hexdigest()
files = {name: HERE / ('review-route1-' + name + '.json') for name in
    ('layout','mmu','active','terminal','pending','wait-source')}
reports = {name: json.loads(path.read_bytes()) for name,path in files.items()}
layout, mmu = reports['layout'], reports['mmu']
assert layout['static_review_passed'] and layout['source_unchanged_during_execution']
assert not layout['dynamic_acceptance'] and not layout['actual_hardware_mmu']
assert mmu['passed'] and mmu['returned'] and not mmu['actual_hardware_mmu']
assert not mmu['frozen_context_consumed_by_mmu']
assert layout['frozen_context_sha256'] == mmu['frozen_context_sha256']
assert layout['mapping_replay_sha256'] == sha(files['mmu'].read_bytes())
assert layout['input_cp_sha256'] == mmu['input_cp_sha256']
assert layout['fragment_count'] == 143 and layout['fragments_nonoverlapping']
assert layout['all_image_bytes_accounted'] and layout['mapping_fragments_match']
assert sum(row['baseline_entries'] for row in layout['previous_entry_names_retained'].values()) == 172
assert layout['component_code_bytes'] == 26438 and layout['reserved_code_bytes'] == 26752
assert all(row['fixed_gap_review_owned'] and row['entire_fixed_gap_originally_zero']
           for row in layout['route_ranges'])
assert next(x for x in layout['elf_sections'] if x['name']=='.entry')['alignment'] == 2
expected = {'tools/native_recipe/' + name: digest for name,digest in
    layout['candidate_source_sha256'].items()} | layout['frozen_context_sha256']
expected['tools/native_recipe/cp_kernel_probe.py'] = '6d7b3547c74cd8453e361b7072ca890ba9a15b6c9268c93a77e43370de5c43e5'
for name,digest in expected.items():
    assert sha((ROOT / name).read_bytes()) == digest, name

def components(rows):
    result = {row['name']: (int(row.get('va', row.get('address')), 16),row['bytes'],row['sha256'])
              for row in rows}
    assert len(result)==len(rows)==24
    return result

code = components(layout['code'])
common_sources = {}
for name in ('layout','mmu','active','terminal','pending'):
    report = reports[name]
    if name in ('active','terminal','pending'):
        assert report['passed'] and report['source_unchanged_during_execution']
        assert report['source_sha256'] == report['source_sha256_after']
        assert report['cp_sha256'] == layout['input_cp_sha256']
        assert components(report['components']) == code
        assert not report['hardware_completion'] and not report['native_service_contract_verified']
        assert not report['all_notification_resources_returned']
        for path,digest in expected.items():
            if path in report['source_sha256']:
                assert report['source_sha256'][path] == digest, (name,path)
    for path,digest in report['source_sha256'].items():
        assert sha((ROOT / path).read_bytes()) == digest, (name,path)
        assert path not in common_sources or common_sources[path] == digest, (name,path)
        common_sources[path] = digest
for name in ('layout','active','terminal','wait-source'):
    script = 'review_route1_' + name.replace('-', '_') + '.py'
    assert reports[name]['review_script_sha256'] == sha((HERE / script).read_bytes()), script
assert mmu['review_script_sha256'] == layout['review_script_sha256']
assert reports['wait-source']['input_cp_sha256'] == layout['input_cp_sha256']
assert reports['wait-source']['static_source_checks_passed']
assert len(reports['wait-source']['checks']) == 57
assert not reports['wait-source']['native_timeout_execution_accepted']
active, terminal = reports['active'], reports['terminal']
assert len(active['rejected_entries']) == 3
for row in active['rejected_entries']:
    assert row['state_and_output_unchanged']
    assert all(name in row['snapshot'] for name in
        ('all_colour_banks','all_outer_gamma_banks','all_inner_gamma_banks','all_sealed_banks'))
assert terminal['observed_native_calls']['0x5f0498'] == 1
assert terminal['observed_native_calls']['0x5f0950'] == 5
assert terminal['observed_native_calls']['0x5f5928'] == 2
assert terminal['observed_native_calls']['0x5ea744'] == 2
assert terminal['observed_native_calls']['0x5e9a4c'] == 3
assert terminal['terminal_source_complete_count'] == 1 and terminal['terminal_source_lease_returned']
assert not terminal['original_800_is_independent_isp_completion']
assert terminal['apply_bits_when_original_800_is_emitted'] == 0
assert not terminal['physical_clock_verified']
assert len(reports['pending']['cases']) == 2
report = dict(schema='sd260-route1-independent-final-binding/1', passed=True,
    scope='Frozen independent layout/MMU, active cancellation, terminal finite Wait and root pending replay',
    source_sha256=expected, all_report_source_bindings_current=True,
    common_sources_consistent=True, component_count=24,
    component_va_size_and_sha256_equal_across_actual_rebuilds=True,
    independently_rebuilt_layout=True, original_mmu_replayed=True,
    original_mmu_instructions=mmu['instructions'],
    evidence_sha256={name: sha(path.read_bytes()) for name,path in files.items()},
    verifier_sha256=sha(Path(__file__).read_bytes()),
    dynamic_cases=dict(active=1,terminal=1,pending=2,added_to_main_pytest_count=False),
    main_junit_verified_by_this_script=False,
    all_platform_services_verified=False, hardware_completion=False,
    native_service_contract_verified=False, physical_clock_verified=False,
    camera_io=False, installable=False, dat_generated=False)
args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(dict(passed=True, component_count=24, independent_cases=4,
    main_junit_verified=False)))

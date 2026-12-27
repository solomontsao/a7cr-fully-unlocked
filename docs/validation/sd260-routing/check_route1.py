"""Check conditional route-one CPU evidence. No device or installable firmware."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_routing as core
ROOT = core.ROOT
COUNTS = {'sd260_route1': 20, 'sd260_route1_link': 2}
FILES = ['tests/test_' + name + '.py' for name in COUNTS]
CP_SHA = '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c'
BK4_SHA = '160a1ec64af7b83e5258049561535f94fa84fc9cb608167d89706c888e9c59c8'

def read(name):
    return json.loads((HERE / name).read_bytes())

def xml(path):
    raw = path.read_bytes()
    return ET.fromstring(gzip.decompress(raw) if path.suffix == '.gz' else raw)

def properties(node):
    pairs = [(p.attrib['name'], p.attrib['value']) for p in node.findall('properties/property')]
    result = dict(pairs)
    assert len(result) == len(pairs), 'Duplicate property'
    return result

def value(name, raw):
    return json.loads(raw) if name in ('route1_bundle', 'route1_test_source_sha256', 'ap_handoff', 'cp_handoff') else raw

def results(paths):
    expected_route = read('route1-metadata.json')
    assert expected_route['route1_source_cp_sha256'] == CP_SHA
    assert expected_route['route1_parameter_bk4_sha256'] == BK4_SHA
    sources = expected_route['route1_test_source_sha256']
    assert set(sources) == {'test_sd260_route1.py','sd260_route1_support.py',
                           'sd260_route1_profile.py','sd260_route1_oracle.py'}
    for name, digest in sources.items():
        assert sha256((ROOT/'tests'/name).read_bytes()).hexdigest() == digest, name
    base = properties(xml(HERE / 'tests-size.xml.gz').find('testsuite'))
    rows = {}
    for path in paths:
        root = xml(path)
        allowed_tags = {'testsuites','testsuite','properties','property','testcase'}
        assert all(node.tag in allowed_tags for node in root.iter()), 'Unexpected XML element'
        assert all(child.tag == 'testsuite' for child in root), 'Unexpected root child'
        for key in ('errors','failures','skipped'):
            if key in root.attrib:
                assert root.get(key) == '0', key
        if 'tests' in root.attrib:
            assert int(root.get('tests')) == len(list(root.iter('testcase')))
        for node in root.iter('properties'):
            assert all(child.tag == 'property' for child in node)
        for node in root.iter('property'):
            assert not list(node) and set(node.attrib) == {'name','value'}
        groups = root.findall('testsuite')
        assert root.tag == 'testsuites' and groups
        assert len(groups) == len(list(root.iter('testsuite')))
        for group in groups:
            cases = group.findall('testcase')
            classes = {c.attrib['classname'] for c in cases}
            assert classes <= {'tests.test_' + n for n in COUNTS} and classes
            assert int(group.get('tests')) == len(cases) > 0
            assert all(group.get(k) == '0' for k in ('errors', 'failures', 'skipped'))
            assert all(ch.tag in ('properties', 'testcase') for ch in group)
            actual = {k: value(k, v) for k, v in properties(group).items()}
            expected = dict(expected_route)
            if 'tests.test_sd260_route1_link' in classes:
                expected.update({k: value(k, v) for k, v in base.items()})
            assert actual == expected, 'Changed suite inputs or candidate component'
            for case in cases:
                key = (case.attrib['classname'], case.attrib['name'])
                assert key not in rows and all(ch.tag == 'properties' for ch in case)
                props = properties(case)
                allowed = {'route1','route1_hold','route1_active_owner',
                    'route1_waiting_main','route1_recovery','route1_unavailable','route1_link'}
                if 'route1_terminal_original_wait' in props:
                    assert set(props) == {'route1_terminal_original_wait','route1_unavailable'}
                else:
                    assert len(props) == 1 and set(props) <= allowed
                rows[key] = props
        assert len(list(root.iter('testcase'))) == sum(len(g.findall('testcase')) for g in groups)
    assert Counter(k[0] for k in rows) == {'tests.test_' + n: v for n, v in COUNTS.items()}
    return rows

def objects(rows, name):
    return [json.loads(p[name]) for p in rows.values() if name in p]

def summarize(rows):
    groups = {k: objects(rows, k) for k in (
        'route1', 'route1_hold', 'route1_active_owner', 'route1_waiting_main',
        'route1_recovery', 'route1_unavailable', 'route1_link')}
    assert {k:len(v) for k,v in groups.items()} == {
        'route1':4, 'route1_hold':4, 'route1_active_owner':2, 'route1_waiting_main':4,
        'route1_recovery':4, 'route1_unavailable':2, 'route1_link':2}
    for values in groups.values():
        for item in values:
            assert item['hardware_completion'] is False
            assert not item.get('camera_io', False)
    combinations = set()
    for item in groups['route1']:
        assert not item['physical_boot']
        gens = item['generations']
        assert len(gens) == 2 and [g['slot_code'] for g in gens] == ['NC','5207']
        assert [g['epoch'] for g in gens] == [1,2]
        assert len({g['parameter'] for g in gens}) == 1
        combinations.add((item['route']['value'], gens[0]['parameter']))
        for g in gens:
            assert g['stages'] == [1,1,0,1,1] and g['apply_bits'] == 3
            assert g['published'] == g['epoch'] and g['complete_parent_returned']
            oracle, frame = g['output_oracle'], g['frame']
            assert oracle['matrix_and_cc1_in_full_colour_bank']
            assert not oracle['native_custom_consumers_installed']
            assert frame['original_copy_749c94'] and frame['epoch'] == g['epoch']
            assert frame['sha256'] == oracle['expanded_sha256']
            assert frame['bytes'] == oracle['expanded_bytes'] == oracle['sealed_bytes'] == 1620
        assert gens[0]['frame']['sha256'] != gens[1]['frame']['sha256']
    assert combinations == {(1,0),(1,21),(3,0),(3,21)}
    assert {(t['route'],t['hold']) for t in groups['route1_hold']} == {
        (r,h) for r in (1,3) for h in ('unfinished_worker','reader')}
    for t in groups['route1_hold']:
        assert t['first_apply_bits'] == 0
        assert t['held_saved_busy'] == (8 if t['hold']=='unfinished_worker' and t['route']!=1 else 0)
    assert {t['cancel'] for t in groups['route1_active_owner']} == {False,True}
    assert all(t['same_request_and_epoch'] and t['original_body_returns_observed']
               and not t['hardware_task_id_authored'] for t in groups['route1_active_owner'])
    assert {t['fault'] for t in groups['route1_waiting_main']} == {
        'none','cancel','configuration','route'}
    for t in groups['route1_waiting_main']:
        assert t['actual_scheduler_receiver'] and not t['foreign_and_repeated_original_bodies_executed']
        assert t['publication_epoch'] == t['initial_epoch'] + int(t['fault'] != 'none')
        output = t['replacement_output']
        if t['fault'] == 'none':
            assert output is None
        else:
            assert output['bank'] in (0,1) and output['bytes'] == 1620
            assert output['sealed_sha256'] == output['actual_frame_sha256'] == output['oracle_sha256']
            assert output['actual_frame_epoch'] == t['publication_epoch'] and output['original_copy_749c94']
    for t in groups['route1_recovery']:
        assert t['replacement_stages'] == [6,6,0,6,6] and t['runtime_parameter'] == 21
        assert t['native_replacement'] == t['first_epoch']+1
        assert t['fresh_custom_epoch'] == t['native_replacement']+1
    for t in groups['route1_unavailable']:
        assert t['replacement_attempts'] == 1 and t['full_original_release_collector']
        assert t['first_stages'] == [1,1,0,0,1]
        assert t['replacement_stages'] == [6,6,0,0,6]
        assert t['fresh_stages'] == [6,6,0,6,6]
        assert t['following_custom_stages'] == [1,1,0,1,1]
        assert t['following_custom_parameter'] == 21 and t['following_custom_slot'] == '5207'
        native = t['actual_fresh_native_output']
        custom = t['actual_following_custom_output']
        assert custom['bytes'] == 1620 and custom['original_copy_749c94']
        assert custom['sha256'] != native['sealed_and_actual_frame_sha256']
    terminal, = objects(rows,'route1_terminal_original_wait')
    assert terminal['native_timeout_scheduler_verified'] and not terminal['alternate_200_authored']
    assert terminal['expected_native_mask'] == '0x1000200'
    assert terminal['external_input_flags'] == '0x1000100'
    assert not terminal['camera_irq_binding_verified'] and not terminal['hardware_completion']
    report = terminal['report']
    assert report['original_collector_returned'] and report['error'] is None
    timeout = report['native_wait_timeout']
    assert timeout['time_initializer'] == '0x5f0498'
    assert timeout['actual_waits'][0]['actual_return'] == 0xFFFFFFCE
    assert len(timeout['ticks']) == 5
    assert timeout['blocked']['resources']['source_lease'] > 0
    assert timeout['final_resources']['source_lease'] == timeout['final_resources']['collectors'] == 0
    assert timeout['final_resources']['publication_epoch'] == timeout['final_resources']['actual_apply_bits'] == 0
    assert timeout['irq_simulation']['input'] == 1 and timeout['irq_simulation']['restored'] == 0
    assert not timeout['irq_simulation']['wall_clock_duration_known']
    assert not any(timeout[k] for k in ('alternate_200_authored','wait_return_authored',
        'task_or_waiter_result_authored','diagnostic_native_ring_consumers_executed','hardware_completion'))
    assert timeout['external_set_mask'] == 0x1000100
    blocked_flags = timeout['event_flags_before_external'] | timeout['external_set_mask']
    assert timeout['blocked']['event_flags'] == blocked_flags
    assert all(t['event_flags'] == blocked_flags for t in timeout['ticks'])
    assert timeout['event_flags'] == blocked_flags | 0x1800
    calls = timeout['original_set_flag_calls']
    assert len(calls) == 3 and [c['mask'] for c in calls] == [0x1000100,0x800,0x1000]
    assert calls[0]['flags_before'] == timeout['event_flags_before_external']
    assert calls[1]['flags_before'] == blocked_flags and calls[1]['caller'] == 0x4DD3C7
    assert calls[2]['flags_before'] == blocked_flags | 0x800 and calls[2]['caller'] == 0x4DD4BB
    assert len(timeout['actual_waits']) == 2 and timeout['actual_waits'][1]['actual_return'] == 0
    assert [(w['event'],w['mask'],w['mode'],w['timeout']) for w in timeout['actual_waits']] == [
        (0x3A,0x1000200,2,4),(0x3A,0x100,2,4)]
    assert all(w['irq_nesting'] == 0 and not w['entry_cpsr'] & 0x80 for w in timeout['actual_waits'])
    assert timeout['after_initialize']['words'][:4] == [0,0,1,0]
    initial_clock = timeout['after_initialize']['words'][2]
    assert timeout['blocked']['heap']['words'][2:4] == [initial_clock,1]
    assert [t['clock'] for t in timeout['ticks']] == list(range(initial_clock+1,initial_clock+6))
    assert {name:timeout['native_calls'][name] for name in (
        '0x5f0950','0x5f1858','0x5f462c','0x5e8f10')} == {
        '0x5f0950':5,'0x5f1858':1,'0x5f462c':1,'0x5e8f10':1}
    assert timeout['original_switch_resumed'] and timeout['native_calls']['0x5f5928'] == 2
    assert not timeout['event_flags'] & 0x200
    assert timeout['diagnostic_returned_to_original_body']
    links = groups['route1_link']
    assert {t['runtime_parameter'] for t in links} == {0,21}
    assert len({t['actual_cp_sha256'] for t in links}) == 1
    for t in links:
        assert t['ap_code_sha256'] == core.CANDIDATE
        assert t['transaction_targets'] == 71 and t['file_writes'] == 1
        assert t['frames'] == t['receipts'] == 12
        assert t['actual_apply_bits'] == 3 and t['published_epoch'] == 1
        assert t['worker_publisher_transport_same_ap_cpu'] and t['separate_guard_controller_cpu']
        assert t['cp_transport_chooser_native_are_three_separate_cpus']
        assert t['native_start_after_verified_choose_is_host_dispatch']
        assert t['synthetic_capability'] and not t['cp_bytes_repaired_between_processors']
        assert not any(t[k] for k in ('platform_native_enter_executed','platform_ipc',
                                     'full_cold_boot','installable'))
    return dict(schema='a7cr-route1-offline-1',counts=COUNTS,cases=len(rows),
        application_cases=90,total_recorded_component_cases=90+len(rows),
        latest_fresh_cpu_cases=len(rows),application_suite_rerun=False,
        historical_cases={'platform':184,'handoff':565},historical_suites_rerun=False,
        flags=core.FLAGS,conditional_outbound_host_queue=True,
        routes_tested=[1,3],routes_not_accepted=[0,2],
        runtime_parameters=[0,21],file_native_contract=2,
        slots_in_two_generation_oracle=['NC','5207'],
        ap_link_actual_cp_sha256=links[0]['actual_cp_sha256'],
        terminal_timeout=dict(native_ticks=5,actual_wait_return=-50,authored_completion=False,wall_clock_duration_known=False),
        case_families={k:len(v) for k,v in groups.items()})

def verify_reviews(metadata):
    names = ('review-route1-pending.json','review-route1-active.json',
             'review-route1-terminal.json','review-route1-recovery-readers.json',
             'review-route1-terminal-ownership.json')
    schemas = ('sd260-route1-independent-pending-review/1',
        'sd260-route1-independent-active-review/1','sd260-route1-independent-terminal-review/1',
        'sd260-route1-independent-recovery-readers/2','sd260-route1-independent-terminal-ownership/1')
    scripts = ('review_route1_pending.py','review_route1_active.py','review_route1_terminal.py',
        'review_route1_recovery_readers.py','review_route1_terminal_ownership.py')
    for name, schema, script in zip(names, schemas, scripts, strict=True):
        report = read(name)
        assert report['schema'] == schema, name
        assert report['bin_sha256'] == 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3', name
        required = {'tools/native_recipe/cp_route1.c','tools/native_recipe/cp_route1.py',
            'tests/sd260_route1_support.py','tests/sd260_route1_profile.py'}
        assert required <= report['source_sha256'].keys(), name
        script_path = 'docs/validation/sd260-routing/'+script
        script_digest = sha256((ROOT/script_path).read_bytes()).hexdigest()
        if script_path in report['source_sha256']:
            assert report['source_sha256'][script_path] == script_digest
        else:
            assert report['review_script_sha256'] == script_digest
        if 'review_script_sha256' in report:
            assert report['review_script_sha256'] == script_digest
        assert report['passed'] and report['source_unchanged_during_execution'], name
        assert report['source_sha256'] == report['source_sha256_after'], name
        for path, digest in report['source_sha256'].items():
            relative = Path(path)
            assert not relative.is_absolute() and '..' not in relative.parts, path
            assert sha256((ROOT/relative).read_bytes()).hexdigest() == digest, (name,path)
        assert report['components'] == metadata['route1_bundle']['code'], name
        assert report['route1_bundle'] == metadata['route1_bundle']['route1'], name
        assert report['cp_sha256'] == CP_SHA and report['parameter_bk4_sha256'] == BK4_SHA
        for flag in ('camera_io','hardware_completion','installable','full_cold_boot',
                     'all_notification_resources_returned'):
            assert report[flag] is False, (name,flag)
        for flag in ('platform_ipc','all_reader_coverage','native_service_contract_verified',
                     'native_service_consumers_executed'):
            if flag in report:
                assert report[flag] is False, (name,flag)
    return len(names)

def check(junit=None):
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    meta = read('route1-manifest.json')
    assert meta['counts'] == COUNTS and meta['flags'] == core.FLAGS
    assert meta['tests'] == sum(COUNTS.values())
    assert meta['errors'] == meta['failures'] == meta['skipped'] == 0
    for path, digest in meta['files'].items():
        assert sha256((ROOT/path).read_bytes()).hexdigest() == digest, path
    # Preserve the earlier code, tests and evidence, permitting only declared
    # document/workflow and landing-page manifest bindings to change.
    prior = core.read('manifest.json')
    bindings = read('core-binding-update.json')
    assert bindings['source_commit'] == '900415ec95fe4c0a0e2e33c6ed82d259a1d4cc49'
    assert bindings['original_manifest_sha256'] == 'dee8d7502496ea9c7ce2fbdae2f1675eebbb7ea840c602942e113267e26ff2a0'
    assert set(bindings['original_values']) == {
        'README.md','.github/workflows/sd260-routing-tools.yml',
        'docs/FIRMWARE-2.60-ROUTING.zh-CN.md','docs/validation/sd260-routing/README.md',
        'docs/validation/sd260-stream/manifest.json',
        'docs/validation/sd260-handoff/manifest.json',
        'docs/validation/sd260-platform/manifest.json'}
    prior['files'].update(bindings['original_values'])
    raw = (json.dumps(prior,sort_keys=True,indent=2)+'\n').encode()
    assert sha256(raw).hexdigest() == bindings['original_manifest_sha256']
    core.check()
    freeze = read('route1-source-freeze.json')
    for path, digest in freeze['files'].items():
        assert sha256((ROOT/path).read_bytes()).hexdigest() == digest, path
    archived = [HERE/'tests-route1.xml.gz',HERE/'tests-route1-link.xml.gz']
    rows = results(archived)
    assert summarize(rows) == read('route1-summary.json')
    independent_reports = verify_reviews(read('route1-metadata.json'))
    for path in FILES:
        assert path in meta['files'] and path in freeze['files']
    if junit:
        assert results(junit) == rows, 'Changed cases or evidence'
    return dict(offline_consistency=True,current_route_cases=len(rows),
        current_application_cases=90,total_recorded_component_cases=90+len(rows),
        latest_fresh_cpu_cases=len(rows),application_suite_rerun=False,
        historical_suites_rerun=False,fresh_junit=bool(junit),
        conditional_outbound_host_queue=True,independent_cpu_reports=independent_reports,**core.FLAGS)

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group()
    group.add_argument('--list',action='store_true')
    group.add_argument('--junit',nargs='+',type=Path)
    args=p.parse_args()
    if args.list: print(*FILES,sep='\n')
    else: print(json.dumps(check(args.junit),sort_keys=True))

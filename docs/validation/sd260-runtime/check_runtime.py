"""Check archived offline evidence, or compare a fresh, complete local run.

The test manifest records software observations. It cannot certify a DAT, an
ISP latch, camera startup, rendered colour or exhaustive coverage of video.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from scripts.check_sd_260 import inspect_bin

COUNTS = dict(native_cp_hot_init=14, native_cp_frame_pool=9, native_cp_irq_schedule=1,
              native_cp_publication_ack=37, sd_260=62, sd_260_check=5, sd_260_example=3,
              native_cp_sd260=8, sd260_start=16, sd260_frame_validity=2,
              sd260_activation=37, sd260_integrated=14, sd260_receipt=17,
              sd260_receipt_integrated=6, sd260_entry_sequence=2,
              sd260_boot_recovery=27, sd260_indirect=10, sd260_isp_observation=22,
              sd260_limits=4)
FILES = ['tests/test_'+name+'.py' for name in COUNTS]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name):
    return json.loads((HERE/name).read_bytes())


def results(file):
    root = ET.parse(file)
    suite = list(root.iter('testsuite'))
    assert suite and not sum(int(r.attrib[k]) for r in suite for k in ('errors','failures','skipped'))
    cases = list(root.iter('testcase'))
    assert len(cases) == sum(int(r.attrib['tests']) for r in suite)
    assert all(not any(r.find(k) is not None for k in ('error','failure','skipped')) for r in cases)
    counts = Counter(r.attrib['classname'] for r in cases)
    assert counts == {'tests.test_'+k:v for k,v in COUNTS.items()}, counts
    keyed = {(r.attrib['classname'], r.attrib['name']):r for r in cases}
    assert len(keyed) == len(cases)
    titles = {k[1] for k in keyed}
    assert 'test_unannounced_loss_between_distinct_frames_forces_fresh_stores' in titles
    assert 'test_strict_empty_boot_cannot_reuse_pointer_credit' in titles
    assert 'test_same_receiver_refreshes_after_unobserved_loss_and_explicit_invalidation' in titles
    assert 'test_persistent_restore_failure_is_visible_and_stops_before_sd' in titles
    assert 'test_post_registration_contention_returns_lease_and_allows_next_source' in titles
    boot = read('boot.json')
    for key in ('worker_sha256','ap_source_sha256','ap_component_sha256','cp_source_sha256',
                'worker_bytes','ui_inventory_sha256','synthetic_cp_descriptor','hardware_acceptance'):
        values = [p.get('value') for s in suite for p in s.findall('properties/property') if p.get('name')==key]
        assert values and all(v == str(boot[key]) for v in values), key
    assert 'test_full_ui_transaction_restores_each_target' in titles
    assert 'test_named_video_readers_recheck_service_at_use' in titles
    return {k: {p.attrib['name']:p.attrib['value'] for p in v.iter('property')}
            for k,v in keyed.items()}


def check_recovery(data, activation, full):
    ap = read('boot.json')
    assert ap['offline_only'] and not ap['installable'] and not ap['camera_io']
    for filename, value in ap['sources'].items():
        assert digest(ROOT/'tools/sd_lut/runtime'/filename) == value, filename
    source = read('source-excerpts.json')
    assert source['camera_io'] is False and source['causality_established'] is False
    assert len(source['excerpts'])==12
    assert {k for k,e in source['excerpts'].items() if e['changed']} == {
        'mount_inspect','sequential_io','positional_io','recovery_to_first_card_call','diagnostic_export'}
    for filename, value in source['files'][2].items():
        assert value==ap['sources'][filename]
    for row in source['excerpts'].values():
        start, end = row['inclusive_lines'][2]
        lines = (ROOT/'tools/sd_lut/runtime'/row['file']).read_bytes().splitlines(keepends=True)
        assert hashlib.sha256(b''.join(lines[start-1:end])).hexdigest() == row['current']
        assert (row['shared_before'] != row['current']) == row['changed']
    assert ap['worker_sha256'] == activation['ap_worker_sha256']
    assert ap['worker_bytes'] == 31720 and ap['synthetic_cp_descriptor']
    assert ap['cp_source_sha256'] == activation['cp_sha256']
    rows = {k[1]:v for k,v in data.items() if k[0]=='tests.test_sd260_boot_recovery'}
    for negative, size, failed in zip(ap['earlier_controls'], [15,5,27], [15,4,2], strict=True):
        assert len(negative['results']) == size
        assert set(negative['results']) <= set(rows)
        assert Counter(negative['results'].values()) == Counter(failure=failed, passed=size-failed)
        assert negative['worker_sha256'] != ap['worker_sha256']
        assert negative['ap_source_sha256'] == ap['ap_source_sha256']
        assert negative['ui_inventory_sha256'] == ap['ui_inventory_sha256']
    assert {r.get('mount_interrupts') for r in rows.values()} == {None,'4'}
    assert Counter((p['status'],p['sd_events'],p['virtual_wait_ms']) for p in rows.values()
                   if 'sd_events' in p) == Counter([('-160','0','0'),('-181','0','0'),
                    ('-120','0','0'),('-130','806','30000'),('-130','806','30000')])
    assert Counter(p['log_sequence'] for p in rows.values() if 'log_sequence' in p) == {
        'munmap,sd_open,sd_write,sd_close':5,'munmap,sd_open':1}
    mounts = [p for p in rows.values() if 'first_sd_flags' in p]
    assert len(mounts) == 2 and {int(p['original_flags']) & 1 for p in mounts} == {0,1}
    assert all(p['first_sd_flags']==p['original_flags'] for p in mounts)
    retried = [p for p in rows.values() if 'restore_attempts' in p]
    assert len(retried) == 2 and {p['primary_status'] for p in retried} == {'-182','-183'}
    for p in retried:
        assert p['restore_attempts']=='2' and p['restore_mount_status']=='0' and p['final_status']=='-184'
        assert json.loads(p['first_failure']) == dict(stage_id=16, stage='restore_mount',
                                                       result=int(p['primary_status']), target=None)
    post, = [p for p in rows.values() if 'restore_status' in p]
    assert post['restore_status']=='-183' and post['final_status']=='-184'
    resume = [r for r in rows.values() if 'scheduled_after_recovery' in r]
    assert len(resume) == 2 and {r['cuts'] for r in resume} == {
        'commit_cp_40000,rollback_ui_17,rollback_cp_4096', 'commit_marker,cleanup_first_backup'}
    for r in resume:
        s = json.loads(r['scheduled_after_recovery'])
        assert s['slot'] == 5 and s['parameter'] == 21 and s['input_revision'] == 2
        assert s['published_epoch'] == 1 and s['active'] and s['apply_mask'] == 3
        assert not s['hardware_acceptance'] and not s['first_error']
        if 'restored_targets' in r:
            assert r['restored_targets']=='71' and r['recovered_cp_sha256']==full['active_full_ram_sha256']
            assert s == activation['scheduled']['21'][4]
        else:
            assert r['retained_targets']=='71' and r['recovered_cp_sha256']!=full['active_full_ram_sha256']
            assert s['frame_sha256'] != activation['scheduled']['21'][4]['frame_sha256']


def check_indirect(props, activation, full):
    rows = [r for r in props if 'video_boundaries' in r]
    assert len(rows) == 10
    slots, restarts = [], []
    for r in rows:
        bound = json.loads(r['video_boundaries'])
        assert bound['ap_output_sha256'] == full['active_full_ram_sha256']
        assert bound['source_bin_sha256'] == activation['bin_sha256']
        slot, parameter = bound['initial_slot'], bound['initial_parameter']
        assert bound['initial_frame_sha256'] == activation['scheduled'][str(parameter)][slot-1]['frame_sha256']
        assert bound['host_fifo'] and bound['native_indirect_target_load']
        assert (bound['original_colour_jobs'], bound['original_descriptors']) == (10,12)
        for key in ('other_jobs_executed','native_video_dequeue','physical_parallelism',
                    'native_frame_kind_selection','exhaustive_indirect_dispatch',
                    'hardware_latch_confirmed','camera_io'):
            assert bound[key] is False
        if 'fifo' in r:
            slots.append((slot,parameter))
            e = json.loads(r['fifo'])
            assert e['order'] == [6,None,6,None,6,6,4,1,6,6,0,0] and e['other_jobs_dropped']==2
            assert e['queued_transfers']==10 and e['queue_tickets']==list(range(3,13))
            assert e['queued_cpu_words']==4050 and e['queued_cpu_segments']==80
            assert e['direct_control'] == e['explicit_tail_control'] == 1
        elif 'recycled' in r:
            e = json.loads(r['recycled'])
            assert e['epochs']==[1,2,3] and e['same_snapshot_and_payload']
            assert e['stale_refused']==10 and e['fresh_transfers']==e['original_producer_refills']==1
            restarts.append(e['service_reopened'])
        else:
            assert json.loads(r['writer']) == dict(in_flight_transfer_completed=1, other_jobs_dropped=2,
                    pending_refused=1, post_abort_transfers=7, writer_refused=1)
    assert len(slots)==7 and set(slots)=={(5,0)} | {(i,21) for i in range(1,7)}
    assert sorted(restarts) == [False, True]


def check():
    if not __debug__:
        raise RuntimeError('Run without -O')
    manifest = read('manifest.json')
    assert manifest['target'] == '2.60' and manifest['offline_only'] is True
    assert manifest['counts'] == COUNTS and manifest['unique_tests'] == sum(COUNTS.values())
    assert manifest['failures'] == manifest['skipped'] == 0
    assert all(manifest[k] is False for k in ('camera_io','hardware_latch_confirmed','dat_built',
                                               'installable','exhaustive_video_coverage'))
    for name, expected in manifest['files'].items():
        assert digest(ROOT/name) == expected, name
    for name in FILES + ['tests/sd260_session.py','tests/sd260_dispatch_support.py',
                        'tests/sd260_boot_support.py','scripts/check_sd_260.py',
                        'tools/native_recipe/isp_observation.py','tools/sd_lut/runtime/sync_worker.c']:
        assert name in manifest['files'], name
    data = results(HERE/'tests.xml')
    layout = read('cp-layout.json')
    activation = read('activation.json')
    receipt = read('receipt.json')
    desk = read('desktop.json')
    kit = ROOT/'docs/examples/sd260'
    assert desk['passed'] and desk['kit_files_checked'] == 6 and desk['bin_studio'] == '1.1.0-rc3'
    assert desk['zip_sha256'] == digest(kit/'A7CR-2.60-offline-kit.zip')
    assert desk['page_sha256'] == digest(ROOT/'docs/tools/A7CR-2.60-check.html')
    assert desk['mask_range'] == [0,63] and desk['accepted_cases'] == 69 and len(desk['rejected_cases']) == 10
    bins = [inspect_bin((kit/name).read_bytes()) for name in ('A7CR6.BIN','six-reset-r2.BIN')]
    assert bins[0]['all_native'] and bins[1]['full_reset']
    assert all(x['runtime_profile21_verified'] is None for x in bins)
    assert layout['passed'] and activation['passed'] and layout['cp_sha256'] == activation['cp_sha256']
    for flag in ('installable','camera_io','all_reader_entries_covered','hardware_latch_confirmed',
                 'joint_runtime_accepted','capability_descriptor_issued','cp_file_written'):
        assert layout[flag] is False, flag
    assert layout['sd_input'] == activation['input'] == dict(target='2.60', format=8,
        native_contract=2, accepts_legacy=False, parameter21=False)
    policy = layout['runtime_policy']
    assert policy == activation['activation'] and policy['eligible_parameters'] == [0,21]
    assert not policy['verified_camera_mode_mapping'] and not policy['file_migration']
    assert activation['bin_sha256'] == bins[0]['sha256']
    for name, expected in layout['source_sha256'].items():
        assert digest(ROOT/'tools/native_recipe'/name) == expected, name
    code = {r['name']:r['sha256'] for r in layout['code']}
    assert len(code) == 16 and code == activation['component_code_sha256']
    assert len(layout['fragments']) == 129 and layout['total_component_code_bytes'] == 24768
    assert layout['upload_policy'] == dict(refresh='each_eligible_receiver',cpu_receipt_reuse=False,
        cpu_completion_recorded=True,hardware_ack_source=None,hardware_timing_validated=False,
        autonomous_reset_detection=False)
    assert activation['arithmetic']['case_count'] == 402
    assert len({r['fault'] for r in activation['rejected']}) == 12
    for r in activation['rejected']:
        assert not r['first_eligible'] and r['published_epoch'] == 2
        assert r['recovery_status'] == [6,6,0,6,6]
    props = [v for v in data.values() if v]
    full, = [r for r in props if 'components' in r]
    assert (full['components'],full['fragments']) == ('16','129')
    assert full['active_full_ram_sha256'] != full['zero_full_ram_sha256']
    slots = [json.loads(r['consumer']) for r in props if 'consumer' in r]
    assert len(slots) == 9
    assert {(s['parameter'],s['slot'],s['full_reset']) for s in slots} == (
        {(21,i,False) for i in range(1,7)} | {(0,5,False),(0,5,True),(21,5,True)})
    for row in slots:
        if row['full_reset']:
            assert row['source_bin_sha256'] == bins[1]['sha256'] and row['stages'] == [6,6,0,6,6]
        else:
            assert row == activation['scheduled'][str(row['parameter'])][row['slot']-1]
    entry = [json.loads(r['entry_control']) for r in props if 'entry_control' in r]
    assert len(entry) == 2 and {r['zero'] for r in entry} == {False,True}
    assert all(r['scheduled_retries'] == 5 and r['retained_after_duplicate'] and
               not r['full_os_boot'] and not r['hardware_ack'] for r in entry)
    assert receipt['controls'] == COUNTS['sd260_receipt']
    assert not any(receipt[k] for k in ('hardware_latch_confirmed','camera_io','live_video_verified','installable'))
    records = sorted((json.loads(r['r2_video']) for r in props if 'r2_video' in r), key=lambda r:r['slot'])
    assert records == receipt['parameter21']['records'] and len(records) == 6
    words = 0
    for i, r in enumerate(records):
        ref = activation['native_oracle'][i]
        assert r['code'] == bins[0]['slots'][i]['code'] and r['slot'] == i+1
        assert r['ap_output_sha256'] == full['active_full_ram_sha256']
        assert (r['direct_sites'],r['queue_callbacks'],r['subsequent_receivers']) == (15,10,13)
        assert ref['consumer_output_matches_native_reference']
        for p in ('0','21'):
            s = activation['scheduled'][p][i]
            assert s['frame_sha256'] == ref['expanded_sha256'] and s['published_epoch'] == 1
            assert s['stages'] == [1,1,0,1,1] and s['apply_mask'] == 3 and s['first_error'] == 0
        assert [x['ticket'] for x in r['receipts']] == [1,2,3,4]
        assert len({x['target'] for x in r['receipts']}) == 4
        for x in r['receipts']:
            assert x['payload_sha256'] == ref['expanded_sha256'] and x['cpu_stores_match']
            assert x['cpu_lut_segments'] == 8 and x['cpu_lut_words'] == 405 and x['cpu_gate_values'] == [0,1,0]
            assert x['emulated_window_reads'] == 0 and not x['hardware_latch_confirmed']
            words += x['cpu_lut_words']
        assert not r['reuse'] and not r['hardware_latch_confirmed'] and not r['camera_io']
        assert r['subsequent_uploads'] == 13 and r['cpu_words_refreshed'] == 5265 and r['last_ticket']==17
    p21 = receipt['parameter21']
    assert words == p21['initial_cpu_words'] == 9720
    assert p21['cpu_words'] == words+sum(r['cpu_words_refreshed'] for r in records)==41310
    assert p21['cpu_uploads'] == sum(r['last_ticket'] for r in records)==102
    model = sorted((json.loads(r['modeled_isp']) for r in props if 'modeled_isp' in r),
                   key=lambda x:x['channel'])
    assert model == receipt['software_sink'] == [dict(channel=i,issued=20,dropped_uploads=9,
        active_transitions=11,matched_bytes=17820,last_loss_recovered=True,
        hardware_latch_confirmed=False) for i in range(4)]
    check_recovery(data, activation, full)
    check_indirect(props, activation, full)
    limits = [r for r in props if 'persistent_restore_error' in r]
    assert limits == [dict(persistent_restore_error='-184', simulated_mount_left_writable='True')]
    assert sorted(int(p['interrupted_after_short_progress']) for p in props
                  if 'interrupted_after_short_progress' in p) == [-180,-103,-88]
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument('--junit', type=Path, help='Compare complete fresh pytest XML, junit_family=legacy')
    choice.add_argument('--fixtures', type=Path, help='Re-run using a directory of four existing 2.53 inputs')
    args = parser.parse_args()
    baseline = check()
    if args.junit:
        assert results(args.junit) == baseline, 'Fresh results differ from the recorded controls'
    if args.fixtures:
        env = os.environ.copy()
        for k in ('PYTEST_ADDOPTS','PYTEST_PLUGINS','PYTHONOPTIMIZE'):
            env.pop(k, None)
        for name, filename in [('CP','cpapp-b.bin'), ('AP','appFw.so'), ('N8','n8.img'), ('N15','n15.img')]:
            src = (args.fixtures/filename).resolve(strict=True)
            if not src.is_file():
                raise ValueError('Missing input '+filename)
            env['A7CR_NATIVE_'+name+'_SOURCE'] = str(src)
        env.update(A7CR_THUMB_ASSEMBLER='zig', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1')
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            env.update(ZIG_LOCAL_CACHE_DIR=str(temp/'local'), ZIG_GLOBAL_CACHE_DIR=str(temp/'global'))
            report = temp/'tests.xml'
            subprocess.run([sys.executable, '-B', '-m', 'pytest', '-p', 'no:cacheprovider', '-q',
                            '--tb=short', '-o', 'junit_family=legacy', '--junitxml='+str(report), *FILES],
                           cwd=ROOT, env=env, check=True)
            assert results(report) == baseline, 'Fresh results differ from the recorded controls'
    print(json.dumps(dict(offline_consistency=True, cases=len(baseline),
                          replayed=bool(args.fixtures), external_junit=bool(args.junit),
                          camera_io=False, installable=False, hardware_latch_confirmed=False,
                          exhaustive_video_coverage=False, dat_built=False)))


if __name__ == '__main__':
    main()

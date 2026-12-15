"""Check archived offline results and optionally local RC3 release assets.

Requires only Python 3.10+. This checks a fixed evidence set. It does not
re-run the emulator, attest to firmware installation or access a camera.
"""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
CANDIDATE = '54a8dc4807b90de6f465db12f32a321d96f77925'
STUDIO = 'c5f7a6005c05de6b303a0288039f427de999debb'
APPLIED = [1, 1, 0, 1, 1]
RESET = [6, 6, 0, 6, 6]


def require(ok, label):
    if not ok:
        raise ValueError(label)


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def check(evidence, *, app_dir=None):
    def record(name):
        doc = read(evidence/(name + '.json'))
        require(doc['camera_io'] is False, name + ' camera scope')
        for key in ('dat_built', 'installable', 'hardware_latch_confirmed', 'dat_release_allowed'):
            require(key not in doc or doc[key] is False, name + ' ' + key)
        return doc

    ci = record('final-ci')
    common = ci['common']
    require(ci['matching_test_cases_and_code'] is True and common['commit'] == CANDIDATE
            and ci['hardware_acceptance'] == 'pending', 'CI identity')
    require(set(ci['hosts']) == {'Darwin','Windows','Windows-comparison'}
            and ci['hosts']['Windows-comparison']['stderr_bytes'] == 0, 'CI variants')
    return check_replays(record, evidence, common, app_dir)


def check_replays(record, evidence, common, app_dir=None):
    codes = common['component_code_sha256']
    require(len(codes) == 16 and {'ack', 'startup', 'commit', 'absolute', 'recovery'} <= codes.keys(),
            'component identities')
    for name in ('profile21', 'reset-pair', 'six-ack-profile21', 'colour-schedule', 'upload-peers', 'late-peer'):
        item = record(name)
        require(item.get('component_code_sha256', item.get('code_sha256')) == codes
                and item.get('cp_sha256', item.get('source_cp_sha256')) == common['cp_sha256'],
                name + ' component mismatch')
    for name in ('ack-restart-review', 'irq-review'):
        audit = record(name)
        require(audit['source_commit'] == CANDIDATE and audit['offline_checks_passed'] is True
                and audit['input_cp_sha256'] == common['cp_sha256'], name)

    ap = record('ap-metadata-review')
    worker = ap['worker']
    require(ap['base_commit'] == CANDIDATE and ap['all_rejections_before_target_writes']
            and ap['revision_2_window_preserved_on_capability_3']
            and ap['ap_status_by_capability'] == {'1':[0,-90,-90], '2':[-90,0,-90], '3':[-90,0,0]},
            'AP compatibility')
    require(worker['base_code_sha256'] == worker['reviewed_code_sha256'] ==
            record('irq-review')['ap_code_sha256'] == record('colour-schedule')['ap_code_sha256'],
            'AP machine code')
    p = record('profile21')
    require(p['arithmetic']['case_count'] == 402 and p['arithmetic']['passed'], 'profile arithmetic')
    require([r['slot'] for r in p['comparisons']] == list(range(1,7)), 'slots')
    for r in p['comparisons']:
        require(r['parameter'] == 21 and r['domain'] == 1 and r['stages'] == APPLIED
                and r['published_epoch'] == 1 and r['consumer_output_matches_native_reference']
                and (r['gamma_bytes'],r['colour_bytes'],r['expanded_bytes']) == (2708,6652,1620),
                'profile slot '+str(r['slot']))
    faults = p['negative_controls']
    require(len(faults) == 8 and {r['fault'] for r in faults} ==
            {'revision2','matrix_selector','cc1_selector','matrix_data','cc1_data',
             'late_cc1','mixed_parameter','mixed_domain'}, 'profile negative controls')
    require(all(not r['first_eligible'] and r['recovery_status'] == RESET
                and r['published_epoch'] == 2 and r['apply_mask'] == 3 for r in faults),
            'whole native recovery')

    comparison = record('reset-pair')
    require(comparison['full_equal_after_matching_two_generations']
            and not comparison['relocation_or_masking'], 'paired control')
    normal, late, reset = record('colour-schedule')['cases']
    require(normal['published_epoch'] == 1 and normal['published_stages'] == APPLIED
            and late['initial_stages'] == APPLIED and reset['initial_stages'] == RESET,
            'preempted worker')
    require(late['published_epoch'] == reset['published_epoch'] == 2
            and late['published_stages'] == reset['published_stages'] == RESET, 'rebuild epoch')
    for field in ('gamma_sha256','colour_sha256','frame_sha256'):
        require(normal[field] != late[field] == reset[field], 'matched reset '+field)

    nine = record('six-ack-profile21')
    rows = nine['generations']
    require([r['published_epoch'] for r in rows] == [1,2,3,4,5,6,6,8,9]
            and rows[6]['invalid_pointer_injected'] and rows[6]['original_apply_bits'] == 0
            and rows[7]['stages'] == RESET and rows[8]['stages'] == APPLIED
            and rows[4]['expected_sha256'] == rows[8]['expected_sha256'], 'fault cycle')
    require(nine['active_direct_and_queued_reads'] == nine['refused_stale_reads'] == 175
            and nine['cpu_transfers'] == 36 and nine['native_cpu_memcpy_calls'] == 288, 'retained reads')
    receipt = record('receipt')
    require(receipt['cp_sha256'] == common['cp_sha256'] and receipt['contract'] == 3
            and len(set(receipt['entered_direct_callers'])) == 15
            and len(receipt['original_queued_callbacks']) == 10
            and receipt['rejected_stale_reads'] == 100 and receipt['original_cpu_memcpy_calls'] == 192,
            'video path')
    peers = record('upload-peers')
    require(len(peers['cases']) == 6 and peers['actual_handler_executions'] == 54
            and {tuple(r['delivery']) for r in peers['cases']} == set(itertools.permutations((1,2,3))),
            'peer order')
    def masks(order):
        values = [1]
        for cpu in order:
            values.append(values[-1] | (1 << cpu))
        return values
    for row in peers['cases']:
        order = row['delivery']
        require(row['masks'] == masks(order) and row['masks'][-1] == 15 and row['copies'] == 8
                and row['fresh_retry_ticket'] and row['same_epoch_reuse'], 'peer completion')
        require(len(row['interruptions']) == 3, 'failure controls')
        for i, failure in enumerate(row['interruptions']):
            require(failure['responding'] == order[:i] and failure['masks'] == masks(order[:i])
                    and failure['status'] == -41 and failure['copies'] == 0
                    and failure['receipt'] is False and failure['late_handler_left_response_clear'],
                    'incomplete peer response')
    independent = record('peers-review')
    require(independent['ok'] is True and independent['source_commit'] == CANDIDATE
            and independent['script_sha256'] == sha(evidence/'upload_peers.py')
            and independent['replay_sha256'] == sha(evidence/'upload-peers.json')
            and independent['component_code_sha256'] == codes
            and independent['independent_replay_byte_identical'], 'peer instruction review')
    delayed = record('late-peer')
    require(delayed['peer_entries'] == 18 and delayed['cpu_transfers'] == 6
            and len(delayed['cases']) == 3, 'overlapping peer control')
    for cpu, row in enumerate(delayed['cases'], 1):
        require(row['delayed_cpu'] == cpu and row['before_new_delivery'] == (15 ^ (1 << cpu))
                and row['old_handler_granted_credit'] is False and row['copies_after_fresh_delivery'] == 8
                and row['current_epoch'] == row['prior_epoch']+1, 'stale handler denial')
    alternate = record('alternate-paths')
    require(alternate['cp_sha256'] == common['cp_sha256']
            and alternate['mapped_to_video_specifications'] is False
            and alternate['shared_read_path']['last_main_refused_all_five']
            and [(r['residual_domain'],len(r['sites'])) for r in alternate['path_groups']]
            == [(3,3),(2,1),(1,1)], 'alternate paths')
    rerun = record('ap-tests')
    require(rerun['base_commit'] == CANDIDATE and rerun['previous_ap_cases'] == 183
            and rerun['changed_sources_sha256'] == ap['changed_files_sha256']
            and rerun['counts'] == dict(tests=184,failures=0,errors=0,skipped=0),
            'AP post-review tests')
    checked = 0
    if app_dir:
        assets = read(evidence.parent/'bin-studio/1.1.0-rc3/published-assets.json')['assets']
        require(len({x['name'] for x in assets}) == len(assets) == 9, 'asset list')
        for item in assets:
            name = item['name']
            require(re.fullmatch('[a-zA-Z0-9._-]+',name), 'asset name')
            path = app_dir/name
            require(path.is_file() and not path.is_symlink() and path.stat().st_size == item['size']
                    and 'sha256:'+sha(path) == item['digest'], name)
            checked += 1
        require(read(app_dir/'PUBLICATION.json')['source_commit'] == STUDIO, 'desktop version')
    return dict(evidence_consistent=True, candidate=CANDIDATE, components=len(codes),
                ci_cases_per_host=common['case_count'], checked_release_files=checked,
                camera_io=False, hardware_acceptance='pending', dat_release_allowed=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-dir', type=Path, help='Directory of all nine RC3 release assets')
    args = parser.parse_args()
    try:
        print(json.dumps(check(HERE, app_dir=args.app_dir), indent=2))
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        sys.exit('Evidence check failed: '+str(exc))

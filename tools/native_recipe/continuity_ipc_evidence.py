"""Read the R2 admission JUnit and optionally summarize offline reset traces.

This is an evidence reader. It never executes a fixture, exports payloads,
or treats a command path in a separate test as a reset-path observation.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def check_link(row, sdk):
    for key in ('platform_ipc', 'camera_io', 'full_cold_boot', 'hardware_ack',
                'task_returned', 'installable'):
        require(row[key] is False, 'unverified boundary: ' + key)
    for key in ('cp_transport_reader_task_same_cpu', 'same_ap_worker_publisher_transport_cpu',
                'host_transport', 'host_loader', 'host_clock', 'host_identity', 'synthetic_capability'):
        require(row[key] is True, 'unexpected fixture: ' + key)
    require(row['colour_entry_slices'] == 6 and row['reader_phase'] == 5, 'task entry')
    calls = row['calls']
    for key in ('ct_take', 'ho_choose', 'ho_enter'):
        require(calls.count(key) == 1, 'single entry: ' + key)
    for key in ('ct_in', 'ct_out', 'ci_receive', 'ci_sent'):
        require(calls.count(key) == 12, 'frame count: ' + key)
    last_ack = len(calls) - 1 - calls[::-1].index('ci_sent')
    require(last_ack < calls.index('ct_take') < calls.index('ho_choose') < calls.index('ho_enter'),
            'dispatch order')
    wire = row['transport']
    mode = wire['final_ack']
    require(wire['host_sockets'] == 'AF_UNIX/SOCK_DGRAM' and wire['nonblocking'] is True,
            'local transport type')
    require(wire['local_tx_released'] == 12 and mode in ('delivered', 'lost', 'late'),
            'sender did not retire all buffers')
    require(wire['ap_confirmed'] == (12 if mode == 'delivered' else 11) and
            wire['ap_transport_status'] == (5 if mode == 'delivered' else 8), 'AP receipt count')
    for key in ('frames', 'acks'):
        require(len(wire[key]) == len(set(wire[key])) == 12, 'duplicate wire data')
    suffix = {'delivered': ['ct_out', 'ct_in'], 'lost': ['ct_out', 'ct_tick'],
              'late': ['ct_out', 'ct_tick', 'ct_in']}[mode]
    require(wire['ap_calls'] == ['ct_init', 'ct_bind'] + ['ct_out', 'ct_in'] * 11 + suffix,
            'unexpected AP transport history')
    if sdk:
        require(row['old_receiver'] == [8, 0, 2, 0] and row['old_offer'] is False and
                row['old_host_thread_joined'] and row['old_worker_returned'] and
                row['old_retained_files'] and row['fresh_key'] and
                row['sdk_on_camera'] is False and row['host_provider'] is True and
                row['old_status'] == {'interrupt': -131, 'late': -203}[row['wake']],
                'old callback was not retired')
    oracle, frame = row['oracle'], row['frame']
    require(row['route'] == row['route_at_entry'] and row['parameter'] == oracle['parameter'],
            'route and source parameter')
    require(row['apply_bits'] == 3 and row['epoch'] == frame['epoch'] == 1 and
            frame['bytes'] == oracle['expanded_bytes'] == 1620 and
            frame['sha256'] == oracle['expanded_sha256'] and
            oracle['matrix_and_cc1_in_full_colour_bank'] is True and
            oracle['slot'] == 4, 'native recipe comparison failed')
    return dict(route=row['route'], parameter=row['parameter'], final_ack=mode,
                cumulative_receipts=wire['ap_confirmed'], sdk_wake=row.get('wake'),
                prior_status=row.get('old_status'), ap_code_sha256=row['ap_code_sha256'],
                cp_file_sha256=row['ap_output_sha256'], frame_sha256=frame['sha256'],
                gamma_sha256=oracle['gamma_sha256'], colour_sha256=oracle['colour_sha256'])


def inspect_junit(paths):
    linked, errors, cases, cp_codes = {}, Counter(), set(), set()
    for path in paths:
        root = ElementTree.parse(path)
        for case in root.iter('testcase'):
            if not case.get('classname', '').split('.')[-1].startswith('test_sd260_continuity_ipc'):
                continue
            name = case.get('name')
            require(name and name not in cases, 'missing or duplicate IPC case')
            cases.add(name)
            require(all(case.find(t) is None for t in ('error', 'failure', 'skipped')), name)
            props = [item for item in case.findall('properties/property')
                     if item.get('name', '').startswith('continuity_ipc')]
            require(len(props) == 1, 'missing or duplicated IPC results')
            p = props[0]
            row = json.loads(p.get('value'))
            if p.get('name') == 'continuity_ipc_fault':
                require(row['case'] == name and row['final_state'][:2] == [8, 0] and
                        row['task_started'] is False and row['camera_io'] is False and
                        row['platform_ipc'] is False and row['hardware_ack'] is False and
                        row['synthetic_manifest'] is True, 'invalid fault result')
                errors[row['final_state'][2]] += 1
                continue
            require(p.get('name') in ('continuity_ipc', 'continuity_ipc_sdk'), name)
            obs = check_link(row, p.get('name') == 'continuity_ipc_sdk')
            cp_codes.add((row['cp_code']['code_sha256'], row['cp_code']['bytes'], row['cp_state_bytes']))
            key = (obs['parameter'], obs['route'], obs['final_ack'], obs['sdk_wake'])
            require(key not in linked, 'repeated schedule')
            linked[key] = obs
    schedules = [(21, 1, 'delivered', None), (0, 1, 'lost', None), (21, 3, 'late', None),
                 (21, 1, 'delivered', 'interrupt'), (21, 1, 'delivered', 'late')]
    require(set(linked) == set(schedules) and len(cp_codes) == 1, 'missing linked session')
    require(len(cases) == 45 and errors == {1: 12, 2: 10, 3: 7, 4: 4, 5: 7},
            'incomplete negative controls')
    selected = [linked[key] for key in schedules]
    require(len(set(r['cp_file_sha256'] for r in selected)) == 1, 'different CP files selected')
    for key in ('gamma_sha256', 'colour_sha256', 'frame_sha256'):
        require(len(set(r[key] for r in selected if r['route'] == 1 and r['parameter'] == 21)) == 1,
                'SDK change altered route-one result: ' + key)
    code, size, state = cp_codes.pop()
    return dict(tests=len(cases), terminal_controls=sum(errors.values()),
                rejection_counts=dict(zip(('protocol', 'expired', 'reset', 'send', 'mismatch'),
                                          (errors[i] for i in range(1, 6)), strict=True)),
                cp_code_sha256=code, cp_code_bytes=size, cp_state_bytes=state, linked=selected)


def inspect_reset(path):
    """Count only directly sampled task and branch observations."""
    raw = path.read_bytes()
    record = json.loads(raw)
    require(record['hardware_acceptance'] == 'pending', 'unexpected device evidence')
    rows = record['service_trace']

    def at(pc, task=None):
        return [s for s in rows if s['pc'] == pc and (task is None or s['task'] == task)]

    waiting = sorted(s['task'] for s in at('0x56b728'))
    require(waiting == [193, 194, 198, 199], 'missing transport waiting tasks')
    for task in waiting:
        prefix = [s['pc'] for s in rows if s['task'] == task and
                  s['pc'] in ('0x56b71c', '0x56b720', '0x56b728')]
        require(prefix == ['0x56b71c', '0x56b720', '0x56b728'], 'receiver prefix changed')
    first, registration = at('0x4b6e10', 153), at('0x4b74a2', 153)
    require(len(first) == len(registration) == 1 and first[0]['n'] < registration[0]['n'],
            'task 153 entry or registration missing')
    require(max(s['n'] for s in at('0x56b728')) < first[0]['n'], 'task order changed')
    prior = at('0x56c45c', 195)
    require(prior, 'no precheck samples')
    require(not at('0x56c468') and not at('0x56b72c'), 'new transport activity needs review')
    ap_file = path.with_name('ap.json')
    if ap_file.is_file():
        ap = json.loads(ap_file.read_bytes())
        scenario = ap['case']
        require(scenario in ('activate', 'neutralize', 'absent', 'empty-card', 'retained') and
                ap['cp_sha256'] == record['sha256'] and ap['platform_ipc'] is False and
                ap['camera_io'] is False, 'unexpected AP or CP pairing')
        offer = ap['offer_sha256'] is not None
        require(offer == (scenario in ('activate', 'neutralize')) and
                ap['ap_status'] == (0 if offer else -130), 'unexpected AP decision')
        label = '260-' + scenario
    else:
        label = {
            '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c': '253',
            '1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943': '270',
        }[record['sha256']]
        offer = None
    return dict(label=label, cp_sha256=record['sha256'], trace_sha256=digest(raw),
                ap_offer_in_separate_run=offer, wait_tasks=waiting, wait_returns=0,
                sender_precheck_count=len(prior), sender_next_branch_count=0,
                task_entry_tick=first[0]['t'], registration_tick=registration[0]['t'])


def report(paths, traces):
    junit = inspect_junit(paths)
    result = dict(junit=junit, device_io=False, platform_ipc=False, independent_boot_loader=False,
                  full_cold_boot=False, hardware_acceptance='pending')
    if traces:
        rows = sorted((inspect_reset(path) for path in traces), key=lambda r: r['label'])
        labels = {r['label'] for r in rows}
        require(len(labels) == len(rows) and {'253', '260-activate', '270'} <= labels,
                'reset controls missing or repeated')
        current = next(r for r in rows if r['label'] == '260-activate')
        require(current['cp_sha256'] == junit['linked'][0]['cp_file_sha256'],
                'cold control did not use the same application bytes')
        result.update(separate_reset_observations=rows, same_continuous_boot=False)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('junit', type=Path, nargs='+')
    parser.add_argument('--cold', type=Path, nargs='+')
    args = parser.parse_args()
    print(json.dumps(report(args.junit, args.cold), indent=2, sort_keys=True))

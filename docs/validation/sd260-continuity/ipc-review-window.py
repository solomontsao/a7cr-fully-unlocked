"""Measure local wait/return boundaries in reset traces and optional controls.

The launcher and the large, local raw traces are not included. The script
parses the supplied observer as data, never imports it. Output is a table of
counts and model ticks, without paths, payloads or environmental metadata.
"""
import argparse
import ast
import json
import mmap
from pathlib import Path


RX_ENTER, RX_RETURN = 0x56B728, 0x56B72C
TX_WAIT, TX_NEXT, TX_BRANCH = 0x56C458, 0x56C45C, 0x56C468
WAIT, RETURN, CLEAR, CLEARED = 0xBEEFE8, 0xBEEFEC, 0xBEEFFE, 0xBEF002
EVENT_A, EVENT_B = 0xBEECE4, 0xBEEDD6
OBSERVED = {RX_ENTER, RX_RETURN, TX_WAIT, TX_NEXT, TX_BRANCH, WAIT, RETURN, CLEAR, CLEARED,
            EVENT_A, EVENT_A + 4, EVENT_B, EVENT_B + 4}
RECEIVERS = {193: 8, 194: 2, 198: 128, 199: 32}
SENDERS = {195: 512, 200: 4096}
CP_IDS = {
    '253': '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c',
    '260': '10896073acd6ca4289f743fbe3dc4783f36126ffc67487a6767408ba8cc4d8bf',
    '270': '1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943',
}
AUX = {196: (EVENT_A, 1024), 197: (EVENT_B, 2048),
       201: (EVENT_A, 8192), 202: (EVENT_B, 16384)}


def check_observer(path, label):
    # Confirm the selected entry and return probes are retained even when
    # less relevant services have reached their ordinary observation cap.
    tree = ast.parse(path.read_text(encoding='utf-8'))
    marks, = (ast.literal_eval(x.value) for x in ast.walk(tree) if isinstance(x, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == 'marks_ipc' for t in x.targets))
    fn, = (x for x in ast.walk(tree) if isinstance(x, ast.FunctionDef) and x.name == 'sample_ipc')
    guard = fn.body[0]
    assert isinstance(guard, ast.If) and isinstance(guard.body[0], ast.Return)
    assert isinstance(guard.test.op, ast.And)
    cap, whitelist = guard.test.values
    assert ast.unparse(cap) == 'len(timeline) > 16000'
    assert isinstance(whitelist.ops[0], ast.NotIn) and ast.unparse(whitelist.left) == 'a'
    assert OBSERVED <= set(marks) & set(ast.literal_eval(whitelist.comparators[0]))
    assert any(isinstance(node, ast.Call) and ast.unparse(node) == 'sample_ipc(a)'
               for node in ast.walk(tree))
    refs, = (ast.literal_eval(x.value) for x in ast.walk(tree) if isinstance(x, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == 'frame_times' for t in x.targets))
    assert len(refs) == (93 if label == 'baseline' else 551)
    plan = [ast.literal_eval(x.value) for x in ast.walk(tree) if isinstance(x, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == 'plan' for t in x.targets)]
    request = {'early': 490, 'late': 510}.get(label)
    assert plan == ([{request: ['message_still']}] if request else [])
    if request:
        observer, = (x for x in ast.walk(tree) if isinstance(x, ast.FunctionDef)
                     and x.name == 'ap_poll')
        gate = ast.unparse(observer.body[1].test)
        assert gate.startswith('ap_counts[hex(a)] > 2 and board.frame < 484 and ')
        assert 0x56c462 not in ast.literal_eval(observer.body[1].test.values[-1].comparators[0])
        assert 0x56c464 not in ast.literal_eval(observer.body[1].test.values[-1].comparators[0])
    return 16000, refs, request


def read_field(mapping, key, *, top=False):
    # Compact recorder output. Limit the diagnostic subset parsed in memory.
    token = b'"' + key.encode() + b'":'
    start = mapping.find(token)
    assert start >= 0 and ((top and start < 128) or mapping.rfind(token) == start)
    start += len(token)
    for shift in (12, 18, 22, 24, 26):
        block = mapping[start:start+(1 << shift)]
        try:
            value, _ = json.JSONDecoder().raw_decode(block.decode('ascii'))
            return value
        except json.JSONDecodeError:
            continue
    raise ValueError('Incomplete trace field: ' + key)


def local_probe(samples, calls, rows, request):
    """Compare sparse CP samples with the local request and scheduler events."""
    call, returned = calls
    assert call['stage'] == 'call' and returned['stage'] == 'returned'
    assert all(x['frame'] == request and x['op'] == 'message_still' for x in calls)
    assert returned['t'] >= call['t'] and int(returned['result'], 16) == 0
    assert all(a['i'] <= b['i'] and a['t'] <= b['t'] for a, b in zip(samples, samples[1:]))
    assert all(s['tx_ready'] == 0 and s['rx_active'] in ([0]*4, [1]*4) for s in samples)
    assert all(bool(s['egress_table']) == bool(s['egress']) for s in samples)
    req, = [s for s in samples if s['pc'] == call['entry'] and s['t'] == call['t']]
    assert req['frame'] == request and req['task'] == 156 and req['rx_active'] == [1]*4
    # The AP observer is filtered separately from the general timeline.
    # Only pair its explicit snapshots with nearby same-task observations.
    pre = [r for r in rows if r['task'] == 195 and int(r['pc'], 16) == TX_NEXT]
    sender = [s for s in samples if s['task'] == 195]
    kept = [i for i, e in enumerate(pre) if i < 2 or e['window'] >= 484]
    assert [int(s['pc'], 16) for s in sender] == [0x56c462, 0x56c464]*len(kept)
    offsets = []
    for j, i in enumerate(kept):
        a, b = sender[2*j:2*j+2]
        assert pre[i]['n'] < a['i'] < b['i']
        assert i+1 == len(pre) or b['i'] < pre[i+1]['n']
        assert pre[i]['window'] == a['frame'] == b['frame']
        assert pre[i]['t'] <= a['t'] and (i >= 2 or pre[i]['window'] == -1)
        assert all(pre[i][k] == a[k] == b[k] for k in ('core', 'sp', 'task'))
        assert b['i'] == a['i'] + 1 and b['r'][0] == 0 and a['t'] == b['t']
        offsets.append([a['t']-pre[i]['t'], a['i']-pre[i]['n'], b['i']-pre[i]['n']])
    after = sum(e['t'] > returned['t'] for e in pre)
    assert after == sum(pre[i]['t'] > returned['t'] for i in kept)
    assert len(pre) == after + sum(e['t'] < call['t'] for e in pre)
    assert (pre[-1]['t'] > returned['t']) == (pre[-1]['window'] > request) == bool(after)
    return dict(frame=request, task=req['task'], call_tick=call['t'], return_tick=returned['t'],
                local_result=int(returned['result'], 16), snapshot_count=len(samples),
                first_tick=samples[0]['t'], final_tick=samples[-1]['t'],
                through_call=sum(s['t'] <= call['t'] for s in samples),
                after_call_through_return=sum(call['t'] < s['t'] <= returned['t'] for s in samples),
                after_return=sum(s['t'] > returned['t'] for s in samples),
                zero_tx_ready=sum(s['tx_ready'] == 0 for s in samples),
                four_rx_active=sum(s['rx_active'] == [1]*4 for s in samples),
                nonempty_egress=sum(bool(s['egress']) for s in samples),
                tx_samples=len(sender), tx_paired_cycles=len(offsets),
                paired_cycles_after_return=after,
                tx_per_site_limit_before_frame_484=2,
                paired_tick_and_instruction_offsets=offsets,
                observed_precheck_cycles=len(pre), last_precheck_window=pre[-1]['window'],
                last_precheck_tick=pre[-1]['t'])


def observe(trace, runner, label, version='260', *, prefixes=None):
    cap, expected_refs, request = check_observer(runner, label)
    ap_path = trace.with_name('ap.json')
    offer = None
    if version == '260':
        ap = json.loads(ap_path.read_bytes())
        assert ap['case'] == 'activate' and ap['ap_status'] == 0 and ap['offer_sha256']
        assert ap['platform_ipc'] is False and ap['camera_io'] is False
        assert ap['cp_sha256'] == CP_IDS[version]
        offer = ap['offer_sha256']
    else:
        assert not ap_path.exists()
    with trace.open('rb') as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as src:
        assert src[:1] == b'{' and src[-3:].rstrip().endswith(b'}')
        assert read_field(src, 'ver', top=True) == version
        assert read_field(src, 'sha256', top=True) == CP_IDS[version]
        assert read_field(src, 'hardware_acceptance') == 'pending'
        pulses = read_field(src, 'pulses')
        rows = read_field(src, 'service_trace')
        refs = read_field(src, 'reference_ticks')
        end_tick = read_field(src, 'tick_now')
        timer = read_field(src, 'expiry')
        invalid = read_field(src, 'invalid')
        final_event = read_field(src, 'handoffs')[-1]['reason']
        horizon = src.find(b'"limit":"reference horizon","av_credit_only":') >= 0
        if request:
            assert read_field(src, 'synthetic_request')['local'] is True
            samples = read_field(src, 'ap_observed')
            calls = read_field(src, 'requests')
        else:
            assert src.find(b'"synthetic_request":') == -1
    assert refs == expected_refs
    # The emulator timer is outside the local AP delivery deadline.
    assert all(e['id'] == 424 and e['when'] >= e['deadline'] for e in timer)
    stopped_read = final_event == 'Invalid memory read (UC_ERR_READ_UNMAPPED)'
    stopped_write = final_event == 'Invalid memory write (UC_ERR_WRITE_UNMAPPED)'
    assert horizon + stopped_read + stopped_write == 1
    assert len(invalid) == stopped_read + stopped_write
    assert horizon == (end_tick >= refs[-1]) == (len(pulses) == len(refs)-1)
    assert pulses and [e['number'] for e in pulses] == list(range(len(pulses)))
    assert all(e['irq'] == 37 for e in pulses)
    assert len(rows) > cap and all(a['n'] <= b['n'] for a, b in zip(rows, rows[1:]))
    seen = [(n, e, int(e['pc'], 16)) for n, e in enumerate(rows)]
    assert not any(pc in (RX_RETURN, TX_BRANCH) for _, _, pc in seen)
    summary = dict(pulses=len(pulses), sent_pulses=sum(int(e['sent']) for e in pulses),
                   reached_reference_end=int(horizon), reference_end_tick=refs[-1],
                   model_read_stop=int(stopped_read), model_write_stop=int(stopped_write),
                   timer_11_events=len(timer),
                   final_model_tick=end_tick, reference_points=len(refs), timeline_records=len(rows),
                   ordinary_record_cap=cap, retained_markers=len(OBSERVED),
                   last_service_tick=rows[-1]['t'], last_service_window=rows[-1]['window'],
                   receiving_tasks=[], sending_tasks=[], additional_waits=[])
    for tid, mask in RECEIVERS.items():
        hits = [(e, pc) for _, e, pc in seen if e['task'] == tid and pc in OBSERVED]
        assert [pc for e, pc in hits] == [RX_ENTER, WAIT]
        wait = hits[1][0]
        assert wait['args'][:3] == [77, mask, 1] and int(wait['lr'], 16) == RX_RETURN + 1
        summary['receiving_tasks'].append(dict(task=tid, group=77, mask=mask, entry_tick=wait['t'],
                                               enters=1, returns=0))
    # Record these separately. They wait on the same event object, but
    # their masks differ and no complete ownership or release ABI follows.
    for tid, (site, mask) in AUX.items():
        hits = [(e, pc) for _, e, pc in seen if e['task'] == tid and pc in OBSERVED]
        assert [pc for e, pc in hits] == [site, WAIT]
        wait = hits[1][0]
        assert wait['args'][:3] == [77, mask, 1] and int(wait['lr'], 16) == site + 5
        summary['additional_waits'].append(dict(task=tid, group=77, mask=mask, entry_tick=wait['t'],
                                                enters=1, returns=0))
    for tid, mask in SENDERS.items():
        hits = [(i, e, pc) for i, e, pc in seen if e['task'] == tid and pc in OBSERVED]
        one = [TX_WAIT, WAIT, RETURN, CLEAR, CLEARED, TX_NEXT]
        n = sum(int(pc == TX_NEXT) for _, _, pc in hits)
        assert [pc for _, _, pc in hits] == one*n + one[:2]
        for _, e, pc in hits:
            if pc == WAIT:
                assert e['args'][:3] == [77, mask, 1] and int(e['lr'], 16) == TX_NEXT+1
            if pc == CLEAR:
                assert e['args'][:2] == [77, 0xffffffff ^ mask]
            if pc in (RETURN, CLEARED, TX_NEXT):
                assert e['args'][0] == 0
        tail = sum(int(i > cap and pc == TX_NEXT) for i, _, pc in hits)
        summary['sending_tasks'].append(dict(task=tid, group=77, mask=mask, waits=n+1,
                                             matched_local_returns=n, cleared=n,
                                             returns_after_cap=tail, next_branches=0))
    assert summary['sending_tasks'][0]['returns_after_cap'] > 0
    if request:
        summary['local_request'] = local_probe(samples, calls, rows, request)
        if prefixes is not None:
            # These two stimuli share the initial schedule. Verify by value,
            # without exporting the contents of the snapshots or raw traces.
            prefix = dict(pulses=[s for s in pulses if s['number'] < 490],
                          service=[s for s in rows if s['window'] < 490],
                          snapshots=[s for s in samples if s['frame'] < 490])
            assert len(prefix['pulses']) == 490
            if version in prefixes:
                previous, first = prefixes.pop(version)
                assert previous == prefix
                sizes = {k: len(v) for k, v in prefix.items()}
                first['shared_before_490'] = summary['shared_before_490'] = sizes
            else:
                prefixes[version] = prefix, summary
    return summary, offer


def verify_summary(tables):
    """Check public arithmetic and event masks without claiming a raw replay."""
    def numeric(x):
        if isinstance(x, dict):
            return all(numeric(v) for v in x.values())
        if isinstance(x, list):
            return all(numeric(v) for v in x)
        return type(x) is int and x >= 0

    assert numeric(tables) and set(tables) == {'baseline', 'extended', 'early', 'late'}
    assert len({'controls' in row for row in tables.values()}) == 1
    count = 0
    for label, case in tables.items():
        controls = case.get('controls', {})
        assert 'controls' not in case or set(controls) == {'253', '270'}
        request = {'early': 490, 'late': 510}.get(label)
        for version, row in {'260': case, **controls}.items():
            count += 1
            assert row['reference_points'] == (93 if label == 'baseline' else 551)
            assert row['last_service_window'] < row['pulses'] < row['reference_points']
            reached = row['reached_reference_end']
            assert reached + row['model_read_stop'] + row['model_write_stop'] == 1
            assert reached == int(row['final_model_tick'] >= row['reference_end_tick'])
            assert reached == int(row['pulses'] == row['reference_points'] - 1)
            assert row['timer_11_events'] == (11 if request else 0)
            assert row['sent_pulses'] == row['pulses'] and row['last_service_tick'] <= row['final_model_tick']
            assert row['timeline_records'] > row['ordinary_record_cap'] == 16000
            assert row['retained_markers'] == len(OBSERVED)
            for key, masks in (('receiving_tasks', RECEIVERS), ('sending_tasks', SENDERS),
                               ('additional_waits', {k: v[1] for k, v in AUX.items()})):
                assert [s['task'] for s in row[key]] == list(masks)
                for event in row[key]:
                    assert event['group'] == 77 and event['mask'] == masks[event['task']]
                    if key == 'sending_tasks':
                        n = event['matched_local_returns']
                        assert event['waits'] == n+1 and event['cleared'] == n and not event['next_branches']
                        assert event['returns_after_cap'] <= n
                        assert (event['returns_after_cap'] > 0 if event['task'] == 195 else n == 0)
                    else:
                        assert event['enters'] == 1 and event['returns'] == 0
            if not request:
                assert 'local_request' not in row and 'shared_before_490' not in row
                continue
            probe = row['local_request']
            assert probe['task'] == 156 and probe['frame'] == request < row['pulses']
            assert not probe['local_result'] and probe['call_tick'] <= probe['return_tick']
            if probe['paired_cycles_after_return']:
                assert probe['last_precheck_window'] > request
                assert probe['last_precheck_tick'] > probe['return_tick']
            else:
                assert probe['last_precheck_window'] < request
                assert probe['last_precheck_tick'] < probe['call_tick']
            assert probe['return_tick'] <= probe['final_tick'] <= row['final_model_tick']
            n = probe['snapshot_count']
            assert probe['through_call'] + probe['after_call_through_return'] + probe['after_return'] == n
            assert probe['zero_tx_ready'] == n >= max(probe['four_rx_active'], probe['nonempty_egress'])
            assert probe['observed_precheck_cycles'] == row['sending_tasks'][0]['cleared']
            pairs = probe['tx_paired_cycles']
            assert probe['tx_per_site_limit_before_frame_484'] == 2
            assert pairs == 2 + probe['paired_cycles_after_return'] and probe['tx_samples'] == 2 * pairs
            offsets = probe['paired_tick_and_instruction_offsets']
            assert len(offsets) == pairs and all(o == [1, 191, 192] for o in offsets)
            assert probe['return_tick'] - probe['call_tick'] == 8
            other = tables['late' if label == 'early' else 'early']
            mate = other if version == '260' else other['controls'][version]
            prefix = row['shared_before_490']
            assert prefix == mate['shared_before_490'] and prefix['pulses'] == 490
            assert prefix['service'] <= row['timeline_records'] and prefix['snapshots'] <= probe['through_call']
    return count


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Enabled assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--case', nargs=3, action='append', metavar=('LABEL', 'TRACE', 'OBSERVER'))
    mode.add_argument('--summary', type=Path, help='Check public table consistency only')
    parser.add_argument('--compare', nargs=3, action='append', default=[],
                        metavar=('LABEL', 'TRACE_253', 'TRACE_270'))
    args = parser.parse_args()
    if args.summary:
        assert not args.compare
        count = verify_summary(json.loads(args.summary.read_bytes()))
        print(json.dumps(dict(tables_checked=count, raw_traces_read=0, camera_io=0)))
        raise SystemExit(0)
    rows = {}
    match = set()
    runners = {}
    prefixes = {}
    for label, trace, runner in args.case:
        assert label in ('baseline', 'extended', 'early', 'late') and label not in rows
        runners[label] = Path(runner)
        rows[label], offer = observe(Path(trace), runners[label], label, prefixes=prefixes)
        match.add(offer)
    assert len(match) == 1
    for label, older, newer in args.compare:
        assert label in rows and 'controls' not in rows[label]
        rows[label]['controls'] = {
            version: observe(Path(trace), runners[label], label, version, prefixes=prefixes)[0]
            for version, trace in (('253', older), ('270', newer))
        }
    if len(rows) == 4 and (not args.compare or len(args.compare) == 4):
        verify_summary(rows)
    print(json.dumps(rows, indent=2, sort_keys=True))

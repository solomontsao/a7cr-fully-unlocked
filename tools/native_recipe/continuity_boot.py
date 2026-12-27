"""Audit one continuous colour-processor trace, without running camera code.

Only the small numeric projection is shareable. The raw recordings and board
model are private test inputs. Replaying application components separately is
not a substitute for an end-to-end boot. All results are diagnostic only.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct

CP = {
    '253': '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c',
    '270': '1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943',
    'active': '10896073acd6ca4289f743fbe3dc4783f36126ffc67487a6767408ba8cc4d8bf',
    'neutral': '962accadb2d4dfcc4f4a59d33df56a6afad12589b4d3b65d71a3bf27d49b780a',
}
JOINT = {
    'active': '3813690ed23d1529d9758c07d39196e1e7ab80b411f2e3a1a0b1cf10340e7ff0',
    'neutral': '9727f3d13eec708f54556f158ef545b2289f466a37b29646a6d53337203eb697',
}
BRIDGE = {
    'ipccode': 'e598803adac6496509fafed14aee082f165312aefaaade9bf7b687a294417f03',
    'ispcode': '59bd86d47a5227380dd1c0c62417e1c438fdfae98c5901f4671c8048848b63b6',
    'ack': 'b9247b18bceb0ff531f3791e6decff64deab57f06b7f2d3a931237b0fb63858c',
}
AP = {'routing': 'b200b3677ce524e787912432439ce8ab62088848fee6be51aac20b9640321d34',
      'sdk': 'eeeaf96b29fe5da916a952abf1b4b266d8070da774ecb1a74953f720479cfd78'}
PROFILE = 'c32cc41cf9b9b899a067ce60b9eab72c2feb9e76caa06b50d9b97c65f79b8e28'
ACTIVE = 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3'
NEUTRAL = '30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e'
CASES = {
    'activate': ('neutral', 'active', True, ACTIVE),
    'neutralize': ('active', 'neutral', True, NEUTRAL),
    'empty-card': ('neutral', 'neutral', True, None),
    'retained': ('active', 'active', True, None),
    'absent': ('active', 'active', False, None),
}
POST = ('0x4dd5f8', '0x4dd65c', '0x4dd660', '0x4dd66c')
CHECKS = ('0x4b2db0', '0x4b2db4')
SOURCE = '0x111d48'
GATES = ('0x4b6e10', '0xb2df9e', '0x8c6ff6', '0x74c508', '0xadb132', '0x4b74a2')


def require(ok, why):
    if not ok:
        raise ValueError(why)


def integer(x):
    if type(x) is str:
        x = int(x, 0)
    require(type(x) is int, 'Invalid trace number')
    return x


def digest(data):
    return sha256(data).hexdigest()


def record_hash(data):
    return digest(json.dumps(data, sort_keys=True, separators=(',', ':')).encode('ascii'))


def ap_choice(ap, cp):
    case = ap['case']
    before, after, present, raw = CASES[case]
    require(ap['sd_present'] is present and ap['input_sha256'] == raw, 'Wrong SD condition')
    pins = JOINT if cp in JOINT.values() else CP
    require(ap['initial_sha256'] == pins[before] and ap['cp_sha256'] == pins[after] == cp,
            'AP and CP bytes differ')
    require(ap['ap_sha256'] in AP.values() and ap['returned'] is True and ap['volume_ro'] is True
            and ap['camera_io'] is False and ap['synthetic_capability'] is True
            and ap['platform_ipc'] is False and ap['installed'] is False
            and ap['hardware_acceptance'] == 'pending', 'AP provenance')
    facts = [ap[x] for x in ('ap_status', 'open_attempts', 'scans', 'virtual_wait_ms', 'writes')]
    expected = [0, 1, 1, 0, 1] if raw else [-130, 806, 31, 30000, 0]
    require(all(type(i) is int for i in facts) and facts == expected, 'AP read or write history')
    offer = ap['offer_sha256']
    require((type(offer) is str and len(offer) == 64) if raw else offer is None, 'Unexpected AP offer')
    return 'offered' if raw else 'withheld-separate-file-replay'


def valid_sha(value):
    return type(value) is str and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def validate_wire(wire, how):
    require(how in ('delivered', 'lost', 'late'), 'ACK scenario')
    terminal = {'delivered': ['ct_in'], 'lost': ['ct_tick'], 'late': ['ct_tick', 'ct_in']}[how]
    calls = ['ct_init','ct_bind'] + ['ct_out','ct_in']*11 + ['ct_out'] + terminal
    require(wire['ap_calls'] == calls and wire['final_ack'] == how, 'ACK sequence')
    require(wire['host_sockets'] == 'AF_UNIX/SOCK_DGRAM' and wire['nonblocking'] is True,
            'Missing host transport')
    require(wire['local_tx_released'] == 12 and
            (wire['ap_confirmed'], wire['ap_transport_status']) ==
            ((12,5) if how == 'delivered' else (11,8)), 'Incorrect sender ownership')
    for name in ('frames', 'acks'):
        data = wire[name]
        require(type(data) is list and len(data) == 12 and all(map(valid_sha, data))
                and len(set(data)) == 12, 'Part records')


def validate_ipc_calls(calls):
    expected = ['ci_begin','ct_init'] + ['ci_receive','ci_tick','ct_in',
                'ct_out','ci_sent','ci_tick'] * 12
    require(calls == expected + ['ct_take','ci_claim','ci_tick','ho_choose',
                                 'ci_loaded','ci_tick','ho_enter'], 'Receiver event sequence')


def grant(approval, how, cp, raw):
    require(approval['approved'] == 0x108000 and approval['cp_sha256'] == cp
            and approval['raw'] == raw and approval['original_file_exact'] is True
            and approval['file_offer'] == approval['manifest'] and valid_sha(approval['manifest']),
            'File readback or reset entry')
    for key in ('host_register_reset', 'host_loader', 'same_evaluator', 'port_missing'):
        require(approval[key] is True, 'Missing reset precondition')
    for key in ('platform_ipc', 'physical_acceptance', 'camera_io', 'installable'):
        require(approval[key] is False, 'Incorrect physical claim')
    for key, pin in BRIDGE.items():
        require(approval[key] == pin, 'Control code mismatch')
    validate_wire(approval['transport'], how)
    validate_ipc_calls(approval['calls'])


def after_grant(approval, check, ap):
    require(check['independent_provider'] is False and check['controller_touched'] is False,
            'Inspect modified controller')
    if 'packet_sha256' not in approval:
        require(check == dict(receiver_unchanged=True, independent_provider=False,
                              controller_touched=False), 'Invalid header control')
        return 'header'
    require(approval['packet_sha256'] == ap['offer_sha256'] and
            [approval[k] for k in ('packet_bytes','manifest_bytes','state_bytes')] ==
            [2688,2676,5456], 'Packet or state range')
    require(check['state_after'] == approval['state_before'] and valid_sha(check['state_after'])
            and check['full_state_unchanged'] is True and check['packet_exact'] is True
            and check['receiver_header_unchanged'] is True, 'Post-reset mismatch')
    return 'full'


def post_rows(records):
    rows = []
    pending = []
    for item in records:
        if item['pc'] not in POST:
            continue
        require(item['pc'] == POST[len(pending)], 'Incomplete or nested POST')
        if pending:
            require(pending[-1]['task'] == item['task'] and pending[-1]['i'] < item['i'],
                    'POST sender or order')
        pending.append(item)
        if len(pending) < 2:
            continue
        start, test = pending[:2]
        requested, seen = integer(start['r'][0]), integer(test['r'][1])
        require(requested == integer(test['r'][9]), 'POST argument changed')
        matched = requested == seen
        if matched and len(pending) < 4:
            continue
        require(len(pending) == (4 if matched else 2), 'POST branch')
        rows.append([start['frame'], start['t'], start['i'], requested, seen, start['pub'], matched])
        pending.clear()
    require(not pending, 'POST tail incomplete')
    return rows


def sources(records, state):
    events, held = [], 0
    for change in records:
        if change['addr'] != SOURCE:
            continue
        prev, value = integer(change['old']), integer(change['value'])
        require(prev == held and change['n'] == 4, 'Unobserved source change')
        if held:
            require(value == 0 and change['i'] > events[-1][2], 'Source replaced without return')
            events[-1].extend((change['frame'], change['t'], change['i']))
        else:
            require(value == len(events)+1 and (not events or change['i'] > events[-1][5]),
                    'Out of order source issue')
            events.append([change['frame'], change['t'], change['i']])
        held = value
    require((len(events), held) == tuple(state[17:19]), 'Source tail mismatch')
    return events


def checks(records):
    # Compare only the elements selected by each actual comparison mask.
    rows = []
    for e in records:
        if e['pc'] not in CHECKS or 'sync' not in e:
            continue
        mask = integer(e['lr'])
        if not 0x8000 <= mask <= 0xffff:
            continue
        x, y = e['sync']
        differences = [[i, a, b] for i, (a, b) in enumerate(zip(x, y, strict=True))
                       if mask & (1 << i) and a != b]
        require(bool(differences) == (e['pc'] == CHECKS[1]), 'Different comparison outcome')
        if differences:
            i, a, b = differences[0]
            require([integer(q) for q in e['r'][1:4]] == [b, i, a], 'Wrong first mismatch')
        rows.append([e['frame'], hex(mask), differences])
    return rows


def extract(path):
    """Read a single original trace and its sibling state dump. No stitching."""
    path = Path(path)
    raw = path.read_bytes()
    sha = digest(raw)
    r = json.loads(raw)
    del raw
    v = r['ver']
    require(v in ('253', '260', '270') and r['order'] == '0123' and r['observing'] is True
            and r['hardware_acceptance'] == 'pending' and r['backup']['sha256'] == PROFILE,
            'Incorrect reference or scope')
    name = 'spaced-' + v + '-0123-trace'
    require(path.stem == name and r['state_file'] == name + '-state.bin', 'Trace/state pair')
    data = path.with_name(name + '-state.bin').read_bytes()
    require(len(data) == 768 and digest(data) == r['state_sha256'], 'State differs from trace')
    final = struct.unpack('<192I', data)
    require(final[188] == r['at_111ff0'], 'Startup state')
    ap = None
    if v == '260':
        ap = json.loads(path.with_name('ap.json').read_bytes())
        disposition = ap_choice(ap, r['sha256'])
    else:
        require(r['sha256'] == CP[v], 'Control input')
        disposition = 'archived-control'
    approval = check = None
    if r['sha256'] in JOINT.values():
        approval = json.loads(path.with_name('approval.json').read_bytes())
        check = json.loads(path.with_name('final.json').read_bytes())
        require(ap['ap_sha256'] == AP['sdk'] and disposition == 'offered', 'Missing AP approval')
        grant(approval, approval['transport']['final_ack'], r['sha256'], ap['input_sha256'])
        after_grant(approval, check, ap)
    controls = [x for x in r['gates'] if x['pc'] != '0x126100']
    require(tuple(x['pc'] for x in controls) == GATES, 'Missing startup entry')
    require([x['start'] for x in controls] == ([0]*6 if v == '253' else list(range(6))),
            'Startup out of order')
    total = Counter(r['imaging_counts'])
    samples = r['imaging']
    observed = Counter(x['pc'] for x in samples)
    require(all(observed[p] == total[p] for p in POST + CHECKS), 'Missing POST or sync samples')
    changes = r['descriptor_changes']
    written = Counter(x['pc']+'/'+x['addr'] for x in changes if x['addr'] == SOURCE)
    require(written == Counter({k: n for k, n in r['change_counts'].items()
                               if k.endswith('/'+SOURCE)}), 'Truncated ownership trace')
    post, sync = post_rows(samples), checks(samples)
    intervals = sources(changes, final) if v != '253' else []
    require(len(post) == total[POST[0]] and sum(item[-1] for item in post) == total[POST[2]],
            'POST coverage')
    require(len(r['cpu_final']) == len(r['instructions']) == len(r['instruction_address_sha256']) == 4,
            'Four contexts required')
    windows = r['lab']['windows']
    for w in windows:
        state = struct.unpack('<192I', bytes.fromhex(w['state']))
        require(state[:4] == tuple(map(integer, w['live'])) and state[109] == integer(w['pub'][13]),
                'Inconsistent checkpoint')
    enters = [i[0] for i in post if not i[-1]]
    pending = sum(len(x) == 3 for x in intervals)
    if v in ('260','270'):
        require(not any(a['pub'] or integer(a['life'][1]) or integer(a['life'][2]) for a in samples),
                'New managed admission observed, inspect the original run')
        require((final[188], final[1], final[2], final[109], final[144], final[145]) == (6,0,0,0,1,0)
                and not any(w['census']['open'] for w in windows), 'New pool or admission state')
    faults = [dict(core=x['core'], pc=x['pc'], address=x['at'], bytes=x['size']) for x in r['invalid']]
    frames = [x['number'] for x in r['pulses']]
    require(frames == list(range(len(frames))) and all(x['sent'] for x in r['pulses']), 'Pulse gap')
    procedure = r['lab']['procedure']
    requests = r['lab']['requests']
    require(procedure in ('unstimulated','message_still','message_movie'), 'Unknown local stimulus')
    require((not requests) if procedure == 'unstimulated' else
            ([x['stage'] for x in requests] == ['call','returned'] and requests[1]['result']=='0x0'),
            'Local message handling')
    return dict(version=v, cp_sha256=r['sha256'], trace_sha256=sha, state_sha256=digest(data),
                approval=approval, after_reset=check,
                offer=disposition, ap=ap, pulses=len(frames), tick_end=r['tick_now'],
                quanta=r['quantum'], procedure=procedure,
                local_request_at=requests[0]['frame'] if requests else None,
                contexts=r['instruction_address_sha256'], instructions=r['instructions'],
                end=r.get('limit','guest-stop'), faults=faults, gate_before=[x['start'] for x in controls],
                gate_end=final[188], pool_open_samples=sum(bool(w['census']['open']) for w in windows),
                checkpoints=len(windows), post_enter=len(post), post_match=total[POST[2]],
                post_rejected_frames=enters, post_evidence=record_hash(post),
                issued=len(intervals), returned=len(intervals)-pending,
                pending_at_end=pending, lease_evidence=record_hash(intervals),
                admission_serial=final[1] if v!='253' else None,
                publication_epoch=final[109] if v!='253' else None,
                sync_first=dict(Counter(f'{mask}/{d[0][0]}/{d[0][1]}/{d[0][2]}' for _, mask,d in sync if d)),
                sync_evidence=record_hash(sync), host_file_replay=True,
                platform_ipc=False, isp_latch=False, full_boot=False, camera_io=False)

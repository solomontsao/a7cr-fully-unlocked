"""Extract and verify a bounded task-99 trace without a board or emulator.

The source capture limits ordinary service events to 16,001 rows. Transport
checkpoints continue after that limit. A task returning to the receive call
does not prove anything about remote delivery or the lifetime of referenced
camera data. Only the 28-byte queue record is passed by value.
"""
from __future__ import annotations

from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
from xml.etree.ElementTree import ParseError
import zlib


SAMPLES = {
    'control-253': ('253', '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c'),
    'control-270': ('270', '1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943'),
    'cold-260': ('260', '10896073acd6ca4289f743fbe3dc4783f36126ffc67487a6767408ba8cc4d8bf'),
    'profile-260': ('260', '10896073acd6ca4289f743fbe3dc4783f36126ffc67487a6767408ba8cc4d8bf'),
    'joint-260': ('260', '3813690ed23d1529d9758c07d39196e1e7ab80b411f2e3a1a0b1cf10340e7ff0'),
}
ARCHIVE = 'video-queue34.json.gz'
SUMMARY = 'video-queue34-summary.json'
CAP = 16001
TASK, QUEUE, OBJECT = 99, 34, 0x18B6E48
DESC, STACK, SP = 0xEB1E50, 0x2BC9000, 0x2BC8FB0
START, WAIT, SEND, SENT = 0x5F5B38, 0x5EDBB0, 0x5ECD9C, 0x51016A
RECEIVED, CALL, RETURN = 0x510272, 0x5102B4, 0x5102B6
INDIRECT, FUNCTION, DATA = 0x870A91, 0x3BC65D, 0x18BC110
BODY = [INDIRECT, 0, FUNCTION, 0, 0, DATA, 0]
PARENT_WRAPPERS = {'253': (INDIRECT, INDIRECT), '270': (0x126B89, 0x10D1EF),
                   '260': (0x126BC5, 0x10D1EF)}
PORTS = ('0x56c458', '0x56c45c', '0x56c468', '0x56b728', '0x56b72c')
LIMITS = dict(camera_io=False, platform_ipc=False, hardware_receipt=False,
              full_trace=False, physical_multicore=False, installable=False)


def require(ok, why):
    if not ok:
        raise ValueError('task 99: ' + why)


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def extract(path: Path):
    """Select task 99, queue 34, paired send returns and matching object registers."""
    raw = path.read_bytes()
    doc = json.loads(raw)
    timeline = doc['service_trace']
    details = doc['lab']['pts']
    require(len(timeline) >= CAP and len(details) == 2500, 'capture policy')
    records, next_send, origins = [], False, []
    for i, e in enumerate(timeline):
        pc = int(e['pc'], 16)
        sending = pc == SEND and e['args'][0] == QUEUE
        receiving = pc == WAIT and e['args'][0] == QUEUE
        if sending:
            # Match the latest parent callback to an actual send on queue
            # 60. Retain its independent ABI arguments and both payloads.
            k = next((k for k in range(i-1, -1, -1)
                      if timeline[k]['task'] == 147 and timeline[k]['pc'] == '0x510272'), None)
            require(k is not None, 'missing parent receipt')
            pos = next((p for p in range(k-1, -1, -1) if timeline[p]['pc'] == '0x5ecd9c' and
                        timeline[p].get('words') == timeline[k]['words']), None)
            require(pos is not None, 'missing parent sender')
            origin = []
            for idx in (pos, pos+1, k, k+1):
                src = timeline[idx]
                origin.append([idx, src['n'], src['task'], src['core'], int(src['pc'], 16),
                               src['args'], src.get('words', [])])
            origins.append(origin)
        if e['task'] == TASK or sending or receiving or next_send:
            require(i < CAP, 'late ordinary event')
            records.append([i, e['n'], e['t'], e['window'], e['task'], e['core'],
                            pc, int(e['lr'], 16), int(e['sp'], 16), e['args'], e.get('words', []),
                            e.get('desc', 0)])
        next_send = sending
    points = []
    for e in details:
        pc = int(e['pc'], 16)
        if pc not in (0x510166, SENT, RECEIVED, CALL, RETURN):
            continue
        register = 9 if pc in (0x510166, SENT) else 4
        obj = int(e['r'][register], 16)
        if obj == OBJECT or [int(x, 16) for x in e['body']] == BODY:
            points.append([e['i'], pc, register, obj, int(e['tcb'][0], 16),
                           [int(x, 16) for x in e['body']]])
    counters = Counter(e['pc'] for e in timeline)
    parents = [[i, r['words']] for i, r in enumerate(timeline[:CAP]) if r['task'] == 147 and
               r['pc'] == '0x510272' and r['words'][2] == 0x4DA0D9]
    analog = Counter(r[3] for r in doc['mmio']['adc_irq'])
    return dict(version=doc['ver'], cp_sha256=doc['sha256'], capture_sha256=sha(raw),
                services_sha256=sha(encode(timeline)), procedure=doc['lab']['procedure'],
                acceptance=doc['hardware_acceptance'], cutoff_window=timeline[CAP-1]['window'],
                records=records, points=points, origins=origins, parents=parents,
                adc=[[k, analog[k]] for k in sorted(analog)], checkpoints=[counters[p] for p in PORTS])


def check_origins(sample):
    version = sample['version']
    require(len(sample['origins']) == 42, 'parent count')
    previous = pair = -1
    gaps = []
    parents = sample['parents']
    require(len(parents) == (85 if version == '253' else 84), 'other parent invocations')
    require(all(type(r[0]) is int and 0 <= r[0] < CAP and len(r[1]) == 7
                and all(type(v) is int for v in r[1]) for r in parents), 'parent data')
    require(all(x[0] < y[0] for x, y in zip(parents, parents[1:])), 'parent ordering')
    used = set()
    for i, origin in enumerate(sample['origins']):
        target = sample['records'][2+6*i]
        require(len(origin) == 4, 'parent events')
        for row in origin:
            require(len(row) == 7 and len(row[5]) == 4 and
                    all(type(v) is int for v in (*row[:5], *row[5], *row[6])), 'parent ABI')
        sent, ack, received, call = origin
        for col in (0, 1):
            require(sent[col] < ack[col] < received[col] < call[col] < target[col], 'parent order')
        require(sent[0]+1 == ack[0] and received[0]+1 == call[0] and sent[0] > previous,
                'parent pairing')
        if i:
            last_wait = sample['records'][2+6*i-1]
            require(last_wait[0] < sent[0] and last_wait[1] < sent[1],
                    'next origin before previous callback retirement')
            gaps.append(sent[1]-last_wait[1])
        previous = target[0]
        require(sent[2:5] == [0, 0, SEND] and sent[5][0] == 60 and sent[5][2] == 28,
                'queue 60 arguments')
        require(ack[2:5] == [0, 0, SENT] and ack[5][0] == 0 and ack[6] == [], 'queue 60 result')
        require(received[2:5] == [147, 2, RECEIVED] and received[5][0] == 28, 'parent receiver')
        require([received[0], received[6]] in parents, 'parent call inventory')
        used.add(received[0])
        require(len(sent[6]) == 7 and received[6] == sent[6], 'parent body')
        wrapper = PARENT_WRAPPERS[version][i % 2]
        tick, epoch = sent[6][5:]
        if i % 2 == 0:
            require(tick & 255 == 0 and tick > pair, 'new pulse pair')
            pair = tick
        require(epoch == (0 if version == '253' else i//2 + 1), 'parent epoch')
        require(sent[6] == [wrapper, 0, 0x4DA0D9, 0 if version == '253' else 3*(i % 2),
                            0, pair + 2*(i % 2), epoch], 'parent wrapper or tick')
        require(call[2:5] == [147, 2, CALL] and call[5] == [0x2C3BFB4, tick, epoch, wrapper]
                and call[6] == [], 'parent indirect call')
    remaining = Counter(words[5] & 255 for idx, words in parents if idx not in used)
    wanted = {1:21, 3:21}
    if version == '253':
        wanted[0] = 1
    require(remaining == wanted, 'unpaired parent inventory')
    return gaps


def check_sample(name, sample):
    require(set(sample) == {'version', 'cp_sha256', 'capture_sha256', 'services_sha256',
                            'procedure', 'acceptance', 'cutoff_window', 'records', 'points', 'origins',
                            'parents', 'adc', 'checkpoints'}, 'sample keys')
    require(encode(sample['adc']) == b'[[426,322]]', 'analogue input fixture')
    require((sample['version'], sample['cp_sha256']) == SAMPLES[name], 'image identity')
    require(sample['procedure'] == 'unstimulated' and sample['acceptance'] == 'pending', 'scope')
    for field in ('capture_sha256', 'services_sha256'):
        d = sample[field]
        require(type(d) is str and len(d) == 64 and not set(d)-set('0123456789abcdef'), field)
    require(type(sample['cutoff_window']) is int and sample['cutoff_window'] >= 0, 'cutoff')
    stream = sample['records']
    require(len(stream) == 2 + 42*6, 'event count')
    gaps = check_origins(sample)
    last, count = (-1, -1, -1, -1), 0
    for event in stream:
        i, n, t, w, tid, core, pc, lr, sp, args, words, desc = event
        require(all(type(v) is int for v in (*event[:9], *args, *words, desc)), 'integer fields')
        require(last[0] < i < CAP and n > last[1] and t >= last[2] and
                last[3] <= w <= sample['cutoff_window'], 'event order')
        require(len(args) == 4, 'ABI')
        last = i, n, t, w
        if pc in (SEND, SENT):
            require((tid, core) == (147, 2), 'sender identity')
        else:
            require((tid, core) == (TASK, 3) and sp == (STACK if pc == START else SP), 'receiver')
        require(words == (BODY if pc in (SEND, RECEIVED) else []), 'record payload')
        require(desc == (DESC if pc == START else 0), 'task descriptor')
    start, waiter = stream[:2]
    require(start[6] == START and start[9][:3] == [0, 0xB43401, DESC], 'task startup')
    require(waiter[6] == WAIT and waiter[9][:3] == [QUEUE, SP+4, 0xFFFFFFFF], 'initial wait')
    points = sample['points']
    detailed = 11 if name == 'control-253' else 10
    require(len(points) == 5*detailed, 'object detail count')
    for k in range(2, len(stream), 6):
        rows = stream[k:k+6]
        require([r[6] for r in rows] == [SEND, SENT, RECEIVED, CALL, RETURN, WAIT], 'task order')
        send, sent, got, call, done, wait = rows
        require(send[7] == 0x51016B and send[9][:3] == [QUEUE, send[8]+16, 28], 'sender args')
        require(sent[0] == send[0]+1 and sent[8] == send[8] and sent[9][0] == 0, 'send result')
        require(got[9][0] == 28 and got[10] == send[10], 'receive contents')
        require(call[9] == [SP+4, DATA, 0, INDIRECT], 'indirect call')
        require(done[7] == 0x3BC6BD and done[9][:2] == [0x1B14FBA, 0], 'callback return')
        require(wait[7] == 0x510273 and wait[9][:3] == [QUEUE, SP+4, 0xFFFFFFFF], 'next wait')
        # Cross-match two distinct native observers by instruction ordinal.
        # The sender wrapper is observed one instruction before kernel entry.
        if count < detailed:
            for index, r in enumerate(rows[:5]):
                sender = index < 2
                task = 147 if sender else TASK
                tcb = 0x1B21CC4 + 88*(task-1)
                expected = [r[1] - int(index == 0), 0x510166 if index == 0 else r[6],
                            9 if sender else 4, OBJECT, tcb, BODY]
                require(encode(points[5*count+index]) == encode(expected), 'object cross-check')
        count += 1
    tx_wait, tx_resume, tx_forward, rx_wait, rx_resume = sample['checkpoints']
    require(all(type(n) is int for n in sample['checkpoints']), 'checkpoint counters')
    require(tx_wait == tx_resume+2 and tx_resume > 0 and rx_wait == 4 and
            tx_forward == rx_resume == 0, 'transport boundary')
    return dict(cp_sha256=sample['cp_sha256'], capture_sha256=sample['capture_sha256'],
                services_sha256=sample['services_sha256'], cutoff_window=sample['cutoff_window'],
                events_sha256=sha(encode(stream)), sends=count, send_successes=count,
                receives=count, callbacks_returned=count, wait_calls=count+1,
                parent_queue=60, parent_pairs=count//2, origins_sha256=sha(encode(sample['origins'])),
                nonoverlapping_successors=len(gaps), min_instruction_gap=min(gaps),
                parent_invocations=len(sample['parents']), adc_sample=426, model_adc_events=322,
                object_checks=detailed, last_observed_wait=stream[-1][2],
                transport_observations=dict(zip(PORTS, sample['checkpoints'])))


def summarize(samples):
    require(set(samples) == set(SAMPLES), 'sample set')
    reports = {k: check_sample(k, v) for k, v in samples.items()}
    require(len({v['capture_sha256'] for v in reports.values()}) == len(SAMPLES), 'duplicate input')
    for name in ('profile-260', 'joint-260'):
        for field in ('records', 'points', 'origins', 'parents', 'services_sha256', 'checkpoints', 'cutoff_window'):
            require(samples['cold-260'][field] == samples[name][field], 'R2 profile drift: ' + field)
    return dict(schema='sd260-queue34-1', samples=reports, task=TASK, queue=QUEUE,
                ordinary_event_limit=CAP, distinct_event_streams=len({v['events_sha256']
                                                                     for v in reports.values()}),
                **LIMITS)


def validate(folder: Path):
    """Check the published projection and its summary, without reading raw traces."""
    try:
        with gzip.open(Path(folder) / ARCHIVE, 'rb') as f:
            raw = f.read(1024*1024 + 1)
        require(len(raw) <= 1024*1024, 'archive size')
        samples = json.loads(raw)
        require(raw == encode(samples), 'noncanonical projection')
        summary = summarize(samples)
        require(json.dumps(summary, sort_keys=True, indent=2) + '\n' ==
                (Path(folder) / SUMMARY).read_text(encoding='utf-8'), 'summary mismatch')
        return summary
    except (OSError, LookupError, EOFError, TypeError, RecursionError, AttributeError, zlib.error) as exc:
        raise ValueError('invalid task 99 evidence') from exc


def _check_timer(actual, shared, normal, payload):
    """Replay the observed store/load order against the two payloads independently."""
    import struct

    first = 'test_registered_timer_before_pickup'
    reference = actual[first + '[pending]']['continuity_timer']['snapshot_words']
    before, after = (reference[k] for k in ('before', 'after'))
    for words in (before, after):
        require(type(words) is list and len(words) == 12 and
                all(type(n) is int and 0 <= n <= 0xFFFFFFFF for n in words), 'timer words')
    a, b = (struct.pack('<12I', *words) for words in (before, after))
    require(sha(a) == payload and sha(b) ==
            'd550582a6a62c561f6d477412504f8f0154dd74706f7c2069afd93365629d4f7', 'timer values')
    delta = [i for i in range(48) if a[i] != b[i]]
    require(delta == [0, 8, 36], 'timer delta')
    timers = []
    for i in range(1, 5):
        jobs = []
        if i % 2 == 0:
            phase = i // 2
            for n, pc in enumerate((0x4DA0D9, 0x4DB379, 0x4DB7CD)):
                jobs.append([60, [0x10D1EF, 0, pc, n+3*(phase-1), 0, phase, 1]])
        timers.append(dict(jobs=jobs, timer=[0, 1, 0x23A1+4170*(i-1), 0x10D001, 0, 0x4DC615, 1, i]))
    stores = normal['parameter_writes']
    write_order = [['write', addr-DATA] for _, _, addr, _ in stores]
    read_order = [['read', i] for i in range(0, 48, 4)]
    prefix = [[0x4DA0D8, 147, 0], [0x3BC48C, 147, 0], [0x3BC4C2, 147, 0], [0x3BC506, 147, 0]]
    prefix += [[0x4DC614, None, 1], [0x4DC614, None, 1], [0x4DA0D8, 147, 1]] * 2
    writing = [[0x3BC48C, 147, 1], [0x3BC4C2, 147, 1]]
    copying = [[0x3BC66C, TASK, 1]]
    guards = [[0x3BC48C, 147, 0, 0, 0], [0x3BC4C2, 147, 0, 0, 0]]
    read_guards = [[0x3BC66C, TASK, 0, 0, 0], [0x3BC678, TASK, 0, 0, 0]]
    expected = {}
    for label in ('split', 'pending'):
        split = label == 'split'
        steps = (read_order[:6]+write_order+read_order[6:] if split else write_order+read_order)
        # Rebuild the private result from byte ranges. Unwritten bytes remain
        # from the initial shared record even after all stores have executed.
        state = bytearray(a)
        captured = bytearray()
        widths = {p-DATA: n for _, _, p, n in stores}
        for operation, offset in steps:
            if operation == 'write':
                end = offset + widths[offset]
                state[offset:end] = b[offset:end]
            else:
                captured.extend(state[offset:offset+4])
        mixed = captured != a and captured != b
        require(state == b and mixed is split, 'timer reconstruction')
        words = dict(before=before, after=after, private=struct.unpack('<12I', captured))
        timing = prefix + (copying+writing if split else writing+copying) + [[0x3BC6C6, TASK, 1]]
        masks = guards + (read_guards[:1]+guards+read_guards[1:] if split else guards+read_guards)
        properties = dict(**shared, callback_returned=True, flag_after=0, post_executed=False,
                          physical_overlap_proven=False, adc_sample=426, adc_hardware=False,
                          adc_reads=[[147, 0, 20]]*2, interrupted_copy=split, mixed_snapshot=mixed,
                          task_layout=[[147, 0xEB25D0, 11, 3, 4], [TASK, DESC, 51, 4, 8]],
                          snapshot_words=words, snapshot_sha256=dict(before=payload, after=sha(b),
                                                                     private=sha(captured)),
                          later_writes=stores, timing=timing, sequence=steps, masks=masks,
                          delta=delta, timer=timers, timer_state=[[n, 0, n+1, n//2] for n in range(4)])
        expected[first + '[' + label + ']'] = {'continuity_timer': properties}
    require(encode(actual) == encode(expected), 'timer interleaving')


def _check_paths(actual):
    comparisons = {
        'producer': [0x3BC46E, 0x3BC53C, '6c34ea6aec25c6d2f20014735be9580e2ea0ba400510f4fdb8e893c17442d3f8'],
        'reader': [0x3BC65C, 0x3BC6D0, '952dd203d6ceb361ff0d0942d5a96aeebd4023e896f1a247fe8795ef978c38e0'],
        'submit': [0x51013C, 0x51016C, 'aa1a658a853aa20ea7e9e5007245953fff13d75fff8066db3d57e532c336f7e1'],
        'receive': [0x510272, 0x5102B8, '57e04e034b729e4385907b2a4c22e9b4a76c76d316b03a9a640945eadd4733b8'],
        'task147': [0xEB25D0, 0xEB25F8, '73c71447a9ed5328b0c82ba73a0b5f69b0ee36534cea787c96df19237cae10e6'],
        'task99': [0xEB1E50, 0xEB1E78, 'efc30c449dcc3b6a70d201352bc1f7ed8ddf6f9b44d8d6db9b949880b2be221f'],
    }
    sources = {k: SAMPLES[k][1] for k in ('control-253', 'control-270', 'joint-260')}
    paths = dict(sources=sources, slices=comparisons, equal=True, cp_execution=False,
                 natural_overlap_proven=False, camera_io=False, synthetic_capability=True, installable=False)
    expected = {'test_drive_segments_by_build': {'continuity_paths': paths}}
    require(encode(actual) == encode(expected), 'task path comparison')


def validate_drive(folder: Path):
    """Validate the separate bounded memory observations for the fifth slot."""
    from .continuity_av_audit import BIN, BUILDS, load

    flag = 0x1B14FBA
    payload = 'd528b8257b9177cf24c6a59d4fbca0dcfff976c9276be5ed47f2c72de80c1c1e'
    shared = dict(format=8, revision=2, route=1, slot=5, parameter=21, task=TASK,
                  queue=QUEUE, queue_empty=True, record=BODY, source_sha256=BIN,
                  cp_sha256=SAMPLES['joint-260'][1], synthetic_capability=True, host_schedule=True,
                  hardware_latch=False, lens_response=False, camera_io=False, installable=False)
    writes = [(0x8C, 0, 4), (0x8C, 4, 4), (0x90, 8, 4), (0x90, 12, 4), (0x94, 16, 4),
              (0x96, 20, 2), (0x98, 24, 4), (0x98, 28, 4), (0x9C, 32, 4), (0x9C, 36, 4),
              (0xAC, 40, 2), (0xB0, 42, 2), (0xB4, 44, 1), (0xBA, 45, 1), (0xBE, 46, 1)]
    phases = ('send', 'sent', 'armed', 'wait', 'received', 'indirect', 'entry', 'copied',
              'use', 'returned', 'renew')
    normal = dict(**shared, ap_sha256=BUILDS[0][1], application_record_bytes=28,
                  referenced_bytes=48, private_payload_sha256=payload,
                  flag_writes=[[0x3BC506, 147, flag, 1, 1], [0x3BC6C6, TASK, flag, 1, 0]],
                  flags=[[label, int(i < 9)] for i, label in enumerate(phases)],
                  parameter_writes=[[0x3BC400+pc, 147, DATA+index, size]
                                    for pc, index, size in writes],
                  reads=[[0x3BC66C if i < 6 else 0x3BC678, DATA+4*i, 4] for i in range(12)],
                  unwritten_offsets=[22, 23, 47], returned=True, lease_before_post=1,
                  lease_after_post=0, post_returned=True)
    try:
        actual = load(folder, 'video-drive', 'video_drive', 1)
        expected = {'test_drive_record_and_parameter_ownership': {'continuity_drive': normal}}
        require(encode(actual) == encode(expected), 'drive replay')
        timings = [[0x7A775E, None, 0], [0x3BC48C, 147, 0], [0x3BC4C2, 147, 0],
                   [0x3BC506, 147, 0], [0x7A775E, None, 1], [0x7A775E, None, 1],
                   [0x3BC66C, 99, 1], [0x3BC678, 99, 1], [0x3BC6C6, 99, 1]]
        delayed = dict(**shared, timing=timings, triggered=[], later_writes=[], delta=[],
                       snapshot_sha256=dict(before=payload, after=payload, private=payload),
                       source_states=[[1, 0x1359, 1], [1, 0x135A, 2]], callback_returned=True,
                       producer_reentered=False, flag_after=0, lease_after_post=0, post_returned=True)
        actual = load(folder, 'video-delayed', 'video_delayed', 1)
        expected = {'test_delayed_drive_pickup': {'continuity_delayed': delayed}}
        require(encode(actual) == encode(expected), 'delayed pickup')
        _check_timer(load(folder, 'video-timer', 'video_timer', 2), shared, normal, payload)
        _check_paths(load(folder, 'video-paths', 'video_paths', 1))
    except (OSError, LookupError, EOFError, TypeError, RecursionError, AttributeError,
            ParseError, zlib.error) as exc:
        raise ValueError('invalid drive replay') from exc
    return dict(tests=4, path_tests=1, identical_sections=6, read_bytes=48,
                written_bytes=sum(n for _, _, n in writes),
                unwritten_offsets=[22, 23, 47], lease_after_post=0,
                comparator_producer_reentered=False, timer_producer_reentered=True,
                mixed_snapshot_in_interleaving=True, physical_overlap_proven=False, **LIMITS)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--extract', nargs=len(SAMPLES), type=Path,
                        help='input trace files in order: ' + ', '.join(SAMPLES))
    args = parser.parse_args()
    if args.extract:
        samples = {name: extract(path) for name, path in zip(SAMPLES, args.extract)}
        report = summarize(samples)
        args.folder.mkdir(parents=True, exist_ok=True)
        (args.folder / ARCHIVE).write_bytes(gzip.compress(encode(samples), mtime=0))
        (args.folder / SUMMARY).write_text(json.dumps(report, sort_keys=True, indent=2) + '\n',
                                           encoding='utf-8')
    print(json.dumps(validate(args.folder), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()

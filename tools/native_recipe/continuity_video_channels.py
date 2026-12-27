"""Verify original wait boundaries for ten application tasks from cold-start traces."""
from __future__ import annotations

import gzip
import json
from pathlib import Path
import zlib

from . import continuity_video_queue34 as drive

FILE = 'video-channels.json.gz'
REPORT = 'video-channels-summary.json'
NAMES = (*drive.SAMPLES, 'movie-260')
TASKS = range(193, 203)
MASKS = (8, 2, 512, 1024, 2048, 128, 32, 4096, 8192, 16384)
ENTRY = (0xBEE6E0, 0xBEE706, 0xBEE72C, 0x56B670, 0x56B670)
START, WAIT, KERNEL = 0x5F5B38, 0xBEEFE8, 0x5EA1B4


def check(ok, what):
    if not ok:
        raise ValueError('video channels: ' + what)


def extract(path):
    raw = Path(path).read_bytes()
    doc = json.loads(raw)
    events = doc['service_trace']
    rows = []
    for i, e in enumerate(events):
        if e['task'] not in TASKS:
            continue
        pc = int(e['pc'], 16)
        count = 3 if pc in (START, WAIT, KERNEL, *ENTRY) else 2 if pc == 0xBEEFFE else 1
        rows.append([i, e['n'], e['task'], e['core'], pc, int(e['sp'], 16), e['args'][:count]])
    return dict(capture_sha256=drive.sha(raw), services_sha256=drive.sha(drive.encode(events)),
                cp_sha256=doc['sha256'], acceptance=doc['hardware_acceptance'],
                procedure=doc['lab']['procedure'], rows=rows)


MOVIE = dict(capture_sha256='1de1425bf73db43d82d2fac7f32a87d95f4ec8e2470317e6bcdafe777c465105',
             services_sha256='aac78587f0233e62e572d0a901647dbfac024ca6fb430bc8f40b29d5ec33144c',
             cp_sha256=drive.SAMPLES['joint-260'][1])
# Counts of the dedicated wait points versus ordinary kernel entry samples.
COUNTS = dict(zip(NAMES, ((118, 47), (118, 48), (120, 50), (120, 50), (120, 50), (54, 54))))


def expected_task(tid, count, kernel_count):
    channel, role = divmod(tid-193, 5)
    limit = 0x2C99000 + (tid-193)*8192
    mask = MASKS[tid-193]
    entry = ENTRY[role]
    desc = 0xEB2D00 + (tid-193)*40
    init = [0, entry+1, desc]
    steps = [[START, limit, init], [entry, limit, init]]
    if role < 2:
        local = limit-0x130
        obj = 0x1747FAC - role*176 + channel*88
        steps += [[0x56B71C, local, [2-2*role]], [0x56B720, local, [1]]]
        wait = [0x56B728, local, [obj]]
    elif role == 2:
        local = limit-0xC8
        wait = [0x56C458, local, [0x174802C + channel*160]]
    else:
        local = limit-0x58
        wait = [0xBEECE4 if role == 3 else 0xBEEDD6,
                local, [0x1A7D828 + channel*28 + (role-3)*12]]
    inner = local-24
    for i in range(count):
        steps += [wait, [WAIT, inner, [77, mask, 1]]]
        if i < kernel_count:
            steps.append([KERNEL, inner, [77, mask, 1]])
        if i+1 < count:
            check(tid == 195, 'unexpected return')
            steps += [[0xBEEFEC, inner, [0]], [0xBEEFFE, inner, [77, 0xFFFFFFFF ^ mask]],
                      [0xBEF002, inner, [0]], [0x56C45C, local, [0]]]
    return steps


def summarize(samples, reference):
    check(set(samples) == set(NAMES), 'sample set')
    reports = {}
    for name, sample in samples.items():
        movie = name == 'movie-260'
        expected = MOVIE if movie else reference['samples'][name]
        signature = {k: expected[k] for k in MOVIE}
        signature.update(procedure='message_movie' if movie else 'unstimulated', acceptance='pending')
        check({k: v for k, v in sample.items() if k != 'rows'} == signature, 'sample identity')
        groups = {tid: [] for tid in TASKS}
        prev_index = prev_instruction = -1
        rows = sample['rows']
        for i, n, tid, core, pc, stack, args in rows:
            check(all(type(k) is int for k in (i, n, tid, core, pc, stack, *args)), 'row type')
            check(i > prev_index and n > prev_instruction, 'order')
            check(tid in TASKS and core == (2 if tid < 198 else 3), 'logical CPU')
            if pc == KERNEL and not movie:
                check(i < drive.CAP, 'ordinary trace cutoff')
            groups[tid].append([pc, stack, args])
            prev_index, prev_instruction = i, n
        waits, kernels = COUNTS[name]
        for tid in TASKS:
            count, kernel_count = (waits, kernels) if tid == 195 else (1, 1)
            check(groups[tid] == expected_task(tid, count, kernel_count), 'task ' + str(tid))
        if not movie:
            observed = expected['transport_observations']
            check([observed[k] for k in drive.PORTS] == [waits+1, waits-1, 0, 4, 0],
                  'independent channel counts')
        reports[name] = dict(**signature, rows_sha256=drive.sha(drive.encode(rows)),
                             task195_waits=waits, task195_returns=waits-1,
                             task195_kernel_entries=kernels, task200_waits=1,
                             task200_returns=0, receive_waits=4, receive_returns=0,
                             auxiliary_waits=4, auxiliary_returns=0)
    check(len({row['capture_sha256'] for row in reports.values()}) == len(NAMES), 'duplicates')
    return dict(schema='sd260-video-channels-1', samples=reports,
                distinct_sequences=len({row['rows_sha256'] for row in reports.values()}),
                wait_object=77, task_masks=dict(zip(map(str, TASKS), MASKS)), waiting_only=[t for t in TASKS if t != 195],
                task195_submit_observed=False, task200_submit_observed=False, **drive.LIMITS)


def validate(folder: Path):
    try:
        reference = drive.validate(folder)
        with gzip.open(folder / FILE, 'rb') as f:
            raw = f.read(1024*1024 + 1)
        check(len(raw) <= 1024*1024, 'projection size')
        samples = json.loads(raw)
        check(drive.encode(samples) == raw, 'noncanonical projection')
        summary = summarize(samples, reference)
        check(json.dumps(summary, indent=2, sort_keys=True) + '\n' ==
              (folder / REPORT).read_text(encoding='utf-8'), 'report')
        return summary
    except (OSError, LookupError, EOFError, AttributeError, TypeError, RecursionError, zlib.error) as exc:
        raise ValueError('invalid channel projection') from exc


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--extract', nargs=len(NAMES), type=Path, help=', '.join(NAMES))
    args = parser.parse_args()
    if args.extract:
        samples = {k: extract(v) for k, v in zip(NAMES, args.extract)}
        result = summarize(samples, drive.validate(args.folder))
        (args.folder / FILE).write_bytes(gzip.compress(drive.encode(samples), mtime=0))
        (args.folder / REPORT).write_text(json.dumps(result, indent=2, sort_keys=True) + '\n',
                                          encoding='utf-8')
    print(json.dumps(validate(args.folder), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()

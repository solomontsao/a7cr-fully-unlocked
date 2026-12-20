"""Check three separate, normalized A7CR 2.60 v8 revision 2 records offline.

For a continuous run of successful transfers, supply an independent manifest
of expected frames, calls, channels, consumption times, sequences, LUTs and
reset boundaries. Never reconstruct it from the intersection of the two logs.
The CPU log supplies issue and close times, actual completion ticket and
normalized status (zero for success). The separate downstream log must
observe the active LUT at consumption, including after a reset. Use one boot
and one monotonic clock. Keep original records apart from these normalized
exports. Missing or ambiguous evidence cannot be filled in by this tool.

This strict profile requires serialized CPU transfers, consecutive tickets,
consecutive frames and a gap-free sequence per logical channel (0 to 3).
Every frame and reset generation covers all declared channels. Reset times
are global. A reset cannot overlap issue through consumption. The same
frame may have repeated transfers of its immutable 1,620-byte LUT. Encode
each LUT in transfer order as 3,240 lowercase hexadecimal digits.

Use --example manifest, --example cpu and --example samples separately for
synthetic JSON templates. Save each as UTF-8. Check all three together with
--manifest plan.json --cpu cpu.json --samples samples.json.

The result only compares the supplied window. It cannot prove independence,
detect jointly falsified inputs or see unrecorded losses between samples.
No camera access, hardware confirmation or permission to skip a refresh.
"""
import argparse
from bisect import bisect_left, bisect_right
import json
from pathlib import Path
import re


FORMAT = 'sd260-r2-capture-1'
MAX_BYTES = 32 * 1024 * 1024
LUT_BYTES = 1620
ROLES = ('manifest', 'cpu', 'samples')
COMMON = {'format', 'role', 'boot', 'segment', 'clock', 'source'}
PLAN = {'start', 'end', 'first_frame', 'last_frame', 'first_ticket', 'last_ticket',
        'channels', 'initial_generation', 'resets', 'entries'}
IDENTITY = {'boot', 'generation', 'channel', 'ticket', 'epoch', 'frame'}
FLAGS = dict(offline_only=True, camera_io=False, installable=False,
             provenance_verified=False, completeness_verified=False,
             hardware_acceptance=False, hardware_latch_confirmed=False,
             hardware_timing_validated=False, autonomous_reset_detection=False,
             cpu_receipt_reuse=False)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(obj, names, label):
    require(type(obj) is dict and obj.keys() == names, label+' missing or unexpected field')


def counter(value, label):
    require(type(value) is int and 0 <= value < 2**64, label+' expected unsigned integer')
    return value


def header(doc, role, names):
    fields(doc, COMMON | names, role)
    require(doc['role'] == role and doc['format'] == FORMAT, role+' invalid role or format')
    require(doc['source'] in ('peripheral_model', 'external_unverified'), role+' unknown source')
    for key in ('boot', 'segment', 'clock'):
        value = doc[key]
        require(type(value) is str and re.fullmatch('[A-Za-z0-9_-]{1,64}', value),
                role+' invalid '+key)
    if role != 'manifest':
        require(counter(doc['dropped_records'], role) == 0, role+' lost records')


def reset_times(doc):
    times = doc['resets']
    require(type(times) is list, doc['role']+' invalid resets')
    previous = -1
    for value in times:
        require(counter(value, 'reset time') > previous, doc['role']+' unordered resets')
        previous = value
    return times


def window(plan, cpu, samples):
    header(plan, 'manifest', PLAN)
    header(cpu, 'cpu', {'requests', 'dropped_records'})
    header(samples, 'samples', {'samples', 'dropped_records', 'resets'})
    for key in ('boot', 'segment', 'clock', 'source'):
        require(plan[key] == cpu[key] == samples[key], 'mixed '+key)
    for key in PLAN - {'entries', 'channels', 'resets'}:
        counter(plan[key], 'manifest '+key)
    require(plan['start'] < plan['end'], 'invalid time window')
    require(0 < plan['first_ticket'] <= plan['last_ticket'] < 0xffffffff, 'invalid ticket range')
    total = plan['last_ticket'] - plan['first_ticket'] + 1
    rows = plan['entries'], cpu['requests'], samples['samples']
    for role, records in zip(ROLES, rows):
        require(type(records) is list and len(records) == total,
                f'{role} expected exactly {total} records')
    channels = plan['channels']
    require(type(channels) is list and 1 <= len(channels) <= 4 and
            all(counter(c, 'channel') < 4 for c in channels) and
            channels == sorted(set(channels)), 'invalid or duplicate channels')
    frames = plan['last_frame'] - plan['first_frame'] + 1
    require(0 < frames * len(channels) <= total, 'incomplete frame range')
    resets = reset_times(plan)
    require(reset_times(samples) == resets, 'reset event log differs from manifest')
    require(all(plan['start'] < t < plan['end'] for t in resets) and
            plan['initial_generation'] + len(resets) < 2**64, 'reset outside window')
    return rows


def row(record, times, payload, label):
    fields(record, IDENTITY | set(times) | {payload}, label)
    for key in (IDENTITY - {'boot'}) | set(times):
        counter(record[key], label+' '+key)
    value = record[payload]
    require(type(value) is str and len(value) == LUT_BYTES * 2 and
            re.fullmatch('[0-9a-f]+', value), label+' invalid '+payload)


def compare(manifest, cpu, samples):
    """Verify a fixed channel set for every frame. Allow multiple calls per frame."""
    plan = manifest
    records = window(plan, cpu, samples)
    resets = plan['resets']
    channels = set(plan['channels'])
    frame, generation = plan['first_frame'], plan['initial_generation']
    in_frame, in_generation = set(), set()
    previous_close = plan['start']
    previous_epoch, previous_lut = 0, None
    last = {}
    for index, (entry, request, sample) in enumerate(zip(*records, strict=True)):
        prefix = f'row {index+1} '
        row(entry, ('consume', 'sequence'), 'expected_hex', prefix+'manifest')
        row(request, ('issued', 'closed', 'consume', 'completed_ticket', 'status'),
            'expected_hex', prefix+'cpu')
        row(sample, ('latched', 'sampled', 'sequence'), 'active_hex', prefix+'samples')
        require(entry['boot'] == plan['boot'], prefix+'wrong boot')
        for key in ('boot', 'generation', 'channel', 'ticket', 'epoch', 'frame'):
            require(entry[key] == request[key] == sample[key], prefix+key+' mismatch')
        require(entry['ticket'] == plan['first_ticket'] + index, prefix+'ticket gap or replay')
        require(request['completed_ticket'] == entry['ticket'] and request['status'] == 0,
                prefix+'stale or failed CPU completion')
        channel, epoch = entry['channel'], entry['epoch']
        require(channel in channels, prefix+'undeclared channel')
        require(0 < epoch < 0xffffffff and epoch >= previous_epoch, prefix+'invalid publication')
        lut = entry['expected_hex']
        require(epoch != previous_epoch or lut == previous_lut, prefix+'changed immutable LUT')
        require(request['expected_hex'] == lut, prefix+'CPU LUT differs from manifest')
        require(sample['active_hex'] == lut, prefix+'active LUT differs from manifest')

        issued, closed = request['issued'], request['closed']
        consume = entry['consume']
        require(previous_close < issued < closed < sample['latched'] <= consume < plan['end'],
                prefix+'overlapping transfer or late latch')
        require(request['consume'] == sample['sampled'] == consume, prefix+'wrong consumption time')
        require(sample['sequence'] == entry['sequence'], prefix+'sequence mismatch')
        if channel in last:
            previous = last[channel]
            require(issued > previous['consume'], prefix+'channel still in use')
            require(entry['sequence'] == previous['sequence'] + 1, prefix+'sequence gap or replay')

        # A reset coinciding with either boundary is ambiguous. A newer ticket
        # cannot rescue a transfer issued before a reset but consumed after it.
        before = bisect_left(resets, issued)
        require(before == bisect_right(resets, consume), prefix+'transfer crosses reset')
        require(entry['generation'] == plan['initial_generation'] + before,
                prefix+'wrong reset generation')
        if entry['generation'] != generation:
            require(entry['generation'] == generation + 1 and in_generation == channels,
                    prefix+'incomplete reset generation')
            generation += 1
            in_generation.clear()
        if entry['frame'] != frame:
            require(entry['frame'] == frame + 1 and in_frame == channels,
                    prefix+'frame gap or missing channel')
            frame += 1
            in_frame.clear()
        elif in_frame:
            require(epoch == previous_epoch, prefix+'mixed publications in one frame')
        in_generation.add(channel)
        in_frame.add(channel)
        last[channel] = entry
        previous_close, previous_epoch, previous_lut = closed, epoch, lut

    require(frame == plan['last_frame'] and in_frame == channels, 'incomplete final frame')
    require(generation == plan['initial_generation'] + len(resets) and in_generation == channels,
            'incomplete final reset generation')
    count = len(plan['entries'])
    return dict(consistent=True, source=plan['source'], transfers=count,
                frames=frame-plan['first_frame']+1, channels=sorted(channels),
                resets=len(resets), bytes_compared=count*LUT_BYTES, **FLAGS)


def unique(pairs):
    doc = {}
    for key, value in pairs:
        require(key not in doc, 'duplicate JSON field')
        doc[key] = value
    return doc


def load(path, role):
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_BYTES+1)
        require(len(raw) <= MAX_BYTES, 'file exceeds 32 MiB')
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(f'{role} input error: {exc}') from exc


def read(manifest, cpu, samples):
    return compare(load(manifest, 'manifest'), load(cpu, 'cpu'), load(samples, 'samples'))


def example():
    """Synthetic templates only. Real expectations need independent evidence."""
    docs = {role: dict(format=FORMAT, role=role, source='peripheral_model',
                       boot='demo', segment='A', clock='ticks') for role in ROLES}
    docs['manifest'].update(start=0, end=50, first_frame=10, last_frame=11,
                            first_ticket=5, last_ticket=8, channels=[0, 2],
                            initial_generation=3, resets=[25], entries=[])
    docs['cpu'].update(dropped_records=0, requests=[])
    docs['samples'].update(dropped_records=0, resets=[25], samples=[])
    for i, channel in enumerate((0, 2, 0, 2)):
        tick, seq = 10*i + 6, i//2
        identity = dict(boot='demo', generation=3+seq, channel=channel, ticket=5+i,
                        epoch=4, frame=10+seq)
        lut = 'ab' * LUT_BYTES
        docs['manifest']['entries'].append(dict(identity, consume=tick+4, sequence=seq,
                                                expected_hex=lut))
        docs['cpu']['requests'].append(dict(identity, issued=tick, closed=tick+2,
                                            consume=tick+4, expected_hex=lut,
                                            completed_ticket=identity['ticket'], status=0))
        docs['samples']['samples'].append(dict(identity, sequence=seq, latched=tick+3,
                                               sampled=tick+4, active_hex=lut))
    return docs


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--example', choices=ROLES, help='print one synthetic template and exit')
    for key in ROLES:
        parser.add_argument('--'+key, type=Path, help='normalized '+key+' JSON, at most 32 MiB')
    args = parser.parse_args()
    paths = [getattr(args, key) for key in ROLES]
    if args.example:
        if any(paths):
            parser.error('use --example by itself')
        print(json.dumps(example()[args.example], indent=2))
        return 0
    if not all(paths):
        parser.error('supply --manifest, --cpu and --samples together')
    try:
        result = read(*paths)
    except ValueError as exc:
        print(json.dumps(dict(consistent=False, error=str(exc), **FLAGS)))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

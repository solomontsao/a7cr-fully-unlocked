"""Compare CPU expectations with separate active-bank observations, offline.

One file describes a single boot, one continuous segment of uploads in issue
order. All counters are normalized by the capture producer. This is a data
contract, not a claim that any particular hardware interface exists. Neither
the provenance nor the completeness of an external capture can be inferred
from JSON. Never grant a capability or mark a device ready on this result.
"""
import argparse
import json
from pathlib import Path
import re

FORMAT = 'sd260-r2-observation-1'
IDENTITY = ('boot', 'generation', 'channel', 'ticket', 'epoch', 'frame')
MAX_BYTES = 32 * 1024 * 1024
FLAGS = dict(camera_io=False, hardware_latch_confirmed=False, installable=False,
             provenance_verified=False)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate JSON field')
        result[key] = value
    return result


def validate_row(row, fields):
    require(type(row) is dict and set(row) == set(IDENTITY) | set(fields), 'invalid record schema')
    require(type(row['boot']) is str and re.fullmatch('[a-zA-Z0-9_-]{1,64}', row['boot']),
            'invalid boot ID')
    for field in IDENTITY[1:] + fields[:-1]:
        value = row[field]
        require(type(value) is int and 0 <= value < 2**64, 'invalid '+field)
    require(row['channel'] < 4 and 0 < row['epoch'] < 0xffffffff and
            0 < row['ticket'] < 0xffffffff, 'invalid transfer identity')
    payload = row[fields[-1]]
    require(type(payload) is str and re.fullmatch('[a-f0-9]{3240}', payload), 'invalid LUT')


def compare(document):
    """One request and one observation per transfer. No wildcard fields."""
    require(type(document) is dict and set(document) == {'format', 'source', 'requests', 'samples'}
            and document['format'] == FORMAT, 'invalid observation format')
    require(document['source'] in ('peripheral_model', 'external_unverified'),
            'expected separate peripheral observations')
    requests, samples = document['requests'], document['samples']
    require(type(requests) is list and type(samples) is list and
            0 < len(requests) == len(samples), 'missing or surplus samples')
    boot = None
    previous_ticket = previous_close = previous_generation = -1
    previous_epoch, previous_lut = -1, None
    channels = {}
    for index, (request, sample) in enumerate(zip(requests, samples), 1):
        validate_row(request, ('closed', 'consume', 'expected_hex'))
        validate_row(sample, ('sequence', 'latched', 'sampled', 'active_hex'))
        if boot is None:
            boot = request['boot']
        require(boot == request['boot'], 'mixed boot sessions')
        require(all(request[k] == sample[k] for k in IDENTITY), f'{index} identity mismatch')
        require(request['ticket'] > previous_ticket and request['closed'] > previous_close,
                f'{index} reused or reordered request')
        require(request['generation'] >= previous_generation, f'{index} stale reset generation')
        # The active bank has to be observed at consumption. A read of
        # staging RAM, or an earlier matching sample, cannot establish that.
        require(request['closed'] < sample['latched'] <= sample['sampled'] == request['consume'],
                f'{index} no timely observation')
        require(request['epoch'] >= previous_epoch, f'{index} stale publication')
        if request['epoch'] == previous_epoch:
            require(request['expected_hex'] == previous_lut, f'{index} changed immutable payload')
        channel = request['channel']
        if request['generation'] > previous_generation:
            require(all(old['sampled'] < request['closed'] for old in channels.values()),
                    f'{index} observation crosses reset generation')
        if channel in channels:
            old = channels[channel]
            require(sample['sequence'] > old['sequence'] and sample['frame'] >= old['frame']
                    and request['closed'] > old['sampled'], f'{index} replay or ambiguous overlap')
        require(sample['active_hex'] == request['expected_hex'], f'{index} active LUT differs')
        previous_ticket, previous_close = request['ticket'], request['closed']
        previous_generation = request['generation']
        previous_epoch, previous_lut = request['epoch'], request['expected_hex']
        channels[channel] = sample
    return dict(consistent=True, source=document['source'], transfers=len(requests),
                channels=sorted(channels), bytes_compared=1620 * len(requests), **FLAGS)


def read(path):
    with path.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES, 'capture exceeds 32 MiB')
    return compare(json.loads(raw.decode('utf-8'), object_pairs_hook=unique))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    args = parser.parse_args()
    try:
        result = read(args.capture)
    except (OSError, ValueError, RecursionError) as exc:
        print(json.dumps(dict(consistent=False, error=str(exc), **FLAGS)))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

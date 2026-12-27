"""Public R2 cost check. No camera files, processor emulator or device access.

Compute a small channel model in Python independently of the C implementation.
The optional C11 path must reproduce every field from the recorded counts.
"""
from __future__ import annotations

from collections import Counter
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'docs/validation/sd260-firstframe/colour-edge.json'
C_INPUTS = ('tests/sd260_firstframe_edge.c', 'tools/native_recipe/firstframe_colour.c',
            'tools/native_recipe/continuity_sink.c', 'tools/native_recipe/continuity_isp.c')
SOURCES = (*C_INPUTS, 'tests/sd260_firstframe_colour.c', 'tools/native_recipe/firstframe_colour.h',
           'tools/native_recipe/continuity_sink.h', 'tools/native_recipe/continuity_isp.h',
           'tools/native_recipe/colour_receipt.h')
COST = 405 * 4
LENGTH = 17
BASE = COST * LENGTH
LEVELS = ('O0', 'O2', 'Os')


def require(cond, message):
    if not cond:
        raise ValueError(message)


def budget(single, pos):
    return LENGTH - pos if single or pos >= 3 else 1


def advance(state, left, op):
    """Independent aggregate transition. 'live' is progress on a held bank.

    Levels 0..3 mean empty, loaded, reused once, reused at least twice.
    'unpaid' counts monitored writes since the last net-positive use.
    'strike' counts orderly resets since any channel paid its cost.
    """
    live, unpaid, strike = state
    tally = Counter()
    loss = op in 'DF'
    if loss:
        if not live:
            return None
        tally['losses'] += 1
    if op == 'F':
        live = 0

    def worthwhile():
        if strike == 2 or unpaid == 2 or (not live and unpaid):
            return False
        return left >= (3, 2, 1, 1)[live]

    if op == 'E':
        if not live or not worthwhile():
            return None
        tally['queries'] += 1
        tally['readbacks'] += live == 1
        tally['retry'] += 1
    if op in 'BE':
        tally['resets'] += 1
        tally['fences'] += strike < 2
        strike = min(2, strike+1)
        live = 0

    if not worthwhile():
        tally['losses'] += bool(live) and not loss
        action = 'N'
        live = 0
    elif not live or op == 'D':
        tally['completions'] += 1
        action = 'U'
        live = 1
        unpaid += 1
    else:
        tally['readbacks'] += live == 1
        action = 'H'
        if live >= 2:
            unpaid = strike = 0
        live = min(3, live+1)
    tally['queries'] += action != 'N'
    tally['terminal'] += action != 'N'
    tally['writes'] += action != 'H'
    cost = dict(N=1620, U=1780, H=128)[action] + 1652*tally['readbacks']
    cost += 36*tally['fences'] + 60*tally['retry']
    return (live, unpaid, strike), cost, action, tally


def profiles(single):
    """Collapse identical prefixes without changing multiplicity.

    For each state retain the maximum prefix cost and an earliest witness.
    Different retry counts are kept separate. Repeated inactive losses and
    resets after permanent retirement are outside this event alphabet.
    """
    priority = {ch:i for i,ch in enumerate('.BEDF')}
    initial = (0,0,0)
    items = {(initial,0):(1,4,(), '')}
    for pos in range(LENGTH):
        updated = {}
        for (state,retries), (weight,total,order,path) in items.items():
            options = '.BEDF' if state[0] else '.B' if state[2] < 2 else '.'
            for op in options:
                row = advance(state,budget(single,pos),op)
                if row is None:
                    continue
                new, cost, _, tally = row
                key = (new,retries+tally['retry'])
                count,high,rank,prev = updated.get(key,(0,-1,(), ''))
                trial = total+cost
                new_order = order + (priority[op],)
                if trial > high or (trial == high and new_order < rank):
                    high,rank,prev = trial,new_order,path+op
                updated[key] = (count+weight,high,rank,prev)
        items = updated
    by_retry = {}
    for (_,retries), (weight,total,order,path) in items.items():
        count,high,rank,prev = by_retry.get(retries,(0,-1,(), ''))
        if total > high or (total == high and order < rank):
            high,rank,prev = total,order,path
        by_retry[retries] = count+weight,high,rank,prev
    return by_retry


FIELDS = ('writes','queries','completions','readbacks','fences','terminal','losses','resets','retry')


def witness(single, operations, retire=False):
    state = (0,0,0)
    total,counts,actions = 4,Counter(),''
    require(len(operations) == LENGTH, 'Operation width')
    for pos,op in enumerate(operations):
        row = advance(state,budget(single,pos),op)
        if row is None:
            return None
        state,cost,action,tally = row
        total += cost
        actions += action
        counts.update(tally)
        if retire and op == 'E':
            require(action == 'N' and counts['fences'] == 1, 'Missing drain')
            state = (0,state[1],2)
    require(counts['queries'] == counts['terminal'] + counts['retry'], 'Final actions')
    require(total == 4 + 1620*counts['writes'] + 60*counts['queries'] + 32*counts['completions']
            + 1652*counts['readbacks'] + 36*counts['fences'] + 68*counts['terminal'],
            'Transfer counts')
    return dict(operations=operations,actions=actions,model_bytes=total,
                **{field:counts[field] for field in FIELDS})


def expected():
    lines = []
    def emit(mode, kind, index, count, row):
        lines.append(' '.join(map(str, (mode, kind, index, count, row['operations'], row['actions'],
                                        row['model_bytes'], *(row[n] for n in FIELDS)))))
    report = {}
    for single, name in enumerate(('four_channels','one_channel')):
        at = 1 if single else 4
        first = '.'*at + 'E' + '.'*(LENGTH-2-at) + 'B'
        samples = {}
        for op in '.BEDF':
            cells = []
            for pos in range(1 if op == '.' else LENGTH):
                row = witness(single, '.'*pos + op + '.'*(LENGTH-1-pos))
                cells.append(None if row is None else row['model_bytes'])
                if row:
                    emit(single,'one',pos+1 if op!='.' else 0,1,row)
            samples[op] = cells
        maxima = []
        for retry,(count,high,_,path) in sorted(profiles(single).items()):
            row = witness(single,path)
            require(row['model_bytes']==high and row['retry']==retry,'Inconsistent peak')
            emit(single,'peak',retry,count,row)
            maxima.append(dict(paths=count, **row))
        edge = witness(single, first[:-1]+'.')
        early = witness(single,first,retire=True)
        emit(single,'retire',1,1,early)
        projected = early['model_bytes'] + 5*BASE
        lines.append(f'{single} group 6 {projected}')
        report[name] = dict(requests=([17] if single else [1,1,1,14]),
                            paths=sum(row['paths'] for row in maxima),
                            single_event_by_position=samples,
                            peak_by_retry=maxima,first_cancelled_readback=edge,
                            explicit_host_retirement=early,
                            host_retirement_then_five_ordinary=projected)
    return report, ('\n'.join(lines)+'\n').encode('ascii')


def summary():
    data,lines = expected()
    digest = sha256(lines).hexdigest()
    return dict(schema='sd260-r2-colour-edge-1',format=8,revision=2,uses=LENGTH,
                paths=sum(item['paths'] for item in data.values()),slot=5,synthetic_table=True,
                force_bytes=BASE,events='No fault, reset before request, reset after hold, loss, override',
                complete_uses_only=True,host_schedules=True,camera_io=False,hardware_ack=False,
                hardware_bandwidth=False,skip_upload_allowed_on_device=False,installable=False,
                controller_modified=False,compiler_outputs={mode:digest for mode in LEVELS},
                source_sha256={p:sha256((ROOT/p).read_bytes()).hexdigest() for p in SOURCES},
                cases=data)


def dump(data):
    return json.dumps(data, sort_keys=True, indent=2, allow_nan=False)+'\n'


def review():
    current = summary()
    require(dump(current).encode('ascii') == REPORT.read_bytes(), 'Recorded summary differs')
    return current


def rebuild(cc):
    _, lines = expected()
    fingerprints = {}
    with TemporaryDirectory(prefix='firstframe-edge-') as temp:
        program = Path(temp)/'edge'
        for grade in LEVELS:
            command = [cc,'-std=c11','-Wall','-Wextra','-Werror','-pedantic','-'+grade,
                       *(str(ROOT/f) for f in C_INPUTS),'-o',str(program)]
            subprocess.run(command,check=True,timeout=90)
            actual = subprocess.check_output([str(program)],timeout=180)
            if actual != lines:
                for i,(a,b) in enumerate(zip(actual.splitlines(),lines.splitlines()),1):
                    require(a == b, f'Output {grade} row {i}, {a!r} differs from {b!r}')
                raise ValueError(f'{grade} record count or encoding differs')
            fingerprints[grade] = sha256(actual).hexdigest()
    return fingerprints


class Edge(unittest.TestCase):
    def test_accounting(self):
        four = review()['cases']['four_channels']
        self.assertEqual(four['single_event_by_position']['.'],[9960])
        self.assertEqual(four['single_event_by_position']['E'][8],13360)
        self.assertEqual(four['single_event_by_position']['B'][8],13300)
        self.assertEqual(four['single_event_by_position']['D'][8],13264)
        self.assertEqual(four['single_event_by_position']['E'][4],29452)
        self.assertEqual(four['host_retirement_then_five_ordinary'],167152)

    def test_peaks(self):
        report = review()
        self.assertEqual(report['paths'],709071)
        for name,count,peaks in (
            ('four_channels',168109,[28096,29488,28412,27336,26260]),
            ('one_channel',540962,[28096,29488,28412,27336,26260,25184])):
            record = report['cases'][name]
            self.assertEqual(record['paths'],count)
            self.assertEqual([r['model_bytes'] for r in record['peak_by_retry']],peaks)
            self.assertEqual(max(peaks)-BASE,1948)
            self.assertEqual(record['explicit_host_retirement']['fences'],1)

    def test_ineligible(self):
        self.assertIsNone(witness(0,'E'+'.'*16))
        self.assertIsNone(witness(1,'D'+'.'*16))
        self.assertEqual(witness(0,'....E' + '.'*12)['terminal'],1)
        for single in [0,1]:
            self.assertEqual(witness(single,'B'*17)['fences'],2)
            # Only the single-channel plan earns an upload before the
            # second reset switches both plans to ordinary writes.
            self.assertEqual(witness(single,'B'*17)['model_bytes'],BASE+76+160*single)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    cli.add_argument('--cc',help='Compile and run the C11 desktop test at three optimization levels')
    args = cli.parse_args()
    verified = review()
    if args.cc:
        require(rebuild(args.cc) == verified['compiler_outputs'],'Unexpected C outputs')
    print(dump(verified),end='')

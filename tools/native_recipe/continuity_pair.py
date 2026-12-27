"""Compare the two R2 inputs at the same observation points on desktop.

The optional raw comparison sees private traces. Only its projection and
the two example BINs are needed for the public consistency checks. A word
sampled by the trace recorder is not evidence that a guest read that word.
"""
from collections import Counter
from pathlib import Path
import json
from .continuity_boot import (ACTIVE, NEUTRAL, digest, extract, integer, record_hash,
                              require, valid_sha)
from .continuity_scenarios import SCENES
from .cp_pack import (PROPOSED_VA, RECORDS_OFFSET, RECORD_BYTES, BASIS_CC1_OFFSET,
                      RECORD_USED_BYTES, GRID_BYTES)
from tools.sd_lut.native_bin import NativeBIN

GRID = 0x110020
# Per-slot CC1 basis in the compiled records, not the target CC1 deltas.
LAST_CC1 = PROPOSED_VA + RECORDS_OFFSET + 5*RECORD_BYTES + BASIS_CC1_OFFSET
# Diagnostic field -> item index, guest register, displacement and read width
PROBES = {'r6cb': (None,6,44,4), 'clv': (6,9,0,4),
          'key_path': (0,9,96,4), 'cap': (4,9,0,2)}
BOUNDARY = 'instruction/time/zero PC boundary'


PINNED = {
    "early": "8f0a93c189d91d32847aeb1a2b030b3a855fc9dd55bfbdfec100d010cf52f0e4",
    "early-partial": "621a30c91e00d129c777b067af3f2aa5e5fbee7f8199b54e5aa5c51b1a05c177",
    "idle": "66b94e2a9d4b76766c50dbf8dad34722bb2b3dfbfd01049a3cadc74331b03a8b",
    "late": "fe4eb761fb94550a0c930bd5c76970fe3f356d8867edcc31802dd4e0b0952369",
    "late-partial": "174888f0672b4e5f71c6b4057c79d7471c740cde2b04db01a2ec6fa8b20a58db",
    "long": "aa807336d3a5555d59784f8054e81be95ea89b205ec8c9c11c12c44b476dbdff",
    "movie": "5ff1deec8f03ee3da9fb6528751c6e412d0f2e0eb4bb71eba579dbc44a4a55a0",
    "still": "7eb7cdc06be76b87266095735318375ce6f5f7ae7488dcaa37b0821ec89eed97"
}


def inputs(folder):
    tables=[]
    for name,pin,mask in (('A7CR6.BIN',ACTIVE,63),('six-reset-r2.BIN',NEUTRAL,0)):
        raw=(folder/name).read_bytes()
        require(digest(raw)==pin,'Different BIN')
        package=NativeBIN.parse(raw)
        require((package.format_version,package.native_contract,package.active_mask)==(8,2,mask),
                'Only R2 example inputs')
        grid=b''.join(x[0] for x in package.legacy.tables)
        require(len(grid)==7290,'Grid width')
        last=package.native_recipes[5]
        basis=bytes.fromhex(last['basis']['cc1_hex']) if last else bytes(64)
        require(len(basis)==RECORD_USED_BYTES-BASIS_CC1_OFFSET,'CC1 basis width')
        tables.append({'grid':grid,'cc1_basis':basis})
    return tables


def location(address,size):
    if GRID<=address<=GRID+6*GRID_BYTES-size:
        return 'grid',address-GRID
    if LAST_CC1<=address<=LAST_CC1+64-size:
        return 'cc1_basis',address-LAST_CC1
    raise ValueError('Sample outside known R2 regions')


def check_probe(probe,grids):
    require(probe['field'] in PROBES,'Unexpected probe')
    require(all(type(probe[k]) is int for k in ('event','frame','base','size','offset'))
            and all(type(x) is int for x in probe['values']),'Invalid numeric probe')
    _,_,displacement,size=PROBES[probe['field']]
    region,offset=location(probe['base']+displacement,size)
    require(probe['region']==region and probe['offset']==offset and probe['size']==size,
            'Invalid probe location or length')
    require(len(probe['values'])==2 and probe['values'][0]!=probe['values'][1] and
            probe['values']==[int.from_bytes(g[region][offset:offset+size],'little') for g in grids],
            'Observer value does not match R2 bytes')


def compare_events(active,other,grids):
    """Check every field in the common imaging-event prefix, including registers."""
    require(len(active)>=len(other)>0,'Unexpected sample order')
    differences=[]
    for i,right in enumerate(other):
        left=active[i]
        for sample in (left,right):
            require(isinstance(sample,dict) and type(sample.get('frame')) is int and
                    isinstance(sample.get('r'),list) and len(sample['r'])==13 and
                    all(type(v) in (str,int) and 0<=integer(v)<2**32 for v in sample['r']),
                    'Missing or malformed event')
        if record_hash(left)==record_hash(right):
            continue
        require(set(left)==set(right) and record_hash(left['r'])==record_hash(right['r']),
                'Register or sampling changes')
        for field in sorted(left):
            if record_hash(left[field])==record_hash(right[field]):
                continue
            require(field in PROBES, 'New field difference '+field)
            index,reg,displacement,size=PROBES[field]
            values=[left[field],right[field]]
            if index is not None:
                a,b=values
                require(len(a)==len(b) and
                        [j for j,x in enumerate(a) if record_hash(x)!=record_hash(b[j])]==[index],
                        'Additional item changed in '+field)
                values=[a[index],b[index]]
            base=integer(left['r'][reg])
            region,offset=location(base+displacement,size)
            item=dict(event=i,field=field,frame=left['frame'],base=base,offset=offset,region=region,
                      size=size,values=[integer(x) for x in values])
            check_probe(item,grids)
            differences.append(item)
    return differences


def paired_projection(active,other,folder,*,partial=False):
    """Optional local step. Store evidence without exporting either private trace."""
    a,b=extract(active),extract(other)
    require(a['ap']['case']=='activate' and b['ap']['case']=='neutralize' and
            a['local_request_at']==b['local_request_at'] and a['procedure']==b['procedure'],
            'Mismatched input pair')
    left,right=(json.loads(Path(p).read_bytes()) for p in (active,other))
    terminal=right['handoffs'][-1]
    if partial:
        require('limit' not in right and not b['faults'] and terminal['reason']==BOUNDARY and
                a['pulses']>b['pulses'],'Not an interrupted run')
    else:
        require(a['pulses']==b['pulses'] and a['faults']==b['faults'] and
                a['end']==b['end'] and len(left['imaging'])==len(right['imaging']) and
                (b['faults'] or b['end']=='reference horizon'), 'Unpaired termination')
    checks={}
    for key in ['pulses','gates','descriptor_changes','signals','timer11','windows','requests']:
        x,y=[z['lab'][key] if key in ('windows','requests') else z[key] for z in (left,right)]
        if partial and key=='windows':
            # The terminal checkpoint is not a completed pulse.
            y=y[:-1]
        require(record_hash(x[:len(y)])==record_hash(y) and (partial or len(x)==len(y)),
                'Nonmatching event stream '+key)
        checks[key]=dict(events=len(y),sha256=record_hash(y))
    samples=right['imaging']
    deltas=compare_events(left['imaging'],samples,inputs(folder))
    evidence=dict(activation=a['trace_sha256'],neutral=b['trace_sha256'],partial=partial,
                  pulses=b['pulses'],samples=len(samples),checks=checks,observer_differences=deltas)
    if partial:
        evidence.update(reason=terminal['reason'],end='incomplete',faults=b['faults'],
                        received=b['approval']['packet_sha256'],state=b['after_reset']['state_after'],
                        matched_post=b['post_match'],issued=b['issued'],returned=b['returned'],
                        admitted=b['admission_serial'],published=b['publication_epoch'])
    return evidence


# number of recorded samples, residual and basis observations, descriptor events
COUNTS={
    'idle':(1640,0,0,6208), 'long':(19148,6,3,32467),
    'movie':(9200,5,0,4271), 'still':(2015,0,1,3391),
    'early':(25924,6,3,30907), 'late':(28492,6,3,31751),
    'early-partial':(22377,6,3,30729), 'late-partial':(22268,6,3,31434)
}
INTERRUPTED={'early-partial':(500,495,496,495), 'late-partial':(517,514,514,513)}


def validate(pairs,records,folder):
    """Bind published observations to the supplied input files and reset evidence."""
    require(set(pairs)==set(COUNTS),'A pair is missing or duplicated')
    short={pairs[k]['neutral'] for k in INTERRUPTED}
    require(len(short)==len(INTERRUPTED) and short.isdisjoint(r['trace_sha256'] for r in records.values()),
            'Repeated or already paired partial trace')
    grids=inputs(folder)
    totals=Counter()
    for label,row in pairs.items():
        name=label.split('-')[0]
        active=records[name+'/full/activate']
        neutral=records[name+'/full/neutralize']
        partial=label in INTERRUPTED
        require(row['activation']==active['trace_sha256'] and row['partial'] is partial,
                'Unrelated activation or unexpected stop')
        if partial:
            pulses,post,issued,returned=INTERRUPTED[label]
            require(all(type(row[k]) is int for k in ('pulses','matched_post','issued','returned',
                                                      'admitted','published')) and
                    (row['pulses'],row['matched_post'],row['issued'],row['returned'])==
                    (pulses,post,issued,returned) and row['admitted']==row['published']==0 and
                    row['end']=='incomplete' and not row['faults'] and row['reason']==BOUNDARY and
                    valid_sha(row['neutral']) and row['neutral']!=neutral['trace_sha256'] and
                    row['received']==neutral['approval']['packet_sha256'] and
                    row['state']==neutral['after_reset']['state_after'] and
                    row['observer_differences']==pairs[name]['observer_differences'],
                    'Incomplete runs are separate observations, not a full pair')
        else:
            pulses=SCENES[name][3][0]
            require(row['neutral']==neutral['trace_sha256'] and
                    row['pulses']==active['pulses']==neutral['pulses']==pulses and
                    active['contexts']==neutral['contexts'] and active['faults']==neutral['faults'],
                    'Different paths through the model')
        samples,grid,basis,events=COUNTS[label]
        expected={'pulses':pulses,'windows':pulses+int(not partial),'signals':pulses*3,
                  'requests':0 if name in ('idle','long') else 2,
                  'timer11':0 if name in ('idle','long') else 326,
                  'gates':12,'descriptor_changes':events}
        check=row['checks']
        require({k:v['events'] for k,v in check.items()}==expected and
                all(valid_sha(v['sha256']) for v in check.values()),'Common prefix changed')
        probes=row['observer_differences']
        require(row['samples']==samples and Counter(d['region'] for d in probes)==
                Counter(grid=grid,cc1_basis=basis),'Sample counts changed')
        seen=set()
        for probe in probes:
            event=probe['event'],probe['field']
            require(0<=probe['event']<samples and event not in seen,'Duplicate observation')
            seen.add(event)
            check_probe(probe,grids)
            if probe['region']=='grid':
                require(probe['offset'] in (4919,4963,5015) and probe['frame']==17,'Grid location')
            else:
                require(probe['offset']==7 and probe['frame']==18,'CC1 basis location')
        # These digests bind the exact event IDs, order, field choices, and
        # complete stream hashes from the local comparison. Neither a valid
        # but unrelated digest nor another in-range probe can stand in.
        require(record_hash(row)==PINNED[label], 'Unexpected projection '+label)
        if not partial:
            totals.update(samples=samples,grid=grid,basis=basis,
                          changed_events=len({p['event'] for p in probes}))
    return dict(pairs=len(SCENES),interrupted=len(INTERRUPTED),paired_samples=totals['samples'],
                changed_events=totals['changed_events'],observed_grid_fields=totals['grid'],
                observed_basis_fields=totals['basis'],
                reader_execution_proven=False,hardware_consumption=False,camera_io=False)

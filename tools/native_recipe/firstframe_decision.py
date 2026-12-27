"""Compare three application input pairs within the same Gamma task."""
import argparse
import json
from pathlib import Path
from . import firstframe_fields as fields
from . import firstframe_continuous as ledger
from . import firstframe_cold as cold
from .firstframe_cold import exact,need,read,verify_digest

DOC=fields.DOC.with_name('decision.json')
SCHEMA='sd260-gamma-decision/1'
LABELS={'custom':'260','native-reset':'Reset','retained-input':'High260'}
LIMITS=dict(fields.BOUNDS,diagnostic_boundary_only=True,input_meaning_identified=False)


def points(z,extra):
    # Names describe what the recording saw, not a device-side ABI.
    work=0x2012838
    algorithm=0x2015470
    a,b,gate=work+0xd37,algorithm+0xa86,work+0x255
    available=algorithm+0xac3
    relevant=[]
    for tick in fields.TICKS:
        taps=[s for s in z['colour_taps'] if s['frame']==tick]
        first=next(e for e in taps if e['point']=='ng_force_dirty')
        selected=[s for s in z['colour_io'] if s['tick']==tick and s['core']==first['core']
                  and s['task']==first['task'] and s['n']==1]
        begin=next(i for i,s in enumerate(selected) if s['at']==gate and s['kind']=='W')
        check=[i for i,s in enumerate(selected) if s['at']==gate and s['kind']=='R']
        exact(len(check),1,'one decision read')
        j=check[0]
        need(j>begin,'checked before reset')
        vals=[[d['kind'],d['old'],d['val']] for d in selected if d['at']==gate]
        reads=[s['old'] for s in selected[:begin] if s['kind']=='R' and s['at']==available]
        capture,=[e for e in taps if e['point']=='nf_worker_capture']
        row=dict(tick=tick,worker=first['core'],check=vals,availability=reads,
                 acquire=sum(e['point']=='nc_gamma_acquire' for e in taps),
                 capture=[capture['work_status'],capture['stage'][3]])
        if extra:
            inputs=selected[begin+1:begin+3]
            exact([(e['kind'],e['at']) for e in inputs],[('R',a),('R',b)],'direct input order')
            row['inputs']=[e['old'] for e in inputs]
            writes=[i for i,k in enumerate(selected) if k['kind']=='W' and k['at']==b]
            copies=[i for i,k in enumerate(selected) if k['kind']=='W' and k['at']==available]
            exact(len(writes),int(tick>14),'second input writes')
            if writes:
                i,=writes
                need(len(copies)==1 and i<copies[0]<begin,'work input order')
                e=selected[i]
                row['before_copy']=[e['old'],e['val'],e['head'][0]]
            else:
                row['before_copy']=None
        relevant.append(row)
    return relevant


def expected(role):
    rows=[]
    for i,tick in enumerate(fields.TICKS):
        current=int(i!=0)
        rows.append(dict(tick=tick,worker=3,check=[['W',0,0]]+([['W',0,1]] if i else [])+
                         [['R',current,None]],availability=[int(i==0 or role=='retained-input')],
                         acquire=1-current,capture=([0,0] if i else [1,6 if role=='native-reset' else 1]),
                         inputs=[0,current],before_copy=([int(i>1),1,8] if i else None)))
    return rows


def stripped(rows):
    return [{k:v for k,v in r.items() if k not in ('inputs','before_copy')} for r in rows]


def status_log(z,role):
    # Relative field location in the input object supplied to the accessor.
    records=[e for e in z['colour_io'] if 'source_object' in e]
    need(records,'missing input reader')
    owner=records[0]['source_object']
    need(owner and all(e['source_object']==owner for e in records),'mixed source object')
    word=owner+0x54
    timeline=[e for e in z['colour_io'] if fields.touches(e,word,4)]
    reads=[e for e in timeline if e['kind']=='R']
    need(all(e['n']==4 and e['at']==word for e in timeline),'partial word')
    for r,d in zip(reads,records,strict=True):
        exact([r['tick'],r['core'],r['task'],r['old'],d['head'][0]],
              [d['tick'],d['core'],d['task'],d['control_word'],d['control_word']],
              'input identity and value')
        need(z['colour_io'].index(r)<z['colour_io'].index(d),'late input')
    control=role=='253'
    summary=ledger.audit_queues(z['video_tracking'],role)
    exact(summary,ledger.expected(role)[0]['queue'],'queue reference')
    exact(ledger.raw_output(z),ledger.expected(role)[0]['output'],'table output')
    if not control:
        exact(points(z,True),expected('custom' if role=='activation' else role),
              'field order at input observer')
    return dict(writes=[[e['tick'],e['old'],e['val']] for e in timeline if e['kind']=='W'],
                copied=[[e['tick'],e['control_word'],e['val']] for e in records],
                transfers=summary['transfer_calls'])


def source_checks(lab):
    out={}
    for role in ('253','activation','native-reset'):
        token=fields.prior.VERSIONS[role][0]
        z,sha=fields.prior.trace(lab/('producer'+token+'302'))
        exact([z['order'],z['unicorn'],z['hardware_acceptance']],
              ['0123','2.1.4','pending'],'input domain')
        if role=='253':
            exact([z['invalid'],z['mmio']['error'][0]],[[],'unmodeled MMIO'],'reference stop')
        else:
            exact([z['mmio']['error'],[(i['op'],i['size']) for i in z['invalid']]],
                  [None,[[20,4]]],'extended stop')
        out[role]=dict(trace=sha,input=z['sha256'],status=status_log(z,role))
    return out


def check_sources(rows,digests):
    exact(sorted(rows),['253','activation','native-reset'],'source groups')
    for role,r in rows.items():
        verify_digest(r['trace'])
        digests.add(r['trace'])
        control=role=='253'
        ticks=[10] if control else [16,17,19,21]
        status=dict(writes=[[-1,0,0],[-1,0,8],[9 if control else 14,8,8]],
                    copied=[[t,8,1] for t in ticks],transfers=2 if control else 0)
        exact(r,dict(trace=r['trace'],input=cold.VERSIONS['253'] if control else
                     cold.CP_INPUTS[int(role=='native-reset')],status=status),'source observations')


def project(lab):
    out={}
    for role,tag in LABELS.items():
        observations={}
        pair=[]
        for prefix in ('guard','choice'):
            z,sha=fields.prior.trace(lab/(prefix+tag+'302'))
            action='native-reset' if role=='native-reset' else 'activation'
            series,seen=ledger.expected(action)
            exact([z['order'],z['unicorn'],z['hardware_acceptance'],z['mmio']['error'],
                   [(k['op'],k['size']) for k in z['invalid']]],
                  ['0123','2.1.4','pending',None,[[20,4]]],'scope')
            exact(z['sha256'],cold.CP_INPUTS[int(action=='native-reset')],'application identity')
            samples=[[r['frame'],r['sample']] for r in z.get('authored_upstream',[])]
            exact(samples,[[15,[0,1]]] if role=='retained-input' else [],'input group')
            exact(ledger.r2_schedule(z),series['schedule'],'publication order')
            exact(ledger.audit_queues(z['video_tracking'],action),series['queue'],'video')
            exact(ledger.raw_output(z),[],'no output')
            exact(ledger.taps(z,action),seen,'ownership')
            observations[prefix]=sha
            pair.append(points(z,prefix=='choice'))
        exact(pair[0],stripped(pair[1]),'observer comparison')
        out[role]=dict(traces=observations,samples=pair[1])
    return dict(schema=SCHEMA,roles=out,limits=LIMITS,source_checks=source_checks(lab))


def verify(data):
    exact(sorted(data),['limits','roles','schema','source_checks'],'keys')
    exact([data['schema'],data['limits']],[SCHEMA,LIMITS],'boundary')
    exact(sorted(data['roles']),sorted(LABELS),'input sets')
    digests=set()
    for role,record in data['roles'].items():
        exact(sorted(record),['samples','traces'],'role keys')
        exact(sorted(record['traces']),['choice','guard'],'observer count')
        for s in record['traces'].values():
            verify_digest(s)
            digests.add(s)
        exact(record['samples'],expected(role),'decision and results')
    exact(len(digests),6,'record reuse')
    check_sources(data['source_checks'],digests)
    exact(len(digests),9,'cross-group reuse')
    return dict(recordings=9,source_controls=3,paired_inputs=3,ticks_per_input=4,combinations=[[0,0],[0,1]],
                follow_up_acquires=0,last_published=4,**LIMITS)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--lab',type=Path)
    cli.add_argument('--write',type=Path)
    args=cli.parse_args()
    if args.write and not args.lab:
        cli.error('--write requires a completed lab')
    data=project(args.lab) if args.lab else read(DOC)
    result=verify(data)
    if args.write:
        with args.write.open('x',encoding='utf-8',newline='\n') as out:
            json.dump(data,out,sort_keys=True,indent=2)
            out.write('\n')
    elif args.lab:
        exact(data,read(DOC),'local projections')
    print(json.dumps(result,sort_keys=True))


if __name__=='__main__':
    main()

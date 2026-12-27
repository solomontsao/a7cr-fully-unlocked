"""Bounded colour-field observations for the R2 video and Gamma regressions.

Run without arguments to verify the public projections. The optional local
reader does not load application binaries or invoke any camera interfaces.
"""
import argparse
import json
from pathlib import Path

from . import firstframe_cold as cold
from . import firstframe_continuous as ledger
from . import firstframe_dispatch as prior
from .firstframe_cold import read, exact, need, verify_digest, DIGEST

DOC=ledger.DOC.with_name('fields.json')
SCHEMA='sd260-colour-inputs/1'
RUNS={'original':'origin253302', 'custom':'origin260302', 'clear':'originReset302',
      'work-copy':'varied260302','upstream':'source260302','upstream-clear':'sourceReset302',
      'upstream-later':'delayed260302'}
TICKS=(14,16,17,19)
BOUNDS=dict(ledger.LIMITS,real_producer_identified=False,verified_binding=False)


def byte_at(event,key,location):
    return (event[key] >> (8*(location-event['at']))) & 255


def touches(row,at,n=1):
    return row['at']<at+n and at<row['at']+row['n']


def flags(z,original):
    v=z['video_tracking']
    io=z['colour_io']
    log=z['colour_taps']
    scans=[]
    same=[]
    for i,k in enumerate(v):
        if k['point']!=('primary' if original else 'prepare'):
            continue
        base=k['args'][0]+0x14af
        accesses=[a for a in io if a['ve']==i+1 and touches(a,base,73)]
        exact([(r['kind'],r['at']-base,r['n']) for r in accesses],
              [('R',72,1)]+[('R',n,1) for n in range(72)]+
              ([] if original else [('W',72,1),('R',72,1)]),'observation order')
        exact(accesses[0]['old'],0,'already unusable')
        scans.append(dict(tick=k['frame'],scan_sha256=DIGEST(bytes(a['old'] for a in accesses[1:73])),
                          initial=accesses[0]['old'],count=len(accesses)))
        need(all(a['core']==k['core'] and a['task']==int(k['task'][0],16) for a in accesses),
             'mixed caller')
        if original:
            exact(v[i+1]['point'],'transfer','missing original transfer')
        else:
            w=accesses[-2]
            last=log[w['se']-1]
            exact([last['ve'],last['point'],last['regs'][0],w['old'],w['val'],accesses[-1]['old']],
                  [i+1,'return',0,0,1,1],'preparation result and marker')
            same.append((i,k['args'][0],base,w))
    result=dict(scans=scans)
    if original:
        return result
    i,subject,base,w=same[0]
    j,=tuple(n for n,e in enumerate(v) if e['point']=='primary')
    exact([v[j]['args'][0],v[j+1]['point'],v[j+1]['args'][0]],[subject,'reader-return',1],
          'primary ownership or return')
    first,=[a for a in io if a['ve']==j+1]
    exact([first['kind'],first['at'],first['n'],first['old'],first['task'],first['core']],
          ['R',base+72,1,1,int(v[j]['task'][0],16),v[j]['core']],'reader')
    a=next(n for n,k in enumerate(io) if k is w)
    b=next(n for n,k in enumerate(io) if k is first)
    middle=io[a+1:b]
    need(all(k['kind']!='W' or not touches(k,base,73) for k in middle),'intervening write')
    for k in v[i:j+1]:
        exact(k['q'],v[i]['q'],'different queue')
        need(k['point'] not in ('offer-video','free') or
             (k['point']=='free' and k['args'][1] not in [int(p,16) for p in k['q'][:2]]),
             'recycled identity')
    exact(sum(e['point']=='prepare' for e in v[i:j]),1,'renewed preparation')
    after=next(k for k in io[b+1:] if k['kind']=='W' and touches(k,base+72))
    result.update(transition=dict(write_tick=w['tick'],step=[w['old'],w['val']],
         between=len(middle),same_marker=[byte_at(e,'old',base+72) for e in middle
                                         if touches(e,base+72)],
         read_tick=first['tick'],read=first['old'],callback_accesses=1,
         next_change=[after['tick'],byte_at(after,'val',base+72)]))
    return result


def gamma(z,case):
    t=z['colour_taps']
    rows=[]
    for tick in TICKS:
        events=[(i,k) for i,k in enumerate(t) if k['frame']==tick]
        def one(name):
            idx,=[j for j,k in events if k['point']==name]
            return idx,t[idx]
        _,start=one('nc_begin')
        _,capture=one('nf_worker_capture')
        checks=[(i,k) for i,k in events if k['point']=='ng_force_dirty']
        need(checks,'cache observation absent')
        first=checks[0][1]
        need(len({e['task'] for e in [first,start,capture]})==3,'lost task boundary')
        begin=[start['input_pair'],first['input_pair']]
        steps=[]
        for i,k in checks:
            exact(ledger.pair_call(k,t[i+1]),1,'dirty response')
            steps.append('dirty')
        inner=sum(k['point']=='ng_inner_dirty' for i,k in events)
        acquires=sum(k['point']=='nc_gamma_acquire' for i,k in events)
        line=dict(tick=tick,serial=first['serial'],begin_then_dirty=begin,
                  dirty_returns=len(steps),inner=inner,acquire=acquires,
                  capture=[capture['work_status'],capture['stage'][3]])
        if case!='work-copy':
            # The work byte is the second byte of a wider store on entry.
            # Counting only writes beginning on the byte misses its clearing.
            work=0x2012838+0x5d
            buf=0x2015470+0xac2
            io=[e for e in z['colour_io'] if e['tick']==tick]
            writes=[e for e in io if e['kind']=='W' and touches(e,work)]
            need(writes and all(e['task']==first['task'] and e['core']==3 for e in writes),
                 'mixed Gamma worker')
            line['work']=[[e['n'],byte_at(e,'old',work),byte_at(e,'val',work)] for e in writes]
            copies=[]
            for i,k in enumerate(io):
                if k['kind']!='W' or not touches(k,buf,2):
                    continue
                src=io[i-1]
                exact([src['kind'],src['n'],src['old'],src['task'],k['task'],k['n']],
                      ['R',1,k['val'],first['task'],first['task'],1],'input read and write')
                need(io.index(writes[0])<i and src['at']!=k['at'],'input order')
                copies.append((src['at'],k['at'],k['val']))
            if copies:
                need(len(copies)==2 and copies[0][0]+1==copies[1][0] and
                     [s[1] for s in copies]==[buf,buf+1],'nonconsecutive inputs')
            line['source_copy']=[x[2] for x in copies]
        rows.append(line)
    return rows


def project(lab):
    out={}
    for case,name in RUNS.items():
        z,sha=prior.trace(lab/name)
        control=case=='original'
        clear=case in ('clear','upstream-clear')
        role='253' if control else 'native-reset' if clear else 'activation'
        exact([z['unicorn'],z['order'],z['hardware_acceptance']],['2.1.4','0123','pending'],'input')
        if control:
            exact([z['invalid'],z['mmio']['error'][0]],[[],'unmodeled MMIO'],'read stop')
        else:
            exact([z['mmio']['error'],[(i['op'],i['size']) for i in z['invalid']]],
                  [None,[[20,4]]],'write stop')
        actual=dict(queue=ledger.audit_queues(z['video_tracking'],role),output=ledger.raw_output(z))
        if not control:
            actual['schedule']=ledger.r2_schedule(z)
        want,tap=ledger.expected(role)
        exact(actual,want,'independent schedule')
        exact(ledger.taps(z,role),tap,'call ownership')
        row=dict(trace=sha,input=z['sha256'],role=role,stop='read-limit' if control else 'unmapped-write',
                 supplied=[[k['frame'],k['external_gamma_input']] for k in z['controlled_gamma']],
                 source=[[k['frame'],k['sample']] for k in z.get('authored_upstream',[])])
        if case!='work-copy':
            row['flags']=flags(z,control)
        if not control:
            row['gamma']=gamma(z,case)
        out[case]=row
    return dict(schema=SCHEMA,limits=BOUNDS,runs=out)


SCAN='8070a9096718d73219757e92c9e8975284a0767fe295f5b1886a133dff8412b5'


def expected(case,trace):
    control=case=='original'
    clear=case in ('clear','upstream-clear')
    before=case in ('upstream','upstream-clear')
    delayed=case=='upstream-later'
    supplied=[[7,[0,1]]]
    if case=='work-copy':
        supplied.extend([[17,[1,1]],[19,[2,1]]])
    info=dict(trace=trace,input=cold.VERSIONS['253'] if control else cold.CP_INPUTS[int(clear)],
              role='253' if control else 'native-reset' if clear else 'activation',
              stop='read-limit' if control else 'unmapped-write',supplied=supplied,
              source=[[15,[0,1]]] if before else [[17,[1,1]]] if delayed else [])
    if case!='work-copy':
        info['flags']=dict(scans=[dict(tick=t,scan_sha256=SCAN,initial=0,count=73 if control else 75)
                                 for t in ((9,10) if control else (14,16,19))])
        if not control:
            info['flags']['transition']=dict(between=23,callback_accesses=1,next_change=[19,0],
                read=1,read_tick=15,same_marker=[1,1,1],step=[0,1],write_tick=14)
    if not control:
        gamma=[]
        for i,t in enumerate(TICKS):
            phases=['0001/0001','0001/0000','0000/0000','0000/0000']
            if before:
                phases=['0001/0001']*4
            if delayed:
                phases[2:]=['0000/0101','0101/0101']
            if case=='work-copy':
                phases[2:]=['0101/0000','0201/0000']
            g=dict(tick=t,serial=i+4,begin_then_dirty=phases[i].split('/'),
                   dirty_returns=1+int(i==0),inner=int(i==0),acquire=int(i==0),
                   capture=[1,6 if clear else 1] if not i else [0,0])
            if case!='work-copy':
                g.update(work=[[4,int(i<2),0]]+([] if i else [[1,0,1]]),
                         source_copy=list(bytes.fromhex(g['begin_then_dirty'][1])) if i else [])
            gamma.append(g)
        info['gamma']=gamma
    return info


def verify(data):
    exact(sorted(data),['limits','runs','schema'],'evidence root')
    exact([data['schema'],data['limits']],[SCHEMA,BOUNDS],'claims')
    exact(sorted(data['runs']),sorted(RUNS),'cases')
    seen=set()
    for case,k in data['runs'].items():
        verify_digest(k['trace'])
        seen.add(k['trace'])
        exact(k,expected(case,k['trace']),case+' data or time order')
    exact(len(seen),7,'duplicate recording')
    return dict(runs=len(seen),independent_flag_scans=17,active_slot=5,
        observed_main_calls_with_marker_one=5,matched_table_uploads_260=0,
        four_stage_publications_per_260_record=4,extra_input_controls=4,
        upstream_available_does_not_imply_gamma=True,**BOUNDS)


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

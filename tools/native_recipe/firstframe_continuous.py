"""Offline R2 video handoff evidence. This module can only read logs.

The optional raw observer checks each admission, descriptor and return in order.
The public reader rechecks the redacted relationships, including refusals.
"""
import argparse
import json
from pathlib import Path
import struct

from . import firstframe_cold as cold
from . import firstframe_dispatch as prior
from .firstframe_cold import exact, need, verify_digest, read, DIGEST

DOC=prior.DOC.with_name('continuous.json')
SCHEMA='sd260-video-batches/1'
REPEATS={'absent':'first-limit','await':'extended','proof':'call-observer'}
ROLES=tuple(prior.VERSIONS)
R2=prior.STUDY
LIMITS=dict(camera_io=False,diagnostic_only=True,verified_ipc=False,
            isp_completion=False,isp_reset=False,recovered=False,firmware_ready=False,
            complete_video_coverage=False,confirmed_270_cause=False)
PAIRS={'primary':'wrapper','other-handler':'other-wrapper'}


def raw_output(z):
    from .cp_publication_ack_probe import CHUNKS,TARGETS
    from .cp_upload_receipt_probe import GATE
    bus=z['lut_bus']
    result=[]
    need(len(bus)%408==0,'partial table')
    indices=[GATE,GATE]+[p+j for p,n in CHUNKS for j in range(0,n,4)]+[GATE]
    for offset in range(0,len(bus),408):
        burst=bus[offset:offset+408]
        tick=burst[0][0]
        channel=burst[0][3]
        need(0<=channel<len(TARGETS),'unexpected output group')
        exact([e[4] for e in burst],indices,'table fragments')
        exact([e[6] for e in (burst[0],burst[1],burst[-1])],[0,1,0],'gate states')
        need(all(e[0]==tick and e[1]==0 and e[3]==channel and e[5]==4 and
                 type(e[6]) is int and e[2]>0 for e in burst),'mixed source or non-write')
        events=z['video_tracking']
        labels=[events[e[2]-1]['point'] for e in burst]
        exact(labels,['transfer']+['lock-transfer']*406+['unlock-transfer'],'transfer scope')
        exact([events[e[2]-1]['frame'] for e in burst],[tick]*408,'transfer tick')
        data=[(e[4],e[6]) for e in burst[2:-1]]
        writes=[(page+disp-TARGETS[channel],value) for at,core,pc,page,disp,n,value
                in z['peripheral_output'] if at==tick and core==0 and n==4 and
                CHUNKS[0][0]<=page+disp-TARGETS[channel]<sum(CHUNKS[-1])]
        exact(data,writes,'dual recorder')
        payload=b''.join(struct.pack('<I',word) for _,word in data)
        result.append(dict(tick=tick,gate=[0,1,0],segment_words=[n//4 for _,n in CHUNKS],
                           words=len(data),positions=len(set(d for d,_ in data)),
                           bytes=len(payload),sha256=DIGEST(payload)))
    return result


def number(a):
    return int(a,16) if isinstance(a,str) else a


def depth(k):
    return number(k['q'][2])


def free(k):
    return number(k['pool'][2])


def audit_queues(v,role):
    from tests.test_sd260_firstframe_video_returns import check_pair, fields, args
    cut=next(i for i,e in enumerate(v) if e['point']=='second-offered')
    _,_,(empty,full,first,aux)=check_pair(v[:cut+1],None)
    shapes=(first[2:7],aux[2:7])
    count,live,seen,returned,offers,posts,main=0,[],set(),[],[],[],[]
    alloc={}
    for i,k in enumerate(v):
        p=k['point']
        if p=='offer-video':
            after=v[i+1]
            need(after['point'] in ('first-offered','second-offered'),'non-adjacent allocation')
            node=args(after)[0]
            kind=int(after['point']=='second-offered')
            exact([depth(k),depth(after),free(after),fields(k,'pool',3)[0]],
                  [len(live),len(live)+1,free(k)-1,node],'allocation effect')
            desc=fields(after,'video_tail',10)
            need(node not in live and desc[2:7]==shapes[kind],'duplicate node or invalid role')
            exact([args(k)[2],args(k)[3],args(after)[3],desc[7:10]],
                  [desc[7],0,desc[7],[desc[7],0,desc[7]]],'subject')
            need(desc[7] and after['frame']==k['frame'],'empty or mixed allocation')
            if kind:
                need(live and alloc[live[-1]][1:]==(0,desc[7]),'not a pair')
            count+=1
            alloc[node]=(count,kind,desc[7])
            live.append(node)
            seen.add(node)
            offers.append([k['frame'],kind,depth(after)])
        elif p=='post':
            posts.append([k['frame'],depth(k)])
            if not depth(k):
                continue
            order=['post','compare','matched','continue-post','walk']
            nodes=list(live)
            ends=[]
            for node in nodes:
                seq,kind,subject=alloc[node]
                handler='other-handler' if kind else 'primary'
                order.extend([PAIRS[handler],handler])
                j=i+len(order)-2
                if v[j+2]['point']=='transfer':
                    need(not kind and args(v[j+2])[5]==subject,'transfer binding')
                    order.extend(['transfer','lock-transfer','unlock-transfer'])
                ends.append((node,j,i+len(order)))
                order.append('reader-return')
            order+=['recycle']+['free']*len(nodes)
            group=v[i:i+len(order)]
            exact([x['point'] for x in group],order,'callback sequence')
            need(all((x['task'],x['core'])==(k['task'],k['core']) for x in group),'mixed dispatch')
            request=args(k)[0]
            need(request and args(v[i+1])[1]==args(v[i+1])[9]==args(v[i+4])[9]==request,
                 'POST request mismatch')
            for rank,(node,j,ret) in enumerate(ends):
                seq,kind,subject=alloc[node]
                d=node+8
                wrap,call,end=v[j],v[j+1],v[ret]
                shape=shapes[kind]
                exact(args(wrap)[:4],[d,subject,0,shape[0]],'wrapper body')
                exact(args(call)[:4],([subject,subject,shape[2],shape[0]] if kind else
                                      [subject,0,0,shape[2]]),'handler body')
                for e in (wrap,call,end):
                    exact([args(e)[5:7],args(e)[8:10]],[[node,d],[empty[0],request]],
                          'recycled descriptor')
                    exact(depth(e),len(nodes),'premature unlink')
                fr=i+len(order)-len(nodes)+rank
                exact([args(v[fr])[:2],free(v[fr+1])],[[empty[3],node],free(v[fr])+1],
                      'node release')
                returned.append(seq)
                if not kind:
                    main.append(args(end)[0])
            exact(depth(v[i+len(order)]),0,'queue drain')
            live.clear()
    exact([depth(v[-1]),count],[len(live),len(returned)+len(live)],'queue accounting')
    exact(sum(k['point']=='reader-return' for k in v),len(returned),'unbound return')
    return dict(admissions=offers,post_depth=posts,returned=returned,main_results=main,
                distinct_nodes=len(seen),remaining=depth(v[-1]),pool_free=free(v[-1]),
                transfer_calls=sum(k['point']=='transfer' for k in v))


def r2_schedule(z):
    v=z['video_tracking']
    added=[a for a in v if a['point']=='offer-video']
    subjects=[a['args'][2] for a in added[::2]]
    alias=list(dict.fromkeys(subjects))
    batches=[[e['frame'],e['request'],e['lease'],e['serial'],e['release'],alias.index(subject)+1]
             for e,subject in zip(added[::2],subjects,strict=True)]
    sequence=['enqueue-post','delivery','post','compare','matched','continue-post','walk',
              'wrapper','primary','reader-return','other-wrapper','other-handler','reader-return',
              'recycle','free','free','callback-done','exit']
    start=next(i for i,k in enumerate(v) if k['point']=='enqueue-post' and depth(k))
    group=v[start:start+len(sequence)]
    exact([e['point'] for e in group],sequence,'unmatched dispatch')
    exact([e['args'][i] for e,i in zip(group[:3],[0,1,0],strict=True)],[78]*3,'request id')
    exact(group[1]['post'][:3],[8,1,8],'scheduled ticket')
    for e in group[:-1]:
        exact([e['frame'],e['request'],e['lease'],e['serial'],e['release'],e['route']],
              [15,78,8,4,4,15],'mixing requests or generations')
    for e in group[2:-1]:
        exact([e['post'][:3],e['access'][13:16]],[ [8,1,(1<<31)|8],[4,8,1] ],'active POST')
    last=group[-1]
    exact([last['lease'],last['post'][:3],last['access'][13:16]],
          [0,[8,0,0],[4,0,0]],'unreleased ticket')
    checkpoint=[[t['point'],depth(t),free(t),t['lease'],t['release']] for t in
                (group[2],group[-2],last)]
    workers=[]
    for item in z['lab']['windows']:
        if item['frame']<14:
            continue
        s=struct.unpack('<192I',bytes.fromhex(item['state']))
        workers.append([item['frame'],s[1],s[2],s[23],s[6:8],s[14:16],s[55:60],
                        s[109],s[29],s[123]])
    banks=[]
    for b in z['published_banks']:
        exact([b['stages_returned'],b['receipts'],b['source_committed'],b['released'],
               b['hardware_latched']],[[4,4],15,1,True,False],'bank commitment')
        exact(b.get('payload_sha256'),b.get('sealed_sha256'),'sealing')
        banks.append([b['frame'],b['epoch'],b['gamma_bank'],b['colour_bank'],b['action'],
                      b['has'],b['marks'],b.get('payload_sha256')])
    return dict(offers=batches,checkpoint=checkpoint,windows=workers,banks=banks)


def pair_call(a,b):
    exact([a['lr'],a['sp'],a['core'],a['task'],a['ve']],
          [b['addr'],b['sp'],b['core'],b['task'],b['ve']],'call return identity')
    exact(b['point'],'return','missing result')
    return b['regs'][0]


def taps(z,role):
    v=z['video_tracking']
    t=z['colour_taps']
    per_call=[]
    for i,k in enumerate(v):
        if k['point']!='primary':
            continue
        tail=next(n for n in range(i+1,len(v)) if v[n]['point']=='reader-return')
        inside=[a for a in t if i<a['ve']<=tail]
        if role=='253':
            exact([a['point'] for a in inside],['original-flag-check','return'],'original call')
            exact(inside[0]['regs'][0],k['args'][0]+0x14af,'different original subject')
            per_call.append([k['frame'],pair_call(*inside)])
        else:
            exact(inside,[],'extra observed readiness at callback')
            per_call.append([k['frame'],None])
    if role=='253':
        return dict(main=per_call)
    prepared=[]
    windows={w['frame']:struct.unpack('<192I',bytes.fromhex(w['state']))
             for w in z['lab']['windows']}
    starts=[a for a in t if a['point']=='np_readiness']
    exact(len(starts),sum(e['point']=='prepare' for e in v),'unmatched prepare')
    for s in starts:
        j=s['ve']
        prior_event=v[j-1]
        tick=s['frame']
        exact([prior_event['point'],prior_event['frame']],['prepare',tick],'timing')
        obj=prior_event['args'][0]
        subjects=[a['args'][2] for a in v[:j] if a['frame']==tick and a['point']=='offer-video']
        exact(subjects,[obj,obj],'unrelated preparation')
        x=[a for a in t if a['ve']==j]
        exact([a['point'] for a in x],[
             'np_readiness','original-flag-check','return','np_frame_ready','np_read_try',
             'return','nf_frame_readable','nf_frame_epoch','return','return',
             'np_read_end','return','return','return'],'call tree')
        for n in (0,1,3):
            exact(x[n]['regs'][0],obj+0x14af,'flag identity')
        for n in (6,7):
            exact(x[n]['regs'][0],obj+0x2e7c,'epoch argument')
        pairs=[(1,2),(4,5),(7,8),(6,9),(10,11),(3,12),(0,13)]
        res=[pair_call(x[a],x[b]) for a,b in pairs]
        before,after=windows[tick-1][144:150],windows[tick][144:150]
        exact(before,after,'pool changed')
        want,ready,base,size,count,_=before
        exact([want,ready,size,count],[1,1,0xc80000,490],'pool layout')
        outside=not base<=obj<base+size
        prepared.append(dict(tick=tick,published=s['release'],pool_frames=count,
            outside=outside,results=res,readers=[x[n]['access'][2] for n in (4,5,11)],
            cumulative=[x[n]['access'][9] for n in (4,11)]))
    return dict(main=per_call,preparation=prepared)


def sample(folder,role,variant):
    z,sha=prior.trace(folder)
    exact([z['order'],z['unicorn'],z['hardware_acceptance']],['0123','2.1.4','pending'],'replay')
    tick=prior.VERSIONS[role][1]
    exact([s[:2] for s in z['absent_ready']],[[tick,2]]*201,'no-ready input')
    stopping='read-limit'
    if z['invalid']:
        exact([z['mmio']['error'],[(k['op'],k['size']) for k in z['invalid']]],
              [None,[[20,4]]],'stop')
        stopping='unmapped-write'
    else:
        exact([z['mmio']['error'][0],z['mmio']['error'][1][:2]],
              ['unmodeled MMIO',[2,'R']],'read boundary')
    v=z['video_tracking']
    series=dict(queue=audit_queues(v,role),output=raw_output(z))
    if role in R2:
        series.update(schedule=r2_schedule(z))
    metadata=dict(trace=sha,input=z['sha256'],stop=stopping,samples=len(z['absent_ready']))
    return series,metadata,taps(z,role) if variant=='proof' else None


def project(lab):
    rows={}
    for role,(name,_) in prior.VERSIONS.items():
        attempts={}
        record=None
        checks=None
        for prefix,out in REPEATS.items():
            if role=='270' and prefix=='proof':
                continue
            series,metadata,tap=sample(lab/(prefix+name+'302'),role,prefix)
            if record is None:
                record=series
            exact(series,record,'independent replay mismatch')
            attempts[out]=metadata
            if tap:
                checks=tap
        rows[role]=dict(series=record,runs=attempts,taps=checks)
    return dict(schema=SCHEMA,records=rows,limits=LIMITS)


def expected(role):
    first={'253':[9,10],'270':[13,15,17,19]}.get(role,[14,16,19,21])
    returned={'253':[1,2,3],'270':[]}.get(role,[1,2])
    mains={'253':[0,0],'270':[]}.get(role,[1])
    available={'253':29,'270':23}.get(role,25)
    total={'253':3,'270':8}.get(role,6)
    posts={'253':[[7,0],[8,0],[9,2],[10,1]],'270':[]}.get(role,[[9,0],[11,0],[13,0],[15,2]])
    offers=[]
    size=0
    for tick in first:
        if tick==10 or (role in R2 and tick==16):
            size=0
        for kind in range(1 if tick==10 else 2):
            size+=1
            offers.append([tick,kind,size])
    results=[dict(tick=t,gate=[0,1,0],segment_words=prior.SIZES,words=405,
                  positions=405,bytes=1620,sha256=cold.PAYLOAD)
             for t in first if role=='253']
    q=dict(admissions=offers,post_depth=[[i,0] for i in range(3,7)]+posts,
           returned=returned,main_results=mains,distinct_nodes=total,
           remaining=len(offers)-len(returned),pool_free=available,transfer_calls=len(results))
    series=dict(queue=q,output=results)
    if role not in R2:
        return series,dict(main=[[9,1],[10,1]]) if role=='253' else None
    clear=role=='native-reset'
    mark=6 if clear else 1
    full=[mark,mark,0,mark,mark]
    windows=[]
    for i,serial in enumerate([4,4,5,6,6,7,7,8]):
        last=i==7
        request=[78,78,80,80,80,83,83,85][i]
        marks=(full if i<2 else [mark,mark,0,0,mark] if i==2 else
               [0]*5 if last else [6,6,0,0,6])
        windows.append([14+i,serial,0 if i in (1,4,6) else serial,request,
            [3,2] if last else [4,4],[int(i>2)]*2,marks,4 if i else 3,2064 if last else 0,0])
    series['schedule']=dict(
        offers=[[14,78,8,4,3,1],[16,80,9,5,4,2],[19,83,10,7,4,3],[21,85,11,8,4,1]],
        checkpoint=[['post',2,30,8,4],['callback-done',0,32,8,4],['exit',0,32,0,4]],
        windows=windows,
        banks=[[7+2*i,i,i%2,i%2,2 if clear else 4,0 if clear else 1,full,
                None if clear else cold.PAYLOAD] for i in range(1,5)])
    calls=dict(main=[[15,None]],preparation=[dict(
        tick=tick,published=3 if i==0 else 4,pool_frames=490,outside=True,
        results=[1,1,0,0,1,0,0],readers=[0,1,0],cumulative=[i+1,i+2])
        for i,tick in enumerate((14,16,19))])
    return series,calls


def verify(data):
    exact(sorted(data),['limits','records','schema'],'top-level keys')
    exact(data['schema'],SCHEMA,'schema')
    exact(data['limits'],LIMITS,'claims')
    traces=set()
    exact(sorted(data['records']),sorted(ROLES),'roles')
    for role,case in data['records'].items():
        exact(sorted(case),['runs','series','taps'],'case')
        names=list(REPEATS.values())[:2 if role=='270' else 3]
        exact(sorted(case['runs']),sorted(names),'observations')
        for name,meta in case['runs'].items():
            stop='read-limit' if name=='first-limit' or role=='253' else 'unmapped-write'
            target=cold.VERSIONS.get(role,cold.CP_INPUTS[int(role=='native-reset')])
            verify_digest(meta['trace'])
            traces.add(meta['trace'])
            exact(meta,dict(trace=meta['trace'],input=target,stop=stop,samples=201),'recording')
        series,tap=expected(role)
        exact(case['taps'],tap,'reader scope')
        exact(case['series'],series,'allocation, ownership, accounting or output')
    exact(len(traces),11,'overlapping evidence')
    return dict(recordings=len(traces),scenarios=4,active_slot=5,
        per_253=dict(admitted=3,returned=3,transfers=2,table_bytes=3240,with_gate_bytes=3264),
        per_260=dict(software_publications=4,first_video_post_tick=15,admitted=8,returned=2,
          last_depth=6,transfers=0,missing_gamma_from=5,preparation_calls_outside_pool=3),
        per_270=dict(admitted=8,returned=0,last_depth=8,transfers=0),**LIMITS)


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

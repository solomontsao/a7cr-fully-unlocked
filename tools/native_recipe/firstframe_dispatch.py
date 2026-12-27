"""R2 colour scheduling: redacted observations of the running timer child.

No camera access or program execution. Optional local evidence projection only.
No values in this module may be treated as a peripheral or recovery response.
"""
import argparse
import json
from dataclasses import asdict
from pathlib import Path
import struct

from . import firstframe_cold as cold
from .firstframe_cold import read, exact, need, verify_digest, DIGEST

DOC=cold.ARCHIVE.with_name('dispatch.json')
SCHEMA='firstframe-scheduling/1'
VERSIONS={'253':('253',9),'270':('270',13),'activation':('260',14),'native-reset':('Reset',14)}
GROUPS={'held':('later',97,'four-ticks'),'mask':('masked',17,'unmodeled-read'),
        'echo':('serial',26,'poll-limit'),'timeout':('natural',18,'next-output')}
STUDY=('activation','native-reset')
SIZES=[75,60,60,48,50,40,40,32]
BOUNDS=dict(camera_io=False,hardware_result=False,isp_latch=False,isp_reset=False,
            confirmed_270_cause=False,firmware_ready=False,all_async_paths=False)
JOB_ROLES=['task-A','task-B','task-C']*3


def trace(folder):
    item,=folder.glob('*-trace.json')
    return read(item),DIGEST(item.read_bytes())


def timer_windows(z,pulse):
    result=[]
    for raw in z['lab']['windows']:
        if raw['frame']<pulse:
            continue
        w=struct.unpack('<192I',bytes.fromhex(raw['state']))
        timers=w[116:136]
        result.append(dict(tick=raw['frame'],worker_state=list(w[6:8]),serial=w[1],work=w[2],
           phase=w[22],lease=w[18],source_due=w[21],source_denied=w[26],
           source_committed=w[25],timer_held=bool(w[29] & (1<<31)),other_aux=w[29]&0x7fffffff,
           stage=list(w[55:60]),published=w[109],timer_lease=timers[0],armed=timers[2],
           inside=timers[4],submitted=timers[5],pending=timers[6],running=timers[7],
           expiry=timers[10],parent_returns=timers[11],ninth_target=timers[14]&255))
    return result


def check_output(z):
    # The three strobes do not identify a hardware receipt. Track the actual
    # data separately, co-indexed with the surrounding software call sequence.
    from .cp_publication_ack_probe import CHUNKS, TARGETS
    from .cp_upload_receipt_probe import GATE
    stream=z['lut_bus']
    if not stream:
        return None
    events=z['video_tracking']
    exact(len(stream),408,'partial or repeated LUT')
    group=stream[0][3]
    need(0<=group<len(TARGETS),'unknown channel')
    exact([s[4] for s in stream],[GATE,GATE]+
          [p+j for p,n in CHUNKS for j in range(0,n,4)]+[GATE],'out of order or incomplete table')
    exact([s[6] for s in (stream[0],stream[1],stream[-1])],[0,1,0],'software gate order')
    parts=stream[2:-1]
    seen=[events[e[2]-1]['point'] for e in stream]
    exact(seen,['transfer']+['lock-transfer']*406+['unlock-transfer'],'outside first callback')
    need(all(e[0]==9 and e[1]==0 and e[3]==group and e[5]==4 and type(e[6]) is int for e in stream),
         'unexpected mixed origin or read')
    words=[(e[4],e[6]) for e in parts]
    port=[(page+offset-TARGETS[group],value)
          for tick,core,pc,page,offset,size,value in z['peripheral_output']
          if TARGETS[group]<=page+offset<TARGETS[group]+65536
          and CHUNKS[0][0]<=page+offset-TARGETS[group]<=CHUNKS[-1][0]+CHUNKS[-1][1]-4]
    exact(words,port,'two store observers')
    payload=b''.join(struct.pack('<I',value) for offset,value in words)
    return dict(gate=[0,1,0],tick=9,segments=[length//4 for _,length in CHUNKS],
                words=len(parts),unique_positions=len(set(t[0] for t in words)),
                payload_bytes=len(payload),payload_sha256=DIGEST(payload),channel=group,
                primary_transfers=1,auxiliary_transfers=0,isp_receipt=False)


def target_job(z):
    # The wrapper for A, B and C shares a return site. The trace label for
    # this common site must not be used to decide which target ran.
    events=z['timed_job_trace']
    jobs=[(j,e) for j,e in enumerate(events) if e['name']=='nt_job' and e['lease']==8]
    exact([e['index'] for j,e in jobs],list(range(9)),'timer jobs')
    done=[]
    for n,(j,e) in enumerate(jobs):
        k=events[j+1]
        exact([e['owner'],e['tm'][7],k['name'],k['lease'],k['tm'][7]],
              [8,0,JOB_ROLES[n],8,1<<n],'timer dispatch')
        exact([e['task'],e['core']],[k['task'],k['core']],'dispatcher context')
        stop=jobs[n+1][0] if n<8 else len(events)
        done.append(any(t['name'].endswith('-ret') and
                        (t['task'],t['core'],t['sp'])==(k['task'],k['core'],k['sp'])
                        for t in events[j+2:stop]))
    origin=events[jobs[-1][0]+1]
    after=events[jobs[-1][0]+2:]
    exact([e['name'] for e in after],['serial','serial','end'],'last callback')
    for q in after[:2]:
        exact([q['frame'],q['core'],q['task'],q['lease'],q['aux'],q['tm'][6],q['tm'][7]],
              [14,origin['core'],origin['task'],8,1<<31,0,256],'serial and worker correlation')
        need(q['sp']<origin['sp'],'nested observation')
    return dict(ordinal=9,target_class=3,returned=done,serial_samples=2,same_task=True,
                same_core=True,cleared=False)


def project(lab):
    from tests.test_sd260_firstframe_video_returns import project as pair
    rows={}
    for label,(token,tick) in VERSIONS.items():
        for group,(prefix,_,stop) in GROUPS.items():
            z,sha=trace(lab/(prefix+token+'302'))
            expected=cold.VERSIONS.get(label,cold.CP_INPUTS[int(label=='native-reset')])
            exact([z['sha256'],z['order'],z['invalid'],z['unicorn'],z['hardware_acceptance']],
                  [expected,'0123',[],'2.1.4','pending'],'input and execution')
            video=z['video_tracking']
            observed=video
            idx=next(i for i,v in enumerate(video) if v['point']=='second-offered')
            if label=='253':
                # Stop this node-identity check at the original first batch exit.
                end=next(i for i in range(idx+1,len(video)) if video[i]['point']=='exit')
                observed=video[:end+1]
            summary=asdict(pair(observed))
            clock=None
            error=z['mmio']['error']
            if group=='held':
                exact([error,z.get('limit')],[None,'bounded observation while serial pending'],
                      'diagnostic horizon')
                before,after=(z['clock_hold'][k] for k in ('before','offered'))
                delta=[x-y for x,y in zip(after['ins'],before['ins'],strict=True)]
                exact(before['owner'],2,'owner')
                clock=dict(start=before['pulse'],end=after['pulse'],instructions=delta,
                           start_depth=before['depth'],end_depth=after['depth'],
                           subsequent_events=after['seen']-before['seen'])
            else:
                exact(error[0],'MMIO poll limit' if group=='echo' else 'unmodeled MMIO','stop')
                exact(error[1][:2],[2,'W' if group=='timeout' else 'R'],'stop origin')
            row=dict(sha256=sha,input_sha256=expected,cores=z['instructions'],
                     streams=z['instruction_address_sha256'],pending_hardware=True,
                     pulses=len(z['pulses']),end=stop,last_video_tick=video[-1]['frame'],
                     second_offer=tick,control_samples=len(z['serial_shadow']),clock=clock,
                     pair=summary,output=check_output(z),windows=[] if label=='253'
                     else timer_windows(z,tick))
            if group=='timeout':
                row['control_reads']=sorted(entry[0] for entry in z['serial_reads'].values())
                exact(sum(e[-1] is None for e in z['external_empty_serial'])>0,True,'control input')
            if group=='held' and label in STUDY:
                follow,receipt=trace(lab/('timed'+token+'302'))
                for key in ('sha256','instructions','instruction_address_sha256','state_sha256',
                            'video_tracking','clock_hold','peripheral_output','lut_bus','serial_shadow'):
                    exact(follow[key],z[key],'observation changed '+key)
                row['job']=dict(target_job(follow),trace_sha256=receipt)
            rows[group+'/'+label]=row
    return dict(schema=SCHEMA,format=[8,2],bounds=BOUNDS,records=rows)


def expected_window(label, tick, offset):
    historic=label=='270'
    lease=7 if historic else 8
    returned=49 if historic else 56
    marker=0 if historic else 6 if label=='native-reset' else 1
    # Interpret the 2.70 sample as a positional comparison only, not ABI proof.
    return dict(tick=tick+offset,worker_state=[5,5] if historic else [4,4],serial=4,work=4,
        phase=4,lease=lease,source_due=int(offset>0),source_denied=min(7+offset,10),
        source_committed=0,timer_held=True,other_aux=0,
        stage=[marker,marker,0,marker,marker],published=0 if historic else 3,timer_lease=lease,
        armed=0,inside=0,submitted=9,pending=0,running=1<<8,expiry=returned,parent_returns=returned,
        ninth_target=3)


def verify(data):
    exact(sorted(data),['bounds','format','records','schema'],'fields')
    exact([data['schema'],data['format'],data['bounds']],[SCHEMA,[8,2],BOUNDS],'authority')
    rows=data['records']
    exact(sorted(rows),sorted(g+'/'+k for g in GROUPS for k in VERSIONS),'scope')
    history=read(cold.ARCHIVE)
    cold.verify(history)
    for p in history['cases']['activation']['publish']:
        exact([p['payload_sha256'],p['expected_sha256'],p['sealed_sha256']],[cold.PAYLOAD]*3,
              'NC reference')
    traces=set()
    for label,(_,tick) in VERSIONS.items():
        only=label=='253'
        expected=cold.VERSIONS.get(label,cold.CP_INPUTS[int(label=='native-reset')])
        for group,(_,samples,ending) in GROUPS.items():
            name=group+'/'+label
            x=rows[name]
            hold=group=='held'
            verify_digest(x['sha256'])
            traces.add(x['sha256'])
            exact([len(x['cores']),len(x['streams'])],[4,4],'CPU contexts')
            for h,n in zip(x['streams'],x['cores'],strict=True):
                verify_digest(h)
                need(type(n) is int and n>0,'instruction count')
            out=None
            if only:
                out=dict(gate=[0,1,0],tick=9,segments=SIZES,words=sum(SIZES),unique_positions=405,
                      payload_bytes=1620,payload_sha256=cold.PAYLOAD,channel=3,primary_transfers=1,
                      auxiliary_transfers=0,isp_receipt=False)
            unrelated=1 if only else 3
            expected_pair=dict(failed_compares=0,final_depth=0 if only else 2,
                  handler_returns=2 if only else 0,node_returns=2 if only else 0,offer_tick=tick,
                  primary_transfers=int(only),release_tick=tick if only else None,
                  secondary_transfers=0,unrelated_frees=unrelated,unrelated_wrappers=unrelated,
                  walk_tick=tick if only else None)
            clock=None
            if hold:
                counts=x['clock']['instructions']
                need(len(counts)==4 and all(type(n) is int and (n==0 if i==2 else n>0)
                     for i,n in enumerate(counts)),'only producer core held')
                depth=0 if only else 2
                clock=dict(start=tick,end=tick+4,instructions=counts,start_depth=depth,
                           end_depth=depth,subsequent_events=17 if only else 0)
            want=dict(sha256=x['sha256'],input_sha256=expected,cores=x['cores'],streams=x['streams'],
                pending_hardware=True,pulses=tick+(5 if hold else 1),end=ending,
                last_video_tick=12 if only and hold else tick,second_offer=tick,
                control_samples=samples,clock=clock,pair=expected_pair,output=out,
                windows=[] if only else [expected_window(label,tick,i) for i in range(5 if hold else 1)])
            if group=='timeout':
                want['control_reads']=[50003]*8+[202004]*2
            if hold and label in STUDY:
                trace_sha=x['job']['trace_sha256']
                verify_digest(trace_sha)
                traces.add(trace_sha)
                want['job']=dict(ordinal=9,target_class=3,returned=[True]*8+[False],
                     serial_samples=2,same_task=True,same_core=True,cleared=False,trace_sha256=trace_sha)
            exact(x,want,name+' correlation')
    exact(len(traces),len(rows)+len(STUDY),'reused log')
    return dict(runs=len(rows),held_runs=len(VERSIONS),independent_taps=len(STUDY),
                old_253_cpu_transfers=sum(t['output'] is not None for t in rows.values()),
                transfers_260=sum(t['pair']['primary_transfers'] for key,t in rows.items()
                                   if key.split('/')[-1] in STUDY),
                active_slot=5,bytes_per_lut=1620,blocked_ordinal=9,**BOUNDS)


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

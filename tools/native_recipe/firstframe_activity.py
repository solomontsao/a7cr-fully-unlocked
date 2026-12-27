"""Correlate camera application POSTs with queue occupancy in completed CPU logs.

Public mode is data-only. --lab reads completed lab reports and checks each
execution against its separately recorded four-core reference. No device I/O.
"""
import argparse
import json
from pathlib import Path
import struct
from . import firstframe_cold as cold
from .firstframe_cold import DIGEST, exact, need, read, verify_digest

ARCHIVE = cold.ARCHIVE.with_name('activity.json')
RUNS = {
    '253-with-input': ('original253302', 9, [3,4,5,6,7,8]),
    '270-with-input': ('original270302', 13, [3,4,5,6]),
    'activation': ('pair260302', 14, [3,4,5,6,9,11,13]),
    'native-reset': ('pairreset302', 14, [3,4,5,6,9,11,13]),
}
STAGES = ['enqueue-post','delivery','post','compare','matched','continue-post','walk',
          'callback-done','exit']
# The three words identify each observed call site, its wrapper, and its callback.
PAIR = ['ffa8c26ec95a8fcc9d79c81fe377e4611372df14bbd328b6de74fca76f08cc2a',
        'd78637db94ab7d1839e2b4d95e6a0b58da3075629d94aa389124784f99053ba4']
LIMITS = dict(camera_io=False, real_queue_timing=False, isp_confirmed=False,
              matched_frame=False, reader_inventory_complete=False, software_return=False,
              installable=False)
SCHEMA = 'firstframe-application-activity/1'


def witness(cold_doc, label):
    part='cases' if label in ('activation','native-reset') else 'controls'
    return cold_doc[part][label]


def word(s):
    return int(s,16)


def project_post(events, pulse):
    rows=[e for e in events if e['frame']==pulse and e['point'] in STAGES]
    # Count only the exit belonging to this sequence. Startup has unrelated
    # visits to the common epilogue; require a single body and a single walk.
    for step in STAGES[:-1]:
        exact(sum(e['point']==step for e in rows),1,'single POST path')
    exact([e['point'] for e in rows[:len(STAGES)]],STAGES,'POST ordering')
    rows=rows[:len(STAGES)]
    offer,delivery,post,compare,matched,_,_,_,end=rows
    published=offer['release']
    ticket=delivery['post'][0]
    request=offer['request']
    for idx,e in enumerate(rows):
        exact([e['release'],e['request'],word(e['q'][2]),word(e['pool'][2])],
              [published,request,0,32],'unexpected epoch or video work')
        exact(e['access'][13:16],[published,0 if e is end else ticket,int(e is not end)],
              'active ticket lifetime')
        expected=([ticket-1,0,0] if e is offer else [ticket,0,0] if e is end else
                  [ticket,1,ticket if e is delivery else ticket | (1<<31)])
        exact(e['post'][:3],expected,'once-only slot')
    exact([offer['args'][0],delivery['args'][1],post['args'][0],compare['args'][1],
           compare['args'][9],matched['args'][1],matched['args'][9]], [request]*7,
          'generation request flow')
    return dict(pulse=pulse,epoch=published,ticket=ticket,request=request,
                result=end['args'][0],path=[r['point'] for r in rows],
                video_depth=[word(e['q'][2]) for e in rows],
                free=[word(e['pool'][2]) for e in rows],exit_slot=end['post'][:3],
                exit_lease=end['access'][13:16])


def project_pair(events):
    indices=[i for i,e in enumerate(events)
             if e['point'] in ('offer-video','first-offered','second-offered')]
    exact(len(indices),4,'two descriptors')
    seq=[events[i] for i in indices]
    exact([r['point'] for r in seq],['offer-video','first-offered','offer-video','second-offered'],
          'order of independent calls')
    first,a,second,b=seq
    need(first['args'][2] and a['args'][0]!=b['args'][0], 'owner and nodes')
    head=word(first['q'][0])
    need(head==word(first['q'][1]) and head not in (a['args'][0],b['args'][0]),'empty queue')
    exact(second['q'],a['q'],'first node retained')
    exact(second['video_tail'],a['video_tail'],'tail after first')
    signatures=[]
    for i,(before,after) in enumerate(((first,a),(second,b))):
        tail=list(map(word,after['video_tail']))
        tag=first['args'][2]
        exact([before['args'][2],tail[7],tail[9]],[tag]*3,'subject agreement')
        exact([tail[j] for j in (3,5,6,8)],[0]*4,'descriptor shape')
        exact(after['video_head'][:3],after['q'][:3],'head and queue')
        exact(list(map(word,after['q'][:3])),[a['args'][0],after['args'][0],i+1],
              'head, tail and depth')
        exact(tail[:2],[head,(head if i==0 else a['args'][0])],'node links')
        signatures.append(DIGEST(struct.pack('<III',word(after['local']),tail[2],tail[4])))
    exact([e['frame'] for e in seq],[first['frame']]*4,'two offers together')
    # The log ends here. A node still queued at a sample does not prove it
    # stayed there forever, let alone that it was subsequently consumed.
    exact(indices[-1],len(events)-1,'extend the analysis for subsequent activity')
    return dict(pulse=first['frame'],depth=[word(e['q'][2]) for e in seq],
                free=[word(e['pool'][2]) for e in seq],distinct_nodes=True,same_subject=True,
                signatures=signatures,matched_dequeues=0,matched_returns=0,matched_uses=0)


def extract(folder,label,source):
    control=label.endswith('with-input')
    projection=(cold.reference if control else cold.extract)(folder)
    verify_digest(projection['trace_sha256'])
    exact({**projection,'trace_sha256':source['trace_sha256']},source,'instrumentation changed run')
    path,=folder.glob('*-trace.json')
    trace=read(path)
    events=trace['video_tracking']
    exact(trace['mmio']['error'][0],'unmodeled MMIO','unresolved I/O boundary')
    exact(trace['invalid'],[],'invalid access')
    pulses=[e['frame'] for e in events if e['point']=='post']
    need(not any(e['point'] in ('primary','reader-return','other-handler') for e in events),
         'new activity requires attribution')
    return dict(trace_sha256=projection['trace_sha256'],reference_sha256=source['trace_sha256'],
                cores=projection['cores'],address_digests=projection['address_digests'],
                post_pulses=pulses,post_depths=[word(e['q'][2]) for e in events if e['point']=='post'],
                releases=[] if control else [project_post(events,i) for i in pulses if i>=9],
                pair=project_pair(events),stop=projection['stop'])


def project(folder,cold_doc):
    return dict(schema=SCHEMA,format=[8,2],limits=LIMITS,cases={
        k:extract(folder/group,k,witness(cold_doc,k)) for k,(group,_,_) in RUNS.items()})


def verify(doc, cold_doc=None):
    if cold_doc is None:
        cold_doc=read(cold.ARCHIVE)
    cold.verify(cold_doc)
    exact(sorted(doc),['cases','format','limits','schema'],'activity sections')
    exact([doc['schema'],doc['format'],doc['limits']],[SCHEMA,[8,2],LIMITS],'scope')
    exact(sorted(doc['cases']),sorted(RUNS),'run inventory')
    traces=set()
    counts=0
    for label,(_,pulse,posts) in RUNS.items():
        ref=witness(cold_doc,label)
        row=doc['cases'][label]
        digest=row['trace_sha256']
        verify_digest(digest)
        need(digest!=ref['trace_sha256'] and digest not in traces,'duplicate log')
        traces.add(digest)
        releases=[]
        for n,bank in enumerate(ref.get('publish',()),1):
            step=bank['frame']
            exact([bank['epoch'],step,bank['post_received']],[n,7+2*n,False],'software generation')
            releases.append(dict(pulse=step,epoch=n,ticket=4+n,request=(71,74,76)[n-1],
                result=1,path=STAGES,video_depth=[0]*len(STAGES),free=[32]*len(STAGES),
                exit_slot=[n+4,0,0],exit_lease=[n,0,0]))
        need(posts[-1]<pulse,'post must precede the first offer')
        counts+=len(releases)
        exact(row,dict(trace_sha256=digest,reference_sha256=ref['trace_sha256'],
              cores=ref['cores'],address_digests=ref['address_digests'],post_pulses=posts,
              post_depths=[0]*len(posts),releases=releases,
              pair=dict(pulse=pulse,depth=[0,1,1,2],free=[31,30,30,29],
                  distinct_nodes=True,same_subject=True,signatures=PAIR,
                  matched_dequeues=0,matched_returns=0,matched_uses=0),stop=ref['stop']),
              'queue record '+label)
    return dict(runs=len(traces),compared_core_streams=len(traces)*4,
                post_bodies=sum(len(x[2]) for x in RUNS.values()),applications_with_ticket=counts,
                offered_pairs=len(traces),verified_readers=0,**LIMITS)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--lab',type=Path)
    cli.add_argument('--write',type=Path)
    args=cli.parse_args()
    if args.write and not args.lab:
        cli.error('--write requires a completed lab')
    cold_doc=read(cold.ARCHIVE)
    data=project(args.lab,cold_doc) if args.lab else read(ARCHIVE)
    result=verify(data,cold_doc)
    if args.write:
        with args.write.open('x',encoding='utf-8',newline='\n') as out:
            json.dump(data,out,sort_keys=True,indent=2)
            out.write('\n')
    elif args.lab:
        exact(data,read(ARCHIVE),'local replay projection')
    print(json.dumps(result,sort_keys=True))


if __name__=='__main__':
    main()

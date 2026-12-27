"""Portable semantic checks for the R2 processor and recovery records."""
from __future__ import annotations

import gzip
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from .continuity_boot import (AP, JOINT, ACTIVE, BRIDGE, CASES, ap_choice, grant,
    require, valid_sha, after_grant, validate_wire, validate_ipc_calls, record_hash)
from .continuity_scenarios import BOUNDARY, WINDOW
from .continuity_sink_audit import validate_sink

GUARD_STATE='2e72528169d4fbcea153d71f6ab3ea09661fceb26b899dce48864f32c5a99978'
COMMITTED=('66711ff9ea419d0fa6d88ee025f25cab84feecaeebc4b3eb00099e0b173cbbca',
           '3a7d90263dcfc5086f20c68b6c00751fd53f4b0efebb57c8e659e564cdf78bd9',
           '924c3cf1e09a69814e6e160442b646991bbc2ba14b55c96506825b472740693d')
AFFINITY=[[75,4,4,277],[85,1,1,274],[169,1,1,274],[166,4,4,277],
          [94,1,4,274],[168,1,4,274],[107,4,4,277]]
SPLIT_DIGESTS=[
    'd528b8257b9177cf24c6a59d4fbca0dcfff976c9276be5ed47f2c72de80c1c1e',
    'd550582a6a62c561f6d477412504f8f0154dd74706f7c2069afd93365629d4f7',
    '149b23aafa7d816afffe9240b678e65c9916e2f3f9716e44e8f17f27d0dbe6ea',
]
SNAP_BUILDS={
    'thumb':(724,'754861532b8f8b0bafcad5128a42961176b8656a6447cb0cab88fe2a61745ee5'),
    'aarch64':(924,'350680638e54d678021cdde509a70201b9a36d0686bb258be1a86b4d388ccc41'),
}


def match(value, expected, reason):
    require(record_hash(value)==record_hash(expected), reason)


def fields(obj, **expected):
    for key,target in expected.items():
        match(obj[key],target,'Incorrect '+key)


def test_records(folder,name,n):
    data=(Path(folder)/name).read_bytes()
    root=ET.fromstring(gzip.decompress(data) if name.endswith('.gz') else data)
    suites=[root] if root.tag=='testsuite' else list(root.findall('testsuite'))
    require(len(suites)==1, 'JUnit suite count')
    suite=suites[0]
    tests=suite.findall('testcase')
    require(len(tests)==int(suite.get('tests'))==n and
            len({(v.get('name'),v.get('classname')) for v in tests})==n and
            all(v.get('name') for v in tests), 'Unexpected count in '+name)
    for status,attr in [('failure','failures'),('error','errors'),('skipped','skipped')]:
        require(int(suite.get(attr,'0'))==0 and not suite.findall('.//'+status),
                'Unsuccessful or missing record')
    return tests


def evidence(folder,key,name,n):
    tests=test_records(folder,key+'-tests.xml.gz',n)
    rows=[]
    for t in tests:
        outputs=t.findall('.//property[@name="'+name+'"]')
        require(len(outputs)==1,'Missing or duplicate property')
        rows.append(json.loads(outputs[0].get('value')))
    return rows


def ap_row(row,case):
    target=CASES[case][1]
    fields(row,case=case, ap_sha256=AP['sdk'], sdk_provider='emulated',
           cp_window_sha256=WINDOW[target],cp_sha256=JOINT[target])
    choice=ap_choice(row,row['cp_sha256'])
    if case in BOUNDARY:
        require(row['offer_sha256']==BOUNDARY[case][2] and choice=='offered','Offer changed')
    else:
        require(choice=='withheld-separate-file-replay','Unexpected grant')


def reset_check(rows):
    cases={x['case']:x for x in rows}
    require(set(cases)==set(CASES)|{'abi','torn-undo','rollback','commit'} and len(rows)==9,
            'Missing recovery control')
    for name,x in cases.items():
        fields(x,camera_io=False,platform_ipc=False,installable=False,physical_storage=False,full_boot=False)
        if name=='abi':
            fields(x['link'],combined_bytes=5204,private_state=7240,interop=True,
                   shared_layout=False,platform_bound=False,installable=False,
                   images={'ipc':dict(bytes=2580,entries=15,sha256=BRIDGE['ipccode']),
                           'isp':dict(bytes=2624,entries=7,sha256=BRIDGE['ispcode'])})
            continue
        if name in CASES:
            ap_row(x['ap'],name)
            if name not in BOUNDARY:
                require(x['grant'] is None,'Grant without offer')
                continue
        details=x['grant']
        info=details['approval']
        source=name if name in BOUNDARY else 'activate'
        raw,cp,packet=(COMMITTED if name=='commit' else
            (CASES[source][3],JOINT[CASES[source][1]],BOUNDARY[source][2]))
        how={'torn-undo':'late','commit':'lost'}.get(name,'delivered')
        grant(info,how,cp,raw)
        checks=details['checks']
        require(after_grant(info,checks,dict(offer_sha256=packet))=='full'
                and checks['corrupted_tail_refused'] is True,'Reset tail or approval')
        if name!='commit':
            require(info['state_before']==BOUNDARY[source][0] and info['manifest']==BOUNDARY[source][1],
                    'Recovered file set differs from reference')
    torn=cases['torn-undo']
    fields(torn,declined=[-131,-130],mid_copy=40000,mid_undo=4096,returned=[0,17,70,71],
           ui_uid_mode_unchanged=True)
    for name in ('commit','rollback'):
        fields(cases[name],files=71,journal_first=True,kept=(name=='commit'))
        require(valid_sha(cases[name]['file_digests']),'File inventory')
    require(cases['commit']['file_digests']!=cases['rollback']['file_digests'],'Same endpoint')
    return dict(tests=9,grants=5,withheld=3,files=71,full_boot=False)


def transfer(x, slot, retry):
    mode=('absent','reset','loss','every-loss','stable','stable')[slot-1]
    require(x['isp_model']==mode, 'Traffic mode')
    pos,q,c,r={'absent':(list(range(1,11)),0,0,0),'stable':([1],10,1,1),
        'loss':([1,6],10,2,2),'reset':([1,6],10,2,2),
        'every-loss':(list(range(1,11)),3,3,0)}['absent' if retry else mode]
    require(x['write_at']==pos,'Upload sequence')
    writes=len(pos)*1620
    service=60*q+32*c+1652*r
    match(x['isp_bytes'],dict(queries=q,completions=c,readbacks=r,uploads=len(pos),
          holds=10-len(pos),write_bytes=writes,service_bytes=service,total_bytes=writes+service),
          'Consumer traffic')


def job(x,route,other):
    slot=x['slot']
    require(type(slot) is int and 1<=slot<=6,'Slot')
    retry=x['epoch']==2
    param=21 if bool(slot%2)!=other else 0
    how=('delivered','lost','late')[(slot-1+int(other))%3]
    delta=int(route==1)
    count=16+delta+5*retry
    ap_row(x['ap_record'],'activate')
    fields(x,ap=AP['sdk'],ack=BRIDGE['ack'],cp_isp_controller=BRIDGE['ispcode'],
        source=ACTIVE,bin_sha256=ACTIVE,ap_output=JOINT['active'],ap_output_sha256=JOINT['active'],
        readback_sha256=BOUNDARY['activate'][1],session_control=GUARD_STATE,full_packet_exact=True,
        cp_state_bytes=5456,guard_code_bytes=1056,isp_test_code_bytes=2624,guard_steps=6,
        start_manifest_exact=True,receiver_after=True,synthetic_capability=True,
        cp_transport_reader_task_same_cpu=True,same_ap_worker_publisher_transport_cpu=True,
        host_clock=True,host_route=True,host_identity=True,host_loader=True,host_transport=True,
        kernel_input='host schedule',camera_io=False,actual_consumption=False,actual_services=False,
        external_notification_consumed=False,release_ready=False,hardware_ack=False,
        hardware_latch=False,full_cold_boot=False,installable=False,physical_multicore=False,
        physical_traffic=False,platform_ipc=False,endpoint_verified=False,task_returned=False,
        parameter=param,route=route,route_at_entry=route,final_ack=how,first_epoch=1,
        reader_phase=5,native_queues=True,native_only=retry,epoch=1+retry,
        initial_stages=([0]*5 if retry else [1,1,0,1,1]),source_lease=0,saved=0,busy=[0]*13,
        application_sends=count,returned=count,ready_receivers=17+delta,task99_received=delta,
        native_parent_notices=4+delta,external_pending=8+3*delta,external_bytes=536+60*delta,
        post_nodes=12,post_returned=True,list_returned=12,consumer_count=10,parked=param==21,
        before=[4,1,1,4,1,1,4],after=[4,4,4,4,1,1,4],affinity=AFFINITY)
    fields(x['cp_code'],bytes=2580,code_sha256=BRIDGE['ipccode'],deployable=False,
           emulated_placement=True,target='thumb-freestanding-eabi')
    validate_wire(x['transport'],how)
    validate_ipc_calls(x['calls'][:-4])
    require(x['calls'][-4:]==['ci_loaded','ci_claim','ci_tick','ci_begin'],'Late calls missing')
    if route==1:
        fields(x,timing_after=[12000], timing_inputs=[
            [196783,28066408,256,'731eee1d98fade3bfa4a5e25b7c2ba9eaacc8512a38ae674ec8f6bfed262265f'],
            [19202054,18940672,256,'9814ef4bd1a406fdee481bc1d47f8c616030922d52d7b5f02747fe61a0401d66']])
        fields(x['profile'],original_parameter_decoder=True,camera_io=False,
               full_parameter_boot=False,application_object_authored=False)
    else:
        require(not any(k in x for k in ('timing_inputs','timing_after','profile')),'Unexpected profile')
    transfer(x,slot,retry)
    require(valid_sha(x['frame_sha256']),'Frame hash')
    if retry:
        fields(x,slot=5,native_retry_epoch=2,rejected_epoch=1,retry_stages=[6,6,0,6,6],
               stale_callbacks=2)
        require('oracle' not in x,'Native fallback incorrectly labelled custom')
    else:
        ref=x['oracle']
        fields(x,comparator_resource='zero-page')
        fields(ref,parameter=param,bank=1,domain=int(param==21),slot=slot-1,
            matrix_and_cc1_in_full_colour_bank=True,native_custom_consumers_installed=False,
            gamma_bytes=2708,colour_bytes=6652,expanded_bytes=1620,sealed_bytes=1620,
            expanded_sha256=x['frame_sha256'],relocated_row_offsets=[24,32,448,452],
            relocated_grid_pointer=2024,verified_internal_bank_pointers={
                '0x1b8':'bank+0x40c','0x1bc':'bank+0x3dc'})
        require(all(valid_sha(ref[k+'_sha256']) for k in ('source','gamma','colour')),'Bank hash')
    return slot,param,retry



def job_check(folder):
    samples = {}
    for route in (1,3):
        for suite in ('joint','complement'):
            for value in evidence(folder,suite+str(route),'continuity_job',7):
                key = (route,*job(value,route,suite=='complement'))
                require(key not in samples,'Repeated case')
                samples[key] = value
    frames={}
    for slot in range(1,7):
        for parameter in (0,21):
            a,b = [samples[r,slot,parameter,False] for r in (1,3)]
            # The parent snapshot varies by route, unlike the normalized outputs.
            ref=lambda d:{k:v for k,v in d['oracle'].items() if k!='source_sha256'}
            match(ref(a),ref(b),'Route output differs')
            frame = a['frame_sha256']
            require(frames.setdefault(slot,frame)==frame,'Residual mismatch')
    require(len(set(frames.values()))==6,'Merged slots')
    native={samples[r,5,p,True]['frame_sha256'] for r in (1,3) for p in (0,21)}
    require(len(native)==1 and not native.intersection(frames.values()),'Unexpected fallback')
    require(len(samples)==28,'Unpaired scenario')
    return dict(tests=28,custom=24,native_recovery=4,matched_route_pairs=12,
                external_pending_by_route=[11,8],full_boot=False),frames


def pool_check(x,frames):
    fields(x,route=1,parameter=21,revision=2,capacity=56,raw=ACTIVE,cp=JOINT['active'],
           camera_io=False,host_pressure=True,platform_completion=False,drained=list(range(13,69)))
    require(len(x['rows'])==68,'Pool count')
    for epoch,row in enumerate(x['rows'],1):
        k=(epoch+3)%6+1
        target=dict(epoch=epoch,slot=k,held=min(56,epoch),bits=3,expanded=frames[k])
        if epoch>56:
            target.update(first_bits=0,prior_visible=epoch-1,lease=epoch,pinned_release=False,
                          released=epoch-56,probe_bits=0,scheduled=True,both_apply_calls=True,
                          selectors_before=[(epoch-1)%2]*2,selectors_after=[epoch%2]*2)
        match(row,target,'Incorrect frame replay')
    return dict(tests=1,held=56,publications=68,resumed_at_next_scheduled_turn=12)


def snapshot_check(folder):
    cases=test_records(folder,'snapshot-tests.xml.gz',3)
    def outputs(key):
        return [json.loads(x.get('value')) for t in cases
                for x in t.findall('.//property[@name="'+key+'"]')]
    targets=outputs('continuity_snapshot')
    require(len(targets)==2 and {t['arch'] for t in targets}==set(SNAP_BUILDS),
            'Both executable tests required')
    for item in targets:
        size,digest=SNAP_BUILDS[item['arch']]
        fields(item,box_bytes=164,code_bytes=size,code_sha256=digest,calls=1065,
               cuts=49,naive_mixed_at=list(range(1,37)),protected_mixed=0,extra_publications=256,
               samples=SPLIT_DIGESTS,version_rotation=True,last_lease_abort=True,
               original_code_modified=False,platform_scheduler=False,hardware_overlap=False,
               integrated=False,format=8,revision=2)
    # Cross-link the two actual recorded inputs and the observed mixed output.
    timer=test_records(folder,'video-timer.xml.gz',2)
    split=[json.loads(v.get('value')) for t in timer for v in
           t.findall('.//property[@name="continuity_timer"]')]
    selected=[v for v in split if v['interrupted_copy'] is True]
    require(len(selected)==1,'Expected one split trace')
    match([selected[0]['snapshot_sha256'][k] for k in ('before','after','private')],
          SPLIT_DIGESTS,'Incorrect replay inputs')
    runs,=outputs('continuity_threads')
    require(len(runs)==5, 'Host run count')
    for r in runs:
        require(all(type(x) is int and x>=0 for x in r.values()) and
                r['published']==r['consumed']+r['coalesced']==100000 and
                r['consumed']>=2 and r['coalesced']>=126 and 'retries' in r,'Thread accounting')
    return dict(tests=3,architectures=2,split_points_per_target=49,host_updates=500000,
                observed_reads=sum(r['consumed'] for r in runs),device_integration=False)


def validate(folder):
    folder=Path(folder)
    jobs,frames=job_check(folder)
    results=reset_check(evidence(folder,'reset','continuity_reset',9))
    pool,=evidence(folder,'pool','continuity_pool',1)
    sink=json.loads((folder/'sink-evidence.json').read_bytes())
    checked=validate_sink(sink)
    builds={}
    for row in evidence(folder,'sink','continuity_sink',3):
        require(len(row)==1,'Build membership')
        builds.update(row)
    match(builds,sink['runs'],'Receiver summary out of sync')
    return dict(reset=results,jobs=jobs,pool=pool_check(pool,frames),
                snapshot=snapshot_check(folder),receiver=checked,hardware_acceptance='pending')

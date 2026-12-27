"""Verify the isolated CP comparison. This module uses the standard library.

The separate local runner lives in tests/sd260_firstframe_colour_joint.py.
Nothing here interprets an approval by the host as a hardware observation.
"""
from __future__ import annotations

from collections import Counter
import json
from . import firstframe_colour as m

FILE=m.ARCHIVE/'colour-cp.json'
SOURCES=(
    'tests/sd260_firstframe_colour_joint.py','tests/sd260_firstframe_colour_adapter.c',
    'tests/sd260_continuity_cpu.c','tests/sd260_continuity_isp_support.py',
    'tests/sd260_continuity_joint.py','tests/sd260_continuity_start.py',
    'tests/sd260_receipt_provider.py','tests/sd260_consumers_support.py',
    'tests/sd260_route1_profile.py','tests/sd260_route1_support.py',
    'tools/native_recipe/cp_publication_ack.c','tools/native_recipe/cp_publication_ack_probe.py',
    'tools/native_recipe/cp_upload_receipt_probe.py',
    *(s for s in m.SOURCES if 'continuity_sink' not in s and not s.startswith('tests/')),
)
CONTROL='13ba34ce4f13c60227834f21639e470245a43c064d919a770707adfa70c100af'
AP_CODE='eeeaf96b29fe5da916a952abf1b4b266d8070da774ecb1a74953f720479cfd78'
AP_OUTPUT='52a68dae017adc5508e7dddc6d7be6983953042489b4185d33f95e198b06bfc9'
SCOPE=dict(**m.SCOPE,synthetic_capability=True,receiver_events='desktop software',
           target_execution='isolated CP interpreter',platform_transport=False,
           standalone_application_boot=False,device_driver=False,hardware_bandwidth=False,
           physical_multicore=False,physical_timing=False)
# Each tuple has path, queries, completions, samples, barrier invocations,
# terminal invocations, rejected operations and instructions in the adapter page.
POST={
    'absent':('N'*10,0,0,0,0,0,0,17067),
    'stable':('U'+'H'*9,10,1,1,0,10,0,33259),
    'loss':('UHHHHUHHHH',10,2,2,0,10,0,39589),
    'reset':('UHHHHUHHHH',10,2,2,1,10,0,39904),
    'every-loss':('UU'+'N'*8,2,2,0,0,2,0,19771),
    'missed-completion':('N'*10,1,1,0,0,0,1,18001),
    'stale-drain':('U'+'N'*9,1,1,0,1,1,1,18650),
    'late-loss':('U'+'N'*9,2,1,1,0,2,1,25610),
}
PRESSURE={'absent':19365,'stable':39642,'once':45972,'reset':46287,
          'every-loss':22478,'reset-edge':47098,'every-reset':21420}


def same(got,want,label):
    # JSON representation also distinguishes bool, int and float.
    m.require(m.dump(got)==m.dump(want),label)


def verify_path(row,name,post):
    if post:
        path,q,u,r,b,invoked,failed,ins=POST[name]
        retired=bool(failed)
    else:
        path,r,b,_,_,retries=m.EXPECTED[name]
        invoked=len(path)-path.count('N')
        q,u,failed,ins=invoked+retries,path.count('U'),0,PRESSURE[name]
        retired=name=='every-reset'
    after=row['after_use']
    m.require(isinstance(after,list) and len(after)==len(path) and
              all(type(n) is int and 0<n<=ins for n in after) and
              all(a<b for a,b in zip(after,after[1:])) and after[-1]==ins,
              'Invalid instruction totals '+name)
    writes=[pos+1 for pos,kind in enumerate(path) if kind!='H']
    data=len(writes)*1620
    service=60*q+32*u+1652*r
    extra=68*invoked+36*b+4*(name!='absent')
    expected=dict(
        controller_instructions=ins,after_use=after,path=path,monitored=len(path)-path.count('N'),
        retired=retired,rejected=failed,terminal_allowance=68*invoked,barriers=b,
        barrier_allowance=36*b,additional_bytes=extra,model_bytes=data+service+extra,
        uploads=len(writes),queries=q,completions=u,readbacks=r,holds=path.count('H'),
        write_bytes=data,service_bytes=service,total_bytes=data+service,writes=writes)
    if post:
        expected.update(model=name,route=1,parameter=21,slot=5,controller_bytes=4096,
                        controller_sha256=CONTROL,frame=m.PAYLOADS[4],cp_comparator_ticks=[4951,4953],
                        route_timing_input=[12000],stages=[1,1,0,1,1],
                        post_returned=True,lease=0,native_queues=True,notifications_pending=11)
    else:
        expected['edges']=int(name=='reset-edge')
    same(row,expected,'Unexpected CP path or byte count '+name)


def assemble(post,slots):
    """Check each independently replayed slot before collapsing identical rows."""
    m.require(set(post)==set(POST) and len(slots)==6,'Missing CP observation')
    for name,row in post.items():
        verify_path(row,name,True)
    identical=slots[0]['cases']
    m.require(set(identical)==set(PRESSURE),'Pressure coverage')
    totals={name:Counter() for name in PRESSURE}
    labels=[]
    for i,slot in enumerate(slots,1):
        observation=dict(slot=i,payload=m.PAYLOADS[i-1],cases=identical,
                         ap_output=AP_OUTPUT,ap_code=AP_CODE,held_to_end=True)
        same(slot,observation,'Pressure order, slot payload, AP identity or schedule differs')
        for name,row in slot['cases'].items():
            verify_path(row,name,False)
            totals[name].update({k:v for k,v in row.items() if type(v) is int})
        labels.append(dict(slot=i,payload=slot['payload'],row_sha256=m.sha(m.dump(slot).encode())))
    cases=m.review()['cases']
    for name,observed in totals.items():
        expected=cases[name]
        for field,other in (
            ('uploads','uploads'),('holds','holds'),('queries','queries'),('readbacks','readbacks'),
            ('barriers','fences'),('completions','guarded'),('monitored','terminals'),
            ('write_bytes','write_bytes'),('total_bytes','comparable_bytes'),
            ('additional_bytes','additional_bytes'),('model_bytes','modeled_bytes')):
            same(observed[field],expected[other],'C11 versus Thumb '+name+' '+field)
    return dict(schema='sd260-r2-cp-colour-1',format=8,revision=2,route=1,parameter=21,
                source_bin=m.SOURCE,source_cp=m.INPUTS['253'],ap_code=AP_CODE,ap_output=AP_OUTPUT,
                controller_bytes=4096,controller_sha256=CONTROL,compiler='Zig 0.13.0 -Oz -flto',
                source_sha256={path:m.sha((m.ROOT/path).read_bytes()) for path in SOURCES},
                post=post,pressure=dict(per_slot=identical,slots=labels,totals=totals,
                    admissions=[1,1,1,14],host_dispatch=True,uses_per_slot=17,
                    original_transfer_interlock=True,snapshot_held_through_trial=True,
                    new_receiver_each_trial=True,post_return_exercised_here=False),**SCOPE)


def validate(record):
    pressure=record['pressure']
    slots=[dict(slot=item['slot'],payload=item['payload'],cases=pressure['per_slot'],
                ap_output=record['ap_output'],ap_code=record['ap_code'],
                held_to_end=pressure['snapshot_held_through_trial']) for item in pressure['slots']]
    actual=assemble(record['post'],slots)
    same(record,actual,'CP controller bindings, totals or scope differ')
    return actual


def review():
    raw=FILE.read_bytes()
    actual=validate(json.loads(raw))
    m.require(m.dump(actual).encode('ascii')==raw,'Expected canonical CP report')
    return actual


if __name__=='__main__':
    data=review()
    print(m.dump(dict(pressure={name:row['model_bytes'] for name,row in data['pressure']['totals'].items()},
                      post={name:row['model_bytes'] for name,row in data['post'].items()},
                      **SCOPE)),end='')

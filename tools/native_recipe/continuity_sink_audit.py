"""Replay exact receiver decisions in the offline three-phase fixture."""
from hashlib import sha256
from pathlib import Path
import json

SOURCES=('tools/native_recipe/colour_receipt.h','tools/native_recipe/continuity_isp.c',
         'tools/native_recipe/continuity_isp.h','tools/native_recipe/continuity_sink.c',
         'tools/native_recipe/continuity_sink.h','tests/sd260_continuity_sink.c')
LIMITS=dict(camera_io=False,hardware=False,installable=False,independent_isp_ack=False,
            skip_authorized=False,serialized_software_receiver=True,format=8,revision=2)
SCENARIOS=('stable','before-loss','before-reset','late-loss','late-reset',
           'late-timeout','late-cancel','after-loss','after-reset')


def source_binding(root):
    return {k:sha256((Path(root)/k).read_bytes()).hexdigest() for k in SOURCES}


def need(test,msg):
    if not test:
        raise ValueError(msg)


def check_output(result):
    def match(a,b):
        need(json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False),
             'Unexpected software decision')
    need(set(result)=={'profiles','orders','bad_events','bad_reads','boundaries','races'},
         'Unexpected receiver fields')
    match([result[k] for k in ('orders','bad_events','bad_reads','boundaries')],[56,156,3742,46])
    profiles=result['profiles']
    need(set(profiles)==set(SCENARIOS),'Incomplete conditions')
    for name in SCENARIOS:
        # First use of four destinations. A loss before use nine makes
        # nine a full upload. After approval it cancels nine; ten uploads.
        # After consumption nine stands, but ten must also upload.
        expected=[1,2,3,4]
        if name!='stable':
            expected.append(9 if name.startswith('before-') else 10)
        cancelled=int(name.startswith('late-'))
        match(profiles[name],dict(uses=17,write_mask=sum(1<<(k-1) for k in expected),
              uploads=len(expected),readbacks=1+int(name!='stable'),
              consumed=17-cancelled,cancelled=cancelled))
    race=result['races']
    need(set(race)=={'consumed_first','revoked_first'} and
         all(type(v) is int and v>=0 for v in race.values()) and sum(race.values())==192,
         'Thread order count')
    return dict(profiles=9,uses=153,consumed=149,cancelled=4,serialized_orders=56,
                thread_pairs=192,event_controls=156,read_controls=3742,boundaries=46)


def validate_sink(report, root=None):
    need(set(report)=={'scope','sources','runs'},'Receiver document')
    need(json.dumps(report['scope'],sort_keys=True)==json.dumps(LIMITS,sort_keys=True),
         'Scope changed')
    if root is None:
        root=Path(__file__).resolve().parents[2]
    need(report['sources']==source_binding(root),'Receiver sources diverged')
    runs=report['runs']
    need(set(runs)=={'O0','O2','Os'},'Compiler matrix')
    metrics=[check_output(r) for r in runs.values()]
    need(all(r==metrics[0] for r in metrics),'Compiler-dependent outcome')
    return dict(**LIMITS,**metrics[0],builds=len(metrics))

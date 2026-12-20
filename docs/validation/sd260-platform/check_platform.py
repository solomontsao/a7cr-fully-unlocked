"""Verify the recorded offline evidence. No camera access or release approval."""
import argparse
from collections import Counter
import xml.etree.ElementTree as ET
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path[:0]=[str(HERE.parent/'sd260-handoff'),str(ROOT)]
import check_handoff as old
from tools.native_recipe.receiver_budget import estimate
from scripts.package_sd_260_platform import contents,NAME,FOLDER
from zipfile import ZipFile

COUNTS={'sd260_'+k:n for k,n in dict(transport=58,guard=45,consumers=4,
    provider=34,provider_post=5,receiver_budget=13,shared_busy=2,compact=23).items()}
FILES=['tests/test_'+n+'.py' for n in COUNTS]
FLAGS=dict(dat_built=False,installable=False,platform_ipc=False,
    independent_isp_ack=False,hardware_acceptance=False,all_video_consumers=False,
    sdk_cancellation_verified=False,complete_cold_boot=False,
    actual_traffic_measured=False,incident_risk_resolved=False,skip_authorized=False)
BASE='e0e53edd83849b76bbe2dbb9897afde17728d0a6'

def read(name):
    return json.loads((HERE/name).read_bytes())

def results(source):
    root=ET.parse(source).getroot()
    groups=list(root.iter('testsuite'))
    assert groups and len(groups)==len(root.findall('testsuite'))
    rows={}
    for group in groups:
        assert all(group.get(name)=='0' for name in ('failures','errors','skipped'))
        cases=group.findall('testcase')
        assert int(group.get('tests'))==len(cases)>0
        assert all(child.tag in ('properties','testcase') for child in group)
        for case in cases:
            key=(case.attrib['classname'],case.attrib['name'])
            assert key not in rows and all(ch.tag=='properties' for ch in case)
            values=list(case.iter('property'))
            props={p.attrib['name']:p.attrib['value'] for p in values}
            assert len(props)==len(values)
            rows[key]=props
    assert len(rows)==len(list(root.iter('testcase')))
    assert Counter(k[0] for k in rows)=={'tests.test_'+k:v for k,v in COUNTS.items()}
    # These inputs are shared with the old suite. Changed candidate code is
    # recorded by each test, not asserted to equal the old worker binary.
    known=old.old.baseline.read('boot.json')
    required={'cp_source_sha256','ui_inventory_sha256','synthetic_cp_descriptor'}
    present={p.get('name') for g in groups for p in g.findall('properties/property')}
    assert required<=present
    hand=old.identities(old.HERE/'tests.xml')
    assert present==required|set(hand)
    for key in present:
        values={p.get('value') for g in groups for p in g.findall('properties/property')
                if p.get('name')==key}
        if key in hand:
            assert len(values)==1 and json.loads(next(iter(values)))==hand[key],key
        else:
            assert values=={str(known[key])},key
    return rows

def objects(rows,key):
    return [json.loads(p[key]) for p in rows.values() if key in p]

def normalize(rows):
    result={}
    for key,props in rows.items():
        row=dict(props)
        if 'transport' in row:
            value=json.loads(row['transport'])
            # Wall time varies; protocol outcomes and payloads must match.
            for k in ('rx_elapsed_ms','tx_elapsed_ms'):
                if k in value:
                    assert type(value[k]) is int and value[k]>=0
                    del value[k]
            row['transport']=json.dumps(value,sort_keys=True)
        result[key]=row
    return result

def summarize(rows):
    transfers=objects(rows,'transport')
    assert len(transfers)==58
    full=[t for t in transfers if t.get('distinct_pids')]
    assert len(full)==3 and {t['ack_policy'] for t in full}=={'normal','lost','late'}
    for t in full:
        assert t['datagrams']==12 and t['data_bytes']==3072 and t['ack_generated']==12
        delivered=11 if t['ack_policy']=='lost' else 12
        confirmed=12 if t['ack_policy']=='normal' else 11
        assert t['ack_delivered']==delivered and t['receipt_bytes']==delivered*32
        assert t['receipts']==confirmed
        assert t['process_count']==2 and not t['platform_ipc'] and not t['hardware_ack']
        assert t['preload']['post']['payload_sha256']=='668df64f35b376ea9f54644cf6b26ec481778d89ef86ad980dbfa65642e84918'
    guards=objects(rows,'guard')
    assert len(guards)==45
    assert all(not t['sdk_cancellation_verified'] and not t['elapsed_time_bound'] and
        t['sd_log_calls']==0 and not t['installable'] for t in guards)
    consumers=objects(rows,'video_consumers')
    assert len(consumers)==4
    assert {t['case']:t['post_returned'] for t in consumers}=={
        'repeat':True,'wake':True,'cancel':True,'ready-boundary':False}
    assert all(not t['external_notification_consumed'] and not t['hardware_latch_confirmed']
        and t['external_notifications']==8 for t in consumers)
    modes=objects(rows,'receiver')
    assert len(modes)==4 and {t['mode'] for t in modes}=={0,1,2,3}
    budgets={}
    for t in modes:
        policy=('off','observe','reserve','adaptive')[t['mode']]
        expected=estimate(policy,sessions=1)
        assert (t['uploads'],t['queries'],t['completions'],t['reads'],t['total'])==(
            expected['uploads'],expected['query_count'],expected['completion_count'],
            expected['readback_count'],expected['total_bytes'])
        assert t['total']==t['written']+t['queries']*60+t['completions']*32+t['reads']*1620
        assert not t['hardware'] and not t['device_enabled']
        budgets[policy]=estimate(policy)
    post=objects(rows,'receiver_post')
    assert len(post)==5
    post_counts={(t['mode'],t['case']):t['total'] for t in post}
    assert post_counts=={(0,'none'):16200,(2,'stable'):3872,(3,'stable'):5432,
        (3,'loss'):8704,(3,'every-loss'):19624}
    for t in post:
        assert t['write_bytes']==len(t['upload_at'])*1620
        assert t['service_bytes']==t['queries']*60+t['completions']*32+t['readbacks']*1620
        assert t['total']==t['write_bytes']+t['service_bytes']
        assert t['runtime_bound_in_emulator'] and not t['hardware'] and not t['device_enabled']
    assert len({t['payload_sha256'] for t in post})==1
    pressure=estimate('adaptive','every-loss')
    assert pressure['total_bytes']==185784
    compact,=objects(rows,'compact_paths')
    assert compact['count']==213 and compact['saved_bytes']==2276
    assert compact['compact']['code_bytes']==32016 and compact['flat']['code_bytes']==34292
    composed=objects(rows,'compact')
    assert len(composed)==19
    assert all(not t['installable'] and not t['platform_ipc'] and not t['hardware_ack']
               and t['sd_log_calls']==0 for t in composed)
    combined=[t for t in composed if t.get('same_elf')]
    assert len(combined)==2
    assert {t['code']['code_bytes'] for t in combined}=={33504,33436}
    assert all(not t['code_budget_fits'] and t['frame_count']==t['receipt_count']==12 for t in combined)
    busy=objects(rows,'shared_busy')
    assert len(busy)==2
    assert {t['native_route_input']:t['main_saved_mask'] for t in busy}=={1:12,3:0}
    assert {t['native_route_input']:t['published_epoch'] for t in busy}=={1:0,3:1}
    assert all(not t['physical_boot'] and not t['hardware_latch_confirmed'] for t in busy)
    return dict(schema='a7cr-platform-offline-1',base=BASE,cases=len(rows),
        counts=COUNTS,historical_baseline_cases=565,historical_baseline_rerun=False,
        flags=FLAGS,transport=dict(process_tests=3,frame_bytes=256,frames=12,
            ack_bytes=32,acks=12,normal_host_protocol_bytes=3456,platform_ipc=False),
        worker=dict(paths=213,saved_bytes=2276,compact_bytes=32016,
            with_transport_bytes=33504,with_transport_lto_bytes=33436,
            smallest_transport_over_budget=668,sdk_cancellation_verified=False),
        receiver=dict(model_budgets=budgets,adaptive_every_loss=pressure,
            post=post,hardware=False,device_enabled=False),
        incident=dict(shared_route_cases=busy,resolved=False))

def check(junit=None):
    if not __debug__:raise RuntimeError('Assertions must be enabled')
    meta=read('manifest.json')
    assert meta['counts']==COUNTS and meta['base']==BASE and meta['flags']==FLAGS
    assert meta['tests']==sum(COUNTS.values()) and meta['errors']==meta['failures']==meta['skipped']==0
    for path,value in meta['files'].items():
        assert sha256((ROOT/path).read_bytes()).hexdigest()==value,path
    # Only the old landing-page bindings were updated; its original evidence stays fixed.
    previous=old.read('manifest.json')
    previous['files']['README.md']='256b010bf147e28455713a6c6acfc6662a44002bbc18846c96e66e1fb8682e99'
    previous['files']['docs/validation/sd260-stream/manifest.json']='62b9f4a663c3f9bd052e10dddea604a97ddf92af3ddb47ebc06589386a9b9568'
    raw=(json.dumps(previous,sort_keys=True,indent=2)+'\n').encode()
    assert sha256(raw).hexdigest()=='9256f69ec1ea0e571a58f6ef3a1c146b457178499cbdb3bc5f57801d7fd48cdd'
    old.check()
    rows=results(HERE/'tests.xml')
    assert summarize(rows)==read('summary.json')
    for path in FILES:
        assert path in meta['files']
    with ZipFile(FOLDER/(NAME+'.zip')) as z:
        expected=contents()
        assert z.namelist()==[NAME+'/'+n for n in sorted(expected)]
        assert all(z.read(NAME+'/'+n)==v for n,v in expected.items())
    if junit:
        assert normalize(results(junit))==normalize(rows),'Changed cases or evidence'
    return dict(offline_consistency=True,current_cases=len(rows),
        historical_baseline_cases=565,historical_baseline_rerun=False,
        fresh_junit=bool(junit),**FLAGS)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group()
    group.add_argument('--list',action='store_true')
    group.add_argument('--junit',type=Path)
    args=p.parse_args()
    if args.list:print(*FILES,sep='\n')
    else:print(json.dumps(check(args.junit),sort_keys=True))


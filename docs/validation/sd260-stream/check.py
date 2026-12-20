"""Verify the new and repeated R2 controls without a camera or raw images.

The archived checks use Python 3.12 and its standard library. --junit accepts
a fresh combined run (see the accompanying guide). Neither mode certifies an
ISP, a native boot sequence, deployment or installation.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path[:0]=[str(HERE.parent/'sd260-runtime'),str(ROOT)]
import check_runtime as baseline
from scripts.package_sd_260_stream import contents, NAME, FOLDER

ADDED=dict(sd260_isp_capture=26,sd260_stream=28,sd260_native_queue=6,
           sd260_stream_pipeline=8,sd260_restart=18,sd260_stream_recovery=1,sd260_stream_kit=3)
COUNTS={**baseline.COUNTS,**ADDED}
FILES=['tests/test_'+name+'.py' for name in COUNTS]
NEGATIVES=dict(hardware_acceptance=False,dat_built=False,installable=False,camera_io=False,hardware_latch_confirmed=False,
               hardware_timing_validated=False,full_os_boot=False,physical_recovery_verified=False,
               exhaustive_video_coverage=False,incident_cause_known=False,cpu_receipt_reuse=False)


def read(name):
    return json.loads((HERE/name).read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def results(source,counts):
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
            data={p.attrib['name']:p.attrib['value'] for p in case.iter('property')}
            assert len(data)==len(list(case.iter('property')))
            rows[key]=data
    assert len(rows)==len(list(root.iter('testcase')))
    assert Counter(k[0] for k in rows)=={'tests.test_'+k:v for k,v in counts.items()}
    for key in ('worker_sha256','ap_source_sha256','ap_component_sha256','cp_source_sha256',
                'worker_bytes','ui_inventory_sha256','synthetic_cp_descriptor','hardware_acceptance'):
        values={p.get('value') for g in groups for p in g.findall('properties/property')
                if p.get('name')==key}
        assert values=={str(baseline.read('boot.json')[key])},key
    return rows


def objects(rows,key):
    return [json.loads(p[key]) for p in rows.values() if key in p]


def cost(rows,old):
    a,=objects(rows,'copy_counts')
    assert a['visits_per_copy']==[563,261] and a['transfers_per_implementation']==8
    assert a['groups']==102 and a['lut_words']==405 and a['sequence_equal']
    assert not a['hardware_timing'] and not a['hardware_latch_confirmed']
    loss,=objects(rows,'sink_loss')
    assert loss==dict(repeats=78,refreshed=78,stale_cpu_receipts=78,
                      cpu_success_with_incomplete_sink=8,next_full_recovery=8,
                      inputs='synthetic_pattern',hardware=False)
    historical={r['slot']:r for r in objects(old,'r2_video')}
    measurements=objects(rows,'stream_pipeline')
    assert len(measurements)==8
    pressure=sorted((r for r in measurements if not r['post_task']),key=lambda r:r['slot'])
    post=sorted((r for r in measurements if r['post_task']),key=lambda r:r['parameter'])
    assert [(r['slot'],r['parameter']) for r in pressure]==[(i,21) for i in range(1,7)]
    assert [(r['slot'],r['parameter']) for r in post]==[(5,0),(5,21)]
    assert len({tuple(r['ap_sha256']) for r in measurements})==1
    assert len({r['frame_sha256'] for r in pressure})==6
    for r in measurements:
        ref=historical[r['slot']]
        assert r['code']==ref['code'] and r['bin_sha256']==ref['source_bin_sha256']
        assert r['ap_sha256'][0]==ref['ap_output_sha256']!=r['ap_sha256'][1]
        assert r['frame_sha256']==ref['receipts'][0]['payload_sha256']
        assert len(bytes.fromhex(r['equal_issued_writes_sha256']))==32
        n=10 if r['post_task'] else 17
        assert r['cpu_receipts_each']==r['transfers_each']==n
        assert r['words_each']==405*n and r['groups_each']==102*n
        assert r['copy_instruction_visits']==[563*n,261*n]
        assert not r['hardware_ack'] and not r['camera_io'] and not r['cpu_reuse']
    total=sum(r['transfers_each'] for r in pressure)
    initial=sum(len(r['receipts']) for r in historical.values())
    assert total==102 and initial==24
    before,after=(sum(r['copy_instruction_visits'][i] for r in pressure) for i in (0,1))
    repeats=total-initial
    size=405*4
    # A lower bound only. With no independent retention guarantee any one
    # of the repeated calls can follow silent loss. Even a full table read
    # at each such call costs as many payload bytes as refreshing it.
    scenarios=[]
    for misses in (0,1,13,39,78):
        writes=(initial+misses)*size
        scenarios.append(dict(modeled_unretained=misses,ideal_writes=initial+misses,
            ideal_payload_bytes=writes,with_full_table_probes_bytes=writes+repeats*size,
            max_average_probe_bytes_to_break_even=round((total*size-writes)/repeats,2)))
    return dict(slots=6,initial=initial,repeated=repeats,transfers_each=total,
                bytes_each=total*size,ratio_to_initial=total/initial,
                copy_instruction_visits=[before,after],reduction_percent=round(100*(before-after)/before,2),
                per_copy_visits=a['visits_per_copy'],word_stores_each=total*405,
                independent_counterfactual_only=scenarios,hardware_bandwidth_measured=False,
                modeled_loss_control=loss,pressure=pressure,separate_post_control=post)


def queues(rows):
    queue=sorted(objects(rows,'native_queue'),key=lambda v:v['case'])
    expected={'mixed':(12,10),'shuffled':(6,5),'empty':(0,0),'full':(32,32),
              'revoked':(12,0),'reentrant':(13,11)}
    assert len(queue)==6 and {r['case'] for r in queue}==set(expected)
    for r in queue:
        name=r['case']
        nodes,count=expected[name]
        assert r['native_contract']==2 and r['parameter']==21 and r['slot']==5
        assert r['post_calls']==r['native_walks']==1 and r['post_request']==0
        assert r['enqueued']==r['returned']==len(r['callback_order'])==nodes
        assert r['free_nodes']==32 and r['attempts']==nodes+(name=='full')
        assert r['descriptor_words_read']==nodes*5 and r['exhausted']==int(name=='full')
        assert r['other_callbacks']==r['callback_order'].count(None)
        assert r['cpu_tickets']==list(range(1,count+1))
        assert r['cpu_lut_words']==405*count and r['cpu_lut_segments']==8*count
        assert r['post_ticket_states']==([1,0x80000001,0] if name=='reentrant' else [1,0])
        assert r['appended_in_walk']==([4] if name=='reentrant' else [])
        assert r['native_video_dequeue'] and r['native_pool_return'] and r['stale_redelivery']
        assert all(r[k] is False for k in ('cpu_receipt_reuse','host_fifo','full_rtos',
            'physical_parallelism','camera_io','hardware_latch_confirmed'))
    assert sum(r['attempts'] for r in queue)==76
    assert sum(r['other_callbacks'] for r in queue)==7
    assert sum(r['returned'] for r in queue)==75
    assert sum(len(r['cpu_tickets']) for r in queue)==58
    return queue


def recovery(rows):
    cases=objects(rows,'restart')
    assert len(cases)==18
    assert all(r['host_scheduled'] and r['synthetic_capability'] and not r['physical_isp']
               and not r['physical_boot_order'] and not r['camera_io'] for r in cases)
    cuts=[r for r in cases if 'marker_committed' in r]
    assert len(cuts)==2 and {r['marker_committed'] for r in cuts}=={False,True}
    for r in cuts:
        assert r['no_card_scans']==31
        for key in ('cp_sha256','frame_sha256'):
            same=r['loaded_before_recovery'][key]==r['loaded_after_recovery'][key]
            assert same==r['marker_committed']==r['same_first_frame']
    stalled=[r for r in cases if 'sdk_entry' in r]
    assert len(stalled)==2 and {r['sdk_entry'] for r in stalled}=={'read','write'}
    assert all(not r['sdk_returned'] and r['live_sd_handles']==1 for r in stalled)
    denied,=[r for r in cases if 'left_writable' in r]
    assert denied['left_writable'] and denied['status']==-184
    retry,=[r for r in cases if r.get('host_retry')]
    assert retry['initial_worker_count']==0 and retry['worker_count']==1
    assert retry['create_error'] and retry['destroy_error']==11 and retry['reset']['full_reset']
    assert [t['ticket'] for t in retry['reset']['receipts']]==[0,0]
    delayed,=[r for r in cases if 'loaded_before_bin_read' in r]
    assert delayed['host_rejected_torn_image'] and delayed['scans']==31
    assert delayed['requested_wait_ms']==30000 and not delayed['same_first_frame']
    assert delayed['sdk_returned'] is True
    for k in ('frame_sha256','cp_sha256'):
        assert delayed['loaded_before_bin_read'][k]!=delayed['loaded_after_commit'][k]
    gates=[r for r in cases if r.get('host_gate')]
    assert len(gates)==11 and all(not r['native_boot_verified'] for r in gates)
    assert sum(r['custom_snapshot_grants'] for r in gates)==1
    chosen,=[r for r in gates if r['custom_snapshot_grants']]
    assert chosen['immutable_targets']==71
    reasons={r['reason']:r['worker_status'] for r in gates if 'reason' in r}
    assert reasons=={'no-card':-130,'mount-denied':-184,'old-tmp':0,
                     'late-ui-change':0,'late-cp-change':0,'late-journal':0}
    assert {r['decision'] for r in gates if r.get('later_worker_success')}=={
        'before-launch','recovering','waiting','log-close'}
    return dict(host_retry=retry,delayed_commit=delayed,marker_cases=sorted(cuts,key=lambda r:r['marker_committed']),
                no_return=sorted(stalled,key=lambda r:r['sdk_entry']),mount_refusal=denied,
                gate_refusals=reasons,early_decisions=4,one_shot_admissions=1,
                immutable_files=71,hardware_acceptance=False)


def capture_flags(doc):
    assert doc['consistent'] is True and doc['offline_only'] is True
    assert all(doc[k] is False for k in ('camera_io','installable','hardware_acceptance',
               'hardware_latch_confirmed','cpu_receipt_reuse','autonomous_reset_detection',
               'provenance_verified','completeness_verified','hardware_timing_validated'))


def archive(rows):
    contents_in_zip=contents()
    path=FOLDER/(NAME+'.zip')
    assert len(contents_in_zip)==8
    with ZipFile(path) as z:
        assert not z.testzip()
        assert sorted(z.namelist())==sorted(NAME+'/'+n for n in contents_in_zip)
        assert all(z.read(NAME+'/'+n)==data for n,data in contents_in_zip.items())
    listed,=objects(rows,'kit_files')
    assert listed=={n:sha256(data).hexdigest() for n,data in contents_in_zip.items()
                    if n!='SHA256SUMS.txt'}
    cli=objects(rows,'capture_cli')
    assert len(cli)==2 and cli[0]==cli[1] and cli[0]['bytes_compared']==6480
    assert cli[0]['source']=='peripheral_model'
    cases=objects(rows,'isp_capture')
    assert len(cases)==2 and {x['source'] for x in cases}=={'peripheral_model','external_unverified'}
    for x in cases+cli:
        capture_flags(x)
        assert x['transfers']==4 and x['resets']==1 and x['frames']==2
        assert x['channels']==[0,2] and x['bytes_compared']==6480
    assert objects(rows,'active_byte_mismatch_controls')==[1620]
    return dict(zip_sha256=digest(path),files=listed,cli=cli[0],windows_software_run=False)


def summary(rows,old):
    batch=cost(rows,old)
    replay,=objects(rows,'recovery_post')
    assert replay['post_nodes']==12 and replay['cold_entry_slices']==6
    assert replay['transfers']==10 and replay['bytes_compared']==16200 and replay['resets']==1
    assert replay['source']=='peripheral_model' and replay['negative_controls']==2
    capture_flags(replay)
    assert replay['slot']==5 and replay['parameter']==21 and replay['channels']==[0]
    assert replay['frames']==1 and replay['modeled_reset'] and replay['offline_only']
    assert replay['targets']==71 and replay['admissions']==1 and replay['host_gate']
    ref=batch['pressure'][4]
    assert replay['selected_sha256']==ref['ap_sha256'][1]
    assert replay['input_sha256']==ref['bin_sha256'] and replay['frame_sha256']==ref['frame_sha256']
    q=queues(rows)
    assert all(r['frame_sha256']==replay['frame_sha256'] and
               r['ap_output_sha256']==ref['ap_sha256'][0] for r in q)
    return dict(target='2.60',format=8,native_contract=2,accepts_legacy=False,
                tests=len(rows)+len(old),new_tests=len(rows),repeated_tests=len(old),
                offline_only=True,kit=archive(rows),cost=batch,recovery=recovery(rows),
                post=q,recovery_post=replay,**NEGATIVES)


def check(junit=None):
    if not __debug__:
        raise RuntimeError('Do not disable checks with -O')
    meta=read('manifest.json')
    assert meta['counts']==COUNTS and meta['tests']==sum(COUNTS.values())
    assert meta['errors']==meta['failures']==meta['skipped']==0
    assert meta['limits']==NEGATIVES
    for rel,value in meta['files'].items():
        assert digest(ROOT/rel)==value,rel
    for rel in FILES+['docs/validation/sd260-runtime/manifest.json',
                      'tests/sd260_native_queue_support.py','tests/sd260_restart.py',
                      'tests/sd260_stream_support.py','tools/native_recipe/boot_snapshot.py',
                      'tools/native_recipe/isp_capture.py','tools/native_recipe/cp_r2_stream.py',
                      'scripts/package_sd_260_stream.py']:
        assert rel in meta['files'],rel
    old=baseline.check()
    assert results(HERE/'regression.xml',baseline.COUNTS)==old
    new=results(HERE/'tests.xml',ADDED)
    computed=summary(new,old)
    assert computed==read('summary.json')
    if junit:
        assert results(junit,COUNTS)==old|new, 'Unexpected cases or measurements'
    return dict(offline_consistency=True,cases=len(old)+len(new),additional=len(new),
                fresh_junit=bool(junit),**NEGATIVES)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    options=parser.add_mutually_exclusive_group()
    options.add_argument('--junit',type=Path)
    options.add_argument('--list',action='store_true')
    args=parser.parse_args()
    if args.list:
        print(*FILES,sep='\n')
    else:
        print(json.dumps(check(args.junit)))

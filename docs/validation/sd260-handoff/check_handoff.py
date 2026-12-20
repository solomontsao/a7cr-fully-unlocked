"""Offline consistency, not a device go-ahead. Use Python 3.12 without -O."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path[:0]=[str(HERE.parent/'sd260-stream'),str(ROOT)]
import check as old
from check import objects, results, digest
from scripts.package_sd_260_handoff import NAME, FOLDER, contents

ADDED={'sd260_'+k:n for k,n in dict(
    async_video=4, isolation=10, isp_isolation=4, handoff=34, linked=16, preload=12,
    reservation=50, reservation_pipeline=6, reservation_rings=4, budget=36, handoff_kit=3).items()}
COUNTS=old.COUNTS|ADDED
FILES=['tests/test_'+k+'.py' for k in COUNTS]
FLAGS=old.NEGATIVES|dict(platform_ipc=False,independent_isp_ack=False,actual_traffic_measured=False,
    sdk_cancellation_verified=False,device_loader_verified=False,skip_authorized=False)
BASE='9b471db4dfea337266f77dcbb2d8386ac129b15a'


def read(name):
    return json.loads((HERE/name).read_bytes())


def by(rows,k,index='case'):
    items=objects(rows,k)
    out={q[index]:q for q in items}
    assert len(items)==len(out)
    return out


def identities(path):
    groups=ET.parse(path).findall('testsuite')
    reports={}
    for tag in ('ap_handoff','cp_handoff'):
        values={p.get('value') for g in groups for p in g.findall('properties/property')
                if p.get('name')==tag}
        assert len(values)==1,tag
        report,=values
        reports[tag]=json.loads(report)
        assert isinstance(reports[tag],dict) and reports[tag].get('deployable') is False,tag
    return reports


def transfers(rows):
    base={q['slot']:q for q in old.read('summary.json')['cost']['pressure']}
    six=by(rows,'reservation_pressure','slot')
    assert set(six)==set(range(1,7))
    assert len({q['ap_output_sha256'] for q in six.values()})==1
    out={}
    for name,expected in [('disconnected',17),('retained',4),('once',5),('every_loss',17)]:
        attached=name!='disconnected'
        for i,r in six.items():
            assert not any(r[k] for k in ('default_changed','hardware','physical_bandwidth','real_frames'))
            assert r['code']==base[i]['code'] and r['parameter']==21
            assert r['source_sha256']==base[i]['bin_sha256']
            assert r['payload_sha256']==base[i]['frame_sha256']
            trial,=[x for x in r['report'] if x['case']==name]
            assert trial['uses']==len(trial['actions'])==17
            assert trial['actions'][:4]==['write']*4
            assert trial['actions'].count('write')==trial['uploads']==expected
            assert trial['actions'].count('hold')==trial['held']==17-expected
            assert trial['lut_bytes']==expected*1620
            assert trial['readback_bytes']==expected*1620*attached
            assert trial['query_bytes']==17*24*attached and trial['reply_bytes']==17*28*attached
            assert trial['model_consumptions']==17*attached
        n=6*expected
        total=n*1620+(n*1620+102*52)*attached
        out[name]=dict(uses=102,uploads=n,holds=102-n,written=n*1620,
                       readback=n*1620*attached,protocol=102*52*attached,
                       modeled_bytes=total,saved_vs_refresh=165240-total)
    demo=by(rows,'budget_demo','assumed_losses')
    assert set(demo)=={0,6,25,26,78}
    for n,b in demo.items():
        assert b['modeled_total_bytes']==(24+n)*3240+102*52
        assert b['max_losses_for_savings']==25 and b['min_holds_for_savings']==53
        assert b['saves_bytes']==(n<=25) and not b['skip_authorized']
    for n,key in [(0,'retained'),(6,'once'),(78,'every_loss')]:
        assert demo[n]['modeled_total_bytes']==out[key]['modeled_bytes']
    probe,=objects(rows,'reservation_probe')
    assert (probe['full'],probe['held'],probe['uses'])==(9,5,14)
    assert not probe['hardware']
    return dict(pressure=out,receiver=probe,slot_codes=[six[i]['code'] for i in sorted(six)],
                first_uploads=24,refresh_multiple=4.25,minimum_holds=53,maximum_losses=25,
                basis='software model, payload bytes only, no bus timing')


def startup(rows):
    ap=objects(rows,'linked')
    assert len(ap)==16 and len(objects(rows,'handoff'))==34
    for x in ap:
        assert x['control']==ap[0]['control'] and x['joined']==ap[0]['joined']
        assert x['host_service_bytes']==8448 and not x['platform_ipc'] and not x['installable']
    assert ap[0]['joined']['bytes']==32564 and ap[0]['control']['bytes']==33128
    paths={r['route']:r for r in ap if 'route' in r}
    assert {k:q['changed'] for k,q in paths.items()}==dict(before=0,after=0,steady=0,change=71,clear=1)
    assert paths['steady']['frame_sha256']==paths['before']['frame_sha256']
    assert paths['change']['frame_sha256']==paths['after']['frame_sha256']
    assert len({x['frame_sha256'] for x in paths.values()})==3
    for k,r in paths.items():
        assert r['packet_bytes']==2688 and r['cold_entry_slices']==6 and len(r['uploads'])==5
        assert r['flow']==['a7cr_sync_entry','lab_acquire','ho_run','colour_work','lab_capture',
                           'ho_publish','a7cr_sync_entry','lab_acquire','ho_run']
        assert r['full_reset']==(k=='clear')
        assert all(t['cpu_lut_words']==405 and t['payload_sha256']==r['frame_sha256'] for t in r['uploads'])
    trials=objects(rows,'handoff')
    check,=[x for x in trials if 'ap_refusals' in x]
    assert check['ap_refusals']==check['cp_refusals']==check['before_entry_refusals']==72
    assert [r['record_controls'] for r in trials if 'record_controls' in r]==[47]
    assert sorted(x['sdk_pause'] for x in trials if 'sdk_pause' in x)==['read','write']
    return dict(control=ap[0]['control'],joined=ap[0]['joined'],host_context_bytes=8448,
                offer_bytes=2688,manifest_bytes=2676,identity_mutations=216,record_controls=47,
                frame_sha256={k:q['frame_sha256'] for k,q in paths.items()})


def dispatch(rows):
    jobs=by(rows,'async_video')
    assert {k:q['native_sends'] for k,q in jobs.items()}=={
        'normal':16,'reject-gamma':16,'pressure':23,'cancel':21}
    for q in jobs.values():
        assert q['native_sends']==q['native_receives'] and q['named_rings']==12
        assert q['initialized_rings']==90 and q['post_calls']==1 and q['cpu_uploads']==10
        assert q['affinity_overlap']==[75,85] and q['affinity_dormant']==7
        assert q['notification_accesses']==0 and q['trace_controls']==4
        assert not q['physical_multicore'] and not q['external_notification_consumed']
    assert jobs['pressure']['duplicate_post_ignored']==7 and jobs['pressure']['ring_full_rejections']==1
    assert jobs['cancel']['native_only'] and jobs['cancel']['stale_worker_rejections']==2
    assert jobs['cancel']['frame_sha256']!=jobs['normal']['frame_sha256']
    assert jobs['reject-gamma']['gamma_transport_rejected']==2
    post=by(rows,'reservation_rings')
    source=by(rows,'reservation_pressure','slot')[5]
    totals={}
    for name,at in [('stable',[1]),('reset',[1,6]),('lost',[1,6]),('disconnected',list(range(1,11)))]:
        q=post[name]
        assert q['messages']==16 and q['callbacks']==12 and q['receivers']==10
        assert q['upload_at']==at and q['transfers']==len(at)
        assert q['payload_sha256']==source['payload_sha256']==jobs['normal']['frame_sha256']
        assert q['ap_output_sha256']==source['ap_output_sha256']
        totals[name]=sum(q[x] for x in ['bytes_written','bytes_readback','protocol_bytes'])
    assert totals==dict(stable=3760,reset=7000,lost=7000,disconnected=16200)
    runs=objects(rows,'preload')
    assert len(runs)==12 and len({x['ap_sha256'] for x in runs})==1
    begin=['ho_preload','ho_choose']
    seen=set()
    for x in runs:
        assert x['ap_sha256']==source['ap_output_sha256'] and x['source_sha256']==source['source_sha256']
        assert x['code']==runs[0]['code'] and x['code']['bytes']==716
        assert not x['hardware_ack'] and not x['platform_ipc']
        steps=begin+(['load','ho_enter'] if x['loader_called'] else [])
        if x['custom_entry']:
            r=x['post']
            assert post[r['case']]==r and x['cold_entry_slices']==6
            seen.add(r['case'])
            steps+=['task']
        assert x['flow']==steps+begin
    assert seen==set(totals)
    return dict(preload=runs[0]['code'],admissions=4,refusals=8,ring_messages=76,ring_tasks=12,
                retained_notification_reads=0,read_controls=16,post_payload_by_mode=totals,
                nc_frame_sha256=source['payload_sha256'],task_return_verified=False)


def stalls(rows):
    notes=by(rows,'isolation')
    assert len(notes)==10 and all(x['readers_finished_while_blocked']==x['readers']==4
                                  and not x['sdk_cancellation'] for x in notes.values())
    close=notes['log-close']
    assert close['paused']['live_sd_handles']==0 and close['paused']['card_bytes']==256
    assert close['paused']['tmp_transaction_ok'] and close['post_return_grants']==0
    dual=by(rows,'isp_isolation','channel')
    assert set(dual)==set(range(4))
    for x in dual.values():
        assert x['transitions']==[3,2] and x['cpu_receipts']==3 and x['same_final_bytes']
        assert not x['independent_hardware_observation'] and x['refreshed_on_next_transfer']
    return dict(host_readers=40,close_while_waiting=close['paused'],
                per_channel_transitions=[3,2],observed_cpu_words=sum(x['lut_words'] for x in dual.values()))


def archive(rows):
    files=contents()
    path=FOLDER/(NAME+'.zip')
    with ZipFile(path) as z:
        assert len(files)==9 and z.testzip() is None
        assert sorted(z.namelist())==sorted(NAME+'/'+n for n in files)
        assert all(z.read(NAME+'/'+n)==data for n,data in files.items())
    table,=objects(rows,'handoff_files')
    assert table=={n:sha256(v).hexdigest() for n,v in files.items() if n!='SHA256SUMS.txt'}
    cli=by(rows,'handoff_cli','newline')
    assert set(cli)=={'LF','CRLF'}
    assert all(r['demo']==[83064,164064,167304] and r['three_files']==13168 and
               r['stale_rejected'] for r in cli.values())
    return dict(zip_sha256=digest(path),members=9,windows_software_run=False)


def summary(rows):
    return dict(target='2.60',format=8,native_contract=2,accepts_legacy=False,offline_only=True,
        cases=sum(COUNTS.values()),repeated=sum(old.COUNTS.values()),added=len(rows),
        adapters=identities(HERE/'tests.xml'),startup=startup(rows),dispatch=dispatch(rows),
        transfer=transfers(rows),isolation=stalls(rows),kit=archive(rows),**FLAGS)


def check(junit=None):
    if not __debug__:
        raise RuntimeError('Do not disable assertions')
    meta=read('manifest.json')
    assert meta['counts']==COUNTS and meta['base']==BASE and meta['limits']==FLAGS
    assert meta['tests']==sum(COUNTS.values()) and meta['errors']==meta['failures']==meta['skipped']==0
    for path,value in meta['files'].items():
        assert digest(ROOT/path)==value,path
    # The previous version bound the repository landing page. Only its
    # hash may change. Check the original manifest with that one line restored.
    prev=old.read('manifest.json')
    assert set(prev['files'])<=set(meta['files'])
    prev['files']['README.md']='da2773592c2ed4648e61ba665c7dcd949e8fe51950c125ea3c8320adac6eef16'
    original=(json.dumps(prev,sort_keys=True,indent=2)+'\n').encode()
    assert sha256(original).hexdigest()=='397481cd74a6e311234f660bdc5dfbb23c213b1dc4e5bfd18215461b8aec5bb6'
    for path in FILES+['docs/validation/sd260-stream/manifest.json',
        'tools/native_recipe/colour_handoff.c','tools/native_recipe/colour_preload.c',
        'tools/native_recipe/isp_budget.py','tests/sd260_linked_callback.c',
        'tests/sd260_reservation_client.c','scripts/package_sd_260_handoff.py']:
        assert path in meta['files'],path
    old.check(HERE/'regression.xml')
    prior=results(HERE/'regression.xml',old.COUNTS)
    new=results(HERE/'tests.xml',ADDED)
    assert summary(new)==read('summary.json')
    if junit:
        assert results(junit,COUNTS)==prior|new, 'Unexpected cases or measurements'
        assert identities(junit)==identities(HERE/'tests.xml')
    return dict(offline_consistency=True,cases=len(prior)+len(new),additional=len(new),
                fresh_junit=bool(junit),**FLAGS)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group()
    g.add_argument('--list',action='store_true')
    g.add_argument('--junit',type=Path)
    args=p.parse_args()
    if args.list:
        print(*FILES,sep='\n')
    else:
        print(json.dumps(check(args.junit)))

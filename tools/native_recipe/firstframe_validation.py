"""Offline release checks for the R2 kit and software experiments.

A valid archive means consistency, not permission to install firmware.
"""
from collections import Counter
from io import BytesIO
import gzip
import json
from pathlib import Path
import xml.etree.ElementTree as xml

from . import firstframe_cold as cold
from . import firstframe_stream_audit as stream
from .firstframe_cold import exact, need

PAPER = cold.ARCHIVE.parent
LABELS = {'messages':74, 'joint':50, 'stream':44}
MODEL = {'stable':(1,4588), 'absent':(10,16200), 'loss':(2,7892), 'reset':(2,7928),
         'every-loss':(10,16524), 'late-loss':(10,18144), 'stale-drain':(10,16400),
         'missed-completion':(10,16296)}


def junit(label):
    raw=(PAPER/(label+'-tests.xml.gz')).read_bytes()
    # Reject original path, extra fields, comments or a local modification time.
    exact(raw[:8].hex(),'1f8b080000000000','gzip metadata')
    body=gzip.decompress(raw)
    need(not any(key in body for key in (b'hostname'+b'=',b'timestamp=',b'/'+b'Users/',
         b'/private/',b'/'+b'Volumes/',b'\\Users\\',b'@')), 'unsanitized report')
    root=xml.fromstring(body)
    need(root.tag=='testsuites' and len(root)==1,'invalid report')
    suite=root[0]
    need(suite.tag=='testsuite' and all(suite.get(k)=='0' for k in ('failures','errors','skipped')),
         'suite contains failures, errors or skips')
    cases=suite.findall('testcase')
    exact([int(suite.get('tests')),len(cases)], [LABELS[label]]*2,'test count')
    names=set()
    for test in cases:
        key=(test.get('classname'),test.get('name'))
        need(key not in names and all(s.tag=='properties' for s in test),'invalid case')
        names.add(key)
    return body,suite,cases


def messages():
    _,suite,cases=junit('messages')
    exact(dict(Counter(t.get('classname').removeprefix('tests.test_sd260_firstframe_') for t in cases)),
          dict(progress=25,post=38,registry=3,native=8),'message inventory')
    builds={i.get('name'):json.loads(i.get('value')) for i in suite.findall('properties/property')}
    expected={'single-regular':31928,'single-lto':32124,'dual-regular':33296,
              'dual-lto':33500,'linked-regular':32584,'linked-lto':32748}
    exact({name:b['code_bytes'] for name,b in builds.items()},expected,'AP sizes')
    for label,code in expected.items():
        entry=builds[label]
        exact([entry[k] for k in ('margin','external_guard_bytes','installable','camera_bindings_verified')],
              [32768-code,40,False,False],'AP cost')
        need('ff_poll' in entry['retained_entries'],'sender')
        exact('ff_read_progress' in entry['retained_entries'],label.startswith('linked-'),'observer')
    exact(builds['linked-regular']['sha256'],cold.WORKER,'AP diagnostic')
    def rows(prop):
        return [json.loads(v.get('value')) for t in cases for v in t.findall('properties/property')
                if v.get('name')==prop]
    registries=rows('firstframe_registry')
    native=rows('native_colours')
    versions=['211','253','270']
    for records in (registries,native):
        exact(sorted(r['version'] for r in records),versions,'application set')
    for r in registries:
        exact([r['camera_io'],r['forward_and_reverse'],r['cpu_input_only'],r['start'],r['count']],
              [False,True,True,768,64],'registry')
        exact(r['values'],registries[0]['values'],'registry mismatch')
        exact(sorted(r['values']),['0','1','17','3'],'registry keys')
        need(all(len(k)==64 for k in r['values'].values()),'registry range')
    for r in native:
        exact([r[k] for k in ('count','cp_dispatches','bytes_each','host_forward','kernel_model',
              'camera_io','platform_ipc','isp_ack')],[204,204,12,True,True,False,False,False],
              'selector profile')
        exact(r['controls'],[0,3,2,1,16,15,17,18,5,13,19,20],'standard looks')
        exact(r['custom'],[0]*6 if r['version']=='211' else list(range(249,255)),'custom')
    links=rows('first_progress')
    need(len(links)==8,'observer coverage')
    per_build=Counter()
    for r in links:
        exact([r[k] for k in ('observation_bytes','message_bytes','ap_observed','duplicate_ignored',
              'epoch','final_completion','camera_io','isp_confirmed','real_queue')],
              [6424,48,True,True,1,False,False,False,False],'progress')
        exact(r['cp']['bytes'],938,'progress observer code')
        per_build[(r['ap_linked_sha256'],r['action'])]+=1
    need(per_build==Counter({(builds['linked-'+tag]['sha256'],k):2 for tag in ('regular','lto')
                             for k in (2,4)}),'AP build pairs')
    return dict(ap_bytes=expected,original_selections=612,registry_entries=3*4*64,
                tested_orders=2,observers=8),builds


def joint(builds):
    _,_,tests=junit('joint')
    worker=builds['linked-regular']['sha256']
    roster=set()
    fingerprints={}
    diagnostics=cancelled=declined=consumers=post_nodes=0
    models,billed,partitions=Counter(),Counter(),set()
    for case in tests:
        need(case.get('classname')=='tests.test_sd260_firstframe_joint','joint source')
        prop,=case.findall('properties/property')
        item=json.loads(prop.get('value'))
        tag=case.get('name').split('[')[0]
        if tag=='test_no_offer':
            exact(prop.get('name'),'firstframe_declined','decline record')
            no_drive=item['case']=='no-drive'
            need(no_drive or item['case']=='empty','decline cause')
            exact([item[k] for k in ('worker_sha256','sdk_status','sdk','changed_files',
                  'device_storage','media_is_fixture','host_callback','offer_sha256')],
                  [worker,-204 if no_drive else -206,[0,0,0] if no_drive else [3,0,0],
                   0,False,True,True,None],'read without a verified offer')
            key=(item['case'],case.get('name'))
            need(key not in partitions,'duplicate missing input')
            partitions.add(key)
            declined+=1
            continue
        exact(prop.get('name'),'firstframe_controlled','observation group')
        route,slot,param=item['route'],item['slot'],item['parameter']
        ident=(tag,route,slot,param)
        need(ident not in roster,'duplicate route')
        roster.add(ident)
        cancel=tag=='test_revoke_whole_generation'
        reset=tag=='test_six_native_reset'
        unchanged=tag=='test_unchanged_new_session'
        expect='neutralize' if reset else ('retain' if unchanged else 'activate')
        ap,d=item['launch_result'],item['exchange']
        exact([ap[k] for k in ('worker_sha256','case','sdk_status','sdk','changed_files','host_callback',
              'device_storage','media_is_fixture','verified_on_disk_in_memory','raw_sha256','cp_frozen')],
              [worker,expect,0,[1,26,1],int(not unchanged),True,False,True,True,
               cold.INPUTS[reset],cold.CP_INPUTS[reset]], 'load inventory')
        exact([item[k] for k in ('ap','ap_output','source','policy','cancelled','marker','guard_steps',
              'scheduler','queue_transport','continuous_reset','post_returned','source_lease',
              'consumer_count','post_nodes','list_returned','epoch')],
              [worker,cold.CP_INPUTS[reset],cold.INPUTS[reset],2 if reset else 4,cancel,
               [0,248+slot,248+slot],6,'controlled','host-to-dispatch',False,True,0,
               10,12,12,2 if cancel else 1], 'controlled scheduler')
        exact([item[k] for k in ('hardware_latch','actual_services','physical_completion',
              'endpoint_verified','external_notification_consumed','physical_multicore',
              'physical_traffic','installable','camera_io')],[False]*9,'fixture overclaim')
        exact([item['external_pending'],item['external_bytes']],
              [11,596] if route==1 else [8,536],'external notifications')
        need(not any(item['busy']) and item['application_sends']==item['returned'],'ownership')
        exact([d[k] for k in ('loaded_before_any_handshake','osal_kernel_simulated','hardware_completion',
              'platform_ipc','camera_io','mailbox_transfers','loaded_sha256','offer_sha256',
              'confirmed_selector','start_steps','software_return')],
              [True,True,False,False,False,[2688,12],item['ap_output'],ap['offer_sha256'],248+slot,6,
               not cancel],'bridge')
        consumers+=item['consumer_count']
        post_nodes+=item['list_returned']
        models[item['isp_model']]+=1
        if cancel:
            need('firstframe_colour' not in item and 'post_diagnostic' not in item,'cancelled use')
            exact([item['native_retry_epoch'],item['stale_callbacks'],d['ap_steps'][-1][-1],
                   d['cp_steps'][-1][-1],'note_sha256' in d],[2,2,7,6,False],'revoke')
            cancelled+=1
            continue
        exact([d[k] for k in ('ready_bytes','offer_bytes','selector_bytes','note_bytes',
              'published','consumed')],[40,2688,12,40,1,1],'final note')
        exact([d['ap_steps'][-1][-1],d['cp_steps'][-1][-1]],[5,5],'software return')
        exact(item['initial_stages'],[6,6,0,6,6] if reset else [1,1,0,1,1],'partial stages')
        billed[item['isp_model']]+=1
        model=item['firstframe_colour']
        uploads,charge=MODEL[item['isp_model']]
        exact([model['uploads'],len(model['path']),model['model_bytes'],model['write_bytes'],
               model['total_bytes']+model['additional_bytes']],
              [uploads,10,charge,1620*uploads,charge],'transfer accounting')
        if not reset:
            ref=item['oracle']
            exact([ref[k] for k in ('slot','parameter','gamma_bytes','colour_bytes','expanded_bytes',
                  'sealed_bytes','matrix_and_cc1_in_full_colour_bank','expanded_sha256')],
                  [slot-1,param,2708,6652,1620,1620,True,item['frame_sha256']],'reference outputs')
            pair=tuple(ref[k+'_sha256'] for k in ('gamma','colour','expanded'))
            key=(slot,param)
            exact(fingerprints.setdefault(key,pair),pair,'route or retained output')
        expected_progress=not reset and route==1
        exact('post_diagnostic' in item,expected_progress,'route one progress')
        if expected_progress:
            record=item['post_diagnostic']
            exact([record[k] for k in ('slot','epoch','ap_linked_sha256','actual_sha256','message_bytes',
                  'reference_sha256','ap_observed','duplicate_ignored','final_completion','isp_confirmed')],
                  [slot,1,worker,item['frame_sha256'],48,item['frame_sha256'],True,True,False,False],
                  'progress separate from final return')
            diagnostics+=1
    expected=set()
    for route in (1,3):
        for slot in range(1,7):
            for param in (0,21):
                expected.add(('test_active',route,slot,param))
            expected.add(('test_six_native_reset',route,slot,21 if slot%2 else 0))
        for slot in (1,5,6):
            expected.add(('test_revoke_whole_generation',route,slot,21))
        for param in (0,21):
            expected.add(('test_unchanged_new_session',route,5,param))
    need(roster==expected and len(fingerprints)==12,'missing joint profile')
    exact([declined,cancelled,diagnostics,consumers,post_nodes],
          [4,6,14,460,552],'joint inventory')
    exact(dict(models),{k:25 if k=='absent' else 3 for k in MODEL},'coverage')
    exact(dict(billed),{k:19 if k=='absent' else 3 for k in MODEL},'charged trials')
    exact(dict(Counter(k for k,_ in partitions)),{'empty':2,'no-drive':2},'missing input inventory')
    return dict(offers=len(roster),declined=declined,frame_uses=consumers,post_nodes=post_nodes,
                billed_models=dict(billed),billed=sum(billed.values()),
                cancelled=cancelled,diagnostics=diagnostics,software_returns=len(roster)-cancelled,
                paired_outputs=len(fingerprints),isp_conditions=dict(models))


def summary():
    from . import firstframe_activity as activity
    from . import firstframe_resources as resources
    from . import firstframe_dispatch as dispatch
    from . import firstframe_continuous as batches
    from . import firstframe_fields as fields
    from . import firstframe_decision as decision
    from . import firstframe_colour as colour
    from . import firstframe_colour_joint as cp
    from . import firstframe_budget as budget

    ap,builds=messages()
    runs=joint(builds)
    body=cold.read(cold.ARCHIVE)
    history=cold.verify(body)
    follow=activity.verify(cold.read(activity.ARCHIVE),body)
    exact(builds['linked-regular']['sha256'],cold.WORKER,'continuous and paired AP build')
    rows=stream.from_junit(BytesIO(junit('stream')[0]))
    exact(rows,cold.read(stream.RESULTS),'independent stream projection')
    reads=stream.validate(rows)
    memory=resources.report()['links']
    for mode,record in memory['ap'].items():
        for label,name in [('single','single_poll'),('dual','segmented_and_poll'),
                           ('linked','single_poll_progress')]:
            exact(ap['ap_bytes'][label+'-'+mode],record['variants'][name]['code'],'build map')
    exact(memory['cp_joint_link'],None,'CP components remain separate')
    desktop,controller,schedules=colour.review(),cp.review(),budget.review()
    estimated=controller['pressure']['totals']
    for name,outcome in controller['post'].items():
        exact([outcome['uploads'],outcome['model_bytes']],list(MODEL[name]),'ten reads')
    exact(sorted(MODEL),sorted(controller['post']),'CP coverage')
    full=estimated['absent']
    held=estimated['stable']
    exact([full['uploads'],full['model_bytes'],held['uploads'],held['write_bytes'],
           held['total_bytes'],held['additional_bytes'],held['model_bytes']],
          [102,165240,24,38880,54024,5736,59760],'repeated use')
    for key in ('stable','absent'):
        host=desktop['cases'][key]
        actual=estimated[key]
        exact([host['uploads'],host['modeled_bytes']],[actual['uploads'],actual['model_bytes']],
              'CP versus desktop services')
    return dict(schema='sd260-firstframe-evidence/1',format=[8,2],
                cpu_test_counts=dict(LABELS),application=ap,controlled=runs,stream=reads,
                cold=history,async_observations=follow,dispatch=dispatch.verify(cold.read(dispatch.DOC)),
                video_batches=batches.verify(cold.read(batches.DOC)),
                colour_fields=fields.verify(cold.read(fields.DOC)),
                gamma_decision=decision.verify(cold.read(decision.DOC)),
                traffic=dict(prior_uploads=full['uploads'],prior_bytes=full['model_bytes'],
                    stable_uploads=held['uploads'],stable_writes=held['write_bytes'],
                    stable_bytes=held['model_bytes'],stable_saving=full['model_bytes']-held['model_bytes'],
                    snapshots=desktop['pressure_samples'],pricing_cases=len(desktop['cases']),
                    budget_cases=len(schedules['cases']),post_accounting=MODEL,
                    conditions_as_measured_on_hardware=False,may_skip_on_camera=False),
                margins={m:record['variants']['single_poll_progress']['margin']
                         for m,record in memory['ap'].items()},
                verdict=dict(component_evidence=True,platform_ipc=False,first_frame_rendered=False,
                    issuer_and_receiver_verified=False,physical_reset=False,sdk_block_recovered=False,
                    risk_270_excluded=False,hardware_accepted=False,installable=False,release=False))


def verify():
    result=summary()
    exact(result,cold.read(PAPER/'summary.json'),'public summary')
    return result


if __name__=='__main__':
    print(json.dumps(verify(),sort_keys=True,indent=2))

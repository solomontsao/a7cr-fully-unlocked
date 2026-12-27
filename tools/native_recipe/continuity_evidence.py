"""Verify the R2 offline evidence set. No platform or firmware dependencies."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import runpy

from . import (continuity_av_audit as av, continuity_scenarios as reset,
               continuity_joint_audit as joint, continuity_ipc_evidence as ipc,
               continuity_video_queue34 as drive, continuity_video_channels as channels,
               continuity_isp_audit as policy, continuity_isp_route_audit as pressure)
from .continuity_boot import BRIDGE, CP, require
from .continuity_pair import validate as validate_pairs
from .continuity_joint_audit import fields,match,test_records

ROOT=Path(__file__).resolve().parents[2]
FOLDER=ROOT/'docs/validation/sd260-continuity'
COUNTS={'complement1-tests.xml.gz':7,'complement3-tests.xml.gz':7,
        'ipc-sdk.xml':2,'ipc-tests.xml':43,'isp-audit.xml':32,'isp-route-audit.xml':10,
        'isp-tests.xml':94,'joint1-tests.xml.gz':7,'joint3-tests.xml.gz':7,
        'pool-tests.xml.gz':1,'reset-tests.xml.gz':9,'sdk-tests.xml.gz':36,
        'sink-tests.xml.gz':3,'snapshot-tests.xml.gz':3,'video-delayed.xml.gz':1,
        'video-drive.xml.gz':1,'video-migrations.xml.gz':2,'video-notifications.xml.gz':2,
        'video-paths.xml.gz':1,'video-timer.xml.gz':2}


def read(key):
    return json.loads((FOLDER/(key+'.json')).read_bytes())


def binding(mapping):
    require(bool(mapping),'Empty binding')
    for key,expected in mapping.items():
        file=ROOT/key
        require(file.resolve().is_relative_to(ROOT) and file.is_file()
                and sha256(file.read_bytes()).hexdigest()==expected,'Source mismatch '+key)


def edges(report):
    fields(report,ack_bytes=1056,ack_sha256=BRIDGE['ack'],client_bytes=2624,
           client_sha256=BRIDGE['ispcode'],cp_source_sha256=CP['253'],
           camera_io=False,hardware=False,physical_isp_ack=False,
           hardware_cancellation_verified=False,physical_reset_source_verified=False,
           primary_junit=False,after_decision=dict(reset_after_cpu_decision=True,
            simulated_consumption_cancelled=True,successor_uploaded=True,then_revalidated=True))
    samples={}
    for e in report['edges']:
        name,ch=e['case'],e['channel']
        fields(e,uploaded=name!='normal',retired=name!='normal',software_consumed=True,
               successor_uploaded=name!='normal',positive_hold_return=name!='service-off')
        samples[name,ch]=1
    require(len(report['edges'])==28 and set(samples)=={
        (n,c) for n in ('normal','service-off','cpu-invalidate','provider-reset',
                        'provider-stop','provider-mode','next-use') for c in range(4)},
            'Edge coverage')
    match(report['completions'],[dict(case=n,pending_after=0,retired=i!=0,successor_uploaded=i!=0,
                                      current_payload_present=i!=2)
          for i,n in enumerate(('old-ticket','failed-ticket','reset-before-finish'))],
          'Completion coverage')
    return 28


def supplemental():
    state=read('isp-state-check')
    fields(state,sequences=6**7,uses=8*6**7,short_reply=32,short_done=32,short_sample=1652,
           sample_bit_change=1652,hardware=False,host_only=True,camera_io=False,primary_junit=False)
    require(state['uses']==state['uploads']+state['holds'],'Sequence accounting')
    cross=read('isp-cross-check')
    fields(cross,device_enabled=False,hardware=False,physical_isp_ack=False,
           physical_platform_ipc=False,physical_sdk_interrupt=False,primary_junit=False,camera_io=False)
    fields(cross['sdk'],cases=384,blocked_after_return=0,double_wakes=0,host_pipe=True)
    fields(cross['admission'],cases=48)
    before=read('isp-route-before')
    fields(before,hardware=False,camera_io=False,primary_junit=False)
    match(before['cases'],[dict(case=k,positive_hold_return=k!='service-off',
          uploaded=k=='service-off',can_consume=k!='provider-reset',pending=0,
          receipt_epoch=0 if k=='cpu-invalidate' else 13,retired=int(k=='service-off'),
          next_full=k!='normal') for k in
          ('cpu-invalidate','provider-reset','normal','service-off')],'Pre-fix control')
    boundary=edges(read('isp-route-check'))
    for key in ('isp-state-check','isp-cross-check','isp-route-check','isp-route-pressure'):
        binding(read(key)['source_sha256'])
    layout=read('ipc-review-layout')
    binding(layout['reviewed_sources'])
    fields(layout,format=8,revision=2,ack_budget=1056,ack_bytes=1056,ack_margin=0,
           component_count=24,fragment_count=143,camera_io=False,installable=False,legacy_bin=False,
           hardware_completion=False,repeated_or_overlapping_ranges=False,provider_verified=False)
    # Independent finite-state walk and source bindings, no desktop C compiler required.
    scope=runpy.run_path(str(FOLDER/'snapshot-review.py'))
    expected=read('snapshot-review')
    match(expected.pop('serial_host_probe'),dict(last_version_cases=24,last_serial_cases=2,
          overwrites_during_hold=256,thumb=False),'Snapshot probe')
    match(scope['run'](None),expected,'Snapshot abstract model')
    s=runpy.run_path(str(FOLDER/'sink-review.py'))
    rep=read('sink-review')
    fields(rep,banks=2,channels=4,initial_and_retained_paths=3,cases_per_build=312)
    match(rep['runs'],{name:s['EXPECTED'] for name in ('O0','O2','Os')},'Terminal gate runs')
    match(rep['sources'],{k.name:sha256(k.read_bytes()).hexdigest() for k in
        (s['SOURCE'],s['SOURCE'].with_suffix('.h'),s['PROBE'],FOLDER/'sink-review.py')},
        'Terminal gate sources')
    fields(rep['scope'],hardware_completion=False,hardware_reset=False,skip_authorized=False,
           installable=False,format=8,revision=2)
    tables=runpy.run_path(str(FOLDER/'ipc-review-window.py'))['verify_summary'](read('ipc-review-window'))
    require(tables==12,'Window count')
    return dict(state_histories=state['sequences'],service_boundaries=boundary,
                window_tables=tables,receive_controls=48,cooperative_calls=384,
                terminal_cases_per_build=312,source_layout_checked=True)


def validate():
    if not __debug__:
        raise RuntimeError('Run without optimization')
    require(set(f.name for f in FOLDER.glob('*.xml*'))==set(COUNTS),'Suite inventory')
    unique=Counter()
    isp=None
    for name,n in COUNTS.items():
        items=test_records(FOLDER,name,n)
        unique.update((t.get('classname'),t.get('name')) for t in items)
        if name=='isp-tests.xml':
            isp=items
    require(len(unique)==sum(COUNTS.values())==270 and set(unique.values())=={1},
            'Duplicate or missing scenario')
    test_links=ipc.inspect_junit([FOLDER/'ipc-tests.xml',FOLDER/'ipc-sdk.xml'])
    match(test_links,read('ipc-evidence')['junit'],'IPC tests')
    fields(read('ipc-evidence'),device_io=False,full_cold_boot=False,
           independent_boot_loader=False,hardware_acceptance='pending')
    def rows(tag):
        return [json.loads(t.get('value')) for item in isp for t in
                item.findall('.//property[@name="continuity_isp_'+tag+'"]')]
    reference=policy.validate(rows('pressure'))
    callback=policy.validate_post(rows('post'))
    measured=pressure.validate_route(read('isp-route-pressure'))
    workloads={k:item['total_bytes'] for k,item in measured['cases'].items()}
    for k,row in reference['cases'].items():
        require(row['total_bytes']==workloads[k],'Standalone / route pressure divergence')
    queue=drive.validate(FOLDER)
    paths=drive.validate_drive(FOLDER)
    waiting=channels.validate(FOLDER)
    fields(paths,tests=4,path_tests=1,identical_sections=6,timer_producer_reentered=True,
           mixed_snapshot_in_interleaving=True,physical_overlap_proven=False)
    fields(waiting,task195_submit_observed=False,task200_submit_observed=False)
    return dict(schema='a7cr-continuity-1',format=8,revision=2,legacy_accepted=False,
           junit_records=len(unique),junit_suites=len(COUNTS),sdk_video=av.validate(FOLDER),
           video_sequences=queue['distinct_event_streams'],queue34=paths,
           task_sequences=waiting['distinct_sequences'],verified_ipc_junit=45,
           route_bytes=workloads,standalone_pressure=reference['samples'],
           standalone_post=callback['samples'],recovery_and_colour=joint.validate(FOLDER),
           projection=reset.validate(read('reset-projections')),reviews=supplemental(),
           input_pairs=validate_pairs(read('reset-pairs'), read('reset-projections'), ROOT/'docs/examples/sd260'),
           firmware_approved=False,isp_hardware_receipt=False,physical_sdk_interrupt=False,
           platform_ipc=False,all_video_consumers_verified=False,device_recovery=False,
           hardware_acceptance='pending',incident_cause_confirmed=False,
           installable=False,camera_io=False,firmware_artifact=None)

"""Offline evidence consistency and negative controls, Python standard library."""
from copy import deepcopy
from pathlib import Path
import unittest

from tools.native_recipe import (continuity_evidence as audit, continuity_joint_audit as joint,
    continuity_scenarios as scenes, continuity_sink_audit as sink)


class EvidenceTests(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(audit.validate(),audit.read('summary'))

    def test_cold_controls(self):
        data=audit.read('reset-projections')
        key='idle/full/activate'
        cases=[
            ('platform_ipc',True),('isp_latch',True),('full_boot',True),
            ('camera_io',True),('gate_end',5),('gate_before',[0]*6),('publication_epoch',1),
            ('end','guest-stop'),('pulses',90),('issued',88),('returned',89),
            ('pending_at_end',0),('checkpoints',1),('pool_open_samples',1),
            ('admission_serial',1),('post_match',90),('quanta',40001),
            ('ap.ap_status',-130),('ap.offer_sha256',None),('ap.ap_sha256',scenes.AP['routing']),
            ('approval.transport.ap_confirmed',11),('approval.transport.acks',[]),
            ('approval.platform_ipc',True),('approval.calls',[]),('approval.port_missing',False),
            ('approval.manifest_bytes',2677),('approval.state_before','a'*64),
            ('after_reset.state_after','d'*64),('after_reset.packet_exact',False),
            ('after_reset.independent_provider',True)]
        for field,value in cases:
            with self.subTest(field=field):
                row=deepcopy(data[key])
                target=row
                *prefix,end=field.split('.')
                for p in prefix:
                    target=target[p]
                target[end]=value
                with self.assertRaises(ValueError):
                    scenes.check(row,scenes.plan()[key])

    def test_failed_horizons_preserved(self):
        data=audit.read('reset-projections')
        for scene in ('early','late','still'):
            for v in ('253','270','full/activate'):
                key=scene+'/'+v
                if data[key]['faults']:
                    with self.subTest(key=key):
                        row=dict(data[key],faults=[],end='reference horizon')
                        with self.assertRaises(ValueError):
                            scenes.check(row,scenes.plan()[key])
        with self.assertRaises(ValueError):
            scenes.validate({k:v for k,v in data.items() if k!='early/270'})

    def test_jobs(self):
        rows=joint.evidence(audit.FOLDER,'joint1','continuity_job',7)
        row=next(x for x in rows if x['slot']==5 and not x['native_only'])
        changes=dict(physical_multicore=True,hardware_ack=True,task99_received=0,
            platform_ipc=True,route_at_entry=3,ready_receivers=17,post_nodes=11,consumer_count=9,
            source_lease=1,first_epoch=0,parameter=0,receiver_after=False,session_control='0'*64,
            post_returned=False,write_at=[1,2],external_pending=0,guard_code_bytes=1057,
            full_packet_exact=False,affinity=[],timing_after=[0],
            calls=row['calls'][:-1],isp_bytes=dict(row['isp_bytes'],total_bytes=1620),
            oracle=dict(row['oracle'],matrix_and_cc1_in_full_colour_bank=False))
        for key,value in changes.items():
            with self.subTest(field=key),self.assertRaises(ValueError):
                joint.job(dict(row,**{key:value}),1,False)
        retry=next(x for x in rows if x['native_only'])
        for key,value in [('retry_stages',[6,6,0,1,1]),('stale_callbacks',1),('native_retry_epoch',1)]:
            with self.subTest(field=key),self.assertRaises(ValueError):
                joint.job(dict(retry,**{key:value}),1,False)

    def test_profile_cost(self):
        data=audit.read('sink-evidence')
        for scenario in sink.SCENARIOS:
            for k in data['runs']['O2']['profiles'][scenario]:
                changed=deepcopy(data)
                changed['runs']['O2']['profiles'][scenario][k]+=1
                with self.subTest(k=k,scenario=scenario),self.assertRaises(ValueError):
                    sink.validate_sink(changed)

    def test_capture_invalidation(self):
        edges=audit.read('isp-route-check')
        for n in range(len(edges['edges'])):
            wrong=deepcopy(edges)
            point=wrong['edges'][n]
            point['uploaded']=not point['uploaded']
            with self.subTest(n=n),self.assertRaises(ValueError):
                audit.edges(wrong)

    def test_recovery(self):
        rows=joint.evidence(audit.FOLDER,'reset','continuity_reset',9)
        for name,delta in [('torn-undo',dict(returned=[0,17,71])),
                           ('absent',dict(grant={})),('commit',dict(journal_first=False)),
                           ('rollback',dict(kept=True)),('activate',dict(full_boot=True))]:
            with self.subTest(name=name),self.assertRaises(ValueError):
                joint.reset_check([dict(r,**delta) if r['case']==name else r for r in rows])

    def test_saturation(self):
        pool,=joint.evidence(audit.FOLDER,'pool','continuity_pool',1)
        frames={r['slot']:r['expanded'] for r in pool['rows'][:6]}
        for i in range(56,68):
            row=deepcopy(pool)
            row['rows'][i]['selectors_after'][0]^=1
            with self.subTest(i=i),self.assertRaises(ValueError):
                joint.pool_check(row,frames)


if __name__=='__main__':
    unittest.main()

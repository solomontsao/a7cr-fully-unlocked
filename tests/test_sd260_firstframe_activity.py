"""Public, data-only regression checks for application scheduling evidence."""
from copy import deepcopy
import json
from unittest import TestCase
from unittest.mock import patch

from tools.native_recipe import firstframe_activity as a
from tools.native_recipe import firstframe_validation as report


class ObservedActivity(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=a.read(a.ARCHIVE)

    def reject(self,path,value):
        data=deepcopy(self.data)
        parent=data
        for k in path[:-1]:
            parent=parent[k]
        parent[path[-1]]=value
        with self.assertRaises((ValueError,KeyError,IndexError,TypeError)):
            a.verify(data)

    def test_four_replays(self):
        result=a.verify(self.data)
        self.assertEqual([result[key] for key in ('runs','compared_core_streams','post_bodies',
            'applications_with_ticket','offered_pairs','verified_readers')],[4,16,24,6,4,0])
        for key in a.LIMITS:
            self.assertIs(result[key],False)

    def test_matching_identity_is_not_sufficient(self):
        for label in a.RUNS:
            prefix=['cases',label,'pair']
            for key,value in (('same_subject',False),('distinct_nodes',False),('matched_returns',1),
                              ('matched_dequeues',1),('matched_uses',2),('signatures',a.PAIR*2),
                              ('depth',[0,1,1,1]),('free',[32,31,31,30]),('pulse',7)):
                self.reject(prefix+[key],value)

    def test_ticket_is_one_shot(self):
        for label in ('activation','native-reset'):
            for i in range(3):
                prefix=['cases',label,'releases',i]
                for key,value in (('result',0),('ticket',0),('epoch',0),('request',1),
                                  ('path',a.STAGES[:-1]),('exit_slot',[i+5,1,1]),
                                  ('exit_lease',[1,i+5,0])):
                    self.reject(prefix+[key],value)
                self.reject(prefix+['video_depth',4],1)

    def test_same_four_streams(self):
        for key in a.LIMITS:
            self.reject(['limits',key],True)
        for label in a.RUNS:
            self.reject(['cases',label,'reference_sha256'],'0'*64)
            self.reject(['cases',label,'cores',0],0)
            self.reject(['cases',label,'address_digests',1],'1'*64)
            self.reject(['cases',label,'post_depths',0],1)
        self.reject(['format'],[8,1])

    def test_controlled_and_continuous_counts(self):
        r=report.verify()
        self.assertEqual(sum(r['cpu_test_counts'].values()),168)
        self.assertEqual(r['controlled']['software_returns'],40)
        self.assertEqual(r['controlled']['billed'],40)
        self.assertEqual(sum(r['controlled']['billed_models'][key]*report.MODEL[key][1]
                             for key in report.MODEL),571116)
        self.assertIs(r['verdict']['release'],False)
        self.assertIs(r['async_observations']['software_return'],False)
        self.assertEqual(r['traffic']['stable_saving'],105480)
        self.assertFalse(r['traffic']['may_skip_on_camera'])

    def test_false_progress_and_miscount(self):
        _,builds=report.messages()
        doc=report.junit('joint')
        cases=doc[2]
        info=next(k.find('properties/property') for k in cases
                  if k.find('properties/property').get('name')=='firstframe_controlled'
                  and 'post_diagnostic' in json.loads(k.find('properties/property').get('value')))
        original=info.get('value')
        with patch.object(report,'junit',return_value=doc):
            for target,key,value in (
                        ('post_diagnostic','final_completion',True),
                        ('post_diagnostic','isp_confirmed',True),
                        ('firstframe_colour','additional_bytes',125),
                        ('exchange','platform_ipc',True),
                        (None,'hardware_latch',True),(None,'external_pending',0),
                        (None,'physical_traffic',True),(None,'installable',True)):
                data=json.loads(original)
                obj=data[target] if target else data
                obj[key]=value
                info.set('value',json.dumps(data))
                with self.assertRaises(ValueError):
                    report.joint(builds)
            info.set('value',original)
            self.assertEqual(report.joint(builds)['billed'],40)

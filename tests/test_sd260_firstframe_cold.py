"""Mutation tests for the public evidence. No CPU, SDK or device is required."""
from copy import deepcopy
import unittest

from tools.native_recipe import firstframe_cold as cold


class ColdEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger=cold.read(cold.ARCHIVE)

    def reject(self, name, path, value):
        record=deepcopy(self.ledger)
        target=record['cases'][name] if name else record
        for key in path[:-1]:
            target=target[key]
        target[path[-1]]=value
        with self.assertRaises((ValueError,TypeError,KeyError,IndexError)):
            cold.verify(record)

    def test_archive(self):
        summary=cold.verify(self.ledger)
        self.assertEqual([summary[k] for k in ('cold','controls','observed_first',
            'held_frame_tests','total_software_generations','custom_generations')],
                         [10,4,4,2,15,6])
        for label in cold.METRICS:
            self.assertIs(summary[label],False)

    def test_capabilities_are_not_measurements(self):
        for key in cold.METRICS:
            self.reject(None,['limits',key],True)
        for v in ([8,1], [8,True], [7,2], [8,2.0]):
            self.reject(None,['format'],v)
        for key in ('camera_io','platform_ipc','hardware_completion','software_return'):
            self.reject('activation',['link',key],True)

    def test_inputs_and_queue_incomplete(self):
        for path,wrong in ((['selector_returns'],[]),(['link','ready_bytes'],48),
            (['ap','raw_sha256'],cold.INPUTS[1]),(['link','kernel_events',-1,1],40),
            (['link','loaded_sha256'],cold.CP_INPUTS[1]),(['link','ap_steps',-1,2],5),
            (['link','cp_steps',2,1],5),(['initial_requests',1],5),
            (['ee','wait_entered'],False),(['operations',1,0],3),
            (['host_jit_refreshes'],0),(['external_algorithm'],[]),(['manual_mode'],[])):
            self.reject('activation',path,wrong)

    def test_sealed_bank_and_lease(self):
        for name in ('activation','native-reset','activation-frame','reset-frame'):
            for field,bad in (('hardware_latched',True),('receipts',7),('owners',0),
                    ('marks',[1,1,0,0,1]),('released',False),('matched',False),
                    ('payload_sha256','e'*64),('serial',99),('shared',1620),
                    ('source_committed',0),('colour_sha256','f'*64),('gamma_sha256','a'*64)):
                self.reject(name,['publish',1,field],bad)
            self.reject(name,['windows',10,'copies_in_flight'],1)

    def test_completion_and_first_notice_are_separate(self):
        for key,bad in (('epoch',2),('ap_observed',False),('camera_io',True),
                        ('external_custody',False),('isp_confirmed',True),('real_queue',True),
                        ('actual_sha256',None),('message_bytes',40),('bank',0),
                        ('final_completion',True),('payload_bytes',1215),('digest','d'*64)):
            self.reject('activation',['diagnostic',key],bad)
        self.reject('reset-frame',['diagnostic','actual_sha256'],cold.PAYLOAD)

    def test_frame_retirement(self):
        for name in ('activation-frame','reset-frame'):
            for idx,key,value in ((5,'ref',1),(6,'users',1),(8,'ref',0),
                    (9,'epoch',3),(9,'points_to_cell',False),(10,'result',0),
                    (11,'result',1),(12,'link',1),(13,'result',1),(14,'result',1)):
                self.reject(name,['frame_lifetime',idx,key],value)

    def test_unselected_is_native_even_with_policy_four(self):
        self.reject('no-selector',['selected'],253)
        self.reject('no-selector',['windows',10,'native'],0)
        self.reject('no-selector',['publish',0,'has'],1)
        self.reject('no-selector',['publish',0,'action'],2)
        self.reject('no-selector',['master_samples',3,1],253)

    def test_missing_inputs(self):
        self.reject('no-pool',['windows',7,'pool'],490)
        self.reject('no-start',['stop'],'unmodeled-peripheral-read')
        self.reject('no-start',['windows',8,'marks'],[1,1,0,1,1])
        self.reject('mode-only',['external_algorithm'],[[7,0,1]])
        self.reject('algorithm-only',['windows',8,'marks'],[1,1,0,1,1])
        self.reject(None,['controls','253-baseline','marks'],[])
        self.reject(None,['controls','270-with-input','marks',0,1],[1,1,0,0,1])
        self.reject(None,['controls','270-baseline','selector'],1)


    def test_native_fallback_and_generation_four(self):
        for key,value in (('routes',0),('leased',7),('returned',[0,0])):
            self.reject('no-selector',['windows',10,key],value)
        self.reject('no-selector',['windows',11,'published'],0)
        self.reject('no-selector',['selector_returns'],[[4,1,253]])
        for name,row in self.ledger['cases'].items():
            if row['publish']:
                for pulse in (9,11,13):
                    self.reject(name,['windows',pulse+1,'request_restore'],1)
                    self.reject(name,['windows',pulse+1,'native'],int(name!='no-selector'))
                for key,value in (('worker_epoch',0),('leased',0),('commit',1),('published',4),
                                  ('returned',[4,4]),('native',1-row['windows'][-1]['native'])):
                    self.reject(name,['windows',-1,key],value)

    def test_history_is_ordered(self):
        for name,row in self.ledger['cases'].items():
            self.reject(name,['master_samples'],[[9,253]])
            self.reject(name,['master_samples',2,0],6)
            self.reject(name,['selector_calls'],2)
        for name,control in self.ledger['controls'].items():
            self.reject(None,['controls',name,'transitions'],control['transitions'][::-1])
            self.reject(None,['controls',name,'address_digests',0],
                        self.ledger['cases']['activation']['address_digests'][0])


if __name__=='__main__':
    unittest.main()

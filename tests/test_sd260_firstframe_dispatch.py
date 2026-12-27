"""Data-only checks for release, worker, timer and transfer attribution."""
from copy import deepcopy
from unittest import TestCase
from tools.native_recipe import firstframe_dispatch as d


class TestDispatch(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=d.read(d.DOC)

    def reject(self,prefix,value):
        sample=deepcopy(self.data)
        node=sample
        for key in prefix[:-1]:
            node=node[key]
        node[prefix[-1]]=value
        with self.assertRaises((KeyError,ValueError,TypeError,IndexError)):
            d.verify(sample)

    def test_public_evidence(self):
        summary=d.verify(self.data)
        self.assertEqual([summary[k] for k in ('runs','independent_taps','held_runs',
              'old_253_cpu_transfers','transfers_260')],[16,2,4,4,0])
        for flag in d.BOUNDS:
            self.assertIs(summary[flag],False)

    def test_hardware_not_inferred(self):
        for key in d.BOUNDS:
            self.reject(['bounds',key],True)
        for value in ([8,1],[8,2.0],[7,2],[8,True]):
            self.reject(['format'],value)

    def test_source_guard(self):
        for label in d.STUDY:
            base=['records','held/'+label,'windows']
            for i in range(5):
                for key,value in (('timer_held',False),('published',4),('running',0),
                                  ('lease',0),('phase',3),('parent_returns',55),
                                  ('ninth_target',2),('source_committed',1)):
                    self.reject(base+[i,key],value)
            self.reject(base+[0,'worker_state'],[5,5])
            self.reject(base+[1,'source_denied'],7)
            self.reject(base+[4,'worker_state'],[4,3])
            self.reject(base+[4,'inside'],1)
            self.reject(base+[4,'pending'],256)

    def test_gates_and_subrange(self):
        for group in d.GROUPS:
            key=['records',group+'/253']
            for item,value in (('gate',[0,1]),('segments',[405]),('unique_positions',404),
                           ('words',406),('isp_receipt',True),('payload_sha256','0'*64)):
                self.reject(key+['output',item],value)
            self.reject(key+['pair','secondary_transfers'],1)
            self.reject(key+['pair','node_returns'],1)
            self.reject(['records',group+'/activation','output'],
                        self.data['records'][group+'/253']['output'])

    def test_pending_callback(self):
        for label in d.STUDY:
            key=['records','held/'+label]
            for item,value in (('same_task',False),('same_core',False),('serial_samples',0),
                               ('returned',[True]*9),('cleared',True)):
                self.reject(key+['job',item],value)
            self.reject(key+['clock','instructions',2],1)
            self.reject(key+['clock','subsequent_events'],1)
            self.reject(key+['clock','end_depth'],0)
            self.reject(key+['last_video_tick'],18)
            self.reject(key+['job','trace_sha256'],self.data['records']['held/'+label]['sha256'])

    def test_controls_separate(self):
        for label in d.VERSIONS:
            self.reject(['records','timeout/'+label,'control_reads',1],4096)
            self.reject(['records','mask/'+label,'end'],'four-ticks')
        self.reject(['records','held/270','windows',-1,'worker_state'],[4,4])
        self.reject(['records','held/270','windows',0,'published'],3)
        self.reject(['records','held/native-reset','windows',0,'stage'],[1,1,0,1,1])

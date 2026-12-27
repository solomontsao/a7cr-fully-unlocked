"""Public comparisons for the example R2 files and reset projections."""
from copy import deepcopy
import unittest
from tools.native_recipe import continuity_evidence as audit, continuity_pair as pair


class PairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=audit.ROOT/'docs/examples/sd260'
        cls.evidence=audit.read('reset-pairs')
        cls.rows=audit.read('reset-projections')

    def test_coverage(self):
        result=pair.validate(self.evidence,self.rows,self.root)
        self.assertEqual(result,audit.read('summary')['input_pairs'])
        self.assertFalse(result['reader_execution_proven'] or result['hardware_consumption'])

    def test_separate_interruption(self):
        for label in pair.INTERRUPTED:
            for field,value in (('partial',False),('reason','guest-stop'),('end','reference horizon'),
                                ('admitted',1),('published',1),('returned',0),
                                ('admitted',False),('published',0.0),
                                ('neutral',self.evidence['idle']['activation']),
                                ('neutral',self.evidence[label.split('-')[0]]['neutral'])):
                altered=deepcopy(self.evidence)
                altered[label][field]=value
                with self.subTest(label=label,field=field),self.assertRaises(ValueError):
                    pair.validate(altered,self.rows,self.root)

    def test_probe(self):
        grids=pair.inputs(self.root)
        for i,probe in enumerate(self.evidence['long']['observer_differences']):
            for field,value in (('base',probe['base']+2),('size',5),('offset',0),('region','unknown'),
                                ('field','unknown'),('frame',float(probe['frame'])),
                                ('values',[probe['values'][0],False]),
                                ('values',list(reversed(probe['values'])))):
                with self.subTest(i=i,k=field),self.assertRaises(ValueError):
                    pair.check_probe({**probe,field:value},grids)
            with self.assertRaises(ValueError):
                pair.check_probe(probe,list(reversed(grids)))

    def test_pair_coverage(self):
        for label in self.evidence:
            with self.subTest(name=label),self.assertRaises(ValueError):
                pair.validate({k:v for k,v in self.evidence.items() if k!=label},self.rows,self.root)
        for key in ('pulses','gates','descriptor_changes','signals','timer11','windows','requests'):
            altered=deepcopy(self.evidence)
            altered['long']['checks'][key]['events']+=1
            with self.subTest(stream=key),self.assertRaises(ValueError):
                pair.validate(altered,self.rows,self.root)

    def test_nonprobe_and_register_change(self):
        grids=pair.inputs(self.root)
        item={'r':[0]*13,'frame':17,'label':1}
        for other in (dict(item,label=2),dict(item,r=[1]*13),dict(item,extra=0),
                      dict(item,label=True),dict(item,r=[False]*13)):
            with self.assertRaises(ValueError):
                pair.compare_events([item],[other],grids)
        with self.assertRaises(ValueError):
            pair.compare_events([],[],grids)
        with self.assertRaises(ValueError):
            pair.compare_events([{}],[{}],grids)
        regs=[0]*13
        regs[9]=0x111357
        left=dict(item,r=regs,cap=[0,0,0,0,4627])
        with self.assertRaises(ValueError):
            pair.compare_events([left],[dict(left,cap=[False,0,0,0,0])],grids)
        right=dict(left,cap=[0]*5)
        self.assertEqual(pair.compare_events([left],[right],grids)[0]['values'],[4627,0])

    def test_duplicate_or_omitted_observation(self):
        for action in ('duplicate','omit','swap','relocate','other-probe','hash','reorder'):
            altered=deepcopy(self.evidence)
            delta=altered['long']['observer_differences']
            if action=='duplicate':
                delta[1]=delta[0]
            elif action=='omit':
                delta.pop()
            elif action=='relocate':
                delta[0]['event']+=5
            elif action=='other-probe':
                delta[0]=dict(delta[1],event=delta[0]['event'])
            elif action=='hash':
                altered['long']['checks']['signals']['sha256']='a'*64
            elif action=='reorder':
                delta.reverse()
            else:
                altered['long']['activation']=altered['long']['neutral']
            with self.subTest(action=action),self.assertRaises(ValueError):
                pair.validate(altered,self.rows,self.root)

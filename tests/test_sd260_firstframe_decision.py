"""Only the two observed combinations are classified. No camera calls."""
import unittest
from tools.native_recipe import firstframe_decision as check


class GammaDecision(unittest.TestCase):
    def setUp(self):
        self.data=check.read(check.DOC)
        self.cases=self.data['roles']
        self.a=self.cases['custom']['samples']
        self.b=self.cases['retained-input']['samples']
        self.c=self.cases['native-reset']['samples']

    def reject(self):
        with self.assertRaises(ValueError):
            check.verify(self.data)

    def test_observed_pairs(self):
        result=check.verify(self.data)
        self.assertEqual(result['recordings'],9)
        self.assertFalse(result['input_meaning_identified'])
        self.assertEqual([s['availability'] for s in self.b],[[1]]*4)
        self.assertEqual([s['acquire'] for s in self.b],[1,0,0,0])

    def test_wrong_task(self):
        self.a[2]['worker']=1
        self.reject()

    def test_assigning_read_to_other_input(self):
        self.b[1]['inputs'].reverse()
        self.reject()

    def test_previous_copy_precedes_next_read(self):
        self.b[1]['before_copy']=None
        self.reject()

    def test_full_width_value_must_be_observed(self):
        self.c[1]['before_copy'][2]=0
        self.reject()

    def test_preparation_cannot_be_inferred_from_availability(self):
        self.b[1]['capture'][0]=1
        self.reject()

    def test_missing_write_cannot_be_inferred_from_reader(self):
        self.a[2]['check'].pop(1)
        self.reject()

    def test_no_additional_combinations(self):
        self.a[1]['inputs']=[1,1]
        self.reject()

    def test_trace_must_be_unique(self):
        a=self.cases['native-reset']['traces']
        a['guard']=a['choice']
        self.reject()

    def test_undocumented_business_label(self):
        self.data['limits']['input_meaning_identified']=True
        self.reject()

    def test_value_was_already_present(self):
        self.data['source_checks']['activation']['status']['writes'][-1][1]=0
        self.reject()

    def test_same_value_in_reference_does_not_prevent_writes(self):
        self.data['source_checks']['253']['status']['transfers']=0
        self.reject()

    def test_read_before_next_event(self):
        self.data['source_checks']['native-reset']['status']['copied'][0][0]=14
        self.reject()

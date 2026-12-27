"""Data-only regressions for marker lifetime and Gamma input controls."""
import unittest
from tools.native_recipe import firstframe_fields as ff


class ColourInput(unittest.TestCase):
    def setUp(self):
        self.doc=ff.read(ff.DOC)
        self.cases=self.doc['runs']
        self.mark=self.cases['custom']['flags']['transition']
        self.work=self.cases['custom']['gamma']

    def reject(self):
        with self.assertRaises(ValueError):
            ff.verify(self.doc)

    def test_claims(self):
        result=ff.verify(self.doc)
        self.assertEqual(result['runs'],7)
        self.assertEqual(sum(len(r['flags']['scans']) for r in self.cases.values() if 'flags' in r),
                         result['independent_flag_scans'])
        self.assertTrue(result['upstream_available_does_not_imply_gamma'])

    def test_original_flags_differ(self):
        self.cases['original']['flags']['scans'][0]['scan_sha256']='0'*64
        self.reject()

    def test_prepare_cannot_predate_its_own_guard(self):
        self.mark['write_tick']=16
        self.reject()

    def test_intermediate_change(self):
        self.mark['same_marker'][1]=0
        self.reject()

    def test_callback_did_not_scan_again(self):
        self.mark['callback_accesses']=73
        self.reject()

    def test_wide_clear_is_a_real_write(self):
        self.work[1]['work']=[]
        self.reject()

    def test_acquisition_does_not_follow_dirty_unconditionally(self):
        self.work[1]['acquire']=1
        self.reject()

    def test_clear_does_not_inherit_custom_result(self):
        self.cases['clear']['gamma'][0]['capture'][1]=1
        self.reject()

    def test_downstream_sample_does_not_survive_new_copy(self):
        self.cases['work-copy']['gamma'][2]['begin_then_dirty'][1]='0101'
        self.reject()

    def test_new_sample_not_visible_at_start_of_delayed_attempt(self):
        self.cases['upstream-later']['gamma'][2]['begin_then_dirty'][0]='0101'
        self.reject()

    def test_retained_input_insufficient(self):
        self.cases['upstream']['gamma'][1]['capture']=[1,1]
        self.reject()

    def test_hardware_cannot_be_claimed(self):
        self.doc['limits']['real_producer_identified']=True
        self.reject()

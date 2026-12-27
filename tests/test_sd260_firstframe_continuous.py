"""Evidence consistency for video batch identities and distinct callback results."""
import unittest

from tools.native_recipe import firstframe_continuous as subject


class VideoHandoff(unittest.TestCase):
    def setUp(self):
        self.doc=subject.read(subject.DOC)
        self.cases=self.doc['records']
        self.r2=self.cases['activation']['series']
        self.queue=self.r2['queue']
        self.schedule=self.r2['schedule']
        self.calls=self.cases['activation']['taps']

    def reject(self):
        with self.assertRaises(ValueError):
            subject.verify(self.doc)

    def test_counts_and_boundaries(self):
        result=subject.verify(self.doc)
        self.assertEqual(result['recordings'],11)
        self.assertEqual(result['per_253']['table_bytes'],2*405*4)
        self.assertEqual(result['per_260']['transfers'],0)
        self.assertEqual(result['per_270']['last_depth'],8)
        self.assertFalse(result['isp_completion'] or result['firmware_ready'])

    def test_original_repeat_has_no_second_allocation(self):
        self.cases['253']['series']['queue']['admissions'].append([10,1,2])
        self.reject()

    def test_nonzero_depth_is_not_an_extra_table(self):
        self.r2['output']=self.cases['253']['series']['output']
        self.reject()

    def test_equal_byte_totals_are_insufficient(self):
        self.cases['253']['series']['output'][1]['segment_words'][:2]=[74,61]
        self.reject()

    def test_duplicate_log_fails(self):
        src=self.cases['activation']['runs']
        src['extended']['trace']=src['first-limit']['trace']
        self.reject()

    def test_reuse_cannot_retire_a_new_node(self):
        self.queue['returned'][0]=3
        self.reject()

    def test_subject_reuse_is_not_a_new_identity(self):
        self.schedule['offers'][-1][-1]=4
        self.reject()

    def test_wrong_request_or_ticket_must_fail(self):
        self.schedule['offers'][0][1]=80
        self.reject()

    def test_callback_cannot_return_a_held_source_early(self):
        self.schedule['checkpoint'][1][3]=0
        self.reject()

    def test_prepare_is_not_inside_the_following_callback(self):
        self.calls['main'][0][1]=0
        self.reject()

    def test_non_pool_object_cannot_acquire_an_epoch(self):
        self.calls['preparation'][0]['results'][2]=3
        self.reject()

    def test_fresh_read_is_not_its_own_return(self):
        self.calls['preparation'][-1]['readers'][-1]=1
        self.reject()

    def test_returned_jobs_do_not_complete_gamma(self):
        self.schedule['windows'][2][6][3]=1
        self.reject()

    def test_clear_does_not_inherit_activation(self):
        self.cases['native-reset']['series']['schedule']['banks'][3][-1]=subject.cold.PAYLOAD
        self.reject()

    def test_integer_is_not_boolean(self):
        self.queue['transfer_calls']=False
        self.reject()

    def test_stop_is_not_a_result(self):
        self.cases['270']['runs']['extended']['stop']='returned'
        self.reject()

    def test_hardware_is_outside_these_records(self):
        self.doc['limits']['isp_completion']=True
        self.reject()


if __name__=='__main__':
    unittest.main()

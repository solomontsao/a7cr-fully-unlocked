"""Live process exchange using frozen application metadata and the public BINs."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tests import sd260_firstframe_relay as relay


class DesktopRelay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix='sd260-r2-relay-')
        cls.addClassCleanup(tmp.cleanup)
        cls.lib = relay.build(Path(tmp.name))

    def test_observed_envelope_reconstruction(self):
        for case in relay.TAGS:
            raw = relay.inputs(case)
            if case=='neutralize':
                self.assertEqual(raw,relay.PACKAGE.with_name('six-reset-r2.BIN').read_bytes())
            for slot in range(1,7):
                key,offer,witness,selection=relay.envelopes(raw,case,slot)
                self.assertEqual(offer[8:-4],witness)
                self.assertEqual(key[:12],witness[:12])
                self.assertEqual(key[-8:],selection[4:])
                self.assertEqual(len(offer),2688)
                self.assertEqual(hashlib.sha256(raw).digest(),witness[88:120])
            with self.assertRaisesRegex(ValueError,'offer or loaded'):
                relay.envelopes(relay._flip(raw,len(raw)-1),case,4)

    def test_each_custom_slot(self):
        for slot in range(1,7):
            with self.subTest(slot=slot):
                report=relay.trial(self.lib,'activate',slot)
                self.assertEqual(report['mailbox_bytes'],[40,2688,12,40])
                self.assertEqual(report['software_epoch'],1)
                self.assertEqual(report['readbacks'],2)
                self.assertEqual(report['original_cpu_table_bytes'],3240)
                self.assertEqual(report['authored_bytes'],9524)
                self.assertFalse(report['hardware_completed'] or report['installable'])
                if slot==5:
                    self.assertEqual(report['authored_sha256'],
                        'c7e95ac929d50480c790dd0ba6d7a3ea25e8666452f4825c0140765b40b003b4')

    def test_each_reset_slot(self):
        for slot in range(1,7):
            with self.subTest(slot=slot):
                report=relay.trial(self.lib,'neutralize',slot)
                self.assertEqual(report['readbacks'],2)
                self.assertTrue(report['clear_confirmed_in_host_copy'])
                self.assertEqual(report['original_cpu_table_bytes'],0)
                self.assertIsNone(report['authored_sha256'])
                self.assertFalse(report['platform_ipc'] or report['camera_io'])

    def test_no_success_after_failure(self):
        for case in relay.TAGS:
            for fault in ('ready','offer','selector','loaded','raw','prep','gamma',
                          'missing-aux','old','timeout','mismatch'):
                if fault=='mismatch' and case=='neutralize':
                    continue
                role='AP' if fault in ('ready','old') else 'CP'
                with self.subTest(case=case,fault=fault):
                    with self.assertRaisesRegex(relay.isolate.IsolationError,
                                                '^'+role+' callback failed$'):
                        relay.trial(self.lib,case,5,fault=fault)

    def test_exact_previous_note_for_identical_bin_and_slot(self):
        for case in relay.TAGS:
            first=relay.trial(self.lib,case,5)
            note=bytes.fromhex(first['software_note_hex'])
            with self.assertRaisesRegex(relay.isolate.IsolationError,'^AP callback failed$'):
                relay.trial(self.lib,case,5,previous=note)
            fresh=relay.trial(self.lib,case,5)
            other=bytes.fromhex(fresh['software_note_hex'])
            self.assertGreater(fresh['replay_ticket'],first['replay_ticket']+1)
            self.assertNotEqual(note[12:16],other[12:16])
            self.assertEqual(note[:12]+note[16:],other[:12]+other[16:])

    def test_reject_missing_or_wrong_supervisor_observation(self):
        case,slot='activate',5
        # Keep this in the parent. Neither child consumes parent results.
        result=relay.isolate.run
        def damaged(*args,**kwargs):
            a,b=result(*args,**kwargs)
            return a,relay._flip(b,len(b)-1)
        with mock.patch.object(relay.isolate,'run',side_effect=damaged):
            with self.assertRaisesRegex(ValueError,'supervisor byte comparison'):
                relay.trial(self.lib,case,slot)


if __name__=='__main__':
    unittest.main()

"""Host-independent checks for both original notification channel families."""
import copy
import gzip
import json
from pathlib import Path
import unittest

from tools.native_recipe import continuity_video_channels as c


FOLDER = Path(__file__).resolve().parents[1] / 'docs' / 'validation' / 'sd260-continuity'


class ChannelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = json.loads(gzip.decompress((FOLDER / c.FILE).read_bytes()))
        cls.traces = c.drive.validate(FOLDER)

    def test_dual_channel_archive(self):
        verified = c.validate(FOLDER)
        self.assertEqual(len(verified['samples']), 6)
        self.assertEqual(verified['distinct_sequences'], 4)
        self.assertEqual(verified['wait_object'], 77)
        self.assertEqual(len(set(verified['task_masks'].values())), 10)
        self.assertEqual(verified['waiting_only'], [193,194,196,197,198,199,200,201,202])
        for name, row in verified['samples'].items():
            self.assertEqual(row['task195_waits']-row['task195_returns'], 1)
            self.assertEqual(row['task200_waits']-row['task200_returns'], 1)
            self.assertEqual(row['task195_waits'], c.COUNTS[name][0])
            self.assertEqual(row['receive_returns']+row['auxiliary_returns'], 0)
            self.assertEqual(row['acceptance'], 'pending')
        for key in ('task195_submit_observed', 'task200_submit_observed', 'platform_ipc',
                    'hardware_receipt', 'physical_multicore', 'installable'):
            self.assertIs(verified[key], False)

    def test_mutated_wait_events(self):
        for tid in c.TASKS:
            for index, changed in ((0, -1), (2, 193 if tid != 193 else 194),
                                   (3, False), (4, 0x56C45C), (5, 0),
                                   (6, [77, 1, 1]), (6, [77, c.MASKS[tid-193], True])):
                with self.subTest(tid=tid, index=index):
                    data = self.samples.copy()
                    item = data['joint-260'] = copy.deepcopy(data['joint-260'])
                    event = next(v for v in item['rows'] if v[2] == tid and v[4] == c.WAIT)
                    event[index] = changed
                    with self.assertRaises(ValueError):
                        c.summarize(data, self.traces)

    def test_provenance_and_truncation(self):
        for key in self.samples:
            for mutation in (lambda item: item['rows'].pop(),
                             lambda item: item.update(acceptance='complete'),
                             lambda item: item.update(services_sha256='0'*64),
                             lambda item: item.update(procedure='other')):
                data = self.samples.copy()
                data[key] = copy.deepcopy(data[key])
                mutation(data[key])
                with self.assertRaises(ValueError):
                    c.summarize(data, self.traces)


if __name__ == '__main__':
    unittest.main()

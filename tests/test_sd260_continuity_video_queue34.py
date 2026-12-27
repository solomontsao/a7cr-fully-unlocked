"""Portable replay of the published task-99 observation subset."""
import copy
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET

from tools.native_recipe import continuity_video_queue34 as q


FOLDER = Path(__file__).resolve().parents[1] / 'docs' / 'validation' / 'sd260-continuity'


class DriveQueue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = json.loads(gzip.decompress((FOLDER/q.ARCHIVE).read_bytes()))

    def test_archived_observations(self):
        result = q.validate(FOLDER)
        self.assertEqual(result['task'], 99)
        self.assertEqual(result['queue'], 34)
        self.assertEqual(result['ordinary_event_limit'], 16001)
        self.assertEqual(result['distinct_event_streams'], 3)
        self.assertEqual(len(result['samples']), 5)
        self.assertEqual(result['samples']['cold-260']['events_sha256'],
                         result['samples']['profile-260']['events_sha256'])
        for sample in result['samples'].values():
            self.assertEqual(sample['sends'], sample['send_successes'])
            self.assertEqual(sample['receives'], sample['sends'])
            self.assertEqual(sample['receives'], sample['callbacks_returned'])
            self.assertEqual(sample['receives']+1, sample['wait_calls'])
            self.assertGreaterEqual(sample['object_checks'], 10)
            self.assertEqual(sample['parent_pairs']*2, sample['receives'])
            self.assertEqual(sample['parent_queue'], 60)
            self.assertIn(sample['parent_invocations'], (84, 85))
            self.assertEqual(sample['adc_sample'], 426)
            self.assertEqual(sample['model_adc_events'], 322)
            self.assertEqual(sample['nonoverlapping_successors'], 41)
            self.assertGreater(sample['min_instruction_gap'], 0)
        for key in ('platform_ipc','hardware_receipt','camera_io','full_trace','installable'):
            self.assertIs(result[key], False)

    def test_parameter_lifecycle(self):
        report = q.validate_drive(FOLDER)
        self.assertEqual(report['read_bytes'], 48)
        self.assertEqual(report['written_bytes'], 45)
        self.assertEqual(report['unwritten_offsets'], [22, 23, 47])
        self.assertIs(report['comparator_producer_reentered'], False)
        self.assertIs(report['timer_producer_reentered'], True)
        self.assertIs(report['mixed_snapshot_in_interleaving'], True)
        self.assertIs(report['physical_overlap_proven'], False)
        self.assertEqual((report['tests'], report['path_tests'], report['identical_sections']),
                         (4, 1, 6))
        self.assertEqual(report['lease_after_post'], 0)
        cases = [('drive', 'parameter_writes', []), ('drive', 'flag_writes', []),
                 ('drive', 'reads', []), ('drive', 'unwritten_offsets', []),
                 ('delayed', 'delta', [1]), ('delayed', 'producer_reentered', True),
                 ('delayed', 'triggered', [60]), ('delayed', 'lease_after_post', False),
                 ('timer', 'snapshot_words', {}), ('timer', 'mixed_snapshot', False),
                 ('timer', 'sequence', []), ('timer', 'masks', []), ('timer', 'task_layout', []),
                 ('timer', 'timer', []), ('timer', 'timer_state', []), ('timer', 'adc_hardware', True),
                 ('timer', 'adc_reads', []), ('timer', 'physical_overlap_proven', True),
                 ('timer', 'post_executed', True), ('timer', 'delta', [0, 8]),
                 ('paths', 'slices', {}), ('paths', 'sources', {}), ('paths', 'equal', 1),
                 ('paths', 'natural_overlap_proven', True)]
        with tempfile.TemporaryDirectory() as tmp:
            for label, key, value in cases:
                with self.subTest(label=label, key=key):
                    for source in FOLDER.glob('video-*.xml.gz'):
                        (Path(tmp)/source.name).write_bytes(source.read_bytes())
                    path = Path(tmp) / ('video-' + label + '.xml.gz')
                    root = ET.fromstring(gzip.decompress(path.read_bytes()))
                    prop = root.find('testsuite/testcase/properties/property')
                    fields = json.loads(prop.get('value'))
                    fields[key] = value
                    prop.set('value', json.dumps(fields))
                    path.write_bytes(gzip.compress(ET.tostring(root), mtime=0))
                    with self.assertRaises(ValueError):
                        q.validate_drive(Path(tmp))
            # A consistent hash alone is insufficient. Replace the private
            # values and hash together with another authentic set while
            # leaving the observed read/write order intact.
            path = Path(tmp) / 'video-timer.xml.gz'
            for case, replacement in (('split', 'before'), ('split', 'after'), ('pending', 'before')):
                with self.subTest(case=case, replacement=replacement):
                    for source in FOLDER.glob('video-*.xml.gz'):
                        (Path(tmp)/source.name).write_bytes(source.read_bytes())
                    root = ET.fromstring(gzip.decompress(path.read_bytes()))
                    node = next(n for n in root.findall('testsuite/testcase')
                                if n.get('name').endswith('[' + case + ']'))
                    prop = node.find('properties/property')
                    fields = json.loads(prop.get('value'))
                    for field in ('snapshot_words', 'snapshot_sha256'):
                        fields[field]['private'] = fields[field][replacement]
                    fields['mixed_snapshot'] = False
                    prop.set('value', json.dumps(fields))
                    path.write_bytes(gzip.compress(ET.tostring(root), mtime=0))
                    with self.assertRaisesRegex(ValueError, 'timer interleaving'):
                        q.validate_drive(Path(tmp))

    def test_order_and_records(self):
        # [startup, wait, send, send returned, receive, call, callback returned, wait, ...].
        changes = [
            ((0, 11), 0), ((1, 9, 0), 35), ((2, 4), 148), ((2, 10, 2), 0),
            ((3, 9, 0), -1), ((4, 1), 1), ((4, 9, 0), 27), ((4, 10, 5), 0),
            ((5, 9, 3), 0), ((6, 7), 0), ((7, 9, 2), 0), ((7, 9, 0), 34.0),
            ((-1, 9, 1), 0), ((-2, 4), 147),
        ]
        for pos, value in changes:
            with self.subTest(pos=pos):
                sample = copy.deepcopy(self.samples['joint-260'])
                x = sample['records']
                for i in pos[:-1]:
                    x = x[i]
                x[pos[-1]] = value
                with self.assertRaises(ValueError):
                    q.check_sample('joint-260', sample)

    def test_cross_observer_and_scope(self):
        for mutate in (
            lambda e: e['points'][0].__setitem__(2, 4),
            lambda e: e['points'][1].__setitem__(3, 0),
            lambda e: e['points'][3].__setitem__(0, e['points'][2][0]),
            lambda e: e['points'][-1][-1].__setitem__(5, 0),
            lambda e: e['origins'][0][0][5].__setitem__(0, 34),
            lambda e: e['origins'][1][3][5].__setitem__(3, 0x870A91),
            lambda e: e['origins'][2][2][6].__setitem__(2, 0),
            lambda e: e['origins'][-1][1][5].__setitem__(0, -1),
            lambda e: e['origins'].__setitem__(1, e['origins'][0]),
            lambda e: e['origins'][1][0].__setitem__(0, e['records'][7][0]),
            lambda e: e['parents'].pop(),
            lambda e: e['parents'][1][1].__setitem__(5, 0),
            lambda e: e['adc'][0].__setitem__(0, 1),
            lambda e: e['records'].pop(),
            lambda e: e['checkpoints'].__setitem__(2, 1),
            lambda e: e.update(acceptance='complete'),
            lambda e: e.update(procedure='scripted'),
        ):
            sample = copy.deepcopy(self.samples['cold-260'])
            mutate(sample)
            with self.assertRaises(ValueError):
                q.check_sample('cold-260', sample)

    def test_duplicate_or_missing_trace(self):
        wrong = dict(self.samples)
        wrong.pop('profile-260')
        with self.assertRaises(ValueError):
            q.summarize(wrong)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            archived = gzip.decompress((FOLDER/q.ARCHIVE).read_bytes())
            (out/q.SUMMARY).write_bytes((FOLDER/q.SUMMARY).read_bytes())
            for raw in (b'null', b'{"control-253":null,' + archived[1:], q.encode(wrong)):
                (out/q.ARCHIVE).write_bytes(gzip.compress(raw, mtime=0))
                with self.assertRaises(ValueError):
                    q.validate(out)


if __name__ == '__main__':
    unittest.main()

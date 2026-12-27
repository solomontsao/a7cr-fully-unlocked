"""Archive-only validation. This module must work without the execution harness."""
import gzip
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from xml.etree import ElementTree as ET

from tools.native_recipe.continuity_av_audit import validate


EVIDENCE = Path(__file__).resolve().parents[1] / 'docs' / 'validation' / 'sd260-continuity'
SDK, VIDEO, NOTICES = ('sdk-tests.xml.gz', 'video-migrations.xml.gz', 'video-notifications.xml.gz')


class Audit(unittest.TestCase):
    def setUp(self):
        target = tempfile.TemporaryDirectory()
        self.addCleanup(target.cleanup)
        self.folder = Path(target.name)
        for name in (SDK, VIDEO, NOTICES):
            shutil.copy(EVIDENCE / name, self.folder / name)

    def alter(self, name, edit):
        root = ET.fromstring(gzip.decompress((EVIDENCE / name).read_bytes()))
        edit(root[0])
        (self.folder / name).write_bytes(gzip.compress(ET.tostring(root), mtime=0))

    def reject(self, name, edit):
        self.alter(name, edit)
        with self.assertRaises(ValueError):
            validate(self.folder)

    def test_archive(self):
        result = validate(self.folder)
        self.assertEqual(result['sdk_tests'], 36)
        self.assertEqual(result['video_tests'], 4)
        self.assertEqual(result['migration_requests'], 14)
        self.assertEqual(result['blocked_operations'], 8)
        self.assertEqual(result['notification_messages_per_replay'], 8)
        for k in ('installable', 'camera_io', 'hardware_receipt'):
            self.assertIs(result[k], False)
        self.alter(SDK, lambda suite: suite.find('testcase').set('time', '8.0'))
        self.assertEqual(validate(self.folder), result)

    def test_bad_container(self):
        path = self.folder / SDK
        path.unlink()
        with self.assertRaises(ValueError):
            validate(self.folder)
        for data in (b'bad', gzip.compress(b'bad'), gzip.compress(b'<testsuites/>'),
                     gzip.compress(b'x' * (2**20+1)), (EVIDENCE / SDK).read_bytes()[:-2]):
            path.write_bytes(data)
            with self.assertRaises(ValueError):
                validate(self.folder)

    def test_duplicate_or_unexpected_junit_nodes(self):
        self.reject(VIDEO, lambda s: s.set('skipped', '1'))
        self.reject(VIDEO, lambda s: s.set('hostname', 'private'))
        self.reject(VIDEO, lambda s: ET.SubElement(s[0], 'failure'))
        self.reject(SDK, lambda s: s[-1].set('name', s[-2].get('name')))
        self.reject(SDK, lambda s: s[0].append(s[0][0]))
        self.reject(SDK, lambda s: s[1][0].append(s[1][0][0]))
        self.reject(SDK, lambda s: s[1][0][0].set('value', '{"a":1,"a":2}'))
        self.reject(SDK, lambda s: s[1][0][0].set('value', 'null'))

    def test_outcome_changes(self):
        rows = (
            (SDK, 'sdk_continuity', ('host_pipe_wake',), False),
            (SDK, 'sdk_continuity', ('pending_wake_released_buffers',), True),
            (SDK, 'sdk_continuity', ('guard', 'returned'), True),
            (SDK, 'sdk_continuity', ('stamps', 0), 10),
            (SDK, 'sdk_builds', (0, 'margin'), 900),
            (SDK, 'compact', ('platform_ipc',), True),
            (SDK, 'compact', ('offer_bytes',), 2687),
            (SDK, 'compact', ('guard', 'decision'), 1),
            (VIDEO, 'continuity_video', ('hardware_latch_confirmed',), True),
            (VIDEO, 'continuity_video', ('affinity_results', 0, 1), -1),
            (VIDEO, 'continuity_video', ('receiver_entries', 12), 86),
            (VIDEO, 'continuity_video', ('source_lease',), 1),
            (NOTICES, 'continuity_notices', ('sender_written_bytes', 4), 20),
            (NOTICES, 'continuity_notices', ('sender_boundary', 'peer_receipt'), True),
            (NOTICES, 'continuity_notices', ('sender_boundary', 'dequeued'), 1),
        )
        for name, prop, path, value in rows:
            with self.subTest(prop=prop, path=path):
                def edit(s):
                    p = s.find("testcase/properties/property[@name='%s']" % prop)
                    obj = target = json.loads(p.get('value'))
                    for k in path[:-1]:
                        target = target[k]
                    target[path[-1]] = value
                    p.set('value', json.dumps(obj))
                self.reject(name, edit)


if __name__ == '__main__':
    unittest.main()

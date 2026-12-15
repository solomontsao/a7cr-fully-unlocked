"""Explicit native-fixture research tests.  Missing images are an error.

Set A7CR_DISPLAY_CP253/AP253/CP270/AP270 to the exact local image paths.  No
fixture is downloaded, camera connected, firmware edited, or device opened.
"""
import os
from pathlib import Path
import struct
import unittest

from tools.display_calibration.evidence import compare_firmware, inspect_firmware, require_cp
from tools.display_calibration.native import compose_parameters
from tools.display_calibration.native_replay import NativeUploadReplay, replay_restore
from tests.test_display_runtime import native_fixture

FIXTURE_NAMES = ('CP253', 'AP253', 'CP270', 'AP270')


class IdentityRejectionTests(unittest.TestCase):
    def test_unknown_cp_rejected(self):
        with self.assertRaises(ValueError):
            require_cp(b'not firmware')

    def test_unknown_input_never_starts_native_execution(self):
        with self.assertRaises(ValueError):
            NativeUploadReplay(b'not firmware')


class ActualDisplayConsumersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not all(os.environ.get('A7CR_DISPLAY_' + name) for name in FIXTURE_NAMES):
            raise RuntimeError('Research test requires all four exact CP/AP fixture paths')
        cls.images = {name: Path(os.environ['A7CR_DISPLAY_' + name]).read_bytes() for name in FIXTURE_NAMES}

    def test_both_baselines_and_display_regions_are_preserved(self):
        result = compare_firmware(*(self.images[name] for name in FIXTURE_NAMES))
        self.assertTrue(all(result['examined_regions_preserved'].values()))
        self.assertFalse(result['storage_allocation_approved'])
        self.assertFalse(result['deployment_ready'])

    def test_cross_version_pair_rejected(self):
        for cp, ap in (('CP253', 'AP270'), ('CP270', 'AP253')):
            with self.subTest(cp=cp, ap=ap), self.assertRaises(ValueError):
                inspect_firmware(self.images[cp], self.images[ap])

    def test_modified_cp_or_ap_rejected(self):
        cp, ap = self.images['CP270'], self.images['AP270']
        with self.assertRaises(ValueError):
            inspect_firmware(bytes([cp[0] ^ 1]) + cp[1:], ap)
        with self.assertRaises(ValueError):
            inspect_firmware(cp, bytes([ap[0] ^ 1]) + ap[1:])

    def test_original_instructions_consume_every_value_and_restore(self):
        base = native_fixture()
        adjusted = compose_parameters(base, {'temperature_mired': 20, 'hue_degrees': 4,
                                            'saturation': 1.1, 'gamma_relative': 1.3, 'contrast': .2})
        reports = []
        for name in ('CP253', 'CP270'):
            with self.subTest(firmware=name):
                report = replay_restore(self.images[name], base, adjusted)
                self.assertTrue(report['complete_simulated_register_restore'])
                self.assertFalse(report['lcd_evf_isolation_confirmed'])
                self.assertFalse(report['deployed_to_firmware'])
                for phase in ('baseline', 'adjusted', 'restored'):
                    self.assertEqual(report[phase]['native_callback_calls'], 162)
                    self.assertEqual(report[phase]['simulated_register_writes'], 162)
                    self.assertTrue(report[phase]['complete_native_parameter_readback'])
                    self.assertTrue(report[phase]['native_input_buffers_aligned'])
                self.assertEqual(report['noop_channel']['simulated_register_writes'], 0)
                reports.append(report)
        self.assertEqual(reports[0]['adjusted']['register_after_sha256'], reports[1]['adjusted']['register_after_sha256'])

    def test_repeat_actual_upload_is_not_cumulative(self):
        value = compose_parameters(native_fixture(), {'rgb_gain': [.6, .8, .9], 'gamma_relative': 1.4})
        replay = NativeUploadReplay(self.images['CP270'])
        replay.apply(value)
        reference = replay.register_bytes()
        replay.apply(value)
        self.assertEqual(replay.register_bytes(), reference)

    def test_unconfirmed_channel_rejected(self):
        replay = NativeUploadReplay(self.images['CP270'])
        before = replay.register_bytes()
        for channel in (True, 2, -1):
            with self.subTest(channel=channel), self.assertRaises(ValueError):
                replay.apply(native_fixture(), channel=channel)
        self.assertEqual(replay.register_bytes(), before)

    def test_native_upload_preserves_every_unrelated_register_bit(self):
        replay = NativeUploadReplay(self.images['CP270'])
        before = replay.register_bytes()
        replay.apply(native_fixture())
        after = replay.register_bytes()
        masks = {0x328: 0xFFFFFF, 0x350: 0x00FF03FF, 0x354: 0x00FF00FF}
        masks.update({offset: 0x03FF03FF for offset in (0x340, 0x344, 0x348, 0x34C)})
        for start in (0x400, 0x480, 0xC00):
            for index in range(49):
                offset = start + (index // 2) * 4
                masks[offset] = masks.get(offset, 0) | (2047 << (16 if index % 2 else 0))
        for offset in range(0, len(before), 4):
            original = struct.unpack_from('<I', before, offset)[0]
            changed = struct.unpack_from('<I', after, offset)[0]
            self.assertEqual((original ^ changed) & ~masks.get(offset, 0), 0,
                             f'Unexpected register bit changed at page offset {offset:x}')


if __name__ == '__main__':
    unittest.main()

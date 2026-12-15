import unittest

from tools.display_calibration.evidence import inspect_firmware, require_cp
from tools.display_calibration.native_replay import NativeUploadReplay


class IdentityRejectionTests(unittest.TestCase):
    def test_unknown_cp_rejected(self):
        with self.assertRaises(ValueError):
            require_cp(b'not firmware')

    def test_mutable_cp_rejected(self):
        with self.assertRaises(ValueError):
            require_cp(bytearray(b'not firmware'))

    def test_unknown_pair_rejected(self):
        with self.assertRaises(ValueError):
            inspect_firmware(b'not CP firmware', b'not AP firmware')

    def test_unknown_input_rejected_before_unicorn_import_or_execution(self):
        # NativeUploadReplay validates the immutable input before importing its
        # optional research-only emulator dependency.
        with self.assertRaises(ValueError):
            NativeUploadReplay(b'not firmware')


if __name__ == '__main__':
    unittest.main()

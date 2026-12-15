import unittest

from tools.display_calibration.native import NativeParameters, NativeTransaction, compose_parameters


def native_fixture():
    # Synthetic, deliberately asymmetric values; not a camera calibration dump.
    return NativeParameters((126, 130, 132),
                            (256, 4, 65532, 65533, 257, 2, 1, 65534, 256, 65535, 17, 64000),
                            tuple(tuple(round(2047 * (i / 48) ** exponent) for i in range(49))
                                  for exponent in (1.1, 1.2, 1.3)))


class NativeParametersTests(unittest.TestCase):
    def test_snapshot_roundtrip_preserves_all_words(self):
        value = native_fixture()
        self.assertEqual(len(value.to_bytes()), 321)
        self.assertEqual(NativeParameters.from_bytes(value.to_bytes()), value)

    def test_unknown_snapshot_size_rejected(self):
        for value in (b'', native_fixture().to_bytes()[:-1], native_fixture().to_bytes() + b'\0'):
            with self.subTest(length=len(value)), self.assertRaises(ValueError):
                NativeParameters.from_bytes(value)

    def test_identity_does_not_normalize_factory_words(self):
        baseline = native_fixture()
        self.assertIs(compose_parameters(baseline), baseline)
        self.assertEqual(compose_parameters(baseline, {}).to_bytes(), baseline.to_bytes())

    def test_signed_matrix_decode(self):
        matrix = native_fixture().signed_matrix
        self.assertEqual(matrix, ((256, 4, -4), (-3, 257, 2), (1, -2, 256)))

    def test_mutable_input_cannot_change_snapshot(self):
        base = native_fixture()
        gain, matrix, gamma = list(base.rgb_gain), list(base.matrix2_words), [list(c) for c in base.gamma]
        snapshot = NativeParameters(gain, matrix, gamma)
        gain[0] = matrix[0] = gamma[0][0] = 42
        self.assertEqual(snapshot, base)

    def test_invalid_gain_rejected(self):
        base = native_fixture()
        for gain in ((True, 2, 3), (-1, 2, 3), (1, 2, 256), (1, 2), (1.0, 2, 3)):
            with self.subTest(gain=gain), self.assertRaises(ValueError):
                NativeParameters(gain, base.matrix2_words, base.gamma)

    def test_invalid_matrix_rejected(self):
        base = native_fixture()
        for matrix in (base.matrix2_words[:-1], (-1,) + base.matrix2_words[1:], (True,) + base.matrix2_words[1:]):
            with self.subTest(matrix=matrix), self.assertRaises(ValueError):
                NativeParameters(base.rgb_gain, matrix, base.gamma)

    def test_invalid_gamma_rejected(self):
        base = native_fixture()
        for gamma in (base.gamma[:2], (base.gamma[0][:-1],) + base.gamma[1:],
                      ((0, 2048) + base.gamma[0][2:],) + base.gamma[1:],
                      ((1, 0) + base.gamma[0][2:],) + base.gamma[1:]):
            with self.subTest(gamma=gamma), self.assertRaises(ValueError):
                NativeParameters(base.rgb_gain, base.matrix2_words, gamma)

    def test_rgb_adjustment_preserves_other_stages(self):
        baseline = native_fixture()
        value = compose_parameters(baseline, {'rgb_gain': [.5, .75, 1]})
        self.assertEqual(value.rgb_gain, (63, 98, 132))
        self.assertEqual(value.matrix2_words, baseline.matrix2_words)
        self.assertEqual(value.gamma, baseline.gamma)

    def test_matrix_adjustment_preserves_full_offset_words(self):
        baseline = native_fixture()
        value = compose_parameters(baseline, {'saturation': 1.1, 'hue_degrees': 3})
        self.assertNotEqual(value.matrix2_words[:9], baseline.matrix2_words[:9])
        self.assertEqual(value.matrix2_words[9:], baseline.matrix2_words[9:])
        self.assertEqual(value.gamma, baseline.gamma)

    def test_curve_adjustment_is_monotone_and_channel_specific(self):
        base = native_fixture()
        for exponent in (.5, 2):
            for contrast in (-.5, .5):
                with self.subTest(exponent=exponent, contrast=contrast):
                    value = compose_parameters(base, {'gamma_relative': exponent, 'contrast': contrast})
                    self.assertEqual(value.rgb_gain, base.rgb_gain)
                    self.assertEqual(value.matrix2_words, base.matrix2_words)
                    self.assertNotEqual(value.gamma[0], value.gamma[1])
                    for channel in value.gamma:
                        self.assertEqual((channel[0], channel[-1]), (0, 2047))
                        self.assertEqual(tuple(sorted(channel)), channel)

    def test_matrix_overflow_rejected(self):
        base = native_fixture()
        excessive = NativeParameters(base.rgb_gain, (511,) * 9 + base.matrix2_words[9:], base.gamma)
        with self.assertRaisesRegex(ValueError, '10-bit'):
            compose_parameters(excessive, {'saturation': 2.0, 'hue_degrees': 30})


class NativeTransactionTests(unittest.TestCase):
    def test_reapply_is_not_cumulative(self):
        transaction = NativeTransaction(native_fixture())
        first = transaction.apply({'rgb_gain': [.5, .75, 1], 'gamma_relative': 1.4})
        self.assertEqual(transaction.apply({'rgb_gain': [.5, .75, 1], 'gamma_relative': 1.4}), first)
        self.assertEqual(transaction.generation, 2)

    def test_changing_parameters_restarts_from_factory_baseline(self):
        base = native_fixture()
        transaction = NativeTransaction(base)
        transaction.apply({'temperature_mired': 20, 'gamma_relative': 1.5})
        self.assertEqual(transaction.apply({'contrast': .2}), compose_parameters(base, {'contrast': .2}))

    def test_restore_is_whole_snapshot(self):
        transaction = NativeTransaction(native_fixture())
        transaction.apply({'temperature_mired': 30, 'saturation': 1.2, 'hue_degrees': 4, 'gamma_relative': 1.5})
        self.assertEqual(transaction.restore().to_bytes(), native_fixture().to_bytes())

    def test_invalid_apply_leaves_current_and_generation_unchanged(self):
        transaction = NativeTransaction(native_fixture())
        transaction.apply({'rgb_gain': [.7, .8, .9]})
        before, generation = transaction.current, transaction.generation
        for invalid in ({'gamma_relative': float('nan')}, {'unknown': 1}, {'saturation': True}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                transaction.apply(invalid)
            self.assertEqual(transaction.current, before)
            self.assertEqual(transaction.generation, generation)

    def test_native_overflow_is_atomic(self):
        base = native_fixture()
        excessive = NativeParameters(base.rgb_gain, (511,) * 9 + base.matrix2_words[9:], base.gamma)
        transaction = NativeTransaction(excessive)
        with self.assertRaises(ValueError):
            transaction.apply({'saturation': 2.0, 'hue_degrees': 30})
        self.assertEqual(transaction.current, excessive)
        self.assertEqual(transaction.generation, 0)

    def test_new_baseline_requires_explicit_restore(self):
        transaction = NativeTransaction(native_fixture())
        transaction.apply({'contrast': .1})
        with self.assertRaisesRegex(ValueError, 'Restore'):
            transaction.replace_baseline(native_fixture())
        transaction.restore()
        transaction.replace_baseline(native_fixture())
        self.assertEqual(transaction.current, transaction.baseline)


if __name__ == '__main__':
    unittest.main()

"""Round7 (== round5) CP-side math, lookup tables and relative-profile tests on A7CR constants.

Round7 V3 semantics: gain order is (R, G, B); Matrix2 is permanently disabled
(through=1, identity, no FLAG_MAT2); the 16 profiles are the V3 tint-only ladder
(display 0 = stock pass-through, 1..7 green G+6..G+0.5, 8 = firmware default
BOOT_DEFAULT, 9..15 magenta M+0.5..M+6).
"""
from __future__ import annotations

import importlib.util
import struct
import unittest

import _helpers as H
import a7cr_sc_common as sc
import a7cr_live_cp as m


def _rows(preset):
    boot = sc.normalize(dict(preset, in_camera_menu=True))
    _, table = m.encode_lookup_tables(boot)
    return [m.decode_live_cfg(table[d * 28:d * 28 + 28]) for d in range(16)]


class Round7Math(unittest.TestCase):
    def test_round5_config_layer_values(self):
        for name in ('_fit_poly', 'add_contrast', 'change_gamma', 'tone_exponent', 'compose_matrix'):
            self.assertTrue(callable(getattr(sc, name)), name)
        srgb = sc.fit_gamma_poly(2.2 / 2.6)
        self.assertAlmostEqual(sc.tone_exponent(srgb), 0.8476, places=4)
        self.assertEqual(sc.tone_exponent((0, 0, 0)), 1.0)
        base = sc.white_point_gains(3, -2)
        self.assertEqual(tuple(round(v, 5) for v in base), (0.99651, 1.0, 0.93728))
        toned = sc.white_point_gains(3, -2, sc.tone_exponent(srgb))
        self.assertEqual(tuple(round(v, 5) for v in toned), (0.99588, 1.0, 0.92642))

        # round4/round5 verified config: (R,G,B) = (127,128,119), gamma (220,-287,596), flags 0xAD
        n = sc.normalize({'temp_ab': 3, 'tint_gm': -2, 'gamma': 'srgb_22'})
        self.assertEqual(n['rgb_gain_q7'], (127, 128, 119))
        self.assertEqual(n['gamma_poly_q10'], (220, -287, 596))
        self.assertEqual(n['matrix2_q8'], sc.IDENTITY_Q8)
        self.assertFalse(n['mat2_en'])
        self.assertTrue(n['gain_en'] and n['gamma_en'])
        self.assertEqual(sc.encode_config(n).hex(),
                         '7f8077addc00e1fe5402000100000000000000010000000000000001')
        # no-gamma variant: (R,G,B) = (128,128,120), flags 0xA9
        n2 = sc.normalize({'temp_ab': 3, 'tint_gm': -2})
        self.assertEqual(n2['rgb_gain_q7'], (128, 128, 120))
        self.assertEqual(sc.encode_config(n2)[3], 0xA9)
        self.assertEqual(sc.encode_config(n2).hex()[:8], '808078a9')
        # temp_ab=+4 (warm) lowers B, not R
        self.assertEqual(sc.normalize({'temp_ab': 4})['rgb_gain_q7'], (128, 124, 118))

    def test_gain_order_rgb_from_round4_probes(self):
        # round4 fixed-WB probes: cfg0=64 -> R halved; cfg1=64 -> G; cfg2=64 -> B.
        for idx in range(3):
            triple = [128, 128, 128]
            triple[idx] = 64
            n = sc.normalize({'rgb_gain_q7': triple})
            self.assertEqual(n['rgb_gain_q7'], tuple(triple))
            raw = sc.encode_config(n)
            self.assertEqual(raw[idx], 64)
            self.assertEqual(list(raw[:3]), triple)
            self.assertEqual(raw[3], 0xA9)  # magic | gain | through (no FLAG_MAT2)

    def test_matrix2_requests_rejected_explicitly(self):
        for cfg in ({'saturation': 1.0}, {'saturation': -5.0}, {'hue': 1.0}, {'hue': -15.0},
                    {'saturation': 0.5, 'hue': 2.0},
                    {'matrix2_q8': [257, 0, 0, 0, 256, 0, 0, 0, 256]}):
            with self.subTest(cfg=cfg):
                with self.assertRaisesRegex(ValueError, 'Matrix2 unsupported on A7CR'):
                    sc.normalize(cfg)
        # explicit neutral values are accepted no-ops
        n = sc.normalize({'saturation': 0, 'hue': 0, 'matrix2_q8': list(sc.IDENTITY_Q8),
                          'in_camera_menu': True})
        self.assertFalse(n['mat2_en'])
        self.assertEqual(n['saturation'], 0.0)
        self.assertEqual(n['hue'], 0.0)
        self.assertEqual(n['matrix2_q8'], sc.IDENTITY_Q8)
        self.assertIsNone(sc.normalize({'saturation': 0, 'hue': 0}))
        # normalized requests for Matrix2 are rejected as well
        base = {'normalized': True, 'in_camera_menu': True, 'rgb_gain_q7': (128, 128, 128),
                'gamma_poly_q10': (0, 0, 0), 'matrix2_q8': sc.IDENTITY_Q8}
        for patch in ({'saturation': 1.0}, {'hue': -1.0}, {'mat2_en': True},
                      {'matrix2_q8': (257, 0, 0, 0, 256, 0, 0, 0, 256)}):
            bad = dict(base, **patch)
            with self.assertRaisesRegex(ValueError, 'Matrix2 unsupported on A7CR'):
                sc.normalize(bad)

    def test_encode_decode_reject_legacy_matrix_configs(self):
        good = sc.encode_config(sc.normalize({'temp_ab': 3, 'tint_gm': -2, 'gamma': 'srgb_22'}))
        d = sc.decode_config(good)
        self.assertEqual(d['gain_rgb_q7'], (127, 128, 119))
        self.assertFalse(d['mat2_en'])
        self.assertEqual(d['matrix2_q8'], sc.IDENTITY_Q8)
        self.assertEqual(d['flags'], 0xAD)
        # old round4 matrix candidate flags (0xAE = FLAG_MAT2) are rejected
        legacy = bytearray(good)
        legacy[3] = 0xAE
        with self.assertRaisesRegex(ValueError, 'Matrix2 unsupported on A7CR'):
            sc.decode_config(bytes(legacy))
        # through=0 is rejected (round4: through=0 -> magenta)
        no_through = bytearray(good)
        no_through[3] = 0xAC
        with self.assertRaises(ValueError):
            sc.decode_config(bytes(no_through))
        # non-identity matrix with through=1 is rejected
        bad_matrix = bytearray(good)
        bad_matrix[10:12] = struct.pack('<H', 257)
        with self.assertRaisesRegex(ValueError, 'Matrix2 unsupported on A7CR'):
            sc.decode_config(bytes(bad_matrix))
        # encode refuses an explicitly enabled / non-identity matrix too
        n = sc.normalize({'temp_ab': 3, 'tint_gm': -2, 'gamma': 'srgb_22'})
        for patch in ({'mat2_en': True}, {'matrix2_q8': (257, 0, 0, 0, 256, 0, 0, 0, 256)}):
            with self.assertRaisesRegex(ValueError, 'Matrix2 unsupported on A7CR'):
                sc.encode_config(dict(n, **patch))

    def test_white_point_gain_allows_for_the_tone_curve(self):
        plain = sc.normalize({'temp_ab': 4})['rgb_gain_q7']
        soft = sc.normalize({'temp_ab': 4, 'gamma': 'soft_20'})['rgb_gain_q7']
        self.assertEqual(plain, (128, 124, 118))
        self.assertEqual(soft, (128, 123, 115))
        # the same linear white ratio behind either curve; warm lowers B
        self.assertLess(soft[2], plain[2])
        self.assertEqual(soft[0], 128)
        self.assertEqual(plain[0], 128)
        rhs = (plain[2] / 128) ** 2.6
        lhs = (soft[2] / 128) ** (2.6 * sc.GAMMA_PRESETS['soft_20'])
        self.assertAlmostEqual(lhs, rhs, delta=0.02)

    def test_add_contrast_and_change_gamma_keep_curve_valid(self):
        srgb = sc.fit_gamma_poly(2.2 / 2.6)
        plus = sc.add_contrast(srgb, 5.0)
        minus = sc.add_contrast(srgb, -5.0)
        self.assertNotEqual(plus, srgb)
        self.assertNotEqual(minus, srgb)
        for poly in (plus, minus):
            dense = [sc._eval_tone(poly, v) for v in range(1024)]
            self.assertEqual(dense[0] >= 0 and dense[-1] <= 1023 and all(b >= a for a, b in zip(dense, dense[1:])), True)
        brighter = sc.change_gamma(srgb, 2.2 / 2.6)
        tone0 = sc.tone_exponent(srgb)
        self.assertAlmostEqual(sc.tone_exponent(brighter), tone0 * 2.2 / 2.6, delta=tone0 * 2.2 / 2.6 * 0.03)
        self.assertIsInstance(sc.add_contrast(sc.fit_gamma_poly(1.4), 5.0), tuple)
        self.assertIsInstance(sc.change_gamma(sc.fit_gamma_poly(1.4), 1.6), tuple)

    def test_compose_matrix_row_sums_and_range(self):
        # Matrix2 math helpers stay for identity validation / tests only (unreachable from configs).
        a = sc.color_matrix(3.0, -5.0)
        b = sc.color_matrix(-2.0, 2.0)
        prod = sc.compose_matrix(a, b)
        self.assertEqual(len(prod), 9)
        self.assertEqual([sum(prod[r:r + 3]) for r in (0, 3, 6)], [256, 256, 256])
        ident = sc.IDENTITY_Q8
        self.assertEqual(sc.compose_matrix(ident, a), a)
        self.assertEqual(sc.compose_matrix(a, ident), a)
        for v in prod:
            self.assertTrue(-512 <= v <= 511)
        sat_hue = sc.compose_matrix(sc.color_matrix(0.0, 3.0), sc.color_matrix(1.5, 0.0))
        direct = sc.color_matrix(1.5, 3.0)
        self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(sat_hue, direct)), (sat_hue, direct))
        self.assertEqual([sum(sat_hue[r:r + 3]) for r in (0, 3, 6)], [256, 256, 256])

    def test_parse_gamma_and_renormalize_round7_semantics(self):
        self.assertEqual(sc._parse_gamma(None), ('stock', 1.0))
        self.assertEqual(sc._parse_gamma(''), ('stock', 1.0))
        self.assertEqual(sc._parse_gamma('   '), ('stock', 1.0))
        self.assertEqual(sc._parse_gamma('srgb_22'), ('srgb_22', sc.GAMMA_PRESETS['srgb_22']))
        with self.assertRaisesRegex(ValueError, 'Unsupported gamma setting'):
            sc._parse_gamma('bogus')
        self.assertEqual(sc._parse_gamma(1.0), ('stock', 1.0))
        for missing in ('rgb_gain_q7', 'gamma_poly_q10', 'matrix2_q8'):
            norm = {'normalized': True, 'in_camera_menu': True, 'rgb_gain_q7': (128, 128, 128),
                    'gamma_poly_q10': (0, 0, 0), 'matrix2_q8': sc.IDENTITY_Q8}
            del norm[missing]
            with self.assertRaisesRegex(ValueError, 'missing required field'):
                sc.normalize(norm)
        self.assertIsNone(sc.normalize(None))
        self.assertIsNone(sc.normalize({'enabled': False, 'in_camera_menu': False}))
        with self.assertRaisesRegex(ValueError, 'replaces gamma and contrast'):
            sc.normalize({'gamma_poly_q10': (1, 2, 3), 'contrast': 1.0})
        # normalized neutral without menu -> None; normalized with menu stays
        neutral = {'normalized': True, 'in_camera_menu': False, 'rgb_gain_q7': (128, 128, 128),
                   'gamma_poly_q10': (0, 0, 0), 'matrix2_q8': sc.IDENTITY_Q8}
        self.assertIsNone(sc.normalize(neutral))
        self.assertIsNotNone(sc.normalize(dict(neutral, in_camera_menu=True)))

    def test_v3_tint_ladder_profile_table(self):
        # V3 (owner mapping 2026-12-24): tint-only G-M ladder.
        # 0 = absolute {} stock pass-through, 1..7 = green G+6..G+0.5,
        # 8 = BOOT_DEFAULT firmware default, 9..15 = magenta M+0.5..M+6.
        green_tint = (-6.0, -5.0, -4.0, -3.0, -2.0, -1.0, -0.5)
        magenta_tint = (0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
        green_names = ('G+6', 'G+5', 'G+4', 'G+3', 'G+2', 'G+1', 'G+0.5')
        magenta_names = ('M+0.5', 'M+1', 'M+2', 'M+3', 'M+4', 'M+5', 'M+6')
        self.assertAlmostEqual(m.GAMMA_STEP, 2.2 / 2.6, places=15)
        self.assertEqual(m.BOOT_PROFILE_RAW, 7)
        self.assertEqual(m.BOOT_TEMP_RAW, 4)
        self.assertEqual(m.COLOR_PROFILES[0]['cfg'], {})
        self.assertTrue(m.COLOR_PROFILES[0].get('absolute'))
        for i, d in enumerate(range(1, 8)):
            self.assertEqual(m.COLOR_PROFILES[d]['cfg'], {'tint_gm': green_tint[i]}, d)
            self.assertNotIn('absolute', m.COLOR_PROFILES[d], d)
        for i, d in enumerate(range(9, 16)):
            self.assertEqual(m.COLOR_PROFILES[d]['cfg'], {'tint_gm': magenta_tint[i]}, d)
            self.assertNotIn('absolute', m.COLOR_PROFILES[d], d)
        self.assertEqual(m.COLOR_PROFILES[8]['cfg'], 'BOOT_DEFAULT')
        self.assertFalse(m.COLOR_PROFILES[8].get('absolute'))
        self.assertEqual([r['display'] for r in m.COLOR_PROFILES], list(range(16)))
        # only tint_gm rows remain: no gamma / contrast / saturation / hue / gain rows
        for row in m.COLOR_PROFILES:
            cfg = row['cfg']
            if isinstance(cfg, dict):
                self.assertEqual(set(cfg), {'tint_gm'} if cfg else set(), row['display'])
                for word in ('saturation', 'hue', 'gamma', 'gamma_ratio', 'contrast', 'rgb_gain_q7'):
                    self.assertNotIn(word, cfg, row['display'])
        for row in m.COLOR_PROFILES:
            for word in ('饱和度', 'Saturation', 'Hue', '肤色', 'Gamma', '伽马', '对比度', 'Contrast'):
                self.assertNotIn(word, row['name_zh'] + ' ' + row['name_en'], row['display'])
        for i, d in enumerate(range(1, 8)):
            self.assertIn('偏绿', m.COLOR_PROFILES[d]['name_zh'])
            self.assertIn(green_names[i], m.COLOR_PROFILES[d]['name_zh'])
            self.assertIn(green_names[i], m.COLOR_PROFILES[d]['name_en'])
        for i, d in enumerate(range(9, 16)):
            self.assertIn('偏品', m.COLOR_PROFILES[d]['name_zh'])
            self.assertIn(magenta_names[i], m.COLOR_PROFILES[d]['name_zh'])
            self.assertIn(magenta_names[i], m.COLOR_PROFILES[d]['name_en'])
        self.assertIn('原厂直通', m.COLOR_PROFILES[0]['name_zh'])
        self.assertEqual(m.COLOR_PROFILES[0]['name_en'], 'Stock Neutral')
        self.assertIn('固件默认', m.COLOR_PROFILES[8]['name_zh'])
        self.assertEqual(m.COLOR_PROFILES[8]['name_en'], 'Firmware Default')
        self.assertEqual([r['raw'] for r in m.TEMP_STEPS], list(range(7)))

    def test_clamp_gain(self):
        self.assertEqual(m._clamp_gain(31.4), 32)
        self.assertEqual(m._clamp_gain(10), 32)
        self.assertEqual(m._clamp_gain(255), 240)
        self.assertEqual(m._clamp_gain(127.6), 128)
        self.assertEqual(m._clamp_gain(240.4), 240)

    def test_normalize_never_emits_saturation_hue_or_matrix(self):
        for cfg in ({'temp_ab': 3, 'tint_gm': -2, 'gamma': 'srgb_22'},
                    {'temp_ab': 4, 'tint_gm': -0.5, 'contrast': 2.0, 'gamma': 'soft_20'},
                    {'in_camera_menu': True}):
            n = sc.normalize(cfg)
            self.assertEqual(n['saturation'], 0.0)
            self.assertEqual(n['hue'], 0.0)
            self.assertFalse(n['mat2_en'])
            self.assertEqual(n['matrix2_q8'], sc.IDENTITY_Q8)
            flags = sc.encode_config(n)[3]
            self.assertEqual(flags & sc.FLAG_MAT2, 0)
            self.assertEqual(flags & sc.FLAG_MAT2_THROUGH, sc.FLAG_MAT2_THROUGH)


class LookupTables(unittest.TestCase):
    def test_lookup_tables_combine_temp_and_color_profile(self):
        boot_norm = sc.normalize({'gamma': 'srgb_22', 'tint_gm': -1.5, 'in_camera_menu': True})
        # V3: display 8 = BOOT_DEFAULT (color_idx 7); display 0 = absolute neutral (color_idx 15)
        raw_boot = m.compute_active_config(boot_norm, 4, 7)
        boot_active = m.decode_live_cfg(raw_boot)
        self.assertEqual(boot_active['gain_rgb_q7'], boot_norm['rgb_gain_q7'])
        self.assertEqual(boot_active['gamma_poly_q10'], boot_norm['gamma_poly_q10'])
        # exactly the cave boot cfg with the live magic nibble
        self.assertEqual(raw_boot, m.encode_boot_config(boot_norm))
        # color_idx 15 -> display 0 = stock pass-through, independent of the boot preset
        self.assertEqual(m.compute_active_config(boot_norm, 4, 15), m.encode_boot_config(None))
        # Switching temp_idx=1 (A3 warm) on top of display 15 (M+6 -> raw color_idx=0)
        warm_magenta = m.compute_active_config(boot_norm, 1, 0)
        warm_neutral = m.compute_active_config(boot_norm, 1, 15)  # same temp, display 0 stock row
        cfg = m.decode_live_cfg(warm_magenta)
        cfg_neutral = m.decode_live_cfg(warm_neutral)
        self.assertTrue(cfg['gain_rgb_q7'][0] > cfg['gain_rgb_q7'][2])  # warm: R > B
        # magenta M+6 pulls G down relative to the same-temperature stock row
        self.assertLess(cfg['gain_rgb_q7'][1] / sum(cfg['gain_rgb_q7']),
                        cfg_neutral['gain_rgb_q7'][1] / sum(cfg_neutral['gain_rgb_q7']))
        self.assertTrue(cfg['gamma_en'])
        self.assertFalse(cfg['mat2_en'])
        self.assertTrue(cfg['flags'] & sc.FLAG_MAT2_THROUGH)
        self.assertFalse(cfg['flags'] & sc.FLAG_MAT2)
        self.assertEqual(warm_magenta[3] & 0xF0, m.FLAG_LIVE_MAGIC)

    def test_tables_shape_flags_and_absolute_rows(self):
        temp_tbl, prof_tbl = m.encode_lookup_tables(None)
        self.assertEqual(len(temp_tbl), 28)
        self.assertEqual(len(prof_tbl), 16 * 28)
        # neutral boot: Standard row is unity (128,128,128,0)
        self.assertEqual(temp_tbl[4 * 4:4 * 4 + 4], bytes((128, 128, 128, 0)))
        for i in range(7):
            self.assertEqual(temp_tbl[i * 4 + 3], 0)
        for c in range(16):
            self.assertEqual(prof_tbl[c * 28 + 3] & 0xF0, m.FLAG_LIVE_MAGIC)
        rows = _rows({})
        # V3: display 0 = absolute stock pass-through and display 8 = BOOT_DEFAULT (neutral boot here)
        self.assertFalse(rows[0]['gain_en'] or rows[0]['gamma_en'] or rows[0]['mat2_en'])
        self.assertEqual(rows[0]['gain_rgb_q7'], (128, 128, 128))
        self.assertEqual(rows[8]['gain_rgb_q7'], (128, 128, 128))
        self.assertFalse(rows[8]['gain_en'] or rows[8]['gamma_en'] or rows[8]['mat2_en'])
        self.assertEqual(rows[8]['matrix2_q8'], sc.IDENTITY_Q8)
        # tint-only ladder: 1..7 green (G level kept), 9..15 magenta (G falls)
        self.assertEqual(rows[1]['gain_rgb_q7'], (117, 128, 119))
        self.assertEqual(rows[4]['gain_rgb_q7'], (123, 128, 123))
        self.assertEqual(rows[7]['gain_rgb_q7'], (127, 128, 127))
        self.assertEqual(rows[9]['gain_rgb_q7'], (128, 127, 128))
        self.assertEqual(rows[12]['gain_rgb_q7'], (128, 123, 127))
        self.assertEqual(rows[15]['gain_rgb_q7'], (128, 118, 127))
        self.assertNotEqual(rows[15]['gain_rgb_q7'], rows[8]['gain_rgb_q7'])
        # each row numbered display d sits at table index d and decodes to display mapping 15 - color_idx
        self.assertEqual(m.decode_live_state(m.encode_live_state(4, 7, 0))['display'], 8)
        self.assertEqual(m.decode_live_state(bytes(m.LIVE_STATE_BYTES))['display'], 8)
        # every decoded row: through=1, no MAT2, identity matrix, gamma 0 (V3 is tint-only)
        for d in range(16):
            self.assertTrue(rows[d]['flags'] & sc.FLAG_MAT2_THROUGH, d)
            self.assertEqual(rows[d]['flags'] & sc.FLAG_MAT2, 0, d)
            self.assertEqual(rows[d]['matrix2_q8'], sc.IDENTITY_Q8, d)
            self.assertFalse(rows[d]['mat2_en'], d)
            self.assertEqual(rows[d]['gamma_poly_q10'], (0, 0, 0), d)
            self.assertFalse(rows[d]['gamma_en'], d)

    def test_tint_ladder_monotonic_and_relative_on_boot(self):
        presets = [
            {}, {'gamma': 'srgb_22', 'tint_gm': -1.5},
            {'temp_ab': 4.0, 'tint_gm': -0.5, 'gamma': 'soft_20'},
            {'tint_gm': -1.0, 'contrast': 2.0, 'gamma': 'srgb_22'},
        ]
        neutral_green = [(117, 128, 119), (119, 128, 120), (121, 128, 122), (123, 128, 123),
                         (124, 128, 125), (126, 128, 126), (127, 128, 127)]
        neutral_magenta = [(128, 127, 128), (128, 126, 128), (128, 124, 128), (128, 123, 127),
                           (128, 121, 127), (128, 119, 127), (128, 118, 127)]
        for preset in presets:
            with self.subTest(preset=preset):
                boot = sc.normalize(dict(preset, in_camera_menu=True))
                rows = _rows(preset)
                # display 0 == absolute stock pass-through, independent of the boot preset
                self.assertEqual(rows[0]['gain_rgb_q7'], (128, 128, 128))
                self.assertEqual(rows[0]['gamma_poly_q10'], (0, 0, 0))
                self.assertFalse(rows[0]['gain_en'] or rows[0]['gamma_en'] or rows[0]['mat2_en'])
                # display 8 == BOOT_DEFAULT == the boot preset
                self.assertEqual(rows[8]['gain_rgb_q7'], boot['rgb_gain_q7'])
                self.assertEqual(rows[8]['gamma_poly_q10'], boot['gamma_poly_q10'])
                # tint rows are relative: gamma unchanged; only gains move; strongest channel keeps level
                tint_rows = list(range(1, 8)) + list(range(9, 16))
                for i in tint_rows:
                    self.assertEqual(rows[i]['gamma_poly_q10'], boot['gamma_poly_q10'], i)
                    self.assertEqual(rows[i]['matrix2_q8'], sc.IDENTITY_Q8, i)
                    self.assertEqual(rows[i]['gain_en'], rows[i]['gain_rgb_q7'] != (128, 128, 128), i)
                    self.assertEqual(rows[i]['gamma_en'], boot['gamma_en'], i)
                    self.assertEqual(max(rows[i]['gain_rgb_q7']), max(boot['rgb_gain_q7']), i)
                green = lambda row: row['gain_rgb_q7'][1] / sum(row['gain_rgb_q7'])
                # relative to display 8 (boot), every green row raises the G share and
                # every magenta row lowers it (at temp 4; exact gain steps are quantised)
                for d in range(1, 8):
                    self.assertGreater(green(rows[d]), green(rows[8]), d)
                for d in range(9, 16):
                    self.assertLess(green(rows[d]), green(rows[8]), d)
                # no matrix values anywhere
                for row in rows:
                    self.assertEqual(row['matrix2_q8'], sc.IDENTITY_Q8)
        # neutral boot exact ladder (0 stock / 1..7 green / 8 firmware default / 9..15 magenta)
        rows = _rows({})
        self.assertEqual([rows[d]['gain_rgb_q7'] for d in range(1, 8)], neutral_green)
        self.assertEqual([rows[d]['gain_rgb_q7'] for d in range(9, 16)], neutral_magenta)
        self.assertEqual(rows[0]['gain_rgb_q7'], (128, 128, 128))
        self.assertEqual(rows[8]['gain_rgb_q7'], (128, 128, 128))
        # channel shape: green rows keep G=128 and only pull R/B down; magenta rows keep
        # R=128 and pull G down (B only drops on the last magenta steps)
        for d in range(1, 8):
            r, g, b = rows[d]['gain_rgb_q7']
            self.assertEqual(g, 128, d)
            self.assertLess(r, 128, d)
            self.assertLess(b, 128, d)
        for d in range(9, 16):
            r, g, b = rows[d]['gain_rgb_q7']
            self.assertEqual(r, 128, d)
            self.assertLess(g, 128, d)
        # each row numbered display d sits at table index d and decodes to display mapping 15 - color_idx
        self.assertEqual(m.decode_live_state(m.encode_live_state(4, 7, 0))['display'], 8)
        self.assertEqual(m.decode_live_state(bytes(m.LIVE_STATE_BYTES))['display'], 8)
        # every decoded row: through=1, no MAT2, identity matrix, gamma 0 (neutral boot)
        for d in range(16):
            self.assertTrue(rows[d]['flags'] & sc.FLAG_MAT2_THROUGH, d)
            self.assertEqual(rows[d]['flags'] & sc.FLAG_MAT2, 0, d)
            self.assertEqual(rows[d]['matrix2_q8'], sc.IDENTITY_Q8, d)
            self.assertFalse(rows[d]['mat2_en'], d)
            self.assertEqual(rows[d]['gamma_poly_q10'], (0, 0, 0), d)

    def test_temperature_steps_are_even(self):
        steps = [row['temp_ab'] for row in m.TEMP_STEPS]
        self.assertEqual([row['raw'] for row in m.TEMP_STEPS], list(range(7)))
        self.assertEqual({a - b for a, b in zip(steps, steps[1:])}, {2.5})
        self.assertEqual(steps[m.BOOT_TEMP_RAW], 0.0)
        # labels follow the AP option record ids (0x2008785..0x2008788)
        self.assertEqual([m.UXC_LABELS_EN[r['id_suffix']] for r in m.TEMP_STEPS], [r['label_en'] for r in m.TEMP_STEPS])
        self.assertEqual([m.UXC_LABELS_ZH[r['id_suffix']] for r in m.TEMP_STEPS], [r['label_zh'] for r in m.TEMP_STEPS])

    def test_compute_active_clamps_and_display_mapping(self):
        boot = sc.normalize(dict(H.DEMO))
        # temp_idx clamps to 0..6; color_idx masked to 4 bits, display = 15 - idx
        self.assertEqual(m.compute_active_config(boot, 7, 7), m.compute_active_config(boot, 6, 7))
        self.assertEqual(m.compute_active_config(boot, -3, 7), m.compute_active_config(boot, 0, 7))
        self.assertEqual(m.compute_active_config(boot, 4, 7 | 0x10), m.compute_active_config(boot, 4, 7))
        # colors 0..15 map to the 16 distinct profile rows (non-neutral boot)
        rows = {m.compute_active_config(boot, 4, c) for c in range(16)}
        self.assertEqual(len(rows), 16)
        # V3: color_idx 15 -> display 0 = absolute neutral stock pass-through
        self.assertEqual(m.compute_active_config(boot, 4, 15), m.encode_boot_config(None))
        # color_idx 7 -> display 8 = BOOT_DEFAULT (the boot preset itself)
        self.assertEqual(m.compute_active_config(boot, 4, 7), m.encode_boot_config(boot))
        # color_idx 0 -> display 15 = magenta M+6: R=128, G=118, B=127 at a neutral boot
        neutral = sc.normalize(dict(H.NEUTRAL))
        self.assertEqual(m.compute_active_config(neutral, 4, 0)[:3], bytes((128, 118, 127)))
        self.assertEqual(m.compute_active_config(neutral, 4, 0)[3], 0xB9)  # live magic | gain | through


class CrossCheckStaticPort(unittest.TestCase):
    """Round7 live math/config layer must agree with the round5 static engine (same round5 semantics)."""

    def _load_static(self):
        path = H.ROOT / 'work/screencolor-port/round5/engine/a7cr_screencolor.py'
        if not path.is_file():
            self.skipTest('round5/engine/a7cr_screencolor.py not present')
        spec = importlib.util.spec_from_file_location('a7cr_static_crosscheck', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_same_round5_config_layer_as_static_engine(self):
        mod = self._load_static()
        for cfg in ({}, {'temp_ab': 3, 'tint_gm': -2, 'gamma': 'srgb_22'}, dict(H.DEMO),
                    {'contrast': 2.0, 'gamma': 'soft_20'},
                    {'temp_ab': -4.0, 'tint_gm': 1.5, 'gamma': 'vivid_24'}):
            self.assertEqual(sc.normalize(cfg), mod.normalize(cfg), cfg)
        for bad in ({'saturation': 1.0}, {'hue': -5.0},
                    {'matrix2_q8': [257, 0, 0, 0, 256, 0, 0, 0, 256]}):
            with self.assertRaises(ValueError):
                sc.normalize(bad)
            with self.assertRaises(ValueError):
                mod.normalize(bad)
        self.assertEqual(sc.fit_tone_poly(2.2 / 2.6, 1.0), mod.fit_tone_poly(2.2 / 2.6, 1.0))
        self.assertEqual(sc.white_point_gains(2.5, -1.5, 0.85), mod.white_point_gains(2.5, -1.5, 0.85))
        self.assertEqual(sc.tone_exponent(sc.fit_tone_poly(0.8, 1.0)), mod.tone_exponent(mod.fit_tone_poly(0.8, 1.0)))
        nl = sc.normalize(dict(H.DEMO))
        self.assertEqual(sc.encode_config(nl), mod.encode_config(mod.normalize(dict(H.DEMO))))
        self.assertEqual(sc.assemble_cave(sc.encode_config(nl))[0],
                         mod.assemble_cave(mod.encode_config(mod.normalize(dict(H.DEMO))))[0])
        self.assertEqual(sc.assemble_cave(sc.encode_config(sc.normalize({'in_camera_menu': True})))[0],
                         mod.assemble_cave(mod.encode_config(mod.normalize({'in_camera_menu': True})))[0])


if __name__ == '__main__':
    unittest.main()

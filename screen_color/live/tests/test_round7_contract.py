"""Round7 V3 acceptance contract: 7x16 full table, 16-step tint ladder, UXC and artifacts.

Every assertion here maps to task-87 / R7-V3A (round7 V3 owner mapping, 2026-12-24):
  * all 112 (temp x profile) configs: Matrix2 off (no FLAG_MAT2, through=1,
    identity matrix), saturation/hue absent;
  * display 0 = absolute stock pass-through ({}), so compute_active_config(boot,
    4, 15) == encode_boot_config(None); compute_active_config(boot, 4, 7) ==
    boot (display 8 = BOOT_DEFAULT firmware default);
  * decode_live_state(zero) -> temp 4 / color_idx 7 / display 8 / dirty 0
    (BOOT_PROFILE_RAW = 7);
  * display 1..7 = green G+6..G+0.5 (tint_gm -6..-0.5); display 9..15 =
    magenta M+0.5..M+6 (tint_gm +0.5..+6);
  * UXC labels describe the V3 tint ladder, point "stock" at mode 0 and
    "firmware default" at mode 8, and never mention saturation / hue / gamma;
  * artifact shas: new cpapp/UXC sha, V2-B + V2-A + older shas marked superseded;
  * no legacy gain-order identifiers/snippets remain in code or manifests.
"""
from __future__ import annotations

import json
import unittest

import _helpers as H
import a7cr_sc_common as sc
import a7cr_live_cp as m

PKG = H.PKG
BOOTS = {
    'neutral': sc.normalize(dict(H.NEUTRAL)),
    'demo': sc.normalize(dict(H.DEMO)),
    'verified': sc.normalize({'temp_ab': 3, 'tint_gm': -2, 'gamma': 'srgb_22'}),
}
GREEN_TINT = (-6.0, -5.0, -4.0, -3.0, -2.0, -1.0, -0.5)
MAGENTA_TINT = (0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)
GREEN_NAMES = ('G+6', 'G+5', 'G+4', 'G+3', 'G+2', 'G+1', 'G+0.5')
MAGENTA_NAMES = ('M+0.5', 'M+1', 'M+2', 'M+3', 'M+4', 'M+5', 'M+6')
NEUTRAL_GREEN = [(117, 128, 119), (119, 128, 120), (121, 128, 122), (123, 128, 123),
                 (124, 128, 125), (126, 128, 126), (127, 128, 127)]
NEUTRAL_MAGENTA = [(128, 127, 128), (128, 126, 128), (128, 124, 128), (128, 123, 127),
                   (128, 121, 127), (128, 119, 127), (128, 118, 127)]


def _cfg(boot, t, c):
    return m.decode_live_cfg(m.compute_active_config(boot, t, c))


def _green_share(cfg):
    g = cfg['gain_rgb_q7']
    return g[1] / sum(g)


class TintLadderTable(unittest.TestCase):
    def test_profile_table_is_the_v3_tint_ladder(self):
        self.assertEqual(m.BOOT_PROFILE_RAW, 7)
        self.assertEqual(m.BOOT_TEMP_RAW, 4)
        self.assertEqual(len(m.COLOR_PROFILES), 16)
        self.assertEqual([r['display'] for r in m.COLOR_PROFILES], list(range(16)))
        # V3: display 0 = absolute stock pass-through, display 8 = BOOT_DEFAULT
        self.assertEqual(m.COLOR_PROFILES[0]['cfg'], {})
        self.assertTrue(m.COLOR_PROFILES[0].get('absolute'))
        self.assertEqual(m.COLOR_PROFILES[8]['cfg'], 'BOOT_DEFAULT')
        self.assertFalse(m.COLOR_PROFILES[8].get('absolute'))
        for i, d in enumerate(range(1, 8)):
            self.assertEqual(m.COLOR_PROFILES[d]['cfg'], {'tint_gm': GREEN_TINT[i]}, d)
            self.assertIn('偏绿', m.COLOR_PROFILES[d]['name_zh'])
            self.assertIn(GREEN_NAMES[i], m.COLOR_PROFILES[d]['name_zh'])
            self.assertIn(GREEN_NAMES[i], m.COLOR_PROFILES[d]['name_en'])
        for i, d in enumerate(range(9, 16)):
            self.assertEqual(m.COLOR_PROFILES[d]['cfg'], {'tint_gm': MAGENTA_TINT[i]}, d)
            self.assertIn('偏品', m.COLOR_PROFILES[d]['name_zh'])
            self.assertIn(MAGENTA_NAMES[i], m.COLOR_PROFILES[d]['name_zh'])
            self.assertIn(MAGENTA_NAMES[i], m.COLOR_PROFILES[d]['name_en'])
        self.assertIn('原厂直通', m.COLOR_PROFILES[0]['name_zh'])
        self.assertEqual(m.COLOR_PROFILES[0]['name_en'], 'Stock Neutral')
        self.assertIn('固件默认', m.COLOR_PROFILES[8]['name_zh'])
        self.assertEqual(m.COLOR_PROFILES[8]['name_en'], 'Firmware Default')
        # no saturation/hue/gamma/contrast rows remain (D1=A; V3 is tint-only)
        for row in m.COLOR_PROFILES:
            if isinstance(row['cfg'], dict):
                for key in ('saturation', 'hue', 'gamma', 'gamma_ratio', 'contrast', 'rgb_gain_q7'):
                    self.assertNotIn(key, row['cfg'], row['display'])
        for row in m.COLOR_PROFILES:
            for word in ('饱和度', 'Saturation', 'Hue', '肤色', 'Gamma', '伽马', '对比度', 'Contrast'):
                self.assertNotIn(word, row['name_zh'] + ' ' + row['name_en'], row['display'])


class FullTable7x16(unittest.TestCase):
    def test_all_112_per_boot_have_no_matrix_and_through1(self):
        seen = set()
        for boot_name, boot in BOOTS.items():
            for t in range(7):
                for c in range(16):
                    with self.subTest(boot=boot_name, temp=t, color=c):
                        raw = m.compute_active_config(boot, t, c)
                        cfg = m.decode_live_cfg(raw)
                        self.assertEqual(raw[3] & 0xF0, m.FLAG_LIVE_MAGIC)
                        self.assertTrue(cfg['flags'] & sc.FLAG_MAT2_THROUGH)
                        self.assertEqual(cfg['flags'] & sc.FLAG_MAT2, 0)
                        self.assertFalse(cfg['mat2_en'])
                        self.assertEqual(tuple(cfg['matrix2_q8']), sc.IDENTITY_Q8)
                        self.assertTrue(all(32 <= v <= 240 for v in cfg['gain_rgb_q7']))
                        # the *profile* flag bits must match its own values at temp 4 (unity);
                        # after a non-unity temperature row the byte gains change but the
                        # profile's informational flag bits are kept (the engine multiplies
                        # by cfg[0..2] regardless of FLAG_GAIN, see the gain handler).
                        if t == 4:
                            self.assertEqual(cfg['gain_en'], cfg['gain_rgb_q7'] != (128, 128, 128))
                            self.assertEqual(cfg['gamma_en'], cfg['gamma_poly_q10'] != (0, 0, 0))
                        seen.add((t, c))
        self.assertEqual(seen, {(t, c) for t in range(7) for c in range(16)})

    def test_stock_pass_through_is_display_0(self):
        # V3: display 0 = absolute {} -> color_idx 15 (15 - 15 = 0), independent of boot
        for boot_name, boot in BOOTS.items():
            with self.subTest(boot=boot_name):
                self.assertEqual(m.compute_active_config(boot, 4, 15), m.encode_boot_config(None))
                cfg = _cfg(boot, 4, 15)
                self.assertEqual(cfg['gain_rgb_q7'], (128, 128, 128))
                self.assertEqual(cfg['gamma_poly_q10'], (0, 0, 0))
                self.assertFalse(cfg['gain_en'] or cfg['gamma_en'] or cfg['mat2_en'])
                self.assertTrue(cfg['flags'] & sc.FLAG_MAT2_THROUGH)

    def test_boot_default_equals_boot(self):
        # V3: display 8 = BOOT_DEFAULT -> color_idx 7 (15 - 7 = 8)
        for boot_name, boot in BOOTS.items():
            with self.subTest(boot=boot_name):
                self.assertEqual(m.compute_active_config(boot, 4, 7), m.encode_boot_config(boot))
                cfg = _cfg(boot, 4, 7)
                self.assertEqual(cfg['gain_rgb_q7'], boot['rgb_gain_q7'])
                self.assertEqual(cfg['gamma_poly_q10'], boot['gamma_poly_q10'])
                self.assertFalse(cfg['mat2_en'])
                self.assertTrue(cfg['flags'] & sc.FLAG_MAT2_THROUGH)

    def test_default_zero_state_is_display_8_firmware_default(self):
        d = m.decode_live_state(bytes(m.LIVE_STATE_BYTES))
        self.assertEqual((d['temp_idx'], d['color_idx'], d['display'], d['dirty']), (4, 7, 8, 0))
        self.assertEqual(d['profile_label_en'], 'Firmware Default')
        self.assertEqual(d['profile_label_zh'], '固件默认')
        for boot_name, boot in BOOTS.items():
            with self.subTest(boot=boot_name):
                # zero live state -> temp_idx 4, color_idx 7 -> display 8 = BOOT_DEFAULT
                self.assertEqual(m.compute_active_config(boot, 4, 7), m.encode_boot_config(boot))
                cfg = _cfg(boot, 4, 7)
                self.assertEqual(cfg['gain_rgb_q7'], boot['rgb_gain_q7'])
                self.assertEqual(cfg['gamma_poly_q10'], boot['gamma_poly_q10'])
                self.assertEqual(cfg['gain_en'], boot['gain_en'])
                self.assertEqual(cfg['gamma_en'], boot['gamma_en'])

    def test_temp0_is_warm_and_temp6_is_cool_on_display_0_stock(self):
        # V3: the stock pass-through is color_idx 15; temperature still applies on top of it
        for boot_name, boot in BOOTS.items():
            with self.subTest(boot=boot_name):
                g0 = _cfg(boot, 0, 15)['gain_rgb_q7']
                g4 = _cfg(boot, 4, 15)['gain_rgb_q7']
                g6 = _cfg(boot, 6, 15)['gain_rgb_q7']
                self.assertEqual(g4, (128, 128, 128))
                self.assertLess(g0[2], g4[2], 'temp 0 warm: B must drop')
                self.assertLessEqual(g0[0], g4[0])
                self.assertGreaterEqual(g0[0], g0[1])
                self.assertGreaterEqual(g0[1], g0[2])
                self.assertLess(g6[0], g4[0], 'temp 6 cool: R must drop')
                self.assertGreaterEqual(g6[2], g6[1])
                self.assertGreaterEqual(g6[1], g6[0])
                self.assertLess(g0[2] / max(g0), g4[2] / max(g4))
                self.assertLess(g6[0] / max(g6), g4[0] / max(g4))
        # neutral boot exact rows: temp 0 (128,118,104), temp 6 (116,121,128)
        self.assertEqual(_cfg(BOOTS['neutral'], 0, 15)['gain_rgb_q7'], (128, 118, 104))
        self.assertEqual(_cfg(BOOTS['neutral'], 6, 15)['gain_rgb_q7'], (116, 121, 128))

    def test_neutral_boot_exact_tint_ladder(self):
        boot = BOOTS['neutral']
        rows = {d: _cfg(boot, 4, 15 - d) for d in range(16)}
        # at the neutral boot both absolute stock (display 0) and BOOT_DEFAULT (display 8) are 128/128/128
        self.assertEqual(rows[0]['gain_rgb_q7'], (128, 128, 128))
        self.assertEqual(rows[8]['gain_rgb_q7'], (128, 128, 128))
        self.assertFalse(rows[0]['gain_en'] or rows[0]['gamma_en'])
        self.assertFalse(rows[8]['gain_en'] or rows[8]['gamma_en'])
        self.assertEqual([rows[d]['gain_rgb_q7'] for d in range(1, 8)], NEUTRAL_GREEN)
        self.assertEqual([rows[d]['gain_rgb_q7'] for d in range(9, 16)], NEUTRAL_MAGENTA)
        # every row: no Matrix2 + gamma 0 at the neutral boot (tint-only ladder)
        for d in range(16):
            self.assertFalse(rows[d]['mat2_en'], d)
            self.assertEqual(rows[d]['matrix2_q8'], sc.IDENTITY_Q8, d)
            self.assertEqual(rows[d]['gamma_poly_q10'], (0, 0, 0), d)
            self.assertFalse(rows[d]['gamma_en'], d)
        # green-side rows only lower R/B (G stays 128); magenta-side rows only lower G
        for d in range(1, 8):
            self.assertEqual(rows[d]['gain_rgb_q7'][1], 128, d)
            self.assertLess(rows[d]['gain_rgb_q7'][0], 128, d)
            self.assertLess(rows[d]['gain_rgb_q7'][2], 128, d)
        for d in range(9, 16):
            self.assertEqual(rows[d]['gain_rgb_q7'][0], 128, d)
            self.assertLess(rows[d]['gain_rgb_q7'][1], 128, d)

    def test_tint_ladder_direction_relative_to_boot_for_all_boots_and_temps(self):
        # Relative to display 8 (the boot preset, BOOT_DEFAULT) every green row raises
        # the G share and every magenta row lowers it - for every boot preset and temp row.
        for boot_name, boot in BOOTS.items():
            for t in range(7):
                with self.subTest(boot=boot_name, temp=t):
                    base = _green_share(_cfg(boot, t, 7))
                    for d in range(1, 8):
                        self.assertGreater(_green_share(_cfg(boot, t, 15 - d)), base, (d, t))
                    for d in range(9, 16):
                        self.assertLess(_green_share(_cfg(boot, t, 15 - d)), base, (d, t))
                    # display 0 is the absolute neutral row (gamma 0); at temp 4 it is 128/128/128 for every boot
                    self.assertEqual(_cfg(boot, t, 15)['gamma_poly_q10'], (0, 0, 0))
                    if t == 4:
                        self.assertEqual(_cfg(boot, t, 15)['gain_rgb_q7'], (128, 128, 128))

    def test_tint_rows_are_relative_to_the_boot_preset(self):
        for boot_name, boot in BOOTS.items():
            with self.subTest(boot=boot_name):
                for d in list(range(1, 8)) + list(range(9, 16)):
                    cfg = _cfg(boot, 4, 15 - d)
                    self.assertEqual(cfg['gamma_poly_q10'], boot['gamma_poly_q10'], d)
                    self.assertEqual(cfg['gamma_en'], boot['gamma_en'], d)
                    self.assertFalse(cfg['mat2_en'], d)
                    # gain_en follows the encoded gains (a relative tint can round back to 128/128/128)
                    self.assertEqual(cfg['gain_en'], cfg['gain_rgb_q7'] != (128, 128, 128), d)


class UxcRound7(unittest.TestCase):
    def test_uxc_labels_describe_v3_tint_ladder_and_mode0_stock(self):
        for filename, labels in m.UXC_LABELS_BY_FILE.items():
            with self.subTest(filename=filename):
                for rid in (0x02008777, 0x02008790):
                    text = labels[rid].lower()
                    for bad in ('饱和度', 'saturation', 'hue', 'gamma', '伽马'):
                        self.assertNotIn(bad, text, (filename, rid))
                desc = labels[0x02008790]
                for token in ('0', '8', '1-7', '9-15', '6', '0.5'):
                    self.assertIn(token, desc, (filename, token))
                for token in ('G+6', 'G+0.5', 'M+0.5', 'M+6'):
                    self.assertIn(token, desc, (filename, token))
                if 'english' in filename:
                    self.assertIn('green', desc.lower())
                    self.assertIn('magenta', desc.lower())
                    self.assertIn('stock', desc.lower())
                    self.assertIn('firmware default', desc.lower())
                    self.assertIn('profile 0 is stock', labels[0x02008778].lower())
                    self.assertIn('temperature and tint', labels[0x02008777].lower())
                else:
                    self.assertIn('偏绿', desc)
                    self.assertIn('偏品', desc)
                    self.assertIn('原厂直通', desc)
                    self.assertIn('固件默认', desc)
                    self.assertIn('模式0为原厂直通', labels[0x02008778])
                    self.assertIn('色温与色调', labels[0x02008777])
                # old V2-B / V2-A wording must be gone everywhere
                for text in labels.values():
                    self.assertNotIn('模式8为原厂', text)
                    self.assertNotIn('profile 8 is stock', text.lower())
                    self.assertNotIn('G+3.5', text)
                    self.assertNotIn('M+3.5', text)
                    self.assertNotIn('固件预设', text)
                    self.assertNotIn('Firmware Preset', text)
                    self.assertNotIn('7固件预设', text)
                    self.assertNotIn('7 Preset', text)

    def test_uxc_candidates_have_new_shas_and_decode(self):
        for variant in ('studio211', 'golden201'):
            d = PKG / 'out' / variant / 'uxc'
            for name, want, old, old2, size in (
                    ('string_english_func_j.uxc', H.UXC_EN_V3_SHA, H.UXC_EN_V2B_SHA, H.UXC_EN_V2A_SHA, H.UXC_EN_V3_SIZE),
                    ('string_simplifiedchinese_func_j.uxc', H.UXC_ZH_V3_SHA, H.UXC_ZH_V2B_SHA, H.UXC_ZH_V2A_SHA,
                     H.UXC_ZH_V3_SIZE)):
                with self.subTest(variant=variant, name=name):
                    raw = (d / name).read_bytes()
                    self.assertEqual(H.sha256(raw), want)
                    self.assertEqual(len(raw), size)
                    self.assertNotEqual(want, old)
                    self.assertNotEqual(want, old2)
                    dec = m.decode_uxc(raw)
                    labels = m.UXC_LABELS_BY_FILE[name]
                    for rid, text in labels.items():
                        self.assertEqual(dec['entries'][rid]['text'], text)
                    # 23 menu ids relabelled (same set as round7 P3a/V2-A/V2-B)
                    self.assertEqual(len(labels), 23)


class ArtifactsRound7(unittest.TestCase):
    def test_candidate_sha_new_and_old_marked_superseded(self):
        for variant, sha, old, initial, v2a, v2b in (
                ('studio211', H.V3_STUDIO_CAND_SHA, H.ROUND2_STUDIO_CAND_SHA,
                 H.ROUND7_INITIAL_STUDIO_CAND_SHA, H.V2A_STUDIO_CAND_SHA, H.V2B_STUDIO_CAND_SHA),
                ('golden201', H.V3_GOLDEN_CAND_SHA, H.ROUND2_GOLDEN_CAND_SHA,
                 H.ROUND7_INITIAL_GOLDEN_CAND_SHA, H.V2A_GOLDEN_CAND_SHA, H.V2B_GOLDEN_CAND_SHA)):
            with self.subTest(variant=variant):
                cand = (PKG / 'out' / variant / 'cpapp-menu.bin').read_bytes()
                self.assertEqual(H.sha256(cand), sha)
                self.assertNotEqual(sha, old)
                self.assertNotEqual(sha, initial)
                self.assertNotEqual(sha, v2a)
                self.assertNotEqual(sha, v2b)
                man = json.loads((PKG / 'out' / variant / 'candidate-manifest.json').read_text(encoding='utf-8'))
                self.assertEqual(man['output']['sha256'], sha)
                self.assertEqual(man['output']['previous_round2_candidate_sha256'], old)
                self.assertEqual(man['output']['initial_round7_candidate_sha256'], initial)
                self.assertEqual(man['output']['previous_v2a_candidate_sha256'], v2a)
                self.assertEqual(man['output']['previous_v2b_candidate_sha256'], v2b)
                self.assertEqual(man['superseded']['v2a_cpapp_sha256'][variant], v2a)
                self.assertEqual(man['superseded']['v2b_cpapp_sha256'][variant], v2b)
                self.assertEqual(man['superseded']['round7_initial_sign_swapped_cpapp_sha256'][variant], initial)
                self.assertNotEqual(man['output']['sha256'], man['output']['previous_round2_candidate_sha256'])
                self.assertNotEqual(man['output']['sha256'], man['output']['initial_round7_candidate_sha256'])
                self.assertNotEqual(man['output']['sha256'], man['output']['previous_v2a_candidate_sha256'])
                self.assertNotEqual(man['output']['sha256'], man['output']['previous_v2b_candidate_sha256'])
                self.assertNotEqual(sha, man['output']['old_base_candidate_sha256'])
                self.assertNotEqual(sha, man['output']['old_head_candidate_sha256'])
                self.assertTrue(all(man['checks'].values()), [k for k, v in man['checks'].items() if not v])
                info = m.inspect_cp_live(cand)
                self.assertTrue(info['through_en'])
                self.assertFalse(info['mat2_en'])
                self.assertIn('gain_rgb_q7', info)
                self.assertEqual(info['gain_rgb_q7'], (128, 128, 128))
                self.assertEqual(info['matrix2_q8'], sc.IDENTITY_Q8)
                self.assertEqual(info['state']['display'], 8)
                self.assertEqual(info['state']['color_idx'], 7)
                self.assertEqual(info['state']['profile_label_en'], 'Firmware Default')

    def test_no_legacy_gain_order_residue(self):
        # Hex-decoded so this scanner source itself contains no legacy token (grep-clean).
        forbidden = [bytes.fromhex(h).decode() for h in (
            '6761696e5f6267725f7137',          # legacy gain field name
            '28622c20672c207229',              # legacy tuple with spaces
            '2874622c2074672c20747229',        # legacy temp tuple with spaces
            '28622c672c7229',                  # legacy tuple without spaces
            '2874622c74672c747229',            # legacy temp tuple without spaces
        )]
        files = [PKG / n for n in ('a7cr_sc_common.py', 'a7cr_live_cp.py', 'build_candidate.py',
                                   'verify_candidate.py', 'anchors.json', 'run_tests.py')]
        files += sorted((PKG / 'tests').glob('*.py'))
        files += [PKG / 'out' / v / 'candidate-manifest.json' for v in ('studio211', 'golden201')]
        for f in files:
            with self.subTest(file=str(f.relative_to(PKG))):
                text = f.read_text(encoding='utf-8')
                for token in forbidden:
                    self.assertNotIn(token, text, token)
        # and the new identifier is present in the config layer + manifests
        self.assertIn('gain_rgb_q7', (PKG / 'a7cr_sc_common.py').read_text(encoding='utf-8'))
        for v in ('studio211', 'golden201'):
            self.assertIn('gain_rgb_q7', (PKG / 'out' / v / 'candidate-manifest.json').read_text(encoding='utf-8'))

    def test_manifest_round7_policy_and_uxc_records(self):
        for variant in ('studio211', 'golden201'):
            man = json.loads((PKG / 'out' / variant / 'candidate-manifest.json').read_text(encoding='utf-8'))
            self.assertEqual(man['round'], 7)
            self.assertEqual(man['round7_policy']['variant'], 'V3')
            self.assertEqual(man['round7_policy']['gain_order'], 'RGB')
            self.assertIn('disabled', man['round7_policy']['matrix2'])
            self.assertEqual(man['round7_policy']['boot_profile_raw'], 7)
            self.assertEqual(man['round7_policy']['default_display'], 8)
            self.assertEqual(man['round7_policy']['profile0']['cfg'], {})
            self.assertEqual(man['round7_policy']['profile8']['cfg'], 'BOOT_DEFAULT')
            self.assertIn('tint-only', man['round7_policy']['table'].lower())
            self.assertIn('display 0 = absolute {}', man['round7_policy']['tint_ladder'])
            self.assertEqual(man['appFw']['changed'], False)
            self.assertEqual(len(man['uxc']['files']), 2)
            self.assertNotEqual(man['uxc']['files'][0]['sha256'], man['uxc']['files'][1]['sha256'])
            got = {f['name']: f['sha256'] for f in man['uxc']['files']}
            self.assertEqual(got, {'string_english_func_j.uxc': H.UXC_EN_V3_SHA,
                                   'string_simplifiedchinese_func_j.uxc': H.UXC_ZH_V3_SHA})
            for f in man['uxc']['files']:
                self.assertEqual(f['previous_candidate_sha256'], H.UXC_EN_V2B_SHA
                                 if 'english' in f['name'] else H.UXC_ZH_V2B_SHA)
            self.assertEqual(man['uxc']['files'][0]['size'], H.UXC_EN_V3_SIZE)
            self.assertEqual(man['uxc']['files'][1]['size'], H.UXC_ZH_V3_SIZE)
            self.assertEqual(man['superseded']['v2b_uxc_sha256']['string_english_func_j.uxc'], H.UXC_EN_V2B_SHA)
            self.assertEqual(man['superseded']['v2b_uxc_sha256']['string_simplifiedchinese_func_j.uxc'],
                             H.UXC_ZH_V2B_SHA)
            expected_v2b = H.V2B_STUDIO_CAND_SHA if variant == 'studio211' else H.V2B_GOLDEN_CAND_SHA
            self.assertEqual(man['output']['previous_v2b_candidate_sha256'], expected_v2b)

    def test_uxc_inverse_and_verify_candidate(self):
        import verify_candidate as vc
        for variant in ('studio211', 'golden201'):
            with self.subTest(variant=variant):
                res = vc.verify(PKG / 'out' / variant, rebuild=False)
                self.assertTrue(all(ok for _, ok, _ in res), [r for r in res if not r[1]])
                self.assertEqual(len(res), 43)


if __name__ == '__main__':
    unittest.main()

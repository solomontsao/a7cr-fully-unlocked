#!/usr/bin/env python3
"""Recompute round7/v2b V2-B facts (no camera, no writes outside evidence/)."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

import a7cr_sc_common as sc  # noqa: E402
import a7cr_live_cp as m  # noqa: E402


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


BOOTS = {
    'neutral': sc.normalize({'in_camera_menu': True}),
    'demo': sc.normalize({'gamma': 'srgb_22', 'tint_gm': -1.5, 'in_camera_menu': True}),
    'verified': sc.normalize({'temp_ab': 3, 'tint_gm': -2, 'gamma': 'srgb_22'}),
}


def main():
    stats = {'configs': 0, 'through1': 0, 'no_mat2_flag': 0, 'mat2_en_false': 0,
             'identity_matrix': 0, 'gains_in_range': 0}
    rows_by_boot = {}
    for bname, boot in BOOTS.items():
        rows = []
        for t in range(7):
            for c in range(16):
                raw = m.compute_active_config(boot, t, c)
                cfg = m.decode_live_cfg(raw)
                stats['configs'] += 1
                stats['through1'] += bool(cfg['flags'] & sc.FLAG_MAT2_THROUGH)
                stats['no_mat2_flag'] += not (cfg['flags'] & sc.FLAG_MAT2)
                stats['mat2_en_false'] += not cfg['mat2_en']
                stats['identity_matrix'] += tuple(cfg['matrix2_q8']) == sc.IDENTITY_Q8
                stats['gains_in_range'] += all(32 <= v <= 240 for v in cfg['gain_rgb_q7'])
                rows.append({
                    'temp_idx': t, 'color_idx': c, 'display': 15 - c,
                    'flags': hex(cfg['flags']),
                    'gain_rgb_q7': list(cfg['gain_rgb_q7']),
                    'gamma_poly_q10': list(cfg['gamma_poly_q10']),
                    'gain_en': cfg['gain_en'], 'gamma_en': cfg['gamma_en'],
                    'mat2_en': cfg['mat2_en'],
                    'matrix_identity': tuple(cfg['matrix2_q8']) == sc.IDENTITY_Q8,
                    'through': bool(cfg['flags'] & sc.FLAG_MAT2_THROUGH),
                })
        rows_by_boot[bname] = rows

    # Profile table decoded at temp 4 (unity) for the neutral boot.
    _temp, prof = m.encode_lookup_tables(BOOTS['neutral'])
    profile_rows = []
    for d in range(16):
        cfg = m.decode_live_cfg(prof[d * 28:d * 28 + 28])
        profile_rows.append({
            'display': d, 'raw': 15 - d, 'name_zh': m.COLOR_PROFILES[d]['name_zh'],
            'name_en': m.COLOR_PROFILES[d]['name_en'],
            'cfg_def': m.COLOR_PROFILES[d]['cfg'],
            'live_flags': hex(prof[d * 28 + 3]),
            'gain_rgb_q7': list(cfg['gain_rgb_q7']),
            'gamma_poly_q10': list(cfg['gamma_poly_q10']),
            'gain_en': cfg['gain_en'], 'gamma_en': cfg['gamma_en'],
            'mat2_en': cfg['mat2_en'],
            'through': bool(cfg['flags'] & sc.FLAG_MAT2_THROUGH),
            'matrix_identity': tuple(cfg['matrix2_q8']) == sc.IDENTITY_Q8,
        })

    # display 0 = BOOT_DEFAULT == boot cfg (color_idx 15); display 8 = absolute {} {
    boot_default_equal = {
        b: (m.compute_active_config(boot, 4, 15) == m.encode_boot_config(boot))
        for b, boot in BOOTS.items()
    }
    default_state_stock = {
        b: {
            'display_8_equals_neutral_boot_cfg': m.compute_active_config(boot, 4, 7) == m.encode_boot_config(None),
            'gain_rgb_q7': list(m.decode_live_cfg(m.compute_active_config(boot, 4, 7))['gain_rgb_q7']),
            'gamma_poly_q10': list(m.decode_live_cfg(m.compute_active_config(boot, 4, 7))['gamma_poly_q10']),
        }
        for b, boot in BOOTS.items()
    }
    zero_state = m.decode_live_state(bytes(m.LIVE_STATE_BYTES))
    state_zero = {k: zero_state[k] for k in
                  ('temp_idx', 'color_idx', 'display', 'dirty', 'profile_label_en', 'profile_label_zh')}
    temp_direction = {}
    for b, boot in BOOTS.items():
        g0 = m.decode_live_cfg(m.compute_active_config(boot, 0, 7))['gain_rgb_q7']
        g4 = m.decode_live_cfg(m.compute_active_config(boot, 4, 7))['gain_rgb_q7']
        g6 = m.decode_live_cfg(m.compute_active_config(boot, 6, 7))['gain_rgb_q7']
        temp_direction[b] = {'temp0': list(g0), 'temp4': list(g4), 'temp6': list(g6),
                             'temp0_warm_B_down': g0[2] < g4[2],
                             'temp6_cool_R_down': g6[0] < g4[0]}

    tint_ladder = {}
    for b, boot in BOOTS.items():
        rows = []
        boot_g = boot['rgb_gain_q7']
        boot_share = boot_g[1] / sum(boot_g)
        for d in range(16):
            g = m.decode_live_cfg(m.compute_active_config(boot, 4, 15 - d))['gain_rgb_q7']
            rows.append({'display': d, 'gain_rgb_q7': list(g),
                         'green_share': round(g[1] / sum(g), 6),
                         'vs_boot_green_share': 'higher' if g[1] / sum(g) > boot_share
                         else ('lower' if g[1] / sum(g) < boot_share else 'equal')})
        tint_ladder[b] = rows

    artifacts = {}
    for v in ('studio211', 'golden201'):
        man = json.loads((PKG / 'out' / v / 'candidate-manifest.json').read_text(encoding='utf-8'))
        artifacts[v] = {
            'cpapp_menu_sha256': man['output']['sha256'],
            'cpapp_menu_size': man['output']['size'],
            'previous_v2a_sha256': man['output']['previous_v2a_candidate_sha256'],
            'previous_round2_sha256': man['output']['previous_round2_candidate_sha256'],
            'old_base_sha256': man['output']['old_base_candidate_sha256'],
            'old_head_sha256': man['output']['old_head_candidate_sha256'],
            'changed_bytes_total': man['changed_bytes_total'],
            'changed_ranges_count': man['changed_ranges_count'],
            'live_code_sha256': man['layout']['live_code']['sha256'],
            'live_code_size': man['layout']['live_code']['size'],
            'boot_config_raw': man['boot_config_raw'],
            'default_state_display': man['inspect_state']['display'],
            'uxc': {f['name']: {'sha256': f['sha256'], 'size': f['size'],
                                 'before_sha256': f['before_sha256'],
                                 'previous_v2a_sha256': f['previous_candidate_sha256']}
                    for f in man['uxc']['files']},
            'appfw_candidate_sha256': man['appFw']['candidate_sha256'],
            'manifest_checks': len(man['checks']),
            'manifest_checks_all_true': all(man['checks'].values()),
        }

    # V2-B vs V2-A (round7/v2): only live_code bytes differ (2 code + lookup tables).
    vs_v2a = {}
    sc_root = next(p for p in (PKG, *PKG.parents) if (p / 'round2' / 'state-reloc').is_dir())
    round7_root = PKG.parents[1]  # round7/v2b/live -> round7
    for v in ('studio211', 'golden201'):
        prev = round7_root / 'v2' / 'live' / 'out' / v / 'cpapp-menu.bin'
        if prev.is_file():
            old_cand = prev.read_bytes()
            new_cand = (PKG / 'out' / v / 'cpapp-menu.bin').read_bytes()
            diffs = [i for i, (x, y) in enumerate(zip(old_cand, new_cand)) if x != y]
            code_off = [i - m.LIVE_CODE_FILE for i in diffs
                        if m.LIVE_CODE_FILE <= i < m.LIVE_CODE_FILE + m.LIVE_CODE_BYTES]
            vs_v2a[v] = {
                'previous_v2a_sha256': sha256(old_cand),
                'new_sha256': sha256(new_cand),
                'diff_bytes': len(diffs),
                'live_code_diff_bytes': len(code_off),
                'live_code_first_diff': hex(min(code_off)) if code_off else None,
                'live_code_last_diff': hex(max(code_off)) if code_off else None,
                'machine_code_diff_before_temp_table': sum(1 for x in code_off if x < 0x238),
                'lookup_table_diff_bytes': sum(1 for x in code_off if x >= 0x238),
                'only_live_code_changed': all(m.LIVE_CODE_FILE <= i < m.LIVE_CODE_FILE + m.LIVE_CODE_BYTES
                                              for i in diffs),
                'note': 'V2-B vs V2-A: same cave/hooks/state; 2 machine-code bytes are the '
                        'BOOT_PROFILE_RAW 8->7 XOR immediates, the rest are the new tint lookup tables',
            }

    # V2-B vs round2 state-reloc: 2 machine-code bytes (BOOT_PROFILE_RAW) + tables.
    vs_round2 = {}
    for v in ('studio211', 'golden201'):
        prev = sc_root / 'round2/state-reloc/live-cp/out' / v / 'cpapp-menu.bin'
        if prev.is_file():
            old_cand = prev.read_bytes()
            new_cand = (PKG / 'out' / v / 'cpapp-menu.bin').read_bytes()
            old_code = old_cand[m.LIVE_CODE_FILE:m.LIVE_CODE_FILE + m.LIVE_CODE_BYTES]
            new_code = new_cand[m.LIVE_CODE_FILE:m.LIVE_CODE_FILE + m.LIVE_CODE_BYTES]
            diffs = [i for i, (x, y) in enumerate(zip(old_code, new_code)) if x != y]
            vs_round2[v] = {
                'previous_candidate_sha256': sha256(old_cand),
                'new_candidate_sha256': sha256(new_cand),
                'live_code_diff_bytes': len(diffs),
                'machine_code_diff_before_temp_table': sum(1 for i in diffs if i < 0x238),
                'lookup_table_diff_bytes': sum(1 for i in diffs if i >= 0x238),
                'first_diff_offsets': [hex(i) for i in diffs[:4]],
                'note': 'round2 state-reloc: 2 machine-code bytes are the BOOT_PROFILE_RAW 8->7 XOR '
                        'immediates (0x14 compute_active, 0x9a IPC handler); everything before 0x238 '
                        'else is byte-identical; the rest are lookup-table bytes',
            }

    facts = {
        'schema': 'a7cr-screencolor-round7-live-facts/1',
        'generated_by': 'round7/v2b/live/evidence/build_evidence.py (V2-B rebuild)',
        'module_sha256': {n: sha256((PKG / n).read_bytes()) for n in
                          ('a7cr_sc_common.py', 'a7cr_live_cp.py', 'build_candidate.py', 'verify_candidate.py')},
        'counts': stats,
        'boot_profile_raw': m.BOOT_PROFILE_RAW,
        'boot_temp_raw': m.BOOT_TEMP_RAW,
        'state_zero': state_zero,
        'boot_default_equal': boot_default_equal,
        'default_state_stock': default_state_stock,
        'temp_direction': temp_direction,
        'tint_ladder': tint_ladder,
        'profile_rows_temp4_neutral': profile_rows,
        'artifacts': artifacts,
        'vs_v2a': vs_v2a,
        'vs_round2': vs_round2,
        'live_code_sha256': {
            'neutral': sha256(m.assemble_live_cp(None)[1]),
            'demo': sha256(m.assemble_live_cp({'gamma': 'srgb_22', 'tint_gm': -1.5, 'in_camera_menu': True})[1]),
        },
        'profile_cfg_keys_with_saturation_or_hue': sum(
            1 for r in m.COLOR_PROFILES if isinstance(r['cfg'], dict) and ({'saturation', 'hue'} & set(r['cfg']))),
        'num_profiles': len(m.COLOR_PROFILES),
    }
    (HERE / 'round7-facts.json').write_text(json.dumps(facts, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    (HERE / 'full-table-7x16.json').write_text(json.dumps({
        'schema': 'a7cr-screencolor-round7-live-7x16/1',
        'boots': list(BOOTS),
        'note': 'all (temp_idx 0..6) x (color_idx 0..15) decoded live configs for three boot presets; display = 15 - color_idx',
        'rows_by_boot': rows_by_boot,
    }, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'counts': stats, 'boot_default_equal': boot_default_equal,
                      'state_zero': state_zero, 'temp_direction': temp_direction},
                     indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()

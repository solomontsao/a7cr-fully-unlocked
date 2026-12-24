#!/usr/bin/env python3
"""Verify a round7 V3 A7CR CP live-menu candidate against its manifest (offline).

    python3 verify_candidate.py --dir out/studio211
    python3 verify_candidate.py --dir out/golden201 --rebuild

Checks: input sha256, region replay == candidate (sha256 + bytes), every region
old bytes present in input, module revert == input, inspect consistency, the
V3 tint-ladder profile table (16 rows, through=1, no Matrix2, display 0 =
absolute stock pass-through, display 8 = BOOT_DEFAULT firmware default, 1..7
green G+6..G+0.5 / 9..15 magenta M+0.5..M+6), the relabelled UXC files
(sha256, size, inverse == stock, labels), the default state (0 -> color_idx 7
-> display 8 = firmware default), and --rebuild re-runs build_candidate for the
same config into a temp dir and requires the same candidate + UXC sha256.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import a7cr_live_cp as m  # noqa: E402
import a7cr_sc_common as sc  # noqa: E402
import build_candidate as bc  # noqa: E402


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify(dir_path: Path, rebuild: bool = False) -> list[tuple[str, bool, str]]:
    res: list[tuple[str, bool, str]] = []

    def check(name, ok, detail=''):
        res.append((name, bool(ok), detail))

    man = json.loads((dir_path / 'candidate-manifest.json').read_text(encoding='utf-8'))
    variant = man['variant']
    spec = bc.VARIANTS[variant]
    stock = spec['input'].read_bytes()
    cand = (dir_path / 'cpapp-menu.bin').read_bytes()

    check('manifest round / schema', man.get('round') == 7 and man.get('schema') == 'a7cr-screencolor-port/cp-live-candidate/2')
    check('round7 policy gain order RGB', man.get('round7_policy', {}).get('gain_order') == 'RGB')
    check('round7 policy is V3 (display 0 = stock, display 8 = BOOT_DEFAULT, default 8)',
          man.get('round7_policy', {}).get('variant') == 'V3'
          and man.get('round7_policy', {}).get('default_display') == 8
          and man.get('round7_policy', {}).get('boot_profile_raw') == 7
          and man.get('round7_policy', {}).get('profile0', {}).get('cfg') == {}
          and man.get('round7_policy', {}).get('profile8', {}).get('cfg') == 'BOOT_DEFAULT')
    check('input sha256', sha256(stock) == man['input']['sha256'] == spec['sha256'], man['input']['sha256'])
    check('candidate size', len(cand) == man['output']['size'], str(len(cand)))
    check('candidate sha256', sha256(cand) == man['output']['sha256'], sha256(cand))
    check('candidate differs from old base candidate', sha256(cand) != spec['old_candidate_sha256'])
    check('candidate differs from previous round2 candidate',
          sha256(cand) != spec['previous_live_candidate_sha256'])
    check('candidate differs from initial round7 candidate (sign-swapped table)',
          sha256(cand) != spec['initial_round7_candidate_sha256'])
    check('candidate differs from previous V2-B candidate',
          sha256(cand) != spec['previous_v2b_candidate_sha256'])

    replay = bytearray(stock)
    regions_ok = True
    for r in man['regions']:
        off, n = r['file_offset'], r['length']
        old, new = bytes.fromhex(r['orig_hex']), bytes.fromhex(r['patched_hex'])
        if stock[off:off + n] != old or cand[off:off + n] != new:
            regions_ok = False
        replay[off:off + n] = new
    check('regions old bytes in input / new bytes in candidate', regions_ok)
    check('region replay == candidate', bytes(replay) == cand, sha256(bytes(replay)))
    check('changed bytes total', sum(r['changed_bytes'] for r in man['regions']) == man['changed_bytes_total'],
          str(man['changed_bytes_total']))

    check('active_cp_live(input) False', m.active_cp_live(stock) is False)
    check('active_cp_live(candidate) True', m.active_cp_live(cand) is True)
    info = m.inspect_cp_live(cand)
    info_j = json.loads(json.dumps(info))  # tuples -> lists, same shape as the manifest
    check('inspect_cp_live matches manifest', info is not None and
          all(info_j[k] == v for k, v in man['inspect'].items()))
    check('inspect through=1 / no Matrix2', info is not None and info.get('through_en') is True and
          info.get('mat2_en') is False and not (info['flags'] & sc.FLAG_MAT2))
    check('inspect Matrix2 identity', info is not None and tuple(info['matrix2_q8']) == sc.IDENTITY_Q8)
    check('inspect decoded gain key is gain_rgb_q7', info is not None and 'gain_rgb_q7' in info)
    check('state boot default (temp 4 / color 7 -> display 8 = firmware default, dirty 0)',
          (info['state']['temp_idx'], info['state']['color_idx'], info['state']['display'], info['state']['dirty']) == (4, 7, 8, 0))
    check('state display 8 label is Firmware Default / 固件默认',
          info['state']['profile_label_en'] == 'Firmware Default'
          and info['state']['profile_label_zh'] == '固件默认')
    check('revert == input', m.patch_cp_live(cand, enabled=False) == stock)
    check('live code size constant', m.LIVE_CODE_BYTES == man['layout']['live_code']['size'])
    check('live code sha256', sha256(cand[m.LIVE_CODE_FILE:m.LIVE_CODE_FILE + m.LIVE_CODE_BYTES]) == man['layout']['live_code']['sha256'])
    check('state region untouched (zero)', not any(cand[m.LIVE_STATE_FILE:m.LIVE_STATE_FILE + m.LIVE_STATE_BYTES]))
    # nothing outside the declared regions changed
    declared = bytearray(len(stock))
    for r in man['regions']:
        declared[r['file_offset']:r['file_offset'] + r['length']] = b'\x01' * r['length']
    outside = [i for i in range(len(stock)) if stock[i] != cand[i] and not declared[i]]
    check('no changed byte outside declared regions', not outside, str(outside[:4]))

    # ---- V3 16-step tint ladder ---------------------------------------------
    prof = man.get('profile_table', [])
    rows = man.get('profile_rows', [])
    check('profile table has 16 rows', len(prof) == 16 and [r['display'] for r in prof] == list(range(16)))
    check('profile cfg keys are tint-only (no gamma/contrast/saturation/hue/gain keys)',
          all(not ({'saturation', 'hue', 'gamma', 'gamma_ratio', 'contrast', 'rgb_gain_q7'} & set(r['cfg']))
              for r in prof if isinstance(r['cfg'], dict)))
    check('all 16 profile rows through=1 / no MAT2 / identity',
          len(rows) == 16 and all(r['through'] and not r['mat2_en'] and r.get('matrix_identity') is True
                                  and int(r['live_flags'], 16) & 0x02 == 0
                                  and int(r['live_flags'], 16) & 0x01 == 1
                                  and int(r['live_flags'], 16) & 0xF0 == 0xB0
                                  for r in rows))
    check('display 0 is absolute stock pass-through ({})',
          prof[0]['cfg'] == {} and prof[0]['absolute'] is True
          and rows[0]['gain_rgb_q7'] == [128, 128, 128] and not rows[0]['gain_en'] and not rows[0]['gamma_en'])
    check('display 8 is BOOT_DEFAULT (firmware default)',
          prof[8]['cfg'] == 'BOOT_DEFAULT' and not prof[8]['absolute']
          and rows[8]['gain_rgb_q7'] == [128, 128, 128]
          and not rows[8]['gain_en'] and not rows[8]['gamma_en'])
    check('1..7 = tint_gm -6..-0.5 (green G+6..G+0.5)',
          [r['cfg'] for r in prof[1:8]] == [{'tint_gm': v} for v in (-6.0, -5.0, -4.0, -3.0, -2.0, -1.0, -0.5)])
    check('9..15 = tint_gm +0.5..+6 (magenta M+0.5..M+6)',
          [r['cfg'] for r in prof[9:16]] == [{'tint_gm': v} for v in (0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)])
    green_ladder = [[117, 128, 119], [119, 128, 120], [121, 128, 122], [123, 128, 123],
                    [124, 128, 125], [126, 128, 126], [127, 128, 127]]
    magenta_ladder = [[128, 127, 128], [128, 126, 128], [128, 124, 128], [128, 123, 127],
                      [128, 121, 127], [128, 119, 127], [128, 118, 127]]
    check('green ladder 1..7 gains at neutral boot (R 128->117, G 128, B 119->127)',
          [r['gain_rgb_q7'] for r in rows[1:8]] == green_ladder)
    check('magenta ladder 9..15 gains at neutral boot (R 128, G 128->118, B 127->128)',
          [r['gain_rgb_q7'] for r in rows[9:16]] == magenta_ladder)
    check('all 16 profile rows gamma 0 / no gamma_en; gain_en only on tint rows',
          all(r['gamma_poly_q10'] == [0, 0, 0] for r in rows) and all(not r['gamma_en'] for r in rows)
          and [r['gain_en'] for r in rows] == ([False] + [True] * 7 + [False] + [True] * 7))
    check('profile display -> raw color_idx = 15 - display',
          [r['raw'] for r in prof] == [15 - d for d in range(16)])

    # ---- UXC relabel (round7) ----------------------------------------------
    uxc_man = man.get('uxc', {})
    uxc_files = uxc_man.get('files', [])
    check('manifest lists 2 UXC files', len(uxc_files) == len(bc.UXC_NAMES))
    uxc_ok = True
    uxc_inverse_ok = True
    uxc_labels_ok = True
    for f in uxc_files:
        p = dir_path / f['file']
        raw = p.read_bytes() if p.is_file() else b''
        uxc_ok = uxc_ok and p.is_file() and sha256(raw) == f['sha256'] and len(raw) == f['size']
        uxc_ok = uxc_ok and f['sha256'] != f.get('previous_candidate_sha256')
        uxc_ok = uxc_ok and f['before_sha256'] == bc.UXC_STOCK_SHA[f['name']]
        uxc_ok = uxc_ok and f['sha256'] != f['before_sha256']
        if p.is_file():
            uxc_inverse_ok = uxc_inverse_ok and m.invert_uxc(raw, f['plan']) == bc.uxc_inputs(variant)[f['name']]
            dec = m.decode_uxc(raw)
            labels = m.UXC_LABELS_BY_FILE[f['name']]
            uxc_labels_ok = uxc_labels_ok and all(dec['entries'][rid]['text'] == text for rid, text in labels.items())
            uxc_labels_ok = uxc_labels_ok and all('饱和度' not in text and 'saturation' not in text.lower()
                                                  and '伽马' not in text and 'gamma' not in text.lower()
                                                  for text in labels.values())
        else:
            uxc_inverse_ok = False
            uxc_labels_ok = False
    check('UXC files match manifest sha256/size + differ from V2-B', uxc_ok)
    check('UXC inverse == stock bytes', uxc_inverse_ok)
    check('UXC labels match V3 labels (no saturation/gamma text)', uxc_labels_ok)
    check('UXC en/zh sha are the V3 values',
          {f['name']: f['sha256'] for f in uxc_files} == {'string_english_func_j.uxc': 'fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d',
                                                           'string_simplifiedchinese_func_j.uxc': '39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f'})
    check('appFw candidate sha recorded unchanged', man.get('appFw', {}).get('changed') is False and
          man.get('appFw', {}).get('candidate_sha256') == spec['appfw_candidate_sha256'])

    if rebuild:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_man, tmp_cand = bc.build_manifest(variant, stock, man['config'], Path(tmp) / variant)
            check('rebuild reproduces candidate sha256', sha256(tmp_cand) == sha256(cand) == tmp_man['output']['sha256'])
            check('rebuild reproduces manifest output sha256', tmp_man['output']['sha256'] == man['output']['sha256'])
            check('rebuild reproduces UXC sha256', [f['sha256'] for f in tmp_man['uxc']['files']] ==
                  [f['sha256'] for f in uxc_files])
            check('rebuild reproduces changed_bytes_total', tmp_man['changed_bytes_total'] == man['changed_bytes_total'])
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--rebuild', action='store_true')
    args = ap.parse_args(argv)
    res = verify(Path(args.dir), args.rebuild)
    for name, ok, detail in res:
        print('%s  %-58s %s' % ('PASS' if ok else 'FAIL', name, detail))
    failed = [r for r in res if not r[1]]
    print('%d checks, %d failed' % (len(res), len(failed)))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())

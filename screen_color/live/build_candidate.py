#!/usr/bin/env python3
"""Build the round7 V3 A7CR CP live-menu candidates (Studio 2.11 + golden 2.01).

    python3 build_candidate.py --variant both          # writes out/<variant>/
    python3 build_candidate.py --variant studio211

V3 semantics (owner mapping 2026-12-24; built on the round5 config layer):
  * gain order is (R, G, B); Matrix2 is permanently disabled (through=1,
    identity, no FLAG_MAT2);
  * the 16 profiles are a tint-only G-M ladder (display 0 = stock pass-through
    {}, 1..7 green G+6..G+0.5, display 8 = firmware default BOOT_DEFAULT, 9..15
    magenta M+0.5..M+6) and **BOOT_PROFILE_RAW = 7** (zero state -> display 8);
  * the two UXC string resources are relabelled (0x02008778 "mode 0 is stock",
    0x02008790 the V3 tint ladder, 0x02008777 no gamma wording) and written
    beside the CP candidate; both sizes change.

Each variant writes ``out/<variant>/cpapp-menu.bin``, ``out/<variant>/uxc/*.uxc``
and ``candidate-manifest.json``.  Inputs are read-only and sha256-checked
before use.  Offline only: no camera, no device, no delivery edits.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import a7cr_sc_common as sc  # noqa: E402
import a7cr_live_cp as m  # noqa: E402


def _workspace_root(start: Path) -> Path:
    """Locate the workspace root by walking up (this work copy is deeper)."""
    for p in (start, *start.parents):
        if (p / 'analysis' / 'a7cr_tar').is_dir() and (p / 'work' / 'screencolor-port').is_dir():
            return p
    raise SystemExit('A7CR workspace root not found above %s' % start)


ROOT = _workspace_root(HERE)
OUT = HERE / 'out'
VARIANTS = {
    'studio211': {
        'input': ROOT / 'work/screencolor-port/cp/cpapp-b.bin',
        'sha256': '7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306',
        'note': 'A7CR Studio 2.11 cpapp-b.bin',
        'usr_image': ROOT / 'work/live/out/parts/nflasha15.bin',
        'old_candidate_sha256': '7646342490a9a33b119452196cbc1fd33eef61d7da6a8b1119d79b693143f174',
        'old_head_candidate_sha256': '03ca086cbf5b59a8be20faaa8a3fcd6da4c5dc7a4d212b6dc504537f810c67d5',
        # round2 state-reloc (head + 0x10C800 state) — superseded by round7 P3a
        'previous_live_candidate_sha256': '468a0b571040150c27a59f7131deacc4baa533a3fa71399e449a16c97de38b5e',
        # round7 P3a initial build (old table sign order: 10=+5, 11=-5) — superseded by the revised table
        'initial_round7_candidate_sha256': 'ecc968bf839ef8160fc1ccfc9224a7dd1aee87841640727d26ea5e119a9263f7',
        # V2-A (round7/v2, stronger contrast/gamma table) — superseded by V2-B / V3
        'previous_v2a_candidate_sha256': '319411a9cc5b87db79490d563db747ed26dc432716bc5cb6600579b1a80bf9fe',
        # V2-B (round7/v2b, 16-step 0.5 tint ladder, display 8 = stock) — superseded by V3
        'previous_v2b_candidate_sha256': '5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b',
        'appfw_candidate_sha256': '262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c',
    },
    'golden201': {
        'input': ROOT / 'analysis/a7cr_tar/cpapp-b.bin',
        'sha256': '2160603247968bb1e620c06f1448bf56fea6e37cb077c780a99b83082c416d67',
        'note': 'A7CR 2.01 golden cpapp-b.bin',
        'usr_image': ROOT / 'analysis/a7cr_tar/nflasha15.img',
        'old_candidate_sha256': '7b8394beabb776b28f31784012499d26a6db18648087fc64cfba1ffdd18c11a1',
        'old_head_candidate_sha256': '0821a6439918246cca7c8244549099344d3e3cf5d655155da386cc2de0d44e94',
        'previous_live_candidate_sha256': '222c78c9414eea842741af44b7809aa55c68e0ef6c4794f9d6be54fb322e462f',
        'initial_round7_candidate_sha256': '657062c4d00eba1161aea0d4a164a2ee18ae781f9cc127525069b89982f6a813',
        'previous_v2a_candidate_sha256': 'f269fec76c20045571e453724c53798190bff99fae68f14c1372d43b845821cf',
        'previous_v2b_candidate_sha256': '2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95',
        'appfw_candidate_sha256': '205b129735a3c983482a83fbfa78a60ea2661e3593fa614f772fc0e745cd2288',
    },
}
DEFAULT_CONFIG = {'in_camera_menu': True}   # neutral boot preset: Standard + "Firmware Default" = stock colour
DEFAULT_CONFIG_JSON = json.dumps(DEFAULT_CONFIG)
DEFAULT_OUT_DIR = HERE / 'out'

UXC_NAMES = ('string_english_func_j.uxc', 'string_simplifiedchinese_func_j.uxc')
UXC_STOCK_SHA = {
    'string_english_func_j.uxc': '9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec',
    'string_simplifiedchinese_func_j.uxc': '35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2',
}
# previous UXC candidate shas (must be superseded: labels changed in V3)
UXC_PREVIOUS_SHA = {
    'string_english_func_j.uxc': 'c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd',
    'string_simplifiedchinese_func_j.uxc': '611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925',
}
# historical: V2-A relabelled UXC candidate shas (old contrast/gamma ladder texts)
UXC_V2A_SHA = {
    'string_english_func_j.uxc': '42e73a39ed3fb1e2ea3d4f05fb1f3be285fe55c713ba63c0067ffc817184c50c',
    'string_simplifiedchinese_func_j.uxc': '62942a0f4e6b1424015faaff7e3bd07b9fc8bfa407baab60b4121c642a4dd406',
}
# historical: round2 live-ap UXC candidate shas (old saturation/hue texts)
UXC_ROUND2_SHA = {
    'string_english_func_j.uxc': 'b028134ecd726ff5605ba33bfdb8c766b356c12f81bd2d4fdbff12b00106f8ed',
    'string_simplifiedchinese_func_j.uxc': 'ed8213401e4d2f40a60458cebdbd24f946a02a50bd60d3e79d340c4397e2771b',
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def changed_ranges(stock: bytes, cand: bytes) -> list[dict]:
    """Maximal contiguous runs of differing bytes."""
    out, i, n = [], 0, len(stock)
    while i < n:
        if stock[i] != cand[i]:
            j = i
            while j < n and stock[j] != cand[j]:
                j += 1
            out.append({'file_offset': hex(i), 'va': hex(sc.BASE + i), 'length': j - i})
            i = j
        else:
            i += 1
    return out


def ext2_cat(image: Path, member: str) -> bytes:
    """Read one file from a read-only ext2 partition image with tools/ext2.py."""
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'tools' / 'ext2.py'), 'cat', str(image), member],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    if not proc.stdout:
        raise ValueError('ext2 cat returned no data for %s' % member)
    return proc.stdout


_UXC_CACHE: dict = {}


def uxc_inputs(variant: str) -> dict:
    """Extract + verify the two stock UXC resources for a variant (cached)."""
    if variant in _UXC_CACHE:
        return _UXC_CACHE[variant]
    image = VARIANTS[variant]['usr_image']
    raw = {}
    for name in UXC_NAMES:
        b = ext2_cat(image, '/share/app/' + name)
        got = sha256(b)
        if got != UXC_STOCK_SHA[name]:
            raise SystemExit('%s: stock UXC sha256 %s != %s' % (name, got, UXC_STOCK_SHA[name]))
        raw[name] = b
    _UXC_CACHE[variant] = raw
    return raw


def build_uxc(raw: bytes, name: str):
    """Relabel one UXC resource from the V3 UXC_LABELS_* tables."""
    out, plan = m.relabel_uxc(raw, filename=name)
    if m.invert_uxc(out, plan) != raw:
        raise AssertionError('UXC inverse not exact: ' + name)
    decoded = m.decode_uxc(out)
    labels = m.UXC_LABELS_BY_FILE[name]
    for rid, text in labels.items():
        if decoded['entries'][rid]['text'] != text:
            raise AssertionError('UXC text mismatch %s %#x' % (name, rid))
    if sha256(out) in (UXC_PREVIOUS_SHA[name], UXC_V2A_SHA[name]):
        raise AssertionError('V3 UXC candidate equals a superseded V2-A/V2-B sha: ' + name)
    return out, plan


def _profile_table_checks() -> dict:
    """V3 contract over the 16 profile rows (tint-only, no Matrix2, through=1)."""
    _temp_tbl, prof_tbl = m.encode_lookup_tables(None)
    ok = True
    rows = []
    for display in range(16):
        raw = prof_tbl[display * 28:display * 28 + 28]
        cfg = m.decode_live_cfg(raw)
        through = bool(cfg['flags'] & sc.FLAG_MAT2_THROUGH)
        rows.append({
            'display': display,
            'flags': hex(cfg['flags']),
            'live_flags': hex(raw[3]),
            'gain_rgb_q7': list(cfg['gain_rgb_q7']),
            'gamma_poly_q10': list(cfg['gamma_poly_q10']),
            'gain_en': cfg['gain_en'],
            'gamma_en': cfg['gamma_en'],
            'mat2_en': cfg['mat2_en'],
            'through': through,
            'matrix_identity': tuple(cfg['matrix2_q8']) == sc.IDENTITY_Q8,
        })
        ok = ok and through and not cfg['mat2_en'] and not (cfg['flags'] & sc.FLAG_MAT2)
        ok = ok and tuple(cfg['matrix2_q8']) == sc.IDENTITY_Q8
    return {'all_16_through1_no_mat2_identity': ok, 'rows': rows}


def build_manifest(variant: str, stock: bytes, config: dict, out_dir: Path):
    cand = m.patch_cp_live(stock, config)
    cave, code, meta = m.assemble_live_cp(config)
    live_state = bytes(m.LIVE_STATE_BYTES)
    regions = []
    for at, orig, patched in m._live_cp_hooks():
        regions.append({
            'name': 'hook@0x%x' % (sc.BASE + at), 'file_offset': at, 'va': sc.BASE + at, 'length': 4,
            'orig_hex': orig.hex(), 'patched_hex': patched.hex(),
        })
    regions.append({'name': 'cave', 'file_offset': m.CAVE_FILE, 'va': m.CAVE_VA, 'length': m.CAVE_SIZE,
                    'orig_hex': stock[m.CAVE_FILE:m.CAVE_FILE + m.CAVE_SIZE].hex(), 'patched_hex': cave.hex()})
    regions.append({'name': 'live_code', 'file_offset': m.LIVE_CODE_FILE, 'va': m.LIVE_CODE_VA,
                    'length': len(code), 'orig_hex': stock[m.LIVE_CODE_FILE:m.LIVE_CODE_FILE + len(code)].hex(),
                    'patched_hex': code.hex()})
    regions.append({'name': 'live_state', 'file_offset': m.LIVE_STATE_FILE, 'va': m.LIVE_STATE_VA,
                    'length': m.LIVE_STATE_BYTES, 'orig_hex': live_state.hex(), 'patched_hex': live_state.hex()})
    # Replay the regions on the input and require an exact match with the module output.
    replay = bytearray(stock)
    for r in regions:
        assert stock[r['file_offset']:r['file_offset'] + r['length']] == bytes.fromhex(r['orig_hex']), r['name']
        assert cand[r['file_offset']:r['file_offset'] + r['length']] == bytes.fromhex(r['patched_hex']), r['name']
        replay[r['file_offset']:r['file_offset'] + r['length']] = bytes.fromhex(r['patched_hex'])
    assert bytes(replay) == cand
    for r in regions:
        r['orig_sha256'] = sha256(bytes.fromhex(r['orig_hex']))
        r['patched_sha256'] = sha256(bytes.fromhex(r['patched_hex']))
        r['changed_bytes'] = sum(1 for a, b in zip(bytes.fromhex(r['orig_hex']), bytes.fromhex(r['patched_hex'])) if a != b)
    ranges = changed_ranges(stock, cand)

    # ---- UXC relabel (round7: 16-profile description texts) ----------------
    stock_uxc = uxc_inputs(variant)
    uxc_out, uxc_plans = {}, {}
    for name in UXC_NAMES:
        out, plan = build_uxc(stock_uxc[name], name)
        uxc_out[name] = out
        uxc_plans[name] = plan

    info = m.inspect_cp_live(cand)
    reverted = m.patch_cp_live(cand, enabled=False)
    declared = bytearray(len(stock))
    for r in regions:
        declared[r['file_offset']:r['file_offset'] + r['length']] = b'\x01' * r['length']
    outside = [i for i in range(len(stock)) if stock[i] != cand[i] and not declared[i]]
    profile_checks = _profile_table_checks()
    # static-engine inputs are not touched by this module
    checks = {
        'input_sha256_matches': sha256(stock) == VARIANTS[variant]['sha256'],
        'stock_is_not_active': m.active_cp_live(stock) is False,
        'stock_legacy_absent': m.legacy_menu_present(stock) is False,
        'stock_no_live_hooks': m.live_hooks_present(stock) is False,
        'candidate_active': m.active_cp_live(cand) is True,
        'candidate_inspect_ok': info is not None and info['live_code_present'] is True,
        'candidate_gain_order_rgb': info is not None and info.get('gain_rgb_q7') is not None and info.get('gain_rgb_q7') == tuple(info['gain_rgb_q7']),
        'candidate_through_1_no_mat2': info is not None and info.get('through_en') is True and info.get('mat2_en') is False,
        'candidate_matrix_identity': info is not None and tuple(info['matrix2_q8']) == sc.IDENTITY_Q8,
        'candidate_state_boot': (info['state']['temp_idx'], info['state']['color_idx'], info['state']['display'],
                                 info['state']['dirty']) == (4, 7, 8, 0),
        'candidate_state_zero_display_8_firmware_default': info['state']['display'] == 8 and
                                                           info['state']['profile_label_en'] == 'Firmware Default',
        'candidate_differs_from_previous_round2': sha256(cand) != VARIANTS[variant]['previous_live_candidate_sha256'],
        'candidate_differs_from_initial_round7': sha256(cand) != VARIANTS[variant]['initial_round7_candidate_sha256'],
        'candidate_differs_from_old_base': sha256(cand) != VARIANTS[variant]['old_candidate_sha256'],
        'candidate_differs_from_previous_v2a': sha256(cand) != VARIANTS[variant]['previous_v2a_candidate_sha256'],
        'candidate_differs_from_previous_v2b': sha256(cand) != VARIANTS[variant]['previous_v2b_candidate_sha256'],
        'revert_equals_input': reverted == stock,
        'replay_equals_candidate': bytes(replay) == cand,
        'all_changes_inside_declared_regions': not outside,
        'live_code_size_matches_constant': len(code) == m.LIVE_CODE_BYTES,
        'live_state_untouched_zero': bytes.fromhex(regions[-1]['orig_hex']) == bytes(m.LIVE_STATE_BYTES),
        'live_state_stock_zero': not any(stock[m.LIVE_STATE_FILE:m.LIVE_STATE_FILE + m.LIVE_STATE_BYTES]),
        'live_state_page_rw_xn_mmu': (
            m.LIVE_STATE_PAGE_VA == (m.LIVE_STATE_MMU_L2 & ~0xFFF)
            and (((m.LIVE_STATE_MMU_L2 >> 4) & 3) | ((m.LIVE_STATE_MMU_L2 >> 7) & 4)) == m.LIVE_STATE_MMU_AP == 1
            and bool(m.LIVE_STATE_MMU_L2 & 1) is m.LIVE_STATE_MMU_XN is True),
        'state_outside_text_zero_run': m.LIVE_STATE_FILE + m.LIVE_STATE_BYTES <= m.ZERO_RUN_FILE_START,
        'profiles_all_through1_no_mat2_identity': profile_checks['all_16_through1_no_mat2_identity'],
        'uxc_input_sha_matches': all(sha256(stock_uxc[n]) == UXC_STOCK_SHA[n] for n in UXC_NAMES),
        'uxc_new_sha_differs_from_previous_v2b': all(sha256(uxc_out[n]) != UXC_PREVIOUS_SHA[n] for n in UXC_NAMES),
        'uxc_new_sha_differs_from_previous_v2a': all(sha256(uxc_out[n]) != UXC_V2A_SHA[n] for n in UXC_NAMES),
        'uxc_inverse_exact': all(m.invert_uxc(uxc_out[n], uxc_plans[n]) == stock_uxc[n] for n in UXC_NAMES),
        'hunks_outside_regions_unchanged': not outside,
    }
    assert all(checks.values()), [k for k, v in checks.items() if not v]
    manifest = {
        'schema': 'a7cr-screencolor-port/cp-live-candidate/2',
        'variant': variant,
        'round': 7,
        'note': VARIANTS[variant]['note'],
        'upstream': {'repo': 'QAQLeonard/a7c2-tools', 'pr': 123,
                     'head': '3a9b6f9569ddaac17707aec5c056b212c0b30977',
                     'port': 'A7CR CP live engine (round7/v3/live/a7cr_live_cp.py) — round7 V3'},
        'round7_policy': {
            'variant': 'V3',
            'table': 'V3 16-step tint-only ladder (owner mapping 2026-12-24)',
            'gain_order': 'RGB',
            'matrix2': 'disabled (through=1, identity, no FLAG_MAT2)',
            'tint_ladder': 'display 0 = absolute {} (stock pass-through); 1..7 = tint_gm -6..-0.5 '
                           '(green G+6..G+0.5); 8 = BOOT_DEFAULT (firmware default); '
                           '9..15 = tint_gm +0.5..+6 (magenta M+0.5..M+6)',
            'boot_profile_raw': m.BOOT_PROFILE_RAW,
            'default_display': 8,
            'profile0': {'display': 0, 'cfg': {}, 'expected': 'stock neutral pass-through'},
            'profile8': {'display': 8, 'cfg': 'BOOT_DEFAULT', 'expected': 'firmware default (= installed boot preset)'},
            'decisions': ['D1=A: Matrix2 permanently disabled', 'D2=A: Stage1 f2f9b0be is final'],
        },
        'generator': {
            'script': 'round7/v3/live/build_candidate.py',
            'module_sha256': {
                'a7cr_live_cp.py': sha256((HERE / 'a7cr_live_cp.py').read_bytes()),
                'a7cr_sc_common.py': sha256((HERE / 'a7cr_sc_common.py').read_bytes()),
            },
        },
        'config': config,
        'input': {'path': str(VARIANTS[variant]['input'].relative_to(ROOT)), 'size': len(stock), 'sha256': sha256(stock)},
        'output': {'file': 'cpapp-menu.bin', 'size': len(cand), 'sha256': sha256(cand),
                   'old_base_candidate_sha256': VARIANTS[variant]['old_candidate_sha256'],
                   'old_head_candidate_sha256': VARIANTS[variant]['old_head_candidate_sha256'],
                   'previous_round2_candidate_sha256': VARIANTS[variant]['previous_live_candidate_sha256'],
                   'initial_round7_candidate_sha256': VARIANTS[variant]['initial_round7_candidate_sha256'],
                   'previous_v2a_candidate_sha256': VARIANTS[variant]['previous_v2a_candidate_sha256'],
                   'previous_v2b_candidate_sha256': VARIANTS[variant]['previous_v2b_candidate_sha256']},
        'layout': {
            'base_va': hex(sc.BASE), 'address_space': 'VA = file offset + 0x108000 (ARM32 Thumb-2)',
            'cave': {'va': hex(m.CAVE_VA), 'file': hex(m.CAVE_FILE), 'size': m.CAVE_SIZE,
                     'cfg_va': hex(m.CFG_VA), 'cfg_file': hex(m.CFG_FILE)},
            'live_code': {'va': hex(m.LIVE_CODE_VA), 'file': hex(m.LIVE_CODE_FILE), 'size': len(code),
                          'end_va': hex(m.LIVE_CODE_VA + len(code)), 'sha256': sha256(code)},
            'live_state': {'va': hex(m.LIVE_STATE_VA), 'file': hex(m.LIVE_STATE_FILE), 'size': m.LIVE_STATE_BYTES,
                           'end_va': hex(m.LIVE_STATE_VA + m.LIVE_STATE_BYTES),
                           'page_va': hex(m.LIVE_STATE_PAGE_VA), 'page_file': hex(m.LIVE_STATE_PAGE_FILE),
                           'mmu_l1_descriptor': hex(m.LIVE_STATE_MMU_L1),
                           'mmu_l2_descriptor': hex(m.LIVE_STATE_MMU_L2),
                           'mmu_ap': m.LIVE_STATE_MMU_AP, 'mmu_xn': m.LIVE_STATE_MMU_XN,
                           'old_va': '0xc2ffc0', 'old_file': '0xb27fc0',
                           'old_mmu_l2_descriptor': '0xc2f63e', 'old_mmu_ap': 7, 'old_mmu_xn': False},
            'zero_run': {'file_start': hex(m.ZERO_RUN_FILE_START), 'file_end': hex(m.ZERO_RUN_FILE_END),
                         'va_start': hex(m.ZERO_RUN_VA_START), 'va_end': hex(m.ZERO_RUN_VA_END),
                         'borrowed_from_file': hex(m.CAVE_FILE), 'borrowed_to_file': hex(m.ZERO_RUN_FILE_END)},
            'entries': {k: hex(meta[k]) for k in ('compute_va', 'ipc_handler_va', 'rgbgain_handler_va',
                                                   'mat2_gam49_handler_va', 'tick_tail_va', 'temp_table_va', 'profile_table_va')},
        },
        'boot_config_raw': m.encode_boot_config(sc.normalize(config)).hex(),
        'regions': regions,
        'changed_bytes_total': sum(r['changed_bytes'] for r in regions),
        'changed_ranges_count': len(ranges),
        'changed_ranges': ranges,
        'inspect': {k: v for k, v in info.items() if k != 'state'},
        'inspect_state': info['state'],
        'profile_table': [
            {'display': row['display'], 'raw': 15 - row['display'],
             'name_zh': row['name_zh'], 'name_en': row['name_en'], 'cfg': row['cfg'],
             'absolute': bool(row.get('absolute'))}
            for row in m.COLOR_PROFILES
        ],
        'profile_rows': profile_checks['rows'],
        'uxc': {
            'source': str(VARIANTS[variant]['usr_image'].relative_to(ROOT)),
            'files': [
                {'name': name, 'file': 'uxc/' + name, 'sha256': sha256(uxc_out[name]),
                 'size': len(uxc_out[name]), 'before_sha256': sha256(stock_uxc[name]),
                 'before_size': len(stock_uxc[name]),
                 'previous_candidate_sha256': UXC_PREVIOUS_SHA[name],
                 'plan': uxc_plans[name]}
                for name in UXC_NAMES
            ],
            'hunk_count': sum(len(uxc_plans[n]['changes']) for n in UXC_NAMES),
            'note': 'V3 UXC texts: 0x02008777 drops gamma wording; 0x02008778 says mode 0 is stock; '
                    '0x02008790 describes the 16-step V3 tint ladder (0 stock / 8 firmware default / '
                    '1-7 green G+6..G+0.5 / 9-15 magenta M+0.5..M+6)',
        },
        'appFw': {
            'changed': False,
            'candidate_sha256': VARIANTS[variant]['appfw_candidate_sha256'],
            'note': 'AP helper/voice-lock bytes unchanged (round1 live-ap candidate); only the two UXC '
                    'string resources change, so the appFw candidate sha is unchanged.',
        },
        'superseded': {
            'note': 'do not use these as live candidates: V2-B (round7/v2b: 16-step 0.5 tint ladder, '
                    'display 8 = stock), V2-A (round7/v2: 16 contrast/gamma rows) and all older builds '
                    '(round7 P3a, round2 state-reloc, head/base) are superseded by this V3 mapping; '
                    'V2-B and V2-A UXC shas are also superseded',
            'v2b_cpapp_sha256': {
                'studio211': '5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b',
                'golden201': '2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95',
            },
            'v2b_uxc_sha256': {
                'string_english_func_j.uxc': UXC_PREVIOUS_SHA['string_english_func_j.uxc'],
                'string_simplifiedchinese_func_j.uxc': UXC_PREVIOUS_SHA['string_simplifiedchinese_func_j.uxc'],
            },
            'v2a_cpapp_sha256': {
                'studio211': '319411a9cc5b87db79490d563db747ed26dc432716bc5cb6600579b1a80bf9fe',
                'golden201': 'f269fec76c20045571e453724c53798190bff99fae68f14c1372d43b845821cf',
            },
            'v2a_uxc_sha256': {
                'string_english_func_j.uxc': UXC_V2A_SHA['string_english_func_j.uxc'],
                'string_simplifiedchinese_func_j.uxc': UXC_V2A_SHA['string_simplifiedchinese_func_j.uxc'],
            },
            'round2_state_reloc_cpapp_sha256': {
                'studio211': '468a0b571040150c27a59f7131deacc4baa533a3fa71399e449a16c97de38b5e',
                'golden201': '222c78c9414eea842741af44b7809aa55c68e0ef6c4794f9d6be54fb322e462f',
            },
            'round7_initial_sign_swapped_cpapp_sha256': {
                'studio211': 'ecc968bf839ef8160fc1ccfc9224a7dd1aee87841640727d26ea5e119a9263f7',
                'golden201': '657062c4d00eba1161aea0d4a164a2ee18ae781f9cc127525069b89982f6a813',
            },
            'round2_uxc_sha256': dict(UXC_ROUND2_SHA),
            'round1_head_cpapp_sha256': {
                'studio211': '03ca086cbf5b59a8be20faaa8a3fcd6da4c5dc7a4d212b6dc504537f810c67d5',
                'golden201': '0821a6439918246cca7c8244549099344d3e3cf5d655155da386cc2de0d44e94',
            },
            'old_base_legacy_layout_cpapp_sha256': {
                'studio211': '7646342490a9a33b119452196cbc1fd33eef61d7da6a8b1119d79b693143f174',
                'golden201': '7b8394beabb776b28f31784012499d26a6db18648087fc64cfba1ffdd18c11a1',
            },
        },
        'checks': checks,
        'revert': 'patch_cp_live(candidate, enabled=False) restores every region to the input bytes '
                  '(hooks -> original BL words, cave -> zeros, live_code -> zeros, live_state -> zeros).',
        'limitations': [
            'Offline candidate only: not a flashing package, not tested on a camera.',
            'The live code/cave live in the cpapp .text tail zero run (offline MMU replay: 0xC2F000 page AP=7 RO-X, '
            'so executable but not writable); the 64 B state was moved to 0x10C800 on an AP=1 RW-XN page. Both are '
            'offline MMU-replay descriptors, not hardware acceptance: G3 (state write/read-back) is still pending.',
            'AP side (appFw helper/UXC/BK4 defaults) is a separate deliverable; the appFw hash is unchanged, only UXC changed.',
        ],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / 'uxc').mkdir(parents=True, exist_ok=True)
    (out_dir / 'cpapp-menu.bin').write_bytes(cand)
    for name in UXC_NAMES:
        (out_dir / 'uxc' / name).write_bytes(uxc_out[name])
    (out_dir / 'candidate-manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    assert sha256((out_dir / 'cpapp-menu.bin').read_bytes()) == manifest['output']['sha256']
    for name in UXC_NAMES:
        assert sha256((out_dir / 'uxc' / name).read_bytes()) == sha256(uxc_out[name])
    return manifest, cand


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--variant', choices=sorted(VARIANTS) + ['both'], default='both')
    ap.add_argument('--config-json', default=DEFAULT_CONFIG_JSON)
    ap.add_argument('--out-dir', default=None)
    args = ap.parse_args(argv)
    config = json.loads(args.config_json)
    names = sorted(VARIANTS) if args.variant == 'both' else [args.variant]
    for variant in names:
        spec = VARIANTS[variant]
        stock = spec['input'].read_bytes()
        if sha256(stock) != spec['sha256']:
            raise SystemExit('input sha256 mismatch for %s: %s' % (variant, sha256(stock)))
        out_dir = Path(args.out_dir) / variant if args.out_dir else DEFAULT_OUT_DIR / variant
        manifest, cand = build_manifest(variant, stock, config, out_dir)
        print('%s: %s' % (variant, manifest['output']['sha256']))
        print('  changed bytes: %d in %d ranges; regions: %s' % (
            manifest['changed_bytes_total'], manifest['changed_ranges_count'],
            ', '.join('%s(%dB)' % (r['name'], r['length']) for r in manifest['regions'])))
        for f in manifest['uxc']['files']:
            print('  uxc %s: %s (%d B)' % (f['name'], f['sha256'], f['size']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

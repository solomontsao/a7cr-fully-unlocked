"""Build the V4-A S-A artifacts from ap_switch.py (offline, deterministic).

Writes inside this directory only:
  helper.json, patches.json, edits.json, evidence/*
Does NOT write a 100 MB candidate binary; the integrator calls
``ap_switch.apply_switch(rprime)`` (or replays ``patches.json``).
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import ap_switch as sw  # noqa: E402

EVIDENCE = HERE / 'evidence'


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(sw._WS))
    except ValueError:
        return str(path)


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    return obj


def _disasm_helper(helper: bytes, layout: dict):
    from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    rows = []
    for ins in md.disasm(helper, sw.AP_CAVE_VA):
        if ins.address < layout['entry2_va']:
            where = 'entry1'
        elif ins.address < layout['send_va']:
            where = 'entry2'
        else:
            where = 'send'
        rows.append({
            'va': f'0x{ins.address:x}',
            'va_int': ins.address,
            'bytes_hex': ins.bytes.hex(),
            'mnemonic': ins.mnemonic,
            'op_str': ins.op_str,
            'block': where,
        })
    return rows


def _helper_doc(cand: bytes, layout: dict):
    helper = sw.assemble_switch_helper()
    rows = _disasm_helper(helper, layout)
    # V3 CP facts used for the Off proof (read-only; no CP code is modified).
    if str(sw.V3_LIVE_DIR) not in sys.path:
        sys.path.insert(0, str(sw.V3_LIVE_DIR))
    import a7cr_live_cp as cp
    boot = cp.encode_boot_config(None)
    state_off = bytearray(64)
    state_off[5] = min(sw.OFF_TEMP_RAW, 6) ^ cp.BOOT_TEMP_RAW
    state_off[6] = sw.OFF_PROFILE_RAW ^ cp.BOOT_PROFILE_RAW
    state_off[7] = 1
    d_off = cp.decode_live_state(bytes(state_off))
    cfg_off = cp.compute_active_config(None, sw.OFF_TEMP_RAW, sw.OFF_PROFILE_RAW)
    state_on = bytearray(64)
    state_on[5] = 4 ^ cp.BOOT_TEMP_RAW
    state_on[6] = 7 ^ cp.BOOT_PROFILE_RAW
    d_on = cp.decode_live_state(bytes(state_on))
    cfg_on = cp.compute_active_config(None, 4, 7)
    doc = {
        'schema': 'a7cr-v4-sa-switch-helper/v1',
        'name': 'A7CR V4 S-A true master-switch AP helper',
        'va': f'0x{layout["va"]:x}',
        'offset': layout['offset'],
        'offset_hex': f'0x{layout["offset"]:x}',
        'len': layout['len'],
        'sha256': layout['sha256'],
        'cave_size': layout['cave_size'],
        'cave_end': f'0x{layout["cave_end"]:x}',
        'cave_free_bytes': layout['cave_free'],
        'entry1': {
            'va': f'0x{layout["entry1_va"]:x}',
            'va_int': layout['entry1_va'],
            'len': layout['entry1_len'],
            'desc': 'notify tail: attr 0x7d1/0x7d2/0x7d3 -> AP_QUEUE_EVF_TEMP_FN(0,1,0) -> AP_NOTIFY_FN(attr)',
        },
        'entry2': {
            'va': f'0x{layout["entry2_va"]:x}',
            'va_int': layout['entry2_va'],
            'va_hex': f'0x{layout["entry2_va"]:x}',
            'len': layout['entry2_len'],
            'desc': 'sequence thread: bl AP_EVF_TEMP_SEND_FN; onoff getter; A0|temp, B0|profile (Off -> 4, 15)',
        },
        'entry2_va': f'0x{layout["entry2_va"]:x}',
        'entry2_va_hex': f'0x{layout["entry2_va"]:x}',
        'send': {
            'va': f'0x{layout["send_va"]:x}',
            'va_int': layout['send_va'],
            'len': layout['send_len'],
            'desc': '10 B 0x0164 dev=1 frame builder + AP_BB_SEND_FN(key 0x92840747, msg, 10, reply, 12)',
        },
        'old_v3_helper': {
            'len': sw.V3_HELPER_LEN,
            'sha256': sw.V3_HELPER_SHA256,
            'entry2_va': f'0x{sw.V3_ENTRY2_VA:x}',
        },
        'tags': {'temp': '0xa0', 'profile': '0xb0'},
        'off': {
            'temp_raw': sw.OFF_TEMP_RAW,
            'profile_raw': sw.OFF_PROFILE_RAW,
            'temp_tag_value': f'0x{sw.TAG_TEMP | sw.OFF_TEMP_RAW:02x}',
            'profile_tag_value': f'0x{sw.TAG_PROFILE | sw.OFF_PROFILE_RAW:02x}',
            'cp_boot_temp_raw': cp.BOOT_TEMP_RAW,
            'cp_boot_profile_raw': cp.BOOT_PROFILE_RAW,
            'cp_state_byte_5': state_off[5],
            'cp_state_byte_6': state_off[6],
            'decoded_temp_idx': d_off['temp_idx'],
            'decoded_color_idx': d_off['color_idx'],
            'display': d_off['display'],
            'profile_label_en': d_off['profile_label_en'],
            'profile_label_zh': d_off['profile_label_zh'],
            'compute_active_config_hex': cfg_off.hex(),
            'boot_config_hex': boot.hex(),
            'equals_boot_config': cfg_off == boot,
        },
        'on_default': {
            'temp_raw': 4,
            'profile_raw': 7,
            'cp_state_byte_6': state_on[6],
            'decoded_color_idx': d_on['color_idx'],
            'display': d_on['display'],
            'profile_label_en': d_on['profile_label_en'],
            'compute_active_config_hex': cfg_on.hex(),
            'equals_boot_config_for_neutral_boot': cfg_on == boot,
        },
        'hex': helper.hex(),
        'disasm': rows,
        'frame_shape': {
            'bytes': 10,
            'hex_header': '0d2001640a008001',
            'fields': '<HHHHBB (0x200d, 0x0164, 0x000a, 0x8001, dev=1, tag|value&0xf)',
            'bb_key': '0x92840747',
            'reply_bytes': 12,
        },
    }
    return doc


def _patches_doc(rprime: bytes, cand: bytes, layout: dict):
    edits = sw.expected_edits()
    diff_r = sw.diff_summary(rprime, cand)
    diff_s = sw.diff_summary(sw.load_stock(), cand)
    diff_v3 = sw.diff_summary(sw.load_v3_appfw(), cand)
    report = sw.verify_switch(cand)
    doc = {
        'schema': 'a7cr-v4-sa-switch-patches/v1',
        'description': 'V4-A S-A edits relative to the R-prime appFw candidate; equal-length byte replacements in apply order',
        'base': {
            'name': 'R-prime appFw (V3 helper + R-prime menu move)',
            'path': _rel(sw.RPRIME_PATH),
            'sha256': sw.RPRIME_SHA256,
            'size': sw.APFW_SIZE,
        },
        'result': {
            'name': 'S-A switch appFw (R-prime + S-A; no later menu label edits)',
            'sha256': report['sha256'],
            'size': report['size'],
            'state': report['state'],
            'verify_ok': report['ok'],
        },
        'helper': {
            'file': 'helper.json',
            'va': f'0x{layout["va"]:x}',
            'len': layout['len'],
            'sha256': layout['sha256'],
            'entry1_len': layout['entry1_len'],
            'entry2_va': f'0x{layout["entry2_va"]:x}',
            'entry2_len': layout['entry2_len'],
            'send_va': f'0x{layout["send_va"]:x}',
            'cave_end': f'0x{layout["cave_end"]:x}',
            'cave_free_bytes': layout['cave_free'],
        },
        'edits': edits,
        'apply_order': [e['id'] for e in edits],
        'summary': {
            'edit_count': len(edits),
            'diff_vs_rprime': {
                'runs': diff_r['runs'],
                'bytes': diff_r['bytes'],
                'span': 'cave 0x17b07fc..0x17b090c, hook 0x1c11ee0..e8, clamps 0x1c11f00/0x2578868/0x2b2c5f0, sequence site 0x34c6628',
            },
            'diff_vs_stock': {'runs': diff_s['runs'], 'bytes': diff_s['bytes']},
            'diff_vs_v3': {'runs': diff_v3['runs'], 'bytes': diff_v3['bytes']},
            'verify_checks_passed': sum(1 for c in report['checks'] if c['ok']),
            'verify_checks_total': len(report['checks']),
        },
        'invariants': {
            'speech_gate_0x17b07cc': sw.SPEECH_GATE_PATCHED.hex(),
            'clamps_stock': {name: stock.hex() for name, _at, stock, _v3 in sw.CLAMP_SPECS},
            'clamps_v3_before': {name: v3.hex() for name, _at, _stock, v3 in sw.CLAMP_SPECS},
            'notify_hooks': {
                '0x7d1': sw._tail_patch(sw.NOTIFY_0x7D1).hex(),
                '0x7d2': sw._tail_patch(sw.NOTIFY_0x7D2).hex(),
                '0x7d3': sw._tail_patch(sw.NOTIFY_0x7D3).hex(),
            },
            'sequence_site_0x34c6628': {
                'old_rprime_hex': sw._a64_bl(sw.AP_SEQUENCE_SITE, sw.V3_ENTRY2_VA).hex(),
                'new_hex': sw._a64_bl(sw.AP_SEQUENCE_SITE, layout['entry2_va']).hex(),
            },
            'off_values': {'temp_raw': sw.OFF_TEMP_RAW, 'profile_raw': sw.OFF_PROFILE_RAW},
            'tags': {'temp': '0xa0', 'profile': '0xb0'},
            'rprime_menu_signature_preserved': sw.rprime_menu_signature_ok(cand),
        },
        'verify_report': report,
    }
    return doc, diff_r, diff_s, diff_v3


def _edits_doc(patches: dict):
    return {
        'schema': 'a7cr-v4-sa-switch-edits/v1',
        'description': 'same edits as patches.json, relative to R-prime; offsets are file offsets (not VAs)',
        'base_sha256': patches['base']['sha256'],
        'result_sha256': patches['result']['sha256'],
        'edits': patches['edits'],
        'apply_order': patches['apply_order'],
    }


def _inputs_doc():
    items = []
    for name, path, expected_sha in (
        ('rprime', sw.RPRIME_PATH, sw.RPRIME_SHA256),
        ('stock', sw.STOCK_PATH, sw.STOCK_SHA256),
        ('v3_appfw', sw.V3_APPFW_PATH, sw.V3_APPFW_SHA256),
        ('v3_cp', sw.V3_CP_PATH, sw.V3_CP_SHA256),
    ):
        exists = path.exists()
        item = {'name': name, 'path': _rel(path), 'exists': exists}
        if exists:
            data = path.read_bytes()
            item.update({'size': len(data), 'sha256': sw.sha256(data),
                         'expected_sha256': expected_sha,
                         'sha_matches': sw.sha256(data) == expected_sha})
        else:
            item.update({'expected_sha256': expected_sha, 'sha_matches': False})
        items.append(item)
    return {'schema': 'a7cr-v4-sa-switch-inputs/v1', 'inputs': items}


def _site_states_doc(rprime: bytes, cand: bytes):
    stock = sw.load_stock()
    layout = sw.helper_layout()

    def hx(b: bytes, at: int, n: int) -> str:
        return b[at:at + n].hex()

    sites = []
    for attr, at, stock_b in (('0x7d1', sw.NOTIFY_0x7D1, sw.NOTIFY_0x7D1_STOCK),
                              ('0x7d2', sw.NOTIFY_0x7D2, sw.NOTIFY_0x7D2_STOCK),
                              ('0x7d3', sw.NOTIFY_0x7D3, sw.NOTIFY_0x7D3_STOCK)):
        sites.append({'site': f'notify_{attr}', 'offset': f'0x{at:x}', 'len': 8,
                      'stock_hex': stock_b.hex(), 'rprime_hex': hx(rprime, at, 8),
                      'sa_hex': hx(cand, at, 8),
                      'sa_is_b_to_cave_nop': cand[at:at + 8] == sw._tail_patch(at)})
    for name, at, stock_b, v3_b in sw.CLAMP_SPECS:
        sites.append({'site': f'clamp_{name}', 'offset': f'0x{at:x}', 'len': 4,
                      'stock_hex': stock_b.hex(), 'rprime_hex': hx(rprime, at, 4),
                      'sa_hex': hx(cand, at, 4), 'sa_is_stock': cand[at:at + 4] == stock_b})
    sites.append({'site': 'speech_gate', 'offset': f'0x{sw.AP_SPEECH_GATE:x}', 'len': 8,
                  'stock_hex': sw.SPEECH_GATE_STOCK.hex(), 'rprime_hex': hx(rprime, sw.AP_SPEECH_GATE, 8),
                  'sa_hex': hx(cand, sw.AP_SPEECH_GATE, 8),
                  'sa_is_patched': cand[sw.AP_SPEECH_GATE:sw.AP_SPEECH_GATE + 8] == sw.SPEECH_GATE_PATCHED})
    sites.append({'site': 'sequence_site', 'offset': f'0x{sw.AP_SEQUENCE_SITE:x}', 'len': 4,
                  'stock_hex': hx(stock, sw.AP_SEQUENCE_SITE, 4),
                  'rprime_hex': hx(rprime, sw.AP_SEQUENCE_SITE, 4),
                  'sa_hex': hx(cand, sw.AP_SEQUENCE_SITE, 4),
                  'sa_target': f'0x{layout["entry2_va"]:x}',
                  'sa_is_bl_entry2': cand[sw.AP_SEQUENCE_SITE:sw.AP_SEQUENCE_SITE + 4] == sw._a64_bl(sw.AP_SEQUENCE_SITE, layout['entry2_va'])})
    sites.append({'site': 'cave_helper', 'offset': f'0x{sw.AP_CAVE_VA:x}', 'len': layout['len'],
                  'rprime_old_helper_len': sw.V3_HELPER_LEN,
                  'rprime_old_helper_sha256': sw.V3_HELPER_SHA256,
                  'sa_helper_len': layout['len'], 'sa_helper_sha256': layout['sha256'],
                  'sa_exact': cand[sw.AP_CAVE_VA:sw.AP_CAVE_VA + layout['len']] == sw.assemble_switch_helper(),
                  'cave_size': sw.AP_CAVE_SIZE, 'cave_end': f'0x{layout["cave_end"]:x}'})

    context = []
    for at, expected in sw.AP_CONTEXT_STOCK:
        context.append({'offset': f'0x{at:x}', 'len': len(expected), 'expected_hex': expected.hex(),
                        'stock_ok': stock[at:at + len(expected)] == expected,
                        'rprime_ok': rprime[at:at + len(expected)] == expected,
                        'sa_ok': cand[at:at + len(expected)] == expected})
    rprime_sig = []
    for at, expected in sw.RPRIME_MENU_WINDOWS + sw.RPRIME_RELOC_WINDOWS:
        rprime_sig.append({'offset': f'0x{at:x}', 'len': len(expected),
                           'rprime_ok': rprime[at:at + len(expected)] == expected,
                           'sa_ok': cand[at:at + len(expected)] == expected})
    getters = []
    for name, at in (('onoff', sw.AP_GET_ONOFF_FN), ('temp', sw.AP_GET_TEMP_FN), ('profile', sw.AP_GET_PROFILE_FN)):
        getters.append({'name': name, 'va': f'0x{at:x}', 'bytes_hex': hx(stock, at, 12),
                        'rprime_same_as_stock': rprime[at:at + 12] == stock[at:at + 12],
                        'sa_same_as_stock': cand[at:at + 12] == stock[at:at + 12]})
    return {
        'schema': 'a7cr-v4-sa-switch-sites/v1',
        'sites': sites,
        'ap_context_stock': context,
        'rprime_menu_signature': rprime_sig,
        'getters': getters,
        'option_row_0x7d1': {
            'on_row': {'row_start': '0x5a1e250', 'key': '0xbfe', 'option_title_label': '0x0200a024',
                       'option_desc_label': '0x0200877f', 'value': 0, 'attr': '0x7d1',
                       'meaning': 'value 0 = On (Sony label On / "Reads out text...")'},
            'off_row': {'row_start': '0x5a1e308', 'key': '0xbff', 'option_title_label': '0x0200a00f',
                        'option_desc_label': '0x0200877e', 'value': 1, 'attr': '0x7d1',
                        'meaning': 'value 1 = Off (Sony label Off / "Does not perform screen reading.")'},
            'evidence_offsets': {'value_word_at': '0x5a1e2b4 / 0x5a1e36c', 'attr_word_at': '0x5a1e2b8 / 0x5a1e370'},
        },
    }


def _cp_proof_doc(cand: bytes):
    if str(sw.V3_LIVE_DIR) not in sys.path:
        sys.path.insert(0, str(sw.V3_LIVE_DIR))
    import a7cr_live_cp as cp
    from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
    v3_cp = sw.load_v3_cp()
    boot = cp.encode_boot_config(None)
    # simulate the CP IPC handler's raw -> state mapping for Off (raw 4 / raw 15)
    state_off = bytearray(64)
    state_off[5] = min(sw.OFF_TEMP_RAW, 6) ^ cp.BOOT_TEMP_RAW
    state_off[6] = sw.OFF_PROFILE_RAW ^ cp.BOOT_PROFILE_RAW
    state_off[7] = 1
    d_off = cp.decode_live_state(bytes(state_off))
    cfg_off = cp.compute_active_config(None, sw.OFF_TEMP_RAW, sw.OFF_PROFILE_RAW)
    cfg_boot = cp.encode_boot_config(None)
    # On default (temp 4 / raw 7)
    state_on = bytearray(64)
    state_on[5] = 4 ^ cp.BOOT_TEMP_RAW
    state_on[6] = 7 ^ cp.BOOT_PROFILE_RAW
    d_on = cp.decode_live_state(bytes(state_on))
    cfg_on = cp.compute_active_config(None, 4, 7)
    # old S-A raw 8 (must NOT be neutral)
    state_8 = bytearray(64)
    state_8[5] = 4 ^ cp.BOOT_TEMP_RAW
    state_8[6] = 8 ^ cp.BOOT_PROFILE_RAW
    d_8 = cp.decode_live_state(bytes(state_8))
    cfg_8 = cp.compute_active_config(None, 4, 8)
    # raw profile -> display table (CP handler: state[6] = raw ^ 7; decode color_idx = raw)
    table = []
    for raw in range(16):
        st = bytearray(64)
        st[6] = raw ^ cp.BOOT_PROFILE_RAW
        d = cp.decode_live_state(bytes(st))
        table.append({'raw': raw, 'state_byte_6': raw ^ cp.BOOT_PROFILE_RAW,
                      'decoded_color_idx': d['color_idx'], 'display': d['display'],
                      'label_en': d['profile_label_en'], 'label_zh': d['profile_label_zh']})
    # CP candidate: embedded live code == generator output; IPC handler disasm.
    cave, code, meta = cp.assemble_live_cp(None)
    embedded_code_ok = v3_cp[cp.LIVE_CODE_FILE:cp.LIVE_CODE_FILE + len(code)] == code
    embedded_cave_ok = v3_cp[cp.CAVE_FILE:cp.CAVE_FILE + len(cave)] == cave
    off = meta['ipc_handler_va'] - meta['live_code_va']
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    ipc_disasm = []
    for ins in md.disasm(code[off:off + 0x64], meta['ipc_handler_va']):
        ipc_disasm.append({'va': f'0x{ins.address:x}', 'bytes_hex': ins.bytes.hex(),
                           'mnemonic': ins.mnemonic, 'op_str': ins.op_str})
    doc = {
        'schema': 'a7cr-v4-sa-switch-cp-proof/v1',
        'cp_module': _rel(sw.V3_LIVE_DIR / 'a7cr_live_cp.py'),
        'cp_candidate': {'path': _rel(sw.V3_CP_PATH), 'sha256': sw.V3_CP_SHA256, 'size': len(v3_cp),
                         'active_cp_live': bool(cp.active_cp_live(v3_cp)),
                         'embedded_live_code_matches': bool(embedded_code_ok),
                         'embedded_cave_matches': bool(embedded_cave_ok)},
        'constants': {'BOOT_TEMP_RAW': cp.BOOT_TEMP_RAW, 'BOOT_PROFILE_RAW': cp.BOOT_PROFILE_RAW,
                      'TAG_TEMP': cp.TAG_TEMP, 'TAG_PROFILE': cp.TAG_PROFILE,
                      'OFF_TEMP_RAW': sw.OFF_TEMP_RAW, 'OFF_PROFILE_RAW': sw.OFF_PROFILE_RAW,
                      'off_temp_tag_value': f'0x{sw.TAG_TEMP | sw.OFF_TEMP_RAW:02x}',
                      'off_profile_tag_value': f'0x{sw.TAG_PROFILE | sw.OFF_PROFILE_RAW:02x}'},
        'cp_handler_raw_to_state': {
            'temp': 'state[5] = min(raw_temp & 0xf, 6) ^ BOOT_TEMP_RAW (4)',
            'profile': 'state[6] = (raw_profile & 0xf) ^ BOOT_PROFILE_RAW (7)',
            'dirty': 'state[7] = 1 when changed',
            'code_checks': {
                'tmp_ldrb_dev_off02': code[off + 0x02:off + 0x04].hex(),
                'tmp_ldrb_value_off08': code[off + 0x08:off + 0x0a].hex(),
                'tmp_eor_r3_4_off2a': code[off + 0x2a:off + 0x2e].hex(),
                'tmp_eor_r3_7_off34': code[off + 0x34:off + 0x38].hex(),
                'tmp_strb_state5_off30': code[off + 0x30:off + 0x32].hex(),
                'tmp_strb_state6_off3a': code[off + 0x3a:off + 0x3c].hex(),
            },
            'ipc_handler_va': f'0x{meta["ipc_handler_va"]:x}',
            'ipc_handler_file': f'0x{meta["live_code_file"] + off:x}',
        },
        'off_4_15': {
            'ap_frames': {'temp': f'0x{sw.TAG_TEMP | sw.OFF_TEMP_RAW:02x}', 'profile': f'0x{sw.TAG_PROFILE | sw.OFF_PROFILE_RAW:02x}'},
            'state_bytes_5_6_7': list(state_off[5:8]),
            'decode': d_off,
            'compute_active_config_hex': cfg_off.hex(),
            'boot_config_hex': boot.hex(),
            'equals_boot_config': cfg_off == boot,
            'equals_encode_boot_config': cfg_off == cfg_boot,
            'neutral': True,
        },
        'on_default_4_7': {
            'ap_frames': {'temp': '0xa4', 'profile': '0xb7'},
            'state_bytes_5_6_7': list(state_on[5:8]),
            'decode': d_on,
            'compute_active_config_hex': cfg_on.hex(),
            'equals_boot_config_for_neutral_boot': cfg_on == boot,
            'display': d_on['display'],
        },
        'old_sa_raw_8_not_neutral': {
            'state_bytes_5_6_7': list(state_8[5:8]),
            'decode': d_8,
            'compute_active_config_hex': cfg_8.hex(),
            'equals_boot_config': cfg_8 == boot,
            'note': 'raw profile 8 under V3 CP decodes to color_idx 8 -> display 7 (G+0.5), not neutral; S-A Off must send raw 15.',
        },
        'raw_profile_to_display': table,
        'ipc_handler_disasm': ipc_disasm,
        'source_refs': {
            'a7cr_live_cp.py': {
                'BOOT_TEMP_RAW': 'L201', 'BOOT_PROFILE_RAW': 'L202',
                'COLOR_PROFILES_display0': 'L240', 'COLOR_PROFILES_display8': 'L248',
                'compute_active_config': 'L389-L399', 'encode_live_state': 'L409-L419',
                'decode_live_state': 'L422-L445', 'ipc_handler_codegen': 'L612-L675',
            },
        },
    }
    return doc, ipc_disasm


def _state_machine_doc():
    stock = sw.load_stock()
    v3 = sw.load_v3_appfw()
    rprime = sw.load_rprime()
    cand = sw.apply_switch(rprime)
    cases = []

    def add(name, data):
        rep = sw.verify_switch(data)
        cases.append({'case': name, 'state': rep['state'], 'verify_ok': rep['ok'],
                      'failed': rep['failed']})

    add('stock', stock)
    add('v3', v3)
    add('rprime', rprime)
    add('sa', cand)

    def mut(data, at, repl):
        b = bytearray(data)
        b[at:at + len(repl)] = repl
        return bytes(b)

    add('rprime_clampA_restored_only', mut(rprime, sw.CLAMP_A_SITE, bytes.fromhex('f303002a')))
    add('sa_0x7d1_tail_stock', mut(cand, sw.NOTIFY_0x7D1, sw.NOTIFY_0x7D1_STOCK))
    add('sa_clampB_v3', mut(cand, sw.CLAMP_B_SITE, bytes.fromhex('33008052')))
    add('sa_seq_old_entry2', mut(cand, sw.AP_SEQUENCE_SITE, sw._a64_bl(sw.AP_SEQUENCE_SITE, sw.V3_ENTRY2_VA)))
    add('sa_helper_corrupt', mut(cand, sw.AP_CAVE_VA + 3, bytes([cand[sw.AP_CAVE_VA + 3] ^ 0xFF])))
    add('sa_gate_stock', mut(cand, sw.AP_SPEECH_GATE, sw.SPEECH_GATE_STOCK))
    add('empty', b'')

    # voice-locked baseline (gate patched + 3 clamps V3) for classification.
    vl = bytearray(stock)
    vl[sw.AP_SPEECH_GATE:sw.AP_SPEECH_GATE + 8] = sw.SPEECH_GATE_PATCHED
    for _n, at, _stock_b, v3_b in sw.CLAMP_SPECS:
        vl[at:at + 4] = v3_b
    add('voice_locked_baseline', bytes(vl))

    # strict/non-strict input validation matrix
    validation = []
    for name, data, strict in (
        ('rprime', rprime, True), ('rprime', rprime, False),
        ('stock', stock, True), ('v3', v3, True), ('sa', cand, True),
    ):
        try:
            info = sw.validate_rprime(data, strict=strict)
            validation.append({'input': name, 'strict': strict, 'accepted': True, 'sha256': info['sha256']})
        except ValueError as exc:
            validation.append({'input': name, 'strict': strict, 'accepted': False, 'error': str(exc)})
    return {'schema': 'a7cr-v4-sa-switch-state-machine/v1', 'cases': cases, 'input_validation': validation}


def _clamp_disasm_doc():
    from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    stock = sw.load_stock()
    rprime = sw.load_rprime()
    cand = sw.apply_switch(rprime)
    out = []
    for name, at, stock_b, v3_b in sw.CLAMP_SPECS:
        rows = {'clamp': name, 'offset': f'0x{at:x}', 'stock': [], 'rprime': [], 'sa': []}
        for label, img in (('stock', stock), ('rprime', rprime), ('sa', cand)):
            for ins in md.disasm(img[at:at + 4], at):
                rows[label].append({'bytes_hex': ins.bytes.hex(), 'mnemonic': ins.mnemonic, 'op_str': ins.op_str})
        out.append(rows)
    # tail/sequence site disasm around the edits
    extra = []
    for name, at, n in (('0x7d1 tail', sw.NOTIFY_0x7D1, 8), ('0x7d2 tail', sw.NOTIFY_0x7D2, 8),
                        ('0x7d3 tail', sw.NOTIFY_0x7D3, 8), ('sequence site', sw.AP_SEQUENCE_SITE, 4)):
        row = {'site': name, 'offset': f'0x{at:x}', 'stock': [], 'rprime': [], 'sa': []}
        for label, img in (('stock', stock), ('rprime', rprime), ('sa', cand)):
            for ins in md.disasm(img[at:at + n], at):
                row[label].append({'bytes_hex': ins.bytes.hex(), 'mnemonic': ins.mnemonic, 'op_str': ins.op_str})
        extra.append(row)
    return {'schema': 'a7cr-v4-sa-switch-clamp-disasm/v1', 'clamps': out, 'sites': extra}


def _write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding='utf-8')


def build_all():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    rprime = sw.load_rprime()
    stock = sw.load_stock()
    cand = sw.apply_switch(rprime)
    layout = sw.helper_layout()
    report = sw.verify_switch(cand)
    assert report['ok'] and report['state'] == 'switch'
    assert report['sha256'] == sw.SA_CANDIDATE_SHA256

    # helper.json
    helper_doc = _helper_doc(cand, layout)
    _write_json(HERE / 'helper.json', helper_doc)

    # patches.json + edits.json
    patches, diff_r, diff_s, diff_v3 = _patches_doc(rprime, cand, layout)
    _write_json(HERE / 'patches.json', patches)
    _write_json(HERE / 'edits.json', _edits_doc(patches))

    # evidence
    _write_json(EVIDENCE / 'inputs.json', _inputs_doc())
    _write_json(EVIDENCE / 'sa_candidate.json', {
        'schema': 'a7cr-v4-sa-switch-candidate/v1',
        'input': {'path': _rel(sw.RPRIME_PATH), 'sha256': sw.RPRIME_SHA256, 'size': sw.APFW_SIZE},
        'output': {'sha256': report['sha256'], 'size': report['size'], 'state': report['state']},
        'verify': report,
        'candidate_bytes_written': False,
        'note': 'apply_switch(R-prime) is pure; no 100 MB candidate is stored in this directory',
    })
    _write_json(EVIDENCE / 'diff_vs_rprime.json', {
        'schema': 'a7cr-v4-sa-switch-diff/v1', 'base': 'R-prime', 'target': 'S-A',
        'base_sha256': sw.RPRIME_SHA256, 'target_sha256': report['sha256'],
        'runs': diff_r['runs'], 'bytes': diff_r['bytes'], 'items': diff_r['items'],
    })
    _write_json(EVIDENCE / 'diff_vs_stock.json', {
        'schema': 'a7cr-v4-sa-switch-diff/v1', 'base': 'stock', 'target': 'S-A',
        'base_sha256': sw.STOCK_SHA256, 'target_sha256': report['sha256'],
        'runs': diff_s['runs'], 'bytes': diff_s['bytes'], 'items': diff_s['items'],
    })
    _write_json(EVIDENCE / 'diff_vs_v3.json', {
        'schema': 'a7cr-v4-sa-switch-diff/v1', 'base': 'V3', 'target': 'S-A',
        'base_sha256': sw.V3_APPFW_SHA256, 'target_sha256': report['sha256'],
        'runs': diff_v3['runs'], 'bytes': diff_v3['bytes'], 'items': diff_v3['items'],
    })
    _write_json(EVIDENCE / 'sites.json', _site_states_doc(rprime, cand))
    _write_json(EVIDENCE / 'state_machine.json', _state_machine_doc())
    _write_json(EVIDENCE / 'clamp_disasm.json', _clamp_disasm_doc())

    # helper disasm text
    lines = [f"S-A helper @ 0x{layout['va']:x}  len={layout['len']}  sha256={layout['sha256']}",
             f"Entry1 0x{layout['entry1_va']:x}..+{layout['entry1_len']}  Entry2 0x{layout['entry2_va']:x}..+{layout['entry2_len']}  send 0x{layout['send_va']:x}..+{layout['send_len']}",
             f"cave 0x{sw.AP_CAVE_VA:x}..0x{sw.AP_CAVE_VA + sw.AP_CAVE_SIZE:x} (free {layout['cave_free']} B)", '']
    block = None
    for row in helper_doc['disasm']:
        if row['block'] != block:
            block = row['block']
            lines.append(f'--- {block} ---')
        lines.append(f"{row['va']}: {row['bytes_hex']:8s} {row['mnemonic']:7s} {row['op_str']}")
    _write_text(EVIDENCE / 'helper_disasm.txt', '\n'.join(lines) + '\n')

    # CP proof + handler disasm
    cp_doc, ipc_disasm = _cp_proof_doc(cand)
    _write_json(EVIDENCE / 'cp_neutral_proof.json', cp_doc)
    cp_lines = [f"V3 CP candidate {sw.V3_CP_SHA256} active={cp_doc['cp_candidate']['active_cp_live']}",
                f"IPC handler VA 0x{cp_doc['cp_handler_raw_to_state']['ipc_handler_va'][2:]} "
                f"file {cp_doc['cp_handler_raw_to_state']['ipc_handler_file']}",
                f"BOOT_TEMP_RAW={cp_doc['constants']['BOOT_TEMP_RAW']} BOOT_PROFILE_RAW={cp_doc['constants']['BOOT_PROFILE_RAW']}",
                'Off frames: temp=0xA4 (raw 4), profile=0xBF (raw 15) -> state[5]=0, state[6]=8 -> display 0 (Stock Neutral)',
                f"compute_active_config(None,4,15) == encode_boot_config(None): {cp_doc['off_4_15']['equals_boot_config']}",
                f"old raw 8 -> display {cp_doc['old_sa_raw_8_not_neutral']['decode']['display']} (not neutral)",
                '', '--- IPC handler (Thumb) ---']
    for ins in ipc_disasm:
        cp_lines.append(f"{ins['va']}: {ins['bytes_hex']:10s} {ins['mnemonic']:8s} {ins['op_str']}")
    _write_text(EVIDENCE / 'cp_ipc_handler_disasm.txt', '\n'.join(cp_lines) + '\n')

    # summary.json (small, report-friendly)
    _write_json(EVIDENCE / 'summary.json', {
        'schema': 'a7cr-v4-sa-switch-summary/v1',
        'inputs': {'rprime_sha256': sw.RPRIME_SHA256, 'stock_sha256': sw.STOCK_SHA256,
                   'v3_appfw_sha256': sw.V3_APPFW_SHA256, 'v3_cp_sha256': sw.V3_CP_SHA256},
        'helper': {'len': layout['len'], 'sha256': layout['sha256'],
                   'entry1_len': layout['entry1_len'],
                   'entry2_va': f'0x{layout["entry2_va"]:x}',
                   'entry2_len': layout['entry2_len'],
                   'send_va': f'0x{layout["send_va"]:x}',
                   'cave_end': f'0x{layout["cave_end"]:x}', 'cave_free': layout['cave_free']},
        'sa_candidate_sha256': report['sha256'],
        'sa_candidate_size': report['size'],
        'verify': {'ok': report['ok'], 'state': report['state'],
                   'checks_ok': sum(1 for c in report['checks'] if c['ok']),
                   'checks_total': len(report['checks']), 'failed': report['failed']},
        'diff_vs_rprime': {'runs': diff_r['runs'], 'bytes': diff_r['bytes']},
        'diff_vs_stock': {'runs': diff_s['runs'], 'bytes': diff_s['bytes']},
        'diff_vs_v3': {'runs': diff_v3['runs'], 'bytes': diff_v3['bytes']},
        'edits': [{'id': e['id'], 'offset': e['offset_hex'], 'old_len': e['old_len'], 'new_len': e['new_len']} for e in patches['edits']],
        'off': {'temp_raw': sw.OFF_TEMP_RAW, 'profile_raw': sw.OFF_PROFILE_RAW,
                'frames': ['0xa4', '0xbf'], 'display': 0, 'profile_en': 'Stock Neutral', 'profile_zh': '原厂直通',
                'compute_active_config_hex': cp_doc['off_4_15']['compute_active_config_hex'],
                'equals_boot_config': cp_doc['off_4_15']['equals_boot_config']},
        'on_default': {'temp_raw': 4, 'profile_raw': 7, 'display': 8,
                       'compute_active_config_hex': cp_doc['on_default_4_7']['compute_active_config_hex']},
    })

    _write_text(EVIDENCE / 'commands.txt', '\n'.join([
        'cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/ap-switch"',
        '/usr/local/bin/python3 run_tests.py      # build artifacts -> tests -> SHA256SUMS -> shasum -c',
        '/usr/local/bin/python3 build_switch.py    # artifacts only',
        '/usr/local/bin/python3 -m unittest -v test_ap_switch_logic test_ap_switch_unicorn',
        'python3 -c "import ap_switch as s; open(\\"/tmp/sa.so\\",\\"wb\\").write(s.apply_switch(s.load_rprime()))"',
        'shasum -a 256 -c SHA256SUMS',
    ]) + '\n')

    # sanity: replay patches
    out = bytearray(rprime)
    for edit in patches['edits']:
        at = edit['offset']
        old = bytes.fromhex(edit['old_hex'])
        new = bytes.fromhex(edit['new_hex'])
        assert bytes(out[at:at + len(old)]) == old, edit['id']
        out[at:at + len(new)] = new
    assert bytes(out) == cand, 'patch table replay differs from apply_switch'
    print(f'helper: len={layout["len"]} sha256={layout["sha256"]} entry2_va=0x{layout["entry2_va"]:x} cave_end=0x{layout["cave_end"]:x}')
    print(f'S-A candidate: sha256={report["sha256"]} size={report["size"]} verify={report["ok"]} ({sum(1 for c in report["checks"] if c["ok"])}/{len(report["checks"])} checks)')
    print(f'diff vs R-prime: {diff_r["runs"]} runs / {diff_r["bytes"]} B; vs stock: {diff_s["runs"]} runs / {diff_s["bytes"]} B; vs V3: {diff_v3["runs"]} runs / {diff_v3["bytes"]} B')
    print(f'edits: {len(patches["edits"])} -> {[e["id"] for e in patches["edits"]]}')
    print('patches replay == apply_switch: OK')
    return 0


if __name__ == '__main__':
    raise SystemExit(build_all())

"""A7CR (ILCE-7CR) real-time in-camera Sony menu — CP live engine, round7 V3.

Port of the **CP side** of PR #123 ``screencolormenu.py`` @ 3a9b6f95 onto the
A7CR anchors (2.01 golden == Studio 2.11).  The AP side (AArch64 helper,
notify tails, viewfinder-colour sequence, voice lock) is a separate module in
``port/live-ap/``; this module never touches appFw.so.

**Round7 V3 (2026-12-24 owner mapping) semantics** — built on the round5 config
layer (``round5/engine/a7cr_screencolor.py``):

* gain order is **(R, G, B)**: TEMP_STEPS packs ``(r, g, b)``,
  ``compute_active_config`` multiplies by ``(tr, tg, tb)`` and ``_preset_with``
  applies the tint to ``(r, g, b)``;
* **Matrix2 is permanently disabled**: no saturation / hue anywhere, every row
  is identity matrix + through=1 with no ``FLAG_MAT2``; ``a7cr_sc_common``
  rejects saturation / hue / non-identity matrices with
  ``ValueError(MAT2_UNSUPPORTED)``;
* COLOR_PROFILES is the **V3 16-step tint-only ladder** (owner table, 2026-12-24):
  **display 0 = stock pass-through (absolute {})**, 1..7 = G+6..G+0.5
  (``tint_gm`` -6..-0.5), **display 8 = firmware default (BOOT_DEFAULT)**, 9..15 =
  M+0.5..M+6 (``tint_gm`` +0.5..+6); no gamma/contrast/gain rows remain;
* **BOOT_PROFILE_RAW = 7**: the idle (zero) live state decodes to
  ``color_idx 7 -> display 15-7 = 8 = firmware default``, so an untouched
  camera boots into the installed boot preset (with the neutral default config
  that is the same look as Sony's original firmware).
* UXC labels (0x02008777, 0x02008778, 0x02008790, ...) describe the V3 tint
  ladder and point "stock" at mode 0 / "firmware default" at mode 8 (no gamma /
  saturation wording), so the relabelled UXC has a new SHA-256 and a new size.

What changed against the earlier A7CR port (which followed upstream 3294785f)
------------------------------------------------------------------------------
* The in-camera menu no longer hooks the LCD panel-colour handler
  (A7CR 0x6d3dcc -> 0x1f8e5c).  Upstream showed that message 0x0164 never
  reaches that handler, so that layout is now called **legacy**: it is only
  *detected* (``legacy_menu_present``) and rejected (``active_cp_live``).
* The engine now hooks the **only** call that forwards message 0x0164:
  A7CR file 0xBC5EA (VA 0x1c45ea), ``bl 0x1ce698``.  The handler claims only
  LCD (dev == 1) values tagged 0xA_ (temperature) / 0xB_ (profile), compares
  the old selection first (unchanged -> answer without dirty), and refuses to
  raise the refresh request unless Sony's LCD-active state reads 1
  (``VPH_SLOT0_ACTIVE_VA`` 0x02269e9c).  Claimed messages return into Sony's
  own "answer 0x1164 with status r5 = 0, then free the message" path at
  hook + 4 + 0x12 = 0x1c4600; everything else is tail-called to 0x1ce698
  with the message untouched.
* Refresh tick tail: the tick's last ``bl`` at A7CR file 0xADA6FA (VA 0xbe26fa,
  ``bl 0xbe2d2a``) is replaced by a stub that calls the original, clears the
  refresh request itself (``str r6, [r5]``), then — only for slot 0 with
  dirty == 1 — marks dirty 2 and re-raises request = 1, returning past the
  tick's own ``str r6, [r5]``.
* gain/mat2 branches guard with ``cmp #2 / bhs`` (the slot->hw_ch table is
  only defined for ch 0..1), Matrix2 is committed through ``VPH_SET_MAT2``
  first and the gains are recomputed only when ``was_dirty``; dirty is cleared
  before ``compute_active``.
* TEMP_STEPS (+-2.5 A-B per step), COLOR_PROFILES (V3: display 0 = stock
  pass-through, 1..7 green G+6..G+0.5, 8 = firmware default, 9..15 magenta
  M+0.5..M+6; no gamma/contrast rows),
  GAMMA_STEP, _clamp_gain, _preset_with, _encode_profile_entry,
  encode_lookup_tables(boot_norm), inspect rebuild of the whole live code from
  the installed 28 B cfg.

A7CR placement (no A7_FIXED on this model: upstream's ``LIVE_CODE_VA`` /
``LIVE_STATE_VA`` are inside A7_FIXED on A7C2).  The code stays in the cpapp
``.text`` tail zero run, file 0xB27237..0xB28000 = VA 0xC2F237..0xC30000; the
64 B live state was relocated in round 2 to a writable page at VA 0x10C800
(file 0x4800; MMU replay: L2 0x10C41F, AP=1 RW / XN=1) because the original
0xC2FFC0 placement sat in the 0xC2F000 code page (L2 0xC2F63E, AP=7 RO-X)::

    VA 0xC2F3E0 .. 0xC2F490  (176 B)  cave: 4 veneers + nop + 28 B boot cfg (shared with the static engine)
    VA 0xC2F4E0 .. +N                LIVE_CODE_VA   live engine (code + lookup tables)
    VA 0x10C800 .. 0x10C840  (0x40 B) LIVE_STATE_VA  live state (zero == boot state, RW-XN page)

The zero run is zero in stock cpapp; ``active_cp_live`` verifies that the whole
borrowed range is zero on a stock image (``_live_stock_guard``).  The state
block is in the image as zeros too (both 2.01 golden and Studio 2.11), so
"zero = boot state" holds without the A7C2 boot copier (reloaded from NOR on
every cold CP start) — see REPORT.md and round2/state-reloc/REPORT.md.
"""

from __future__ import annotations

import struct

try:  # package import (tests) or flat module import (scripts)
    from . import a7cr_sc_common as screencolor
except ImportError:  # pragma: no cover - exercised by direct scripts
    import a7cr_sc_common as screencolor


# ---------------------------------------------------------------------------
# A7CR CP placement (relocated from A7C2's A7_FIXED)
# ---------------------------------------------------------------------------

CAVE_VA = screencolor.CAVE_VA          # 0xC2F3E0 (same address as A7C2)
CAVE_FILE = screencolor.CAVE_FILE      # 0xB273E0
CAVE_SIZE = screencolor.CAVE_SIZE      # 176
CFG_VA = screencolor.CFG_VA            # 0xC2F474
CFG_FILE = screencolor.CFG_FILE        # 0xB27474
CFG_SIZE = screencolor.CFG_SIZE        # 28

# PR placed the engine at A7_FIXED CODE_START + 0x2000.  A7CR has no fixed
# region; the engine goes 0x100 bytes after the (shared) 176 B cave so a static
# candidate (cave..cave+176) never overlaps it.
LIVE_CODE_OFFSET = 0x100
LIVE_CODE_VA = CAVE_VA + LIVE_CODE_OFFSET        # 0xC2F4E0
LIVE_CODE_FILE = LIVE_CODE_VA - screencolor.BASE  # 0xB274E0
LIVE_CODE_BYTES = 1044                           # exact assemble_live_cp() output size (0x414, see REPORT.md)

# The 0x40 B live state (PR: inside the 4 KiB STATE_START page zeroed by the
# boot copier).  Round 2 relocated it OUT of the .text tail zero run to
# 0x10C800 (file 0x4800), a 64 B zero block in both stock images on a page
# the boot+Main MMU replay describes as AP=1 (RW) / XN=1 (L2 0x10C41F).  The
# old placement 0xC2FFC0 shared the code page L2 0xC2F63E = AP=7 (RO) / XN=0,
# where the engine's own stores (dirty/temp/profile) would fault.
LIVE_STATE_VA = 0x10C800
LIVE_STATE_FILE = LIVE_STATE_VA - screencolor.BASE  # 0x4800
LIVE_STATE_BYTES = 0x40
LIVE_STATE_PAGE_VA = LIVE_STATE_VA & ~0xFFF          # 0x10C000
LIVE_STATE_PAGE_FILE = LIVE_STATE_FILE & ~0xFFF      # 0x4000
# Software page descriptor read from the boot+Main MMU replay (same on 2.01
# golden and Studio 2.11): l1_base = *(0x1A92AF4) = 0x1B88000,
# L1[0x10C000 >> 20] = 0x1B8C011, L2[(0x10C000 >> 12) & 0xFF] = 0x10C41F.
# AP = ((l2 >> 4) & 3) | ((l2 >> 7) & 4) = 1; XN = l2 & 1 = 1.
# Evidence: round2/unlocked/evidence/mmu-replay-201-attempt.json; re-run on the
# relocated candidates in round2/state-reloc/evidence/mmu-replay-201-state-reloc.json.
LIVE_STATE_MMU_L1 = 0x1B8C011
LIVE_STATE_MMU_L2 = 0x10C41F
LIVE_STATE_MMU_AP = 1
LIVE_STATE_MMU_XN = True

# The enclosing .text-tail zero run (file, then VA = file + 0x108000), for
# guards/tests.  It holds the cave and the live code; the state is NOT in it.
ZERO_RUN_FILE_START = 0xB27237
ZERO_RUN_FILE_END = 0xB28000
ZERO_RUN_VA_START = ZERO_RUN_FILE_START + screencolor.BASE   # 0xC2F237
ZERO_RUN_VA_END = ZERO_RUN_FILE_END + screencolor.BASE       # 0xC30000
assert CAVE_FILE >= ZERO_RUN_FILE_START
assert LIVE_CODE_FILE + LIVE_CODE_BYTES <= ZERO_RUN_FILE_END
assert LIVE_STATE_FILE + LIVE_STATE_BYTES <= ZERO_RUN_FILE_START  # state is outside the zero run
assert LIVE_STATE_VA % 16 == 0
assert LIVE_STATE_PAGE_VA == 0x10C000 and LIVE_STATE_PAGE_VA == (LIVE_STATE_MMU_L2 & ~0xFFF)
assert (((LIVE_STATE_MMU_L2 >> 4) & 3) | ((LIVE_STATE_MMU_L2 >> 7) & 4)) == LIVE_STATE_MMU_AP == 1
assert bool(LIVE_STATE_MMU_L2 & 1) is LIVE_STATE_MMU_XN is True
assert (LIVE_CODE_VA & ~0xFFF) != LIVE_STATE_PAGE_VA  # code: RO-X page; state: RW-XN page

FLAG_LIVE_MAGIC = 0xB0
# Value-byte tags in the 0x0164 payload; untagged values are Sony's own.
TAG_TEMP = 0xA0
TAG_PROFILE = 0xB0

# ---------------------------------------------------------------------------
# CP hook sites and A7CR targets (head layout, re-anchored)
# ---------------------------------------------------------------------------

CP_BASE = screencolor.BASE
# 0x0164's only forwarder: bl 0x1ce698 (r0 = message; dev at +8, value at +9).
CP_IPC_HOOK_FILE = 0xBC5EA                       # VA 0x1c45ea
CP_IPC_ORIG_BL = bytes.fromhex('0af055f8')
CP_IPC_TARGET = 0x1CE698
# hook + 4 + 0x12 = 0x1c4600: `ldr r2,[r4]; ldr.w r0,[r8,#0xc]; mov r1,r5;
# bl 0x69cd9c; b 0x1c46da` — Sony's own answer path for this message class.
CP_IPC_REPLY_OFFSET = 0x12
# The earlier A7CR port hooked the LCD panel-colour handler 0x6d3dcc instead.
# Message 0x0164 never gets there, so its menu had no effect (upstream "legacy").
CP_LEGACY_IPC_HOOK_FILE = 0x5CBDCC               # VA 0x6d3dcc, bl 0x1f8e5c
CP_LEGACY_IPC_ORIG_BL = bytes.fromhex('25f746f0')
# Last call of the per-slot refresh tick 0xbe26c0 (r0 = r4 = slot). The tick
# clears the refresh request right after it, so a selection that arrives while
# a refresh runs would be lost without the rewritten tail.
CP_TICK_HOOK_FILE = 0xADA6FA                     # VA 0xbe26fa
CP_TICK_ORIG_BL = bytes.fromhex('00f016fb')      # bl 0xbe2d2a
CP_TICK_TARGET = 0xBE2D2A
# *(0x0229ba30 + 0*0xe8 + 0xc0), polled by tick 0xbe26c0(0).
VPH_SLOT0_DIRTY_VA = 0x0229BAF0
# Sony's 0xbca860(slot) commits *(0x02269e94 + slot*0xa8 + 0xc) into +8 on each
# mode change; 0xbca08e zeroes it.  0xbca058(0) analog: getter 0xbcaeb2 above.
VPH_SLOT0_ACTIVE_VA = 0x02269E9C                 # *(0x02269e94 + 0*0xa8 + 8)
CP_ACTIVE_FN_FILE = 0xAC1EB2                     # VA 0xbcaeb2, returns *(base + slot*0xa8 + 8)
VPH_SLOT_CH_TABLE_VA = screencolor.VPH_SLOT_CH_TABLE_VA  # 0x01a7d5b8, uint32 hw_ch[slot]
VPH_SET_RGBGAIN_VA = 0x00BE7412                  # VPH_SetRgbGain(r, g, b, hw_ch)
# Round4 order analysis: all 4 callers load r0=out0(R), r1=out1(G), r2=out2(B)
# into set_rgbgain without swapping, and cfg[0..2] = (R,G,B) -> r0/r1/r2, so
# the direct VPH_SET_RGBGAIN call with cfg bytes is already in the right order.

# screencolor.CONTEXT (10 static caller windows) + the 7 head hook windows,
# every byte derived from the A7CR 2.01 / Studio 2.11 cpapp disassembly
# (port/live-cp/anchors.json).
CP_LIVE_CONTEXT = screencolor.CONTEXT + (
    (CP_IPC_HOOK_FILE - 8, bytes.fromhex('d8f0b2f378e03046')),     # ...; bl log; mov r0, r6
    (CP_IPC_HOOK_FILE + 4, bytes.fromhex('0546002d72d02168')),     # mov r5, r0; cmp; beq; ldr r1, [r4]
    (CP_IPC_HOOK_FILE + 4 + CP_IPC_REPLY_OFFSET, bytes.fromhex('2268d8f80c002946d8f0c8f365e0')),
    (CP_LEGACY_IPC_HOOK_FILE, CP_LEGACY_IPC_ORIG_BL),              # must still be Sony's bl 0x1f8e5c
    (CP_ACTIVE_FN_FILE, bytes.fromhex('49f69461a822c0f2262100fb021080687047')),
    (CP_TICK_HOOK_FILE - 8, bytes.fromhex('214676f5bef12046')),
    (CP_TICK_HOOK_FILE + 4, bytes.fromhex('2e605df804bbf0bd')),    # str r6, [r5]; ldr fp; pop
)

# BK4 keys behind the rows.  Values/offsets identical to A7C2.
ONOFF_KEY = 0x02CF0475      # 0x7d1 Screen Reader On/Off: stays 1 (Off), voice lock
TEMP_KEY = 0x02CF0476       # 0x7d2 Speed  -> Color Temp
PROFILE_KEY = 0x02CF0477    # 0x7d3 Volume -> Color Profile
BOOT_TEMP_RAW = 4           # Standard
BOOT_PROFILE_RAW = 7        # V3: displayed 8 = firmware default (15 - 7 = 8)

# PR's compose writes these one-byte records into the setting layer
# (wanted[0][key] = bytes((value,))).  A7CR's /setting BK4 unit is a whole-RAM
# backup (SC3), so this module only declares the desired values.
BK4_DEFAULTS = ((TEMP_KEY, BOOT_TEMP_RAW), (PROFILE_KEY, BOOT_PROFILE_RAW))


def bk4_wanted():
    """The 1-byte setting records layered into wanted[0] (TEMP=4, PROFILE=7)."""
    return {TEMP_KEY: bytes((BOOT_TEMP_RAW,)), PROFILE_KEY: bytes((BOOT_PROFILE_RAW,))}


# 7-step Color Temp (0x7d2 speed raw 0..6; Sony factory default raw=4 -> Standard).
# Every step is 2.5 A-B units (12.5 mired) in both directions.
TEMP_STEPS = (
    {'raw': 0, 'id_suffix': 0x2008785, 'label_zh': '暖 +4 (A4)', 'label_en': 'Warm +4 (A4)', 'temp_ab': 10.0},
    {'raw': 1, 'id_suffix': 0x2008784, 'label_zh': '暖 +3 (A3)', 'label_en': 'Warm +3 (A3)', 'temp_ab': 7.5},
    {'raw': 2, 'id_suffix': 0x2008783, 'label_zh': '暖 +2 (A2)', 'label_en': 'Warm +2 (A2)', 'temp_ab': 5.0},
    {'raw': 3, 'id_suffix': 0x2008782, 'label_zh': '暖 +1 (A1)', 'label_en': 'Warm +1 (A1)', 'temp_ab': 2.5},
    {'raw': 4, 'id_suffix': 0x2008786, 'label_zh': '标准 (0)', 'label_en': 'Standard (0)', 'temp_ab': 0.0},
    {'raw': 5, 'id_suffix': 0x2008787, 'label_zh': '冷 -1 (B1)', 'label_en': 'Cool -1 (B1)', 'temp_ab': -2.5},
    {'raw': 6, 'id_suffix': 0x2008788, 'label_zh': '冷 -2 (B2)', 'label_en': 'Cool -2 (B2)', 'temp_ab': -5.0},
)

# One midtone step. Stock (about 2.6) becomes sRGB 2.2 and back, so neither step can
# coincide with the preset as a fixed target gamma would.
GAMMA_STEP = 2.2 / 2.6

# 16-step Color Profiles (0x7d3 volume displayed as display = 15 - (raw & 0xf)).
# V3 (owner mapping, 2026-12-24): the whole table is one tint-only G-M ladder
# (negative tint_gm = green G, positive = magenta M).  Matrix2 stays permanently
# disabled: every row is identity matrix + through=1 (no FLAG_MAT2).
# Display 0 is the absolute stock pass-through ({}); display 8 is the firmware
# default (BOOT_DEFAULT); 1..7 are green G+6..G+0.5 (tint_gm -6..-0.5) and
# 9..15 are magenta M+0.5..M+6 (tint_gm +0.5..+6).  BOOT_PROFILE_RAW=7 makes
# the zero live state boot into display 8 = firmware default.
COLOR_PROFILES = (
    {'display': 0 , 'name_zh': '原厂直通', 'name_en': 'Stock Neutral', 'cfg': {}, 'absolute': True},
    {'display': 1 , 'name_zh': '偏绿 G+6', 'name_en': 'Tint Green G+6', 'cfg': {'tint_gm': -6.0}},
    {'display': 2 , 'name_zh': '偏绿 G+5', 'name_en': 'Tint Green G+5', 'cfg': {'tint_gm': -5.0}},
    {'display': 3 , 'name_zh': '偏绿 G+4', 'name_en': 'Tint Green G+4', 'cfg': {'tint_gm': -4.0}},
    {'display': 4 , 'name_zh': '偏绿 G+3', 'name_en': 'Tint Green G+3', 'cfg': {'tint_gm': -3.0}},
    {'display': 5 , 'name_zh': '偏绿 G+2', 'name_en': 'Tint Green G+2', 'cfg': {'tint_gm': -2.0}},
    {'display': 6 , 'name_zh': '偏绿 G+1', 'name_en': 'Tint Green G+1', 'cfg': {'tint_gm': -1.0}},
    {'display': 7 , 'name_zh': '偏绿 G+0.5', 'name_en': 'Tint Green G+0.5', 'cfg': {'tint_gm': -0.5}},
    {'display': 8 , 'name_zh': '固件默认', 'name_en': 'Firmware Default', 'cfg': 'BOOT_DEFAULT'},
    {'display': 9 , 'name_zh': '偏品 M+0.5', 'name_en': 'Tint Magenta M+0.5', 'cfg': {'tint_gm': 0.5}},
    {'display': 10, 'name_zh': '偏品 M+1', 'name_en': 'Tint Magenta M+1', 'cfg': {'tint_gm': 1.0}},
    {'display': 11, 'name_zh': '偏品 M+2', 'name_en': 'Tint Magenta M+2', 'cfg': {'tint_gm': 2.0}},
    {'display': 12, 'name_zh': '偏品 M+3', 'name_en': 'Tint Magenta M+3', 'cfg': {'tint_gm': 3.0}},
    {'display': 13, 'name_zh': '偏品 M+4', 'name_en': 'Tint Magenta M+4', 'cfg': {'tint_gm': 4.0}},
    {'display': 14, 'name_zh': '偏品 M+5', 'name_en': 'Tint Magenta M+5', 'cfg': {'tint_gm': 5.0}},
    {'display': 15, 'name_zh': '偏品 M+6', 'name_en': 'Tint Magenta M+6', 'cfg': {'tint_gm': 6.0}},
)

UXC_LABELS_ZH = {
    0x02008776: '屏幕色彩调节',
    0x02008777: '实时调节后背LCD的色温与色调（固件内置）。',
    0x02008778: '屏幕朗读保持关闭。用“色温”和“色彩模式”调节LCD；标准色温加模式0为原厂直通。',
    0x02008779: '暖色温 +1 (A1)',
    0x0200877A: '暖色温 +2 (A2)',
    0x0200877B: '暖色温 +3 (A3)',
    0x0200877C: '暖色温 +4 (A4)',
    0x0200877D: '标准色温 (0)',
    0x0200877E: '屏幕朗读保持关闭；LCD色彩由下方两项控制。',
    0x0200877F: '已锁定：屏幕朗读不可开启。',
    0x02008780: '冷色温 -1 (B1)',
    0x02008781: '冷色温 -2 (B2)',
    0x02008782: '暖 +1 (A1)',
    0x02008783: '暖 +2 (A2)',
    0x02008784: '暖 +3 (A3)',
    0x02008785: '暖 +4 (A4)',
    0x02008786: '标准 (0)',
    0x02008787: '冷 -1 (B1)',
    0x02008788: '冷 -2 (B2)',
    0x02008789: '色温 (A-B)',
    0x0200878A: '实时调整LCD屏幕色温：暖 (A4..A1) / 标准 / 冷 (B1..B2)。',
    0x0200878F: '色彩模式 (0-15)',
    0x02008790: '0原厂直通 / 8固件默认 / 1-7偏绿：G+6、G+5、G+4、G+3、G+2、G+1、G+0.5 / 9-15偏品：M+0.5、M+1、M+2、M+3、M+4、M+5、M+6',
}

UXC_LABELS_EN = {
    0x02008776: 'LCD Color Calibration',
    0x02008777: 'Adjust rear LCD color temperature and tint.',
    0x02008778: 'Screen Reader stays Off. Standard color temp with profile 0 is stock.',
    0x02008779: 'Warm color temp +1 (A1)',
    0x0200877A: 'Warm color temp +2 (A2)',
    0x0200877B: 'Warm color temp +3 (A3)',
    0x0200877C: 'Warm color temp +4 (A4)',
    0x0200877D: 'Standard color temp (0)',
    0x0200877E: 'Screen Reader stays Off; the two rows below control LCD color.',
    0x0200877F: 'Locked: Screen Reader cannot be turned on.',
    0x02008780: 'Cool color temp -1 (B1)',
    0x02008781: 'Cool color temp -2 (B2)',
    0x02008782: 'Warm +1 (A1)',
    0x02008783: 'Warm +2 (A2)',
    0x02008784: 'Warm +3 (A3)',
    0x02008785: 'Warm +4 (A4)',
    0x02008786: 'Standard (0)',
    0x02008787: 'Cool -1 (B1)',
    0x02008788: 'Cool -2 (B2)',
    0x02008789: 'Color Temp (A-B)',
    0x0200878A: 'Adjust rear LCD color temp: Warm A4..A1 / Standard / Cool B1..B2.',
    0x0200878F: 'Color Profile (0-15)',
    0x02008790: '0 Stock Neutral / 8 Firmware Default / 1-7 Green: G+6, G+5, G+4, G+3, G+2, G+1, G+0.5 / 9-15 Magenta: M+0.5, M+1, M+2, M+3, M+4, M+5, M+6',
}

UXC_LABELS_BY_FILE = {
    'string_simplifiedchinese_func_j.uxc': UXC_LABELS_ZH,
    'string_english_func_j.uxc': UXC_LABELS_EN,
}


# ---------------------------------------------------------------------------
# Boot config & lookup tables (used by both live CP code and Python tests)
# ---------------------------------------------------------------------------

_NEUTRAL = {'rgb_gain_q7': (128, 128, 128), 'gamma_poly_q10': (0, 0, 0), 'matrix2_q8': screencolor.IDENTITY_Q8}


def encode_boot_config(norm):
    """Pack a normalized screencolor dict (or None) into the 28-byte live CFG_VA block."""
    if norm is None:
        norm = {
            'rgb_gain_q7': (128, 128, 128),
            'gamma_poly_q10': (0, 0, 0),
            'matrix2_q8': (256, 0, 0, 0, 256, 0, 0, 0, 256),
            'gain_en': False,
            'gamma_en': False,
            'mat2_en': False,
        }
    raw = bytearray(screencolor.encode_config(norm))
    raw[3] = (raw[3] & 0x0F) | FLAG_LIVE_MAGIC
    return bytes(raw)


def _clamp_gain(value):
    return max(32, min(240, int(round(value))))


def _preset_with(boot, cfg):
    """Return the firmware preset with one menu adjustment applied on top."""
    gains, poly, matrix = (tuple(boot[key]) for key in ('rgb_gain_q7', 'gamma_poly_q10', 'matrix2_q8'))
    tone = screencolor.tone_exponent(poly)
    if 'tint_gm' in cfg:
        r, g, b = screencolor.white_point_gains(0.0, cfg['tint_gm'], tone)
        moved = [gain * step for gain, step in zip(gains, (r, g, b))]
        scale = max(gains) / max(moved)  # the strongest channel keeps its level
        gains = tuple(_clamp_gain(gain * scale) for gain in moved)
    if 'contrast' in cfg:
        poly = screencolor.add_contrast(poly, cfg['contrast'])
    if 'gamma_ratio' in cfg:
        poly = screencolor.change_gamma(poly, cfg['gamma_ratio'])
        ratio = tone / screencolor.tone_exponent(poly)  # same white behind the new curve
        gains = tuple(_clamp_gain(128.0 * (gain / 128.0) ** ratio) for gain in gains)
    # Matrix2 is permanently disabled (round7/D1=A): no saturation / hue branch.
    return screencolor.normalize({'normalized': True, 'in_camera_menu': True, 'rgb_gain_q7': gains,
                                  'gamma_poly_q10': poly, 'matrix2_q8': matrix})


def _encode_profile_entry(row, boot_norm):
    if row['cfg'] == 'BOOT_DEFAULT':
        return encode_boot_config(boot_norm)
    if row.get('absolute'):
        return encode_boot_config(screencolor.normalize(row['cfg']))
    return encode_boot_config(_preset_with(boot_norm or _NEUTRAL, row['cfg']))


def encode_lookup_tables(boot_norm=None):
    """Build 7-entry Temp Q7 table (28B) + 16-entry Profile table (448B).

    Both follow from the preset's gains, tone polynomial and matrix alone, so
    inspect_cp_live() can rebuild them from the installed 28-byte block.
    """
    tone = 1.0 if boot_norm is None else screencolor.tone_exponent(boot_norm['gamma_poly_q10'])
    temp_buf = bytearray()
    for row in TEMP_STEPS:
        r, g, b = screencolor.white_point_gains(row['temp_ab'], 0.0, tone)
        temp_buf.extend(struct.pack('<4B', *(_clamp_gain(128.0 * gain) for gain in (r, g, b)), 0))
    prof_buf = bytearray()
    for row in COLOR_PROFILES:
        prof_buf.extend(_encode_profile_entry(row, boot_norm))
    assert len(temp_buf) == 28 and len(prof_buf) == 16 * 28
    return bytes(temp_buf), bytes(prof_buf)


def compute_active_config(boot_norm, temp_idx, color_idx):
    """Pure-Python equivalent of the CP runtime combiner for verification/tests."""
    temp_idx = min(max(int(temp_idx), 0), 6)
    display_vol = 15 - (int(color_idx) & 0x0F)
    temp_tbl, prof_tbl = encode_lookup_tables(boot_norm)
    tr, tg, tb, _ = temp_tbl[temp_idx * 4:temp_idx * 4 + 4]
    entry = bytearray(prof_tbl[display_vol * 28:display_vol * 28 + 28])
    for i, t_mul in enumerate((tr, tg, tb)):
        val = (entry[i] * t_mul + 64) >> 7
        entry[i] = max(32, min(240, val))
    return bytes(entry)


# ---------------------------------------------------------------------------
# Live state block (0x40 B at LIVE_STATE_VA): zero == boot state
#   +5 = temp_idx ^ BOOT_TEMP_RAW   (0..6)
#   +6 = color_idx ^ BOOT_PROFILE_RAW
#   +7 = dirty: 0 clean, 1 new selection, 2 refresh already repeated once
# ---------------------------------------------------------------------------

def encode_live_state(temp_idx=BOOT_TEMP_RAW, color_idx=BOOT_PROFILE_RAW, dirty=0):
    """Inverse of decode_live_state (all other bytes stay zero)."""
    if not 0 <= int(temp_idx) <= 6:
        raise ValueError('temp_idx must be 0..6')
    if not 0 <= int(color_idx) <= 15:
        raise ValueError('color_idx must be 0..15')
    out = bytearray(LIVE_STATE_BYTES)
    out[5] = int(temp_idx) ^ BOOT_TEMP_RAW
    out[6] = int(color_idx) ^ BOOT_PROFILE_RAW
    out[7] = int(dirty) & 0xFF
    return bytes(out)


def decode_live_state(raw):
    """Decode a 0x40-byte live state block into indices/labels (pure, no I/O)."""
    if len(raw) < 8:
        raise ValueError('Live state block is too short')
    temp_byte, color_byte, dirty = raw[5], raw[6], raw[7]
    temp_idx_raw = temp_byte ^ BOOT_TEMP_RAW
    temp_idx = min(temp_idx_raw, 6)  # compute_active clamps hi (it hi / movhi)
    color_idx = color_byte ^ BOOT_PROFILE_RAW
    display = 15 - (color_idx & 0x0F)
    return {
        'temp_byte': temp_byte,
        'temp_idx_raw': temp_idx_raw,
        'temp_idx': temp_idx,
        'temp_ab': TEMP_STEPS[temp_idx]['temp_ab'],
        'temp_label_en': TEMP_STEPS[temp_idx]['label_en'],
        'temp_label_zh': TEMP_STEPS[temp_idx]['label_zh'],
        'color_byte': color_byte,
        'color_idx': color_idx,
        'display': display,
        'profile_label_en': COLOR_PROFILES[display]['name_en'],
        'profile_label_zh': COLOR_PROFILES[display]['name_zh'],
        'dirty': dirty,
        'dirty_name': {0: 'clean', 1: 'pending', 2: 'repeated'}.get(dirty, 'unknown'),
    }


def live_state_query_table():
    """The complete 7 temp x 16 profile selection table (used by the menu)."""
    rows = []
    for t in range(7):
        for c in range(16):
            raw = encode_live_state(t, c, 0)
            d = decode_live_state(raw)
            assert d['temp_idx'] == t and d['color_idx'] == c and d['display'] == 15 - c
            rows.append({
                'temp_idx': t,
                'color_idx': c,
                'display': d['display'],
                'temp_label_en': d['temp_label_en'],
                'temp_label_zh': d['temp_label_zh'],
                'profile_label_en': d['profile_label_en'],
                'profile_label_zh': d['profile_label_zh'],
                'temp_state_byte': raw[5],
                'color_state_byte': raw[6],
            })
    return rows


# ---------------------------------------------------------------------------
# Thumb-2 CP live engine (veneers in cave 0xC2F3E0 + body at LIVE_CODE_VA)
# ---------------------------------------------------------------------------

def _movw_t3(rd, imm16):
    imm4 = (imm16 >> 12) & 0xF
    i = (imm16 >> 11) & 1
    imm3 = (imm16 >> 8) & 7
    imm8 = imm16 & 0xFF
    return struct.pack('<HH', 0xF240 | (i << 10) | imm4, (imm3 << 12) | (rd << 8) | imm8)


def _movt_t1(rd, imm16):
    imm4 = (imm16 >> 12) & 0xF
    i = (imm16 >> 11) & 1
    imm3 = (imm16 >> 8) & 7
    imm8 = imm16 & 0xFF
    return struct.pack('<HH', 0xF2C0 | (i << 10) | imm4, (imm3 << 12) | (rd << 8) | imm8)


def _lit32(rd, val):
    return _movw_t3(rd, val & 0xFFFF) + _movt_t1(rd, (val >> 16) & 0xFFFF)


def _far_blx(target_thumb_va):
    return _lit32(12, target_thumb_va | 1) + b'\xe0\x47'  # blx ip


def _far_bx(target_thumb_va):
    return _lit32(12, target_thumb_va | 1) + b'\x60\x47'  # bx ip


def _t16_bl_local(pc_va, target_va):
    return screencolor._bl(pc_va, target_va)


def _t16_bne(pc_va, target_va):
    diff = target_va - (pc_va + 4)
    assert -256 <= diff <= 254 and not (diff & 1)
    return struct.pack('<H', 0xD100 | ((diff >> 1) & 0xFF))


def _t32_adr_w(rd, pc_va, target_va):
    # T3 ADR.W Rd, label (forward only: f20f (i:imm3:d:imm8))
    base = (pc_va + 4) & ~3
    diff = target_va - base
    if not (0 <= diff < 4096):
        raise ValueError(f'ADR.W out of range: 0x{pc_va:x} -> 0x{target_va:x}')
    i = (diff >> 11) & 1
    imm3 = (diff >> 8) & 7
    imm8 = diff & 0xFF
    return struct.pack('<HH', 0xF20F | (i << 10), (imm3 << 12) | (rd << 8) | imm8)


def _veneer(target_va):
    # ldr.w pc, [pc, #0]; .word target_va|1 (8 bytes, same idiom as fixedbankcode.py)
    return bytes.fromhex('dff800f0') + struct.pack('<I', target_va | 1)


def assemble_live_cp(config=None, *, live_code_va=None, live_state_va=None):
    """Build (cave_176B, live_code_bytes, metadata) for the A7CR placement.

    ``live_code_va`` / ``live_state_va`` are parameterised: every ``here()``,
    relative branch, ADR.W and absolute state literal follows the chosen
    addresses.  Defaults are the A7CR placement at the top of this module.
    """
    code_va = LIVE_CODE_VA if live_code_va is None else int(live_code_va)
    state_va = LIVE_STATE_VA if live_state_va is None else int(live_state_va)
    if code_va & 3:
        raise ValueError('live_code_va must be 4-byte aligned (ADR.W encoding)')

    norm = screencolor.normalize(config)
    boot_cfg = encode_boot_config(norm)
    temp_tbl, prof_tbl = encode_lookup_tables(norm)

    code = bytearray()

    def here():
        return code_va + len(code)

    def u16(v):
        code.extend(struct.pack('<H', v & 0xFFFF))

    def u32w(h1, h2):
        code.extend(struct.pack('<HH', h1 & 0xFFFF, h2 & 0xFFFF))

    def align4():
        while len(code) & 3:
            u16(0xBF00)

    # Place code first then aligned lookup tables so ADR.W uses forward offsets.
    # ------------------------------------------------------------------
    # Helper: compute_active(dst=r0) -> r0 = dst. Writes the 28-byte config for the current
    # selection into the caller's own stack buffer, so no reader sees a half-written one.
    align4()
    compute_va = here()
    u16(0xB570)                               # push {r4, r5, r6, lr}
    code.extend(_lit32(4, state_va))          # r4 = LIVE_STATE_VA
    u16(0x4606)                               # mov r6, r0 (dst)
    u16(0x79A1)                               # ldrb r1, [r4, #6] (color_idx ^ 7)
    u16(0xF001); u16(0x010F)                  # and r1, r1, #0xf
    u16(0xF081); u16(0x0100 | (15 ^ BOOT_PROFILE_RAW))  # eor r1, r1, #8 (display_vol = 15 - color_idx)
    u16(0x221C)                               # movs r2, #28
    u16(0x4351)                               # muls r1, r2
    pos_adr_prof = len(code); code.extend(b'\x00\x00\x00\x00')  # adr.w r0, prof_tbl
    u16(0x1841)                               # adds r1, r0, r1 (src profile)
    u16(0x4630)                               # mov r0, r6 (dst)
    u16(0x2200)                               # movs r2, #0
    copy_prof_loop = here()
    u16(0x5800 | (2 << 6) | (1 << 3) | 3)     # ldr r3, [r1, r2]
    u16(0x5000 | (2 << 6) | (0 << 3) | 3)     # str r3, [r0, r2]
    u16(0x3204)                               # adds r2, #4
    u16(0x2A1C)                               # cmp r2, #28
    code.extend(_t16_bne(here(), copy_prof_loop))

    # Multiply RGB by temp_table[temp_idx] and clamp to [32, 240]
    u16(0x7961)                               # ldrb r1, [r4, #5] (temp_idx ^ 4)
    u16(0xF081); u16(0x0100 | BOOT_TEMP_RAW)  # eor r1, r1, #4
    u16(0x2906)                               # cmp r1, #6
    u16(0xBF88)                               # it hi
    u16(0x2106)                               # movhi r1, #6
    pos_adr_temp = len(code); code.extend(b'\x00\x00\x00\x00')  # adr.w r5, temp_tbl
    u16(0xEB05); u16(0x0581)                  # add.w r5, r5, r1, lsl #2
    u16(0x2600)                               # movs r6, #0
    mul_loop = here()
    u16(0x5C00 | (6 << 6) | (0 << 3) | 1)     # ldrb r1, [r0, r6]
    u16(0x5C00 | (6 << 6) | (5 << 3) | 2)     # ldrb r2, [r5, r6]
    u16(0x4351)                               # muls r1, r2
    u16(0x3140)                               # adds r1, #64
    u16(0x11C9)                               # asrs r1, r1, #7
    u16(0x2920)                               # cmp r1, #32
    u16(0xBFB8)                               # it lt
    u16(0x2120)                               # movlt r1, #32
    u16(0x29F0)                               # cmp r1, #240
    u16(0xBFC8)                               # it gt
    u16(0x21F0)                               # movgt r1, #240
    u16(0x5400 | (6 << 6) | (0 << 3) | 1)     # strb r1, [r0, r6]
    u16(0x3601)                               # adds r6, #1
    u16(0x2E03)                               # cmp r6, #3
    code.extend(_t16_bne(here(), mul_loop))
    u16(0xBD70)                               # pop {r4, r5, r6, pc} (r0 = dst)

    # ------------------------------------------------------------------
    # Entry 1: ipc_handler(msg=r0) @ CP_IPC_HOOK_FILE (0x1c45ea), replacing bl 0x1ce698.
    # Only LCD (dev 1) values tagged 0xA_ (temp) / 0xB_ (profile) are claimed.
    align4()
    ipc_entry_va = here()
    u16(0xB510)                               # push {r4, lr}
    u16(0x7A01)                               # ldrb r1, [r0, #8] (dev)
    u16(0x2901)                               # cmp r1, #1        (LCD?)
    pos_ipc_skip = len(code); u16(0)          # bne forward
    u16(0x7A41)                               # ldrb r1, [r0, #9] (value)
    u16(0x090A)                               # lsrs r2, r1, #4 (tag)
    u16(0x2A00 | (TAG_TEMP >> 4))             # cmp r2, #0xA
    pos_tagged = len(code); u16(0)            # beq tagged
    u16(0x2A00 | (TAG_PROFILE >> 4))          # cmp r2, #0xB
    pos_untagged = len(code); u16(0)          # bne forward (Sony payload: untouched)
    tagged_va = here()
    struct.pack_into('<H', code, pos_tagged, 0xD000 | (((tagged_va - (code_va + pos_tagged + 4)) >> 1) & 0xFF))
    code.extend(_lit32(4, state_va))
    u32w(0xF001, 0x030F)                      # and.w r3, r1, #0xf
    u16(0x2A00 | (TAG_TEMP >> 4))             # cmp r2, #0xA
    pos_is_color = len(code); u16(0)          # bne color
    u16(0x2B06)                               # cmp r3, #6
    u16(0xBF88)                               # it hi
    u16(0x2306)                               # movhi r3, #6
    u32w(0xF083, 0x0300 | BOOT_TEMP_RAW)      # eor r3, r3, #4
    u16(0x7962)                               # ldrb r2, [r4, #5]
    u16(0x7163)                               # strb r3, [r4, #5] (temp_idx ^ 4)
    pos_b_changed = len(code); u16(0)          # b changed
    color_va = here()
    struct.pack_into('<H', code, pos_is_color, 0xD100 | (((color_va - (code_va + pos_is_color + 4)) >> 1) & 0xFF))
    u32w(0xF083, 0x0300 | BOOT_PROFILE_RAW)   # eor r3, r3, #7
    u16(0x79A2)                               # ldrb r2, [r4, #6]
    u16(0x71A3)                               # strb r3, [r4, #6] (color_idx ^ 7)
    changed_va = here()
    struct.pack_into('<H', code, pos_b_changed, 0xE000 | (((changed_va - (code_va + pos_b_changed + 4)) >> 1) & 0x7FF))
    # The AP repeats both selections whenever Sony reapplies the viewfinder setup; an
    # unchanged one needs no refresh (its earlier request, if still pending, stays).
    u16(0x429A)                               # cmp r2, r3
    pos_same = len(code); u16(0)              # beq answer
    u16(0x2001)                               # movs r0, #1
    u16(0x71E0)                               # strb r0, [r4, #7] (dirty = 1)
    # Refresh only while the LCD is on: the shared channel otherwise belongs to the EVF. The
    # mode change that brings the LCD back requests its own refresh and applies it.
    code.extend(_lit32(1, VPH_SLOT0_ACTIVE_VA))
    u16(0x6809)                               # ldr r1, [r1]
    u16(0x2901)                               # cmp r1, #1
    pos_hidden = len(code); u16(0)            # bne answer
    code.extend(_lit32(1, VPH_SLOT0_DIRTY_VA))# r1 = 0x0229baf0 (polled by 0xbe26c0(0) on VPH tick)
    u16(0x6008)                               # str r0, [r1]      (*(uint32_t*)0x0229baf0 = 1)
    answer_va = here()
    struct.pack_into('<H', code, pos_same, 0xD000 | (((answer_va - (code_va + pos_same + 4)) >> 1) & 0xFF))
    struct.pack_into('<H', code, pos_hidden, 0xD100 | (((answer_va - (code_va + pos_hidden + 4)) >> 1) & 0xFF))
    # Return into Sony's answer path with status r5 = 0 (OK); r5 is dead at the call,
    # r4 (operation) and r8 (answer context) are preserved.
    u16(0x2500)                               # movs r5, #0
    u16(0x9801)                               # ldr r0, [sp, #4]  (saved lr = 0x1c45ef)
    u16(0x3000 | CP_IPC_REPLY_OFFSET)         # adds r0, #0x12    (-> 0x1c4601)
    u16(0x9001)                               # str r0, [sp, #4]
    u16(0xBD10)                               # pop {r4, pc}
    ipc_forward_va = here()
    for pos in (pos_ipc_skip, pos_untagged):
        struct.pack_into('<H', code, pos, 0xD100 | (((ipc_forward_va - (code_va + pos + 4)) >> 1) & 0xFF))
    u32w(0xE8BD, 0x4010)                      # pop.w {r4, lr}
    code.extend(_far_bx(CP_IPC_TARGET))       # tail call with r0 = message untouched

    # ------------------------------------------------------------------
    # Entry 2: rgbgain_handler(out_b=r0, out_g=r1, out_r=r2, slot=r3)
    align4()
    gain_entry_va = here()
    u16(0x2B00)                               # cmp r3, #0
    pos_gain_lcd = len(code); u16(0)          # beq is_lcd
    code.extend(_far_bx(screencolor.VPH_GET_RGB_GAIN))
    gain_lcd_va = here()
    struct.pack_into('<H', code, pos_gain_lcd, 0xD000 | (((gain_lcd_va - (code_va + pos_gain_lcd + 4)) >> 1) & 0xFF))
    u16(0xB537)                               # push {r0, r1, r2, r4, r5, lr}
    u16(0xB088)                               # sub sp, #32       ([sp..sp+27] = active config)
    u16(0x2300)                               # movs r3, #0
    code.extend(_far_blx(screencolor.VPH_GET_RGB_GAIN))
    u16(0x4668)                               # mov r0, sp
    code.extend(_t16_bl_local(here(), compute_va))
    u16(0x4603)                               # mov r3, r0        (config)
    u16(0xAC08)                               # add r4, sp, #32   (saved out pointers)
    u16(0x2500)                               # movs r5, #0
    gain_loop = here()
    u32w(0xF854, 0x0025)                      # ldr.w r0, [r4, r5, lsl #2]
    u16(0x7801)                               # ldrb r1, [r0]
    u16(0x5C00 | (5 << 6) | (3 << 3) | 2)     # ldrb r2, [r3, r5]
    u16(0x4351)                               # muls r1, r2
    u16(0x3140)                               # adds r1, #64
    u32w(0xF3A1, 0x11C8)                      # usat r1, #8, r1, asr #7
    u16(0x7001)                               # strb r1, [r0]
    u16(0x3501)                               # adds r5, #1
    u16(0x2D03)                               # cmp r5, #3
    code.extend(_t16_bne(here(), gain_loop))
    # Re-assert the Matrix2 through bit: every display-mode set restores Sony's
    # value and then reaches this handler (0xbe1f36 -> 0xbe2006).
    code.extend(_lit32(1, VPH_SLOT_CH_TABLE_VA))
    u16(0x6809)                               # ldr r1, [r1]      (hw_ch for slot 0)
    u16(0x2902)                               # cmp r1, #2        (slot->hw_ch table only has ch 0..1)
    pos_skip_through = len(code); u16(0)      # bhs skip
    u32w(0xF89D, 0x0003)                      # ldrb.w r0, [sp, #3] (cfg flags, bit 0 = through)
    code.extend(_far_blx(screencolor.VPH_SET_MAT2_THROUGH))
    skip_through_va = here()
    struct.pack_into('<H', code, pos_skip_through, 0xD200 | (((skip_through_va - (code_va + pos_skip_through + 4)) >> 1) & 0xFF))
    u16(0xB008)                               # add sp, #32
    u16(0xBD37)                               # pop {r0, r1, r2, r4, r5, pc}

    # ------------------------------------------------------------------
    # Entry 3: mat2_gam49_handler(r0=mat2_ptr, r1=hw_ch, r4=slot)
    align4()
    mat2_entry_va = here()
    u16(0x2C00)                               # cmp r4, #0
    pos_mat_lcd = len(code); u16(0)           # beq
    code.extend(_far_bx(screencolor.VPH_SET_MAT2))
    mat_lcd_va = here()
    struct.pack_into('<H', code, pos_mat_lcd, 0xD000 | (((mat_lcd_va - (code_va + pos_mat_lcd + 4)) >> 1) & 0xFF))
    u16(0xB5F3)                               # push {r0, r1, r4, r5, r6, r7, lr}
    u16(0xB089)                               # sub sp, #36 ([sp+0..2]=b,g,r; [sp+4]=was_dirty; [sp+8..35]=active cfg)
    code.extend(_lit32(6, state_va))
    # Clear dirty before computing active config so any IPC arriving during refresh
    # marks dirty = 1 again for tick_tail; defer VPH_SET_MAT2_THROUGH until after
    # Matrix2 coefficients are committed so hardware never sees uninitialized coefficients.
    u16(0x79F3)                               # ldrb r3, [r6, #7] (dirty)
    u16(0x9301)                               # str r3, [sp, #4]  (was_dirty)
    u16(0x2B00)                               # cmp r3, #0
    pos_no_clear = len(code); u16(0)          # beq no_clear
    u16(0x2300)                               # movs r3, #0
    u16(0x71F3)                               # strb r3, [r6, #7] (dirty = 0)
    no_clear_va = here()
    struct.pack_into('<H', code, pos_no_clear, 0xD000 | (((no_clear_va - (code_va + pos_no_clear + 4)) >> 1) & 0xFF))
    u16(0xA802)                               # add r0, sp, #8
    code.extend(_t16_bl_local(here(), compute_va))
    u16(0x4606)                               # mov r6, r0 (active config)
    u16(0x9809)                               # ldr r0, [sp, #36] (original mat2_ptr)
    # Apply Gamma49 polynomial on r4 = r0 - 0x128 (147 halfwords)
    u32w(0xF2A0, 0x1428)                      # subw r4, r0, #0x128
    u16(0x2593)                               # movs r5, #147
    gam_loop = here()
    u16(0x8821)                               # ldrh r1, [r4]
    u32w(0xF240, 0x4200)                      # movw r2, #0x400
    u16(0x4291)                               # cmp r1, r2
    pos_gam_skip = len(code); u16(0)          # bge
    u16(0x1A52)                               # subs r2, r2, r1
    u32w(0xF9B6, 0x3008)                      # ldrsh.w r3, [r6, #8]
    u16(0x4353)                               # muls r3, r2
    u32w(0xF9B6, 0x7006)                      # ldrsh.w r7, [r6, #6]
    u32w(0xEB07, 0x23A3)                      # add.w r3, r7, r3, asr #10
    u16(0x4353)                               # muls r3, r2
    u32w(0xF9B6, 0x7004)                      # ldrsh.w r7, [r6, #4]
    u32w(0xEB07, 0x23A3)                      # add.w r3, r7, r3, asr #10
    u16(0x4351)                               # muls r1, r2
    u16(0x1289)                               # asrs r1, r1, #10
    u16(0x4359)                               # muls r1, r3
    u16(0x8823)                               # ldrh r3, [r4]
    u32w(0xEB03, 0x21A1)                      # add.w r1, r3, r1, asr #10
    u32w(0xF381, 0x010A)                      # usat r1, #10, r1
    u16(0x8021)                               # strh r1, [r4]
    gam_skip_va = here()
    struct.pack_into('<H', code, pos_gam_skip, 0xDA00 | (((gam_skip_va - (code_va + pos_gam_skip + 4)) >> 1) & 0xFF))
    u16(0x3402)                               # adds r4, #2
    u16(0x3D01)                               # subs r5, #1
    code.extend(_t16_bne(here(), gam_loop))
    # Matrix2 always comes from the config (identity when unused): Sony's LCD
    # coefficients are only valid while the stage is in through mode.
    u16(0x360A)                               # adds r6, #10
    u16(0x9809)                               # ldr r0, [sp, #36]
    u16(0x2210)                               # movs r2, #16
    mat_loop = here()
    u16(0x5A00 | (2 << 6) | (6 << 3) | 1)     # ldrh r1, [r6, r2]
    u16(0x5200 | (2 << 6) | (0 << 3) | 1)     # strh r1, [r0, r2]
    u16(0x3A02)                               # subs r2, #2
    u16(0xD500 | (((mat_loop - (here() + 4)) >> 1) & 0xFF))
    # Commit Matrix2 before gain_entry_va clears the through bit.
    u16(0x9809)                               # ldr r0, [sp, #36] (mat2_ptr)
    u16(0x990A)                               # ldr r1, [sp, #40] (hw_ch)
    code.extend(_far_blx(screencolor.VPH_SET_MAT2))
    # A new selection also changes the gains and Matrix2 through bit.
    u16(0x9B01)                               # ldr r3, [sp, #4]  (was_dirty)
    u16(0x2B00)                               # cmp r3, #0
    pos_skip_dirty = len(code); u16(0)        # beq skip_dirty
    u16(0x4668)                               # mov r0, sp
    u16(0x1C41)                               # adds r1, r0, #1
    u16(0x1C82)                               # adds r2, r0, #2
    u16(0x2300)                               # movs r3, #0       (slot = 0)
    code.extend(_t16_bl_local(here(), gain_entry_va))
    code.extend(_lit32(3, VPH_SLOT_CH_TABLE_VA))
    u16(0x681B)                               # ldr r3, [r3]      (hw_ch for slot 0)
    u16(0x2B02)                               # cmp r3, #2        (slot->hw_ch table only has ch 0..1)
    pos_skip_setgain = len(code); u16(0)      # bhs skip_set_gain
    u32w(0xF89D, 0x0000)                      # ldrb.w r0, [sp, #0]
    u32w(0xF89D, 0x1001)                      # ldrb.w r1, [sp, #1]
    u32w(0xF89D, 0x2002)                      # ldrb.w r2, [sp, #2]
    code.extend(_far_blx(VPH_SET_RGBGAIN_VA))
    skip_setgain_va = here()
    struct.pack_into('<H', code, pos_skip_setgain, 0xD200 | (((skip_setgain_va - (code_va + pos_skip_setgain + 4)) >> 1) & 0xFF))
    skip_dirty_va = here()
    struct.pack_into('<H', code, pos_skip_dirty, 0xD000 | (((skip_dirty_va - (code_va + pos_skip_dirty + 4)) >> 1) & 0xFF))
    u16(0xB009)                               # add sp, #36
    u32w(0xE8BD, 0x80F3)                      # pop.w {r0, r1, r4, r5, r6, r7, pc}

    # ------------------------------------------------------------------
    # Entry 4: tick_tail(slot=r0=r4) replacing the tick's last `bl 0xbe2d2a`.
    # Clears the refresh request (r5, r6 = 0 from the tick) before looking at dirty, then
    # returns past the tick's own `str r6, [r5]`: a selection sets dirty before the request,
    # so whenever it lands, either this re-raises the request or the IPC's own store stays.
    # Marking dirty 2 bounds the repeat to one even if no refresh reaches the Matrix2 hook.
    align4()
    tick_entry_va = here()
    u16(0xB508)                               # push {r3, lr}
    code.extend(_far_blx(CP_TICK_TARGET))
    u16(0x602E)                               # str r6, [r5]      (request = 0)
    u16(0x2C00)                               # cmp r4, #0
    pos_tick_slot = len(code); u16(0)         # bne done
    code.extend(_lit32(3, state_va))
    u16(0x79D9)                               # ldrb r1, [r3, #7] (dirty)
    u16(0x2901)                               # cmp r1, #1
    pos_tick_clean = len(code); u16(0)        # bne done
    u16(0x2102)                               # movs r1, #2
    u16(0x71D9)                               # strb r1, [r3, #7]
    u16(0x2101)                               # movs r1, #1
    u16(0x6029)                               # str r1, [r5]      (request = 1)
    tick_done_va = here()
    for pos in (pos_tick_slot, pos_tick_clean):
        struct.pack_into('<H', code, pos, 0xD100 | (((tick_done_va - (code_va + pos + 4)) >> 1) & 0xFF))
    u16(0x9901)                               # ldr r1, [sp, #4]
    u16(0x3102)                               # adds r1, #2 (skip str r6, [r5])
    u16(0x9101)                               # str r1, [sp, #4]
    u16(0xBD08)                               # pop {r3, pc}

    # Align and append lookup tables (resolved by ADR.W inside compute_active)
    align4()
    temp_tbl_va = here()
    code.extend(temp_tbl)
    align4()
    prof_tbl_va = here()
    code.extend(prof_tbl)

    # Patch forward ADR.W instructions inside compute_active
    code[pos_adr_prof:pos_adr_prof + 4] = _t32_adr_w(0, code_va + pos_adr_prof, prof_tbl_va)
    code[pos_adr_temp:pos_adr_temp + 4] = _t32_adr_w(5, code_va + pos_adr_temp, temp_tbl_va)

    # 176-byte CP .text cave (4 x 8B veneers + NOPs + 28B boot_cfg kept for inspection)
    cave = bytearray()
    cave.extend(_veneer(gain_entry_va))       # CAVE_VA      (8B)
    cave.extend(_veneer(mat2_entry_va))       # CAVE_VA+8    (8B)
    cave.extend(_veneer(ipc_entry_va))        # CAVE_VA+16   (8B)
    cave.extend(_veneer(tick_entry_va))       # CAVE_VA+24   (8B)
    while len(cave) < screencolor.CFG_FILE - screencolor.CAVE_FILE:
        cave.extend(b'\x00\xbf')
    cave.extend(boot_cfg)
    assert len(cave) == screencolor.CAVE_SIZE

    meta = {
        'live_code_va': code_va,
        'live_code_file': code_va - screencolor.BASE,
        'live_state_va': state_va,
        'live_state_file': state_va - screencolor.BASE,
        'live_state_bytes': LIVE_STATE_BYTES,
        'rgbgain_handler_va': gain_entry_va,
        'mat2_gam49_handler_va': mat2_entry_va,
        'ipc_handler_va': ipc_entry_va,
        'tick_tail_va': tick_entry_va,
        'compute_va': compute_va,
        'temp_table_va': temp_tbl_va,
        'profile_table_va': prof_tbl_va,
        'code_bytes': len(code),
    }
    return bytes(cave), bytes(code), meta


# ---------------------------------------------------------------------------
# CP live hooks / install / inspect
# ---------------------------------------------------------------------------

def _live_cp_hooks():
    specs = []
    for file_off, orig_bl, kind in screencolor.HOOK_SPECS:
        va = CP_BASE + file_off
        veneer_va = screencolor.CAVE_VA if kind == 'gain' else screencolor.CAVE_VA + 8
        specs.append((file_off, orig_bl, screencolor._bl(va, veneer_va)))
    specs.append((CP_IPC_HOOK_FILE, CP_IPC_ORIG_BL, screencolor._bl(CP_BASE + CP_IPC_HOOK_FILE, screencolor.CAVE_VA + 16)))
    specs.append((CP_TICK_HOOK_FILE, CP_TICK_ORIG_BL, screencolor._bl(CP_BASE + CP_TICK_HOOK_FILE, screencolor.CAVE_VA + 24)))
    return tuple(specs)


def legacy_menu_present(cp):
    """True for the ineffective pre-release layout that hooked the panel-colour handler."""
    at = CP_LEGACY_IPC_HOOK_FILE
    return cp[at:at + 4] == screencolor._bl(CP_BASE + at, screencolor.CAVE_VA + 16)


def _live_stock_guard(cp):
    """The bytes we borrow must be zero on a stock cpapp.

    Round 2: the borrowed ranges are no longer one contiguous run.  The cave
    and the live code stay in the .text tail zero run [CAVE_FILE, ZERO_RUN_FILE_END)
    while the 64 B live state moved to file 0x4800 (VA 0x10C800, a RW-XN page).
    """
    for at, end, what in (
        (CAVE_FILE, ZERO_RUN_FILE_END, 'zero-run allocation'),
        (LIVE_STATE_FILE, LIVE_STATE_FILE + LIVE_STATE_BYTES, 'state block'),
    ):
        chunk = cp[at:end]
        if len(chunk) != end - at or any(chunk):
            bad = at + (next((i for i, b in enumerate(chunk) if b), 0))
            raise ValueError('A7CR CP %s conflicts at %s' % (what, hex(bad)))


def decode_live_cfg(raw):
    """Decode a live CFG block (0xB0 magic nibble) with the round7 validator.

    The live cave uses FLAG_LIVE_MAGIC (0xB0) instead of the static 0xA0 magic
    nibble; everything else is the round5/round7 gain-(R,G,B), Matrix2-off
    config contract enforced by ``a7cr_sc_common.decode_config``.
    """
    if len(raw) != CFG_SIZE:
        raise ValueError('Unexpected screen color config size')
    tmp = bytearray(raw)
    tmp[3] = (tmp[3] & 0x0F) | screencolor.FLAG_MAGIC
    return screencolor.decode_config(bytes(tmp))


def active_cp_live(cp):
    """Validate A7CR CP context; True if the live screen-colour menu is installed."""
    if legacy_menu_present(cp):
        raise ValueError('This CP carries an earlier in-camera screen color menu whose commands never '
                         'reach the display; rebuild from official 2.01')
    # Round 2: the state is at file 0x4800, far below the cave/code/context/hooks,
    # so a truncation check must cover every region we read or write.
    required = max(
        CAVE_FILE + CAVE_SIZE,
        LIVE_CODE_FILE + LIVE_CODE_BYTES,
        LIVE_STATE_FILE + LIVE_STATE_BYTES,
        max(at + len(b) for at, b in CP_LIVE_CONTEXT),
        max(at + len(orig) for at, orig, _ in _live_cp_hooks()),
    )
    if len(cp) < required:
        raise ValueError('A7CR CP binary is truncated')
    for at, expected in CP_LIVE_CONTEXT:
        if cp[at:at + len(expected)] != expected:
            raise ValueError('A7CR CP screen-color context differs at ' + hex(at))

    cave, _, _ = assemble_live_cp(None)
    prefix = cave[:CFG_FILE - CAVE_FILE]
    cur_cave = cp[CAVE_FILE:CAVE_FILE + CAVE_SIZE]
    if cur_cave[:len(prefix)] == prefix:
        cfg_byte3 = cur_cave[CFG_FILE - CAVE_FILE + 3]
        if (cfg_byte3 & 0xF0) != FLAG_LIVE_MAGIC:
            raise ValueError('Invalid live screen-color config signature in cave')
        if cfg_byte3 & screencolor.FLAG_MAT2:
            raise ValueError(screencolor.MAT2_UNSUPPORTED)
        if not (cfg_byte3 & screencolor.FLAG_MAT2_THROUGH):
            raise ValueError('Invalid live screen-color config signature in cave: Matrix2 through bit must be 1')
        decode_live_cfg(cur_cave[CFG_FILE - CAVE_FILE:])  # through=1, no FLAG_MAT2, identity matrix
        cave_state = True
    elif cur_cave == bytes(CAVE_SIZE):
        cave_state = False
        # Stock: everything we are going to borrow must be zero.
        _live_stock_guard(cp)
    else:
        raise ValueError('Screen-color cave conflicts at ' + hex(CAVE_FILE))

    states = [cave_state]
    for at, orig, patched in _live_cp_hooks():
        cur = cp[at:at + len(orig)]
        if cur == patched:
            states.append(True)
        elif cur == orig:
            states.append(False)
        else:
            raise ValueError('CP screen-color live hook conflicts at ' + hex(at))
    if len(set(states)) != 1:
        raise ValueError('Incomplete CP live screen-color patch; preserve previous transaction')
    return states[0]


def inspect_cp_live(cp):
    """Return None if stock, or decoded live-menu boot config and addresses."""
    if not active_cp_live(cp):
        return None
    raw = cp[CFG_FILE:CFG_FILE + CFG_SIZE]
    vals = struct.unpack('<3BB3h9H', raw)
    cfg = decode_live_cfg(raw)
    state_raw = cp[LIVE_STATE_FILE:LIVE_STATE_FILE + LIVE_STATE_BYTES]
    matrix = cfg['matrix2_q8']
    # The installed preset determines every temperature and profile row: rebuild
    # the whole engine from the 28-byte block and require an exact match.
    cave, expected, _ = assemble_live_cp({'normalized': True, 'in_camera_menu': True,
                                          'rgb_gain_q7': cfg['gain_rgb_q7'],
                                          'gamma_poly_q10': cfg['gamma_poly_q10'],
                                          'matrix2_q8': matrix})
    if cave[CFG_FILE - CAVE_FILE:] != raw:
        raise ValueError('Live screen-color preset flags differ from its values')
    actual = cp[LIVE_CODE_FILE:LIVE_CODE_FILE + len(expected)]
    if actual != expected:
        raise ValueError('Live screen-color engine differs at ' + hex(LIVE_CODE_FILE))
    return {
        'in_camera_menu': True,
        'gain_rgb_q7': cfg['gain_rgb_q7'],
        'flags': cfg['flags'],
        'gain_en': cfg['gain_en'],
        'gamma_en': cfg['gamma_en'],
        'mat2_en': cfg['mat2_en'],
        'through_en': bool(cfg['flags'] & screencolor.FLAG_MAT2_THROUGH),
        'gamma_poly_q10': cfg['gamma_poly_q10'],
        'matrix2_q8': matrix,
        'live_code_va': LIVE_CODE_VA,
        'live_code_file': LIVE_CODE_FILE,
        'live_state_va': LIVE_STATE_VA,
        'live_state_file': LIVE_STATE_FILE,
        'live_code_present': True,
        'cave_va': screencolor.CAVE_VA,
        'hooks': [hex(CP_BASE + spec[0]) for spec in _live_cp_hooks()],
        'state': decode_live_state(state_raw),
    }


def live_hooks_present(cp):
    """True when the CP routes the menu messages into the cave (no validation).

    Includes the earlier ineffective menu layout, which active_cp_live() then rejects.
    """
    patched = screencolor._bl(CP_BASE + CP_IPC_HOOK_FILE, screencolor.CAVE_VA + 16)
    return cp[CP_IPC_HOOK_FILE:CP_IPC_HOOK_FILE + 4] == patched or legacy_menu_present(cp)


def inspect_any(cp):
    """Inspect either hook layout; None when the CP carries no screen color hooks."""
    return inspect_cp_live(cp) if live_hooks_present(cp) else screencolor.inspect(cp)


def patch_cp_live(cp, config=None, enabled=True):
    """Install or revert live veneers, boot config, IPC and refresh-tick hooks in cpapp-b.bin.

    Reverting also clears the live engine + state bytes borrowed from the zero
    run, so a live candidate reverts bit-for-bit to the stock cpapp.
    """
    active_cp_live(cp)
    result = bytearray(cp)
    if not enabled:
        for at, orig, _ in _live_cp_hooks():
            result[at:at + len(orig)] = orig
        result[CAVE_FILE:CAVE_FILE + CAVE_SIZE] = bytes(CAVE_SIZE)
        result[LIVE_CODE_FILE:LIVE_CODE_FILE + LIVE_CODE_BYTES] = bytes(LIVE_CODE_BYTES)
        result[LIVE_STATE_FILE:LIVE_STATE_FILE + LIVE_STATE_BYTES] = bytes(LIVE_STATE_BYTES)
        return bytes(result)
    cave, code, meta = assemble_live_cp(config)
    if len(code) != LIVE_CODE_BYTES:
        raise ValueError(f'Live engine size changed: {len(code)} != {LIVE_CODE_BYTES}')
    for at, _, patched in _live_cp_hooks():
        result[at:at + len(patched)] = patched
    result[CAVE_FILE:CAVE_FILE + CAVE_SIZE] = cave
    result[LIVE_CODE_FILE:LIVE_CODE_FILE + LIVE_CODE_BYTES] = code
    result[LIVE_STATE_FILE:LIVE_STATE_FILE + LIVE_STATE_BYTES] = bytes(LIVE_STATE_BYTES)
    return bytes(result)


# ---------------------------------------------------------------------------
# UXC-v7 Group-4 Menu String Relabeling (exact inverse preserved)
# ---------------------------------------------------------------------------

def decode_uxc(raw):
    """Minimal UXC-v7 string-resource decoder (PR ``resources.decode`` equivalent)."""
    if len(raw) < 16 or raw[:8] != b'uxc\x07\0\0\0\0':
        raise ValueError('Expected UXC-v7 string resource')
    kind, group, descriptor = struct.unpack_from('<HHI', raw, 8)
    count = descriptor & 0x1FFF
    if kind != 8 or not count or descriptor != count | (((count + 1) & ~1) << 12):
        raise ValueError('Unsupported UXC index descriptor')
    base = (16 + count * 2 + 3) & ~3
    if base >= len(raw) or len(raw) % 4:
        raise ValueError('Resource index/alignment differs')
    entries = {}
    for i in range(count):
        pointer = struct.unpack_from('<H', raw, 16 + 2 * i)[0]
        if pointer == 0xFFFF:
            continue
        at = base + pointer * 4
        rid = 0x02000000 | (group << 13) + i
        if at + 5 > len(raw) or struct.unpack_from('<I', raw, at)[0] != (0x1E000000 | (rid & 0xFFFFFF)):
            raise ValueError('Resource index/record mismatch')
        end = raw.find(b'\0', at + 4)
        if end < 0:
            raise ValueError('Unterminated resource name')
        entries[rid] = {'text': raw[at + 4:end].decode('utf-8'), 'index_offset': 16 + 2 * i, 'pointer': pointer}
    return {'count': count, 'group': group, 'data_base': base, 'entries': entries}


def relabel_uxc(raw, labels=None, *, filename=None):
    """Append replacement UXC-v7 strings for IDs 0x02008776..0x02008790."""
    if labels is None:
        if filename is None or filename not in UXC_LABELS_BY_FILE:
            raise ValueError('Unknown UXC string language file: ' + repr(filename))
        labels = UXC_LABELS_BY_FILE[filename]
    source = decode_uxc(raw)
    if source['group'] != 4 or source['count'] < 3932:
        raise ValueError('Expected group-4 func_j UXC string resource')
    base = source['data_base']
    target = bytearray(raw)
    changes = []
    for rid, text in sorted(labels.items()):
        entry = source['entries'].get(rid)
        if entry is None:
            raise ValueError('Missing UXC string ID: ' + hex(rid))
        encoded = text.encode('utf-8')
        if not encoded or b'\x00' in encoded:
            raise ValueError('Invalid UXC replacement text for ' + hex(rid))
        pad = (-(len(target) - base)) % 4
        if pad:
            target.extend(bytes(pad))
        pointer = (len(target) - base) // 4
        if pointer >= 0xFFFF:
            raise ValueError('UXC string pointer space exhausted')
        idx_off = entry['index_offset']
        struct.pack_into('<H', target, idx_off, pointer)
        target.extend(struct.pack('<I', 0x1E000000 | (rid & 0xFFFFFF)) + encoded + b'\x00')
        target.extend(bytes((-(len(target) - base)) % 4))
        changes.append({
            'id': rid,
            'index_offset': idx_off,
            'before_pointer': entry['pointer'],
            'after_pointer': pointer,
        })
    after = decode_uxc(bytes(target))
    for rid, entry in source['entries'].items():
        expected = labels.get(rid, entry['text'])
        if after['entries'][rid]['text'] != expected:
            raise ValueError('UXC string verification mismatch at ' + hex(rid))
    return bytes(target), {
        'before_bytes': len(raw),
        'after_bytes': len(target),
        'changes': changes,
    }


def invert_uxc(raw, plan):
    """Restore an exact byte-for-byte copy of the original UXC resource."""
    if len(raw) != plan['after_bytes']:
        raise ValueError('UXC inverse size differs')
    result = bytearray(raw[:plan['before_bytes']])
    for change in plan['changes']:
        if struct.unpack_from('<H', raw, change['index_offset'])[0] != change['after_pointer']:
            raise ValueError('UXC inverse pointer differs at ' + hex(change['id']))
        struct.pack_into('<H', result, change['index_offset'], change['before_pointer'])
    decode_uxc(bytes(result))
    return bytes(result)

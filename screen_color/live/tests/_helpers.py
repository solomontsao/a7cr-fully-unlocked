"""Shared helpers for the A7CR CP live-engine test-suite (unittest, no pytest needed)."""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent


def _workspace_root(start: Path) -> Path:
    """Locate the workspace root by walking up (the round2 work copy is deeper)."""
    for p in (start, *start.parents):
        if (p / 'analysis' / 'a7cr_tar').is_dir() and (p / 'work' / 'screencolor-port').is_dir():
            return p
    raise RuntimeError('A7CR workspace root not found above %s' % start)


ROOT = _workspace_root(PKG)
if str(PKG) not in sys.path:
    sys.path.insert(0, str(PKG))

import a7cr_sc_common as screencolor  # noqa: E402
import a7cr_live_cp as menu  # noqa: E402

STUDIO_CP = ROOT / 'work/screencolor-port/cp/cpapp-b.bin'
GOLDEN_CP = ROOT / 'analysis/a7cr_tar/cpapp-b.bin'
STUDIO_USR = ROOT / 'work/live/out/parts/nflasha15.bin'
GOLDEN_USR = ROOT / 'analysis/a7cr_tar/nflasha15.img'
STUDIO_CP_SHA = '7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306'
GOLDEN_CP_SHA = '2160603247968bb1e620c06f1448bf56fea6e37cb077c780a99b83082c416d67'
OLD_STUDIO_CAND_SHA = '7646342490a9a33b119452196cbc1fd33eef61d7da6a8b1119d79b693143f174'
OLD_GOLDEN_CAND_SHA = '7b8394beabb776b28f31784012499d26a6db18648087fc64cfba1ffdd18c11a1'
# round2 state-reloc live candidates: superseded by round7 P3a (must differ)
ROUND2_STUDIO_CAND_SHA = '468a0b571040150c27a59f7131deacc4baa533a3fa71399e449a16c97de38b5e'
ROUND2_GOLDEN_CAND_SHA = '222c78c9414eea842741af44b7809aa55c68e0ef6c4794f9d6be54fb322e462f'
# round7 V3 candidates (this directory's out/)
# round7 P3a initial build (old table sign order: 10=+5, 11=-5): superseded
ROUND7_INITIAL_STUDIO_CAND_SHA = 'ecc968bf839ef8160fc1ccfc9224a7dd1aee87841640727d26ea5e119a9263f7'
ROUND7_INITIAL_GOLDEN_CAND_SHA = '657062c4d00eba1161aea0d4a164a2ee18ae781f9cc127525069b89982f6a813'
# V2-A (round7/v2: 16 contrast/gamma rows) is superseded by V2-B / V3
V2A_STUDIO_CAND_SHA = '319411a9cc5b87db79490d563db747ed26dc432716bc5cb6600579b1a80bf9fe'
V2A_GOLDEN_CAND_SHA = 'f269fec76c20045571e453724c53798190bff99fae68f14c1372d43b845821cf'
# V2-B (round7/v2b: 16-step 0.5 tint ladder, display 8 = stock) is superseded by V3
V2B_STUDIO_CAND_SHA = '5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b'
V2B_GOLDEN_CAND_SHA = '2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95'
# V3 (this directory: display 0 = stock, 1-7 G+6..G+0.5, 8 = firmware default, 9-15 M+0.5..M+6)
V3_STUDIO_CAND_SHA = '7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7'
V3_GOLDEN_CAND_SHA = 'd5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a'
# stock UXC sha256 (both images are byte-identical / version independent)
EN_SHA = '9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec'
ZH_SHA = '35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2'
# V2-A relabelled UXC candidate sha256 (superseded)
UXC_EN_V2A_SHA = '42e73a39ed3fb1e2ea3d4f05fb1f3be285fe55c713ba63c0067ffc817184c50c'
UXC_ZH_V2A_SHA = '62942a0f4e6b1424015faaff7e3bd07b9fc8bfa407baab60b4121c642a4dd406'
# V2-B relabelled UXC candidate sha256 (superseded by the V3 texts)
UXC_EN_V2B_SHA = 'c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd'
UXC_ZH_V2B_SHA = '611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925'
# round7 V3 relabelled UXC candidate sha256 (V3 16-step tint ladder texts)
UXC_EN_V3_SHA = 'fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d'
UXC_ZH_V3_SHA = '39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f'
UXC_EN_V3_SIZE = 158972
UXC_ZH_V3_SIZE = 139172
# previous (round2) UXC candidate sha256 — superseded
UXC_EN_R2_SHA = 'b028134ecd726ff5605ba33bfdb8c766b356c12f81bd2d4fdbff12b00106f8ed'
UXC_ZH_R2_SHA = 'ed8213401e4d2f40a60458cebdbd24f946a02a50bd60d3e79d340c4397e2771b'

UXC_NAMES = ('string_english_func_j.uxc', 'string_simplifiedchinese_func_j.uxc')
# Neutral menu-enabled boot config: Standard RGB gains, identity matrix, gamma 0.
NEUTRAL = {'in_camera_menu': True}
# A non-trivial boot config used to exercise gamma/matrix/gain paths (upstream head test DEMO).
DEMO = {'gamma': 'srgb_22', 'tint_gm': -1.5, 'in_camera_menu': True}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@lru_cache(maxsize=None)
def ext2_cat(image: str, member: str) -> bytes:
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'tools' / 'ext2.py'), 'cat', image, member],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    return proc.stdout


@lru_cache(maxsize=None)
def studio_cp() -> bytes:
    b = STUDIO_CP.read_bytes()
    assert sha256(b) == STUDIO_CP_SHA, sha256(b)
    return b


@lru_cache(maxsize=None)
def golden_cp() -> bytes:
    b = GOLDEN_CP.read_bytes()
    assert sha256(b) == GOLDEN_CP_SHA, sha256(b)
    return b


@lru_cache(maxsize=None)
def studio_uxc(name: str) -> bytes:
    b = ext2_cat(str(STUDIO_USR), '/share/app/' + name)
    assert sha256(b) in (EN_SHA, ZH_SHA), sha256(b)
    return b


@lru_cache(maxsize=None)
def golden_uxc(name: str) -> bytes:
    b = ext2_cat(str(GOLDEN_USR), '/share/app/' + name)
    assert sha256(b) == sha256(studio_uxc(name))
    return b


@lru_cache(maxsize=None)
def anchors():
    return json.loads((PKG / 'anchors.json').read_text(encoding='utf-8'))


def decode_live_cfg(raw: bytes):
    """Decode a live CFG block (0xB0 magic nibble) with the round7 validator."""
    return menu.decode_live_cfg(raw)


# ---- BL decoding (Thumb-2 T1) for anchor evidence in the tests --------------

def bl_target(data: bytes, va: int) -> int:
    base = screencolor.BASE
    h1, h2 = struct.unpack_from('<HH', data, va - base)
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) != 0xD000:
        raise ValueError('not a Thumb-2 BL at 0x%x' % va)
    s = (h1 >> 10) & 1
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    i1 = (~(j1 ^ s)) & 1
    i2 = (~(j2 ^ s)) & 1
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s:
        imm -= 1 << 25
    return va + 4 + imm


def tb_target(data: bytes, tbh_va: int, table_va: int, index: int) -> int:
    entry = struct.unpack_from('<H', data, table_va + 2 * index - screencolor.BASE)[0]
    return ((tbh_va + 4) & ~1) + 2 * entry


@lru_cache(maxsize=None)
def bl_map(data: bytes) -> dict:
    """target VA -> tuple of halfword-aligned caller VAs for every Thumb-2 BL word.

    A linear halfword scan can contain aliases inside literal data; the callers
    checked by the tests are unique (0x1ce698, 0xbe2d2a) or a known shared
    handler list (0x1f8e5c), so aliases would only ever add entries, never hide
    a real caller.  BL encodings checked: (h1 & 0xF800) == 0xF000 and
    (h2 & 0xD000) == 0xD000 (T1 BL).
    """
    n = len(data) // 2
    h = struct.unpack('<%dH' % n, data[:n * 2])
    out: dict = {}
    base = screencolor.BASE
    for k in range(n - 1):
        a, b = h[k], h[k + 1]
        if (a & 0xF800) != 0xF000 or (b & 0xD000) != 0xD000:
            continue
        s = (a >> 10) & 1
        j1 = (b >> 13) & 1
        j2 = (b >> 11) & 1
        imm = (s << 24) | (((~(j1 ^ s)) & 1) << 23) | (((~(j2 ^ s)) & 1) << 22) | ((a & 0x3FF) << 12) | ((b & 0x7FF) << 1)
        if s:
            imm -= 1 << 25
        va = base + k * 2
        out.setdefault(va + 4 + imm, []).append(hex(va))
    return {t: tuple(v) for t, v in out.items()}


# ---- Unicorn memory layout used by the CP engine tests ----------------------

ARM_MAP = [
    # (start, size)
    (0x01A70000, 0x00020000),   # slot -> hw_ch table (0x1A7D5B8)
    (0x01B10000, 0x00010000),
    (0x02260000, 0x00050000),   # VPH per-slot state (0x2269E94 ...), tick state (0x229BA30...)
    (0x03000000, 0x00010000),   # scratch / stack / sentinel
    (0xF42A7000, 0x00002000),   # VPH MMIO
]
STACK = 0x03008000
BUF = 0x03009000
SENTINEL = 0x0300FFF0
# Stub code lives in the last mapped page of the cpapp image (unused tail after
# the 18,085,024 B file) so Thumb-2 B.W from the getter (0xBCEA70) can reach it.
STUB = 0x01247000
DEV_PTR = 0x03009000
PAYLOAD = 0x03009100
MAT2_PTR = 0x0300B000
TICK_RETURN = 0x0300F000


def build_uc(cp_candidate: bytes):
    """Map the candidate cpapp + scratch and return a Uc in Thumb mode."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB

    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    size = (len(cp_candidate) + 0xFFF) & ~0xFFF
    uc.mem_map(screencolor.BASE, size)
    uc.mem_write(screencolor.BASE, cp_candidate)
    for start, sz in ARM_MAP:
        uc.mem_map(start, sz)
    return uc

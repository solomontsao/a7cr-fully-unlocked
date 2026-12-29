"""A7CR V4 S-A true master switch (AP-only) on top of the R' appFw candidate.

This module is the single source of truth for the **V4-A S-A** edit set:

* Keep the V3 speech gate patched (``0x17b07cc`` = ``mov w0,#0; ret``).
* Restore the three ``0x7d1`` setter clamps to their stock instructions so the
  Screen Reader on/off value (0 = On, 1 = Off) passes through.
* Hook the ``0x7d1`` notify tail ``0x1c11ee0`` with ``b AP_CAVE_VA; nop``.
* Replace the 224 B V3 helper at ``0x17b07fc`` with the S-A helper (272 B,
  fits the 368 B cave) whose Entry 1 also queues Sony's EVF sequence for
  attribute ``0x7d1`` and whose Entry 2 reads the on/off getter ``0x27795ac``:
  On -> current temp getter (``0x2779600``) / profile getter (``0x277963c``);
  Off -> temp raw 4 / profile raw 15 (V3 display 0 = stock pass-through).
* Retarget the sequence-site ``bl`` at ``0x34c6628`` to the new Entry 2 VA.

Everything else in R' (the V3 helper's other two notify tails and the R' menu
move) is left untouched.

Public API (importable by the V4 integrator)::

    from ap_switch import apply_switch, active, verify, helper_layout
    v4_switch = apply_switch(rprime_bytes)       # strict: input must be R'

``apply_switch(ap_rprime, strict=True)`` returns the complete S-A appFw
(99,960,744 B).  ``strict=False`` additionally accepts an R' candidate that
already carries unrelated edits **outside** the switch sites and the R' menu
move (e.g. V4-C menu label edits): the switch-relevant regions, the V3 helper,
the clamps/gate and the R' page 0x36 / SR / reloc signature are still asserted.

``verify(ap)`` returns a structured check report; ``active(ap)`` is True iff
the complete S-A switch is installed.  ``classify_state(ap)`` returns one of
``stock``, ``voice_locked``, ``v3``, ``rprime``, ``switch`` or ``inconsistent``.

Off semantics under V3 CP (``round7/v3/live/a7cr_live_cp.py``):
``BOOT_TEMP_RAW = 4``, ``BOOT_PROFILE_RAW = 7``; the CP handler stores
``state[5] = temp_raw ^ 4`` and ``state[6] = profile_raw ^ 7``.  Off sends
``A0|4`` and ``B0|15`` -> state ``+5=0``, ``+6=8`` -> decoded ``temp_idx=4``,
``color_idx=15``, ``display = 15 - 15 = 0`` = absolute ``{}`` Stock Neutral
(``compute_active_config(boot, 4, 15) == encode_boot_config(boot)``).  This is
the V3 adaptation of the older S-A design, which used profile raw 8; under V3,
raw 8 would decode to display 7 (G+0.5), **not** neutral.

All addresses are file offsets in the A7CR appFw.so (ELF64, 99,960,744 B).
Offline only: this module never touches a camera.
"""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

__all__ = [
    'RPRIME_SHA256', 'STOCK_SHA256', 'V3_APPFW_SHA256', 'V3_CP_SHA256',
    'APFW_SIZE', 'AP_CAVE_VA', 'AP_CAVE_SIZE', 'AP_SPEECH_GATE', 'AP_GET_ONOFF_FN',
    'OFF_TEMP_RAW', 'OFF_PROFILE_RAW', 'TAG_TEMP', 'TAG_PROFILE',
    'assemble_switch_helper', 'helper_layout', 'expected_edits', 'diff_runs',
    'verify_switch', 'verify', 'active', 'assert_active', 'classify_state',
    'validate_rprime', 'apply_switch', 'load_rprime', 'load_stock',
    'load_v3_appfw', 'load_v3_cp',
]

HERE = Path(__file__).resolve().parent
_WS = HERE.parents[4]                         # .../A7CR firmware dev

# ---------------------------------------------------------------------------
# Inputs (only read by the convenience loaders; apply_switch is pure)
# ---------------------------------------------------------------------------
RPRIME_PATH = _WS / 'work/screencolor-port/round7/rprime/appfw/candidates/studio211/appFw-menu.so'
STOCK_PATH = _WS / 'work/screencolor-port/round7/v3/stage2/build/stock_cache/appfw.bin'
V3_APPFW_PATH = _WS / 'deliveries/A7CR-屏幕校准工具-20261221/port/live-ap/out/studio211/appFw-menu.so'
V3_CP_PATH = _WS / 'work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin'
V3_LIVE_DIR = _WS / 'work/screencolor-port/round7/v3/live'

APFW_SIZE = 99_960_744
RPRIME_SHA256 = 'f7a1f6517535d053c14452bac414de0ad7758543fd888329d6e083c45784af26'
STOCK_SHA256 = '10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a'
V3_APPFW_SHA256 = '262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c'
V3_CP_SHA256 = '7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7'

# Frozen output of apply_switch(R-prime); see helper.json / patches.json.
SA_CANDIDATE_SHA256 = 'e330ec146631a6743459268251740c6c9c5d7c73f1b6366711ab03f61f3d040f'

# ---------------------------------------------------------------------------
# AP locations (A7CR Studio 2.11 / 2.01 golden use the same offsets)
# ---------------------------------------------------------------------------
AP_SPEECH_GATE = 0x17B07CC
AP_CAVE_VA = 0x17B07FC
AP_CAVE_SIZE = 368                           # ends at 0x17b096c

AP_NOTIFY_FN = 0x25071B4
AP_BB_SEND_FN = 0x34E5A14
AP_QUEUE_EVF_TEMP_FN = 0x24D3208             # queue sequence_set_evf_color_temp(flag*, 1, cb)
AP_EVF_TEMP_SEND_FN = 0x34E9068              # Sony's own dev=2 0x0164 request
AP_GET_ONOFF_FN = 0x27795AC                  # ldr w0,[0x7e73038]  (0 = On, 1 = Off)
AP_GET_TEMP_FN = 0x2779600                   # ldr w0,[0x7e73060]  (0..6)
AP_GET_PROFILE_FN = 0x277963C                # ldr w0,[0x7e73088]  (0..15)

NOTIFY_0x7D1 = 0x1C11EE0                     # 0x7d1 On/Off notify tail (stock)
NOTIFY_0x7D2 = 0x1C11FD4                     # 0x7d2 Color Temp notify tail (folded w/ 0x1ce3)
NOTIFY_0x7D3 = 0x1C120C8                     # 0x7d3 Color Profile notify tail
CLAMP_A_SITE = 0x1C11F00                     # setter fn 0x1c11eec: mov w19, w0 (stock)
CLAMP_B_SITE = 0x2578868                     # fn 0x2578850: mov w19, w1 (stock)
CLAMP_C_SITE = 0x2B2C5F0                     # fn 0x2b2c5d4: ldr w1, [x19] (stock)
AP_SEQUENCE_SITE = 0x34C6628                 # bl AP_EVF_TEMP_SEND_FN (only caller)

# V3/R' helper layout.
V3_ENTRY2_VA = AP_CAVE_VA + 0x40             # 0x17b083c; V3 helper is 224 B (0xe0)
V3_HELPER_LEN = 224
V3_HELPER_SHA256 = 'feb856e0be62bcca9634881188ebdfb8767202d198c7dc35b138ba0c6e887fdb'

# Tags / raw values.
TAG_TEMP = 0xA0
TAG_PROFILE = 0xB0
OFF_TEMP_RAW = 4                             # Standard
OFF_PROFILE_RAW = 15                         # V3 display 0 = absolute {} (stock pass-through)
ONOFF_ON = 0
ONOFF_OFF = 1

NOP = bytes.fromhex('1f2003d5')

# ---------------------------------------------------------------------------
# Frozen expected bytes (all re-checked by tests/evidence)
# ---------------------------------------------------------------------------
SPEECH_GATE_STOCK = bytes.fromhex('807e805215eb0e14')
SPEECH_GATE_PATCHED = bytes.fromhex('00008052c0035fd6')

# Stock 0x7d1 notify tail (R' keeps it stock).
NOTIFY_0x7D1_STOCK = bytes.fromhex('001040b9b4d42314')
# Stock 0x7d2 / 0x7d3 notify tails; R' replaces both with `b AP_CAVE_VA; nop`.
NOTIFY_0x7D2_STOCK = bytes.fromhex('001040b977d42314')
NOTIFY_0x7D3_STOCK = bytes.fromhex('001040b93ad42314')

# The three 0x7d1 setter clamps: stock (pass-through) vs V3/R' (force w19/w1 = 1).
#   A 0x1c11f00: stock `mov w19, w0`  (f303002a) ; V3 `mov w19, #1` (33008052)
#   B 0x2578868: stock `mov w19, w1`  (f303012a) ; V3 `mov w19, #1` (33008052)
#   C 0x2b2c5f0: stock `ldr w1, [x19]` (610240b9) ; V3 `mov w1, #1`  (21008052)
CLAMP_SPECS = (
    ('A', CLAMP_A_SITE, bytes.fromhex('f303002a'), bytes.fromhex('33008052')),
    ('B', CLAMP_B_SITE, bytes.fromhex('f303012a'), bytes.fromhex('33008052')),
    ('C', CLAMP_C_SITE, bytes.fromhex('610240b9'), bytes.fromhex('21008052')),
)

# R' bytes at the 224 B V3 helper tail inside the cave (stock dead speech body).
RPRIME_CAVE_TAIL = bytes.fromhex(
    '1f7c00a9a04b40f9b80307a9a09b40b9a08300b9e00319aaf78c7494a0a30191c06a6038d6060091'
    'df0a00f160821b38a08f40b960c21bb8a09b40b960021cf8a04b40f960821cf8a0af40b960021db8'
    'a0bb40b960421db8a05b40f960821df8a06740f960021ef8a0d340b960821eb8a0d740b960c21eb8'
    'a06f40f960021ff8a0e340b960821fb881f8ff54b4ea1939'
)
assert len(RPRIME_CAVE_TAIL) == AP_CAVE_SIZE - V3_HELPER_LEN

# V3/R' helper exactly as found at 0x17b07fc in the V3 and R' candidates.
V3_HELPER = bytes.fromhex(
    '091040b93f491f71600000543f4d1f7141010054fd7bbea9fd030091e91300b9000080d221008052'
    '020080d2788a3494e91340b9fd7bc2a8e003092a5f5a3514fd7bbea9fd030091f30b00f908e27494'
    'f30300aa6c233f94011480520800009478233f940116805205000094e00313aaf30b40f9fd7bc2a8'
    'c0035fd6fd7bbda9fd030091000c00120a00012aab018452eb2b00798b2c8052eb2f00794b018052'
    'eb3300792b009052eb3700792b008052eb730039ea770039ff7f02a9e0e880528050b272e1530091'
    '42018052e38300918401805251d47494fd7bc3a8c0035fd6'
)
assert len(V3_HELPER) == V3_HELPER_LEN
assert hashlib.sha256(V3_HELPER).hexdigest() == V3_HELPER_SHA256

# Context windows that must remain stock in R' and in the S-A candidate.
# (Includes the +/-8 windows around 0x1c11ee0: only the 8 B site itself is
# hookable, both neighbours stay stock; plus clamp-adjacent context.)
AP_CONTEXT_STOCK = tuple((at, bytes.fromhex(h)) for at, h in (
    (AP_CAVE_VA - 8, '1f1c0072a00b0054'),
    (NOTIFY_0x7D1 - 8, '420040b9220000b9'),
    (NOTIFY_0x7D1 + 8, 'c0035fd6fd7bb9a9'),
    (NOTIFY_0x7D2 - 8, '420040b9220000b9'),
    (NOTIFY_0x7D2 + 8, 'c0035fd6fd7bb9a9'),
    (NOTIFY_0x7D3 - 8, '420040b9220000b9'),
    (NOTIFY_0x7D3 + 8, 'c0035fd6fd7bb9a9'),
    (CLAMP_A_SITE - 8, 'b5030191f35301a9'),
    (CLAMP_A_SITE + 4, 'e00315aacaf6ed97'),
    (CLAMP_B_SITE - 8, 'e00315aaf35301a9'),
    (CLAMP_B_SITE + 8, 'b42740f9c8d00b94'),
    (CLAMP_C_SITE - 8, 'b40301916f01f597'),
    (CLAMP_C_SITE + 4, '011000b9e00314aa'),
    (AP_SEQUENCE_SITE - 12, '7cf40694e10314aae00313aa'),
    (AP_SEQUENCE_SITE + 4, 'f35341a921058052fd7bc2a800008052'),
    (AP_QUEUE_EVF_TEMP_FN, 'fd7bbaa9fd030091f35301a9f40300aa'),
    (AP_QUEUE_EVF_TEMP_FN + 0x24, '351c0053608e1ff8f60302aa'),
    (AP_QUEUE_EVF_TEMP_FN + 0x34, 'c0cb02f017205839'),
    (AP_GET_TEMP_FN, 'c0b702d0006040b9c0035fd6'),
    (AP_GET_PROFILE_FN, 'c0b702d0008840b9c0035fd6'),
    (AP_GET_ONOFF_FN, 'c0b702d0003840b9c0035fd6'),
))

# R' menu-move signature (only used to recognise the R' base; the S-A switch
# itself never touches any of these).  If a later V4 menu-label edit keeps the
# page/SR move (as V4-C does) the signature still holds.
RPRIME_MENU_WINDOWS = tuple((at, bytes.fromhex(h)) for at, h in (
    (0x51E3878, '0c000000'),                                                     # page 0x36 count 9 -> 12
    (0x51E3958, '02040000000000004852a405000000000000000000000000'),             # entry 9
    (0x51E3970, '0304000000000000a013a305000000000000000000000000'),             # entry 10
    (0x51E3988, '0404000000000000f8c3a305000000000000000000000000'),             # entry 11
    (0x5A4A128, '02000000'),                                                     # SR group count 5 -> 2
    (0x5A4A138, '05040000000000000853a4050000000006040000000000007039a50500000000'),
))
RPRIME_RELOC_WINDOWS = tuple((at, bytes.fromhex(h)) for at, h in (
    (0xE34B80, '60391f0500000000'),     # r_offset 0x51f3960
    (0xE34B98, '78391f0500000000'),     # r_offset 0x51f3978
    (0xE34BB0, '90391f0500000000'),     # r_offset 0x51f3990
    (0xE34BC8, '40a1a50500000000'),     # r_offset 0x5a5a140
    (0xE34BE0, '50a1a50500000000'),     # r_offset 0x5a5a150
))


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _slice(data: bytes, at: int, n: int) -> bytes:
    return data[at:at + n]


def load_rprime() -> bytes:
    b = RPRIME_PATH.read_bytes()
    if len(b) != APFW_SIZE or sha256(b) != RPRIME_SHA256:
        raise ValueError('R-prime candidate differs: ' + RPRIME_PATH.name)
    return b


def load_stock() -> bytes:
    b = STOCK_PATH.read_bytes()
    if len(b) != APFW_SIZE or sha256(b) != STOCK_SHA256:
        raise ValueError('stock appFw differs: ' + STOCK_PATH.name)
    return b


def load_v3_appfw() -> bytes:
    b = V3_APPFW_PATH.read_bytes()
    if len(b) != APFW_SIZE or sha256(b) != V3_APPFW_SHA256:
        raise ValueError('V3 appFw candidate differs: ' + V3_APPFW_PATH.name)
    return b


def load_v3_cp() -> bytes:
    b = V3_CP_PATH.read_bytes()
    if sha256(b) != V3_CP_SHA256:
        raise ValueError('V3 CP candidate differs: ' + V3_CP_PATH.name)
    return b


# ---------------------------------------------------------------------------
# AArch64 encoder
# ---------------------------------------------------------------------------
def _a64_b(pc: int, target: int) -> bytes:
    imm26 = (target - pc) >> 2
    if not (-(1 << 25) <= imm26 < (1 << 25)):
        raise ValueError(f'AArch64 B out of range: 0x{pc:x} -> 0x{target:x}')
    return struct.pack('<I', 0x14000000 | (imm26 & 0x03FFFFFF))


def _a64_bl(pc: int, target: int) -> bytes:
    imm26 = (target - pc) >> 2
    if not (-(1 << 25) <= imm26 < (1 << 25)):
        raise ValueError(f'AArch64 BL out of range: 0x{pc:x} -> 0x{target:x}')
    return struct.pack('<I', 0x94000000 | (imm26 & 0x03FFFFFF))


def _a64_b_cond(cond: int, pc: int, target: int) -> bytes:
    imm19 = (target - pc) >> 2
    if not (-(1 << 18) <= imm19 < (1 << 18)):
        raise ValueError(f'AArch64 B.cond out of range: 0x{pc:x} -> 0x{target:x}')
    return struct.pack('<I', 0x54000000 | ((imm19 & 0x7FFFF) << 5) | (cond & 0xF))


def _tail_patch(at: int) -> bytes:
    """``b AP_CAVE_VA; nop`` for a notify-tail site."""
    return _a64_b(at, AP_CAVE_VA) + NOP


def _sequence_patch(entry2_va: int) -> bytes:
    return _a64_bl(AP_SEQUENCE_SITE, entry2_va)


# ---------------------------------------------------------------------------
# S-A helper (Entry 1 = notify tail; Entry 2 = sequence thread; then send)
# ---------------------------------------------------------------------------
def _assemble_switch_helper():
    """Return (helper_bytes, layout).

    Entry 1 (``AP_CAVE_VA``, reached by ``b`` from the 0x7d1/0x7d2/0x7d3 notify
    tails, x0 = notify record): if ``[x0+0x10]`` is 0x7d1/0x7d2/0x7d3 queue
    Sony's own viewfinder colour-temperature sequence
    ``AP_QUEUE_EVF_TEMP_FN(NULL, 1, NULL)``, then every attribute (including
    others, e.g. the folded 0x1ce3) tail-calls ``AP_NOTIFY_FN(attr)``.  The
    value pointer ``[x0]`` is never read (boot_start_seq may pass NULL).

    Entry 2 (right after Entry 1, reached from the retargeted
    ``bl AP_EVF_TEMP_SEND_FN`` at ``0x34c6628``): make Sony's original EVF
    call (and return its x0 result), read the 0x7d1 on/off getter, then send
    two 10-byte 0x0164 dev=1 frames through ``AP_BB_SEND_FN`` exactly like V3:
    ``A0 | (temp & 0xf)`` and ``B0 | (profile & 0xf)``.  On (onoff == 0) sends
    the current temp/profile getters; Off (onoff != 0) sends 4 / 15.

    Register/stack discipline: Entry 1 saves x29/x30 and x9 across the queue
    call; Entry 2 saves x19/x29/x30 and uses ``[sp,#0x18]`` (inside its 0x20
    frame) for the on/off snapshot; ``send`` has its own 0x30 frame.  Only
    caller-saved scratch registers (w0/w1/w2/w9/w10/w11) are touched otherwise;
    x19..x28, x29, x30 and SP are restored on every return path.
    """
    code = bytearray()

    def here() -> int:
        return AP_CAVE_VA + len(code)

    def emit(*words: int) -> None:
        for word in words:
            code.extend(struct.pack('<I', word))

    def movz_w(rd: int, imm16: int) -> None:
        emit(0x52800000 | ((imm16 & 0xFFFF) << 5) | rd)

    def bl(target: int) -> None:
        code.extend(_a64_bl(here(), target))

    # ---- Entry 1: notify tail ------------------------------------------
    emit(0xB9401009)                             # ldr w9, [x0, #0x10] ; attribute
    emit(0x711F493F)                             # cmp w9, #0x7d2
    pos_beq_7d2 = len(code); emit(0)             # b.eq queue
    emit(0x711F4D3F)                             # cmp w9, #0x7d3
    pos_beq_7d3 = len(code); emit(0)             # b.eq queue
    emit(0x711F453F)                             # cmp w9, #0x7d1
    pos_bne_tail = len(code); emit(0)            # b.ne tail (other attrs, e.g. 0x1ce3)
    queue_va = here()
    emit(0xA9BE7BFD, 0x910003FD)                 # stp x29, x30, [sp, #-0x20]! ; mov x29, sp
    emit(0xB90013E9)                             # str w9, [sp, #0x10]
    emit(0xD2800000)                             # mov x0, #0          ; no flag byte
    movz_w(1, 1)                                 # mov w1, #1          ; as Sony's callers
    emit(0xD2800002)                             # mov x2, #0          ; no completion callback
    bl(AP_QUEUE_EVF_TEMP_FN)                     # queue Sony's EVF sequence
    emit(0xB94013E9)                             # ldr w9, [sp, #0x10]
    emit(0xA8C27BFD)                             # ldp x29, x30, [sp], #0x20
    tail_va = here()
    emit(0x2A0903E0)                             # mov w0, w9
    code.extend(_a64_b(here(), AP_NOTIFY_FN))    # tail-call notify(attr)

    code[pos_beq_7d2:pos_beq_7d2 + 4] = _a64_b_cond(0x0, AP_CAVE_VA + pos_beq_7d2, queue_va)
    code[pos_beq_7d3:pos_beq_7d3 + 4] = _a64_b_cond(0x0, AP_CAVE_VA + pos_beq_7d3, queue_va)
    code[pos_bne_tail:pos_bne_tail + 4] = _a64_b_cond(0x1, AP_CAVE_VA + pos_bne_tail, tail_va)

    entry1_len = len(code)
    entry2_va = here()

    # ---- Entry 2: sequence thread --------------------------------------
    emit(0xA9BE7BFD, 0x910003FD)                 # stp x29, x30, [sp, #-0x20]! ; mov x29, sp
    emit(0xF9000BF3)                             # str x19, [sp, #0x10]
    bl(AP_EVF_TEMP_SEND_FN)                      # Sony's own dev=2 EVF request (always)
    emit(0xAA0003F3)                             # mov x19, x0        ; save its return value
    bl(AP_GET_ONOFF_FN)                          # w0 = 0 On / 1 Off (any nonzero = Off)
    emit(0xB9001BE0)                             # str w0, [sp, #0x18] ; snapshot onoff

    # temp: getter, then override with 4 unless onoff == 0
    bl(AP_GET_TEMP_FN)                           # w0 = current temp raw
    emit(0xB9401BE2)                             # ldr w2, [sp, #0x18]
    emit(0x7100005F)                             # cmp w2, #0
    pos_beq_temp = len(code); emit(0)            # b.eq keep_temp
    movz_w(0, OFF_TEMP_RAW)                      # mov w0, #4
    keep_temp = here()
    movz_w(1, TAG_TEMP)                          # mov w1, #0xA0
    pos_send_temp = len(code); emit(0)           # bl send

    # profile: getter, then override with 15 unless onoff == 0
    bl(AP_GET_PROFILE_FN)                        # w0 = current profile raw
    emit(0xB9401BE2)                             # ldr w2, [sp, #0x18]
    emit(0x7100005F)                             # cmp w2, #0
    pos_beq_prof = len(code); emit(0)            # b.eq keep_profile
    movz_w(0, OFF_PROFILE_RAW)                   # mov w0, #15
    keep_profile = here()
    movz_w(1, TAG_PROFILE)                       # mov w1, #0xB0
    pos_send_prof = len(code); emit(0)           # bl send

    emit(0xAA1303E0)                             # mov x0, x19        ; return EVF result
    emit(0xF9400BF3)                             # ldr x19, [sp, #0x10]
    emit(0xA8C27BFD, 0xD65F03C0)                 # ldp x29, x30, [sp], #0x20 ; ret

    code[pos_beq_temp:pos_beq_temp + 4] = _a64_b_cond(0x0, AP_CAVE_VA + pos_beq_temp, keep_temp)
    code[pos_beq_prof:pos_beq_prof + 4] = _a64_b_cond(0x0, AP_CAVE_VA + pos_beq_prof, keep_profile)

    entry2_len = len(code) - entry1_len
    send_va = here()

    # ---- send(w0 = value, w1 = tag) ------------------------------------
    # 10 B frame at [sp+0x14..0x1d]: <HHHHBB (0x200d, 0x0164, 0x000a, 0x8001,
    # dev=1, tag | value & 0xf)>; 16 B zeroed reply buffer at [sp+0x20..0x2f].
    emit(0xA9BD7BFD, 0x910003FD)                 # stp x29, x30, [sp, #-0x30]! ; mov x29, sp
    emit(0x12000C00)                             # and w0, w0, #0xf
    emit(0x2A01000A)                             # orr w10, w0, w1
    for off, value in ((0x14, 0x200D), (0x16, 0x0164), (0x18, 0x000A), (0x1A, 0x8001)):
        movz_w(11, value)
        emit(0x79000000 | ((off // 2) << 10) | (31 << 5) | 11)  # strh w11, [sp, #off]
    movz_w(11, 1)                                # dev = 1 (LCD)
    emit(0x390073EB)                             # strb w11, [sp, #0x1c]
    emit(0x390077EA)                             # strb w10, [sp, #0x1d]
    emit(0xA9027FFF)                             # stp xzr, xzr, [sp, #0x20]
    emit(0x5280E8E0, 0x72B25080)                 # mov w0, #0x0747 ; movk w0, #0x9284, lsl #16
    emit(0x910053E1)                             # add x1, sp, #0x14
    movz_w(2, 10)
    emit(0x910083E3)                             # add x3, sp, #0x20
    movz_w(4, 12)
    emit(0x94000000)                             # patched below: bl AP_BB_SEND_FN
    pos_bb_send = len(code) - 4
    emit(0xA8C37BFD, 0xD65F03C0)                 # ldp x29, x30, [sp], #0x30 ; ret

    code[pos_bb_send:pos_bb_send + 4] = _a64_bl(AP_CAVE_VA + pos_bb_send, AP_BB_SEND_FN)
    for pos in (pos_send_temp, pos_send_prof):
        code[pos:pos + 4] = _a64_bl(AP_CAVE_VA + pos, send_va)

    helper = bytes(code)
    if len(helper) > AP_CAVE_SIZE:
        raise ValueError(f'S-A helper exceeds cave: {len(helper)} > {AP_CAVE_SIZE}')

    layout = {
        'va': AP_CAVE_VA,
        'offset': AP_CAVE_VA,
        'len': len(helper),
        'sha256': sha256(helper),
        'cave_size': AP_CAVE_SIZE,
        'cave_end': AP_CAVE_VA + len(helper),
        'cave_free': AP_CAVE_SIZE - len(helper),
        'entry1_va': AP_CAVE_VA,
        'entry1_len': entry1_len,
        'entry2_va': entry2_va,
        'entry2_len': entry2_len,
        'send_va': send_va,
        'send_len': len(helper) - (send_va - AP_CAVE_VA),
        'old_helper_len': V3_HELPER_LEN,
        'old_entry2_va': V3_ENTRY2_VA,
    }
    return helper, layout


def assemble_switch_helper() -> bytes:
    """Return the S-A AArch64 helper (272 B) to place at ``AP_CAVE_VA``."""
    return _assemble_switch_helper()[0]


def helper_layout() -> dict:
    """Return the frozen layout/hash of the S-A helper."""
    return dict(_assemble_switch_helper()[1])


# ---------------------------------------------------------------------------
# Edit table (relative to R')
# ---------------------------------------------------------------------------
def expected_edits():
    """The exact edits applied to R' (all equal-length byte replacements).

    The helper replacement is split into two equal-length edits: the first
    224 B replace the V3 helper, the next 48 B replace stock dead-speech bytes
    that follow the old helper inside the 368 B cave.
    """
    helper, layout = _assemble_switch_helper()
    edits = []

    for name, at, stock, v3 in CLAMP_SPECS:
        edits.append({
            'id': f'restore_clamp_{name}',
            'kind': 'clamp_restore',
            'offset': at,
            'offset_hex': f'0x{at:x}',
            'old_hex': v3.hex(),
            'new_hex': stock.hex(),
            'old_len': len(v3),
            'new_len': len(stock),
            'region': '0x7d1 setter clamp (restore stock pass-through)',
        })

    edits.append({
        'id': 'hook_0x7d1_notify_tail',
        'kind': 'notify_hook',
        'offset': NOTIFY_0x7D1,
        'offset_hex': f'0x{NOTIFY_0x7D1:x}',
        'old_hex': NOTIFY_0x7D1_STOCK.hex(),
        'new_hex': _tail_patch(NOTIFY_0x7D1).hex(),
        'old_len': len(NOTIFY_0x7D1_STOCK),
        'new_len': 8,
        'region': '0x7d1 notify tail (b AP_CAVE_VA; nop)',
    })

    edits.append({
        'id': 'helper_head',
        'kind': 'helper_replace_head',
        'offset': AP_CAVE_VA,
        'offset_hex': f'0x{AP_CAVE_VA:x}',
        'old_hex': V3_HELPER.hex(),
        'new_hex': helper[:V3_HELPER_LEN].hex(),
        'old_len': V3_HELPER_LEN,
        'new_len': V3_HELPER_LEN,
        'region': 'dead speech body cave: first 224 B (V3 helper -> S-A helper)',
    })

    ext = len(helper) - V3_HELPER_LEN
    if ext > 0:
        old_ext = RPRIME_CAVE_TAIL[:ext]
        new_ext = helper[V3_HELPER_LEN:]
        edits.append({
            'id': 'helper_tail_extension',
            'kind': 'helper_replace_tail',
            'offset': AP_CAVE_VA + V3_HELPER_LEN,
            'offset_hex': f'0x{AP_CAVE_VA + V3_HELPER_LEN:x}',
            'old_hex': old_ext.hex(),
            'new_hex': new_ext.hex(),
            'old_len': len(old_ext),
            'new_len': len(new_ext),
            'region': 'dead speech body cave: +224..+272 (stock bytes -> S-A helper tail)',
        })
    elif ext < 0:
        raise ValueError('S-A helper shorter than V3 helper; unsupported edit layout')

    edits.append({
        'id': 'sequence_site_retarget',
        'kind': 'sequence_site_bl',
        'offset': AP_SEQUENCE_SITE,
        'offset_hex': f'0x{AP_SEQUENCE_SITE:x}',
        'old_hex': _sequence_patch(V3_ENTRY2_VA).hex(),
        'new_hex': _sequence_patch(layout['entry2_va']).hex(),
        'old_len': 4,
        'new_len': 4,
        'region': 'sequence thread `bl AP_EVF_TEMP_SEND_FN` -> Entry 2',
    })

    return edits


# ---------------------------------------------------------------------------
# Diff helper (used by evidence/tests; chunked to stay fast on 100 MB)
# ---------------------------------------------------------------------------
def diff_runs(old: bytes, new: bytes, *, limit: int | None = None):
    """Return contiguous differing byte runs as dicts (offset/len/old/new hex).

    Runs are merged across the 1 MiB scan chunks.  ``limit`` truncates the
    returned list after that many runs (``total_runs``/``total_bytes`` still
    cover the whole diff when ``limit`` is used? no -- callers that need exact
    totals do not pass limit).
    """
    if len(old) != len(new):
        raise ValueError(f'diff_runs size mismatch: {len(old)} != {len(new)}')
    runs = []
    chunk = 1 << 20
    n = len(old)
    for start in range(0, n, chunk):
        end = min(start + chunk, n)
        if old[start:end] == new[start:end]:
            continue
        i = start
        while i < end:
            if old[i] != new[i]:
                s = i
                while i < end and old[i] != new[i]:
                    i += 1
                if runs and runs[-1]['offset'] + runs[-1]['length'] == s:
                    prev = runs[-1]
                    prev['length'] += i - s
                    prev['old_hex'] += old[s:i].hex()
                    prev['new_hex'] += new[s:i].hex()
                else:
                    runs.append({
                        'offset': s,
                        'offset_hex': f'0x{s:x}',
                        'length': i - s,
                        'old_hex': old[s:i].hex(),
                        'new_hex': new[s:i].hex(),
                    })
            else:
                i += 1
    if limit is not None:
        return runs[:limit]
    return runs


def diff_summary(old: bytes, new: bytes) -> dict:
    runs = diff_runs(old, new)
    return {
        'runs': len(runs),
        'bytes': sum(r['length'] for r in runs),
        'items': runs,
    }


# ---------------------------------------------------------------------------
# State classification / verification
# ---------------------------------------------------------------------------
def _rprime_signature_problems(ap: bytes):
    problems = []
    for at, expected in RPRIME_MENU_WINDOWS + RPRIME_RELOC_WINDOWS:
        if _slice(ap, at, len(expected)) != expected:
            problems.append(f'R-prime menu signature differs at 0x{at:x}')
    return problems


def rprime_menu_signature_ok(ap: bytes) -> bool:
    return not _rprime_signature_problems(ap)


def classify_state(ap) -> str:
    """Best-effort state label; never raises for content differences."""
    try:
        ap = bytes(ap)
    except Exception:
        return 'invalid'
    layout = helper_layout()
    helper = assemble_switch_helper()
    if len(ap) == APFW_SIZE:
        sha = sha256(ap)
        if sha == STOCK_SHA256:
            return 'stock'
        if sha == V3_APPFW_SHA256:
            return 'v3'
        if sha == RPRIME_SHA256:
            return 'rprime'
    gate = _slice(ap, AP_SPEECH_GATE, 8)
    clamps = tuple(_slice(ap, at, 4) for _n, at, _s, _v in CLAMP_SPECS)
    stock_clamps = tuple(stock for _n, _at, stock, _v in CLAMP_SPECS)
    v3_clamps = tuple(v3 for _n, _at, _s, v3 in CLAMP_SPECS)
    tail_7d1 = _slice(ap, NOTIFY_0x7D1, 8)
    tail_7d2 = _slice(ap, NOTIFY_0x7D2, 8)
    tail_7d3 = _slice(ap, NOTIFY_0x7D3, 8)
    tail_7d1_stock = NOTIFY_0x7D1_STOCK
    tail_7d2_stock = NOTIFY_0x7D2_STOCK
    tail_7d3_stock = NOTIFY_0x7D3_STOCK
    tail_7d1_patched = _tail_patch(NOTIFY_0x7D1)
    tail_7d2_patched = _tail_patch(NOTIFY_0x7D2)
    tail_7d3_patched = _tail_patch(NOTIFY_0x7D3)
    cave_head = _slice(ap, AP_CAVE_VA, len(helper))
    cave_old = _slice(ap, AP_CAVE_VA, V3_HELPER_LEN)
    cave_stock = _slice(ap, AP_CAVE_VA, 8)
    seq = _slice(ap, AP_SEQUENCE_SITE, 4)
    seq_stock = _a64_bl(AP_SEQUENCE_SITE, AP_EVF_TEMP_SEND_FN)
    seq_old = _a64_bl(AP_SEQUENCE_SITE, V3_ENTRY2_VA)
    seq_new = _a64_bl(AP_SEQUENCE_SITE, layout['entry2_va'])

    if (gate == SPEECH_GATE_PATCHED and clamps == stock_clamps
            and tail_7d1 == tail_7d1_patched and tail_7d2 == tail_7d2_patched
            and tail_7d3 == tail_7d3_patched and cave_head == helper and seq == seq_new):
        return 'switch'
    if (gate == SPEECH_GATE_PATCHED and clamps == v3_clamps
            and tail_7d1 == tail_7d1_stock and tail_7d2 == tail_7d2_patched
            and tail_7d3 == tail_7d3_patched and cave_old == V3_HELPER and seq == seq_old):
        return 'rprime' if rprime_menu_signature_ok(ap) else 'v3'
    if (gate == SPEECH_GATE_PATCHED and clamps == v3_clamps
            and tail_7d1 == tail_7d1_stock and tail_7d2 == tail_7d2_stock
            and tail_7d3 == tail_7d3_stock and cave_stock == bytes.fromhex('a13d02d0731d0290')
            and seq == seq_stock):
        return 'voice_locked'
    if (gate == SPEECH_GATE_STOCK and clamps == stock_clamps
            and tail_7d1 == tail_7d1_stock and tail_7d2 == tail_7d2_stock
            and tail_7d3 == tail_7d3_stock and seq == seq_stock):
        return 'stock'
    return 'inconsistent'


def verify_switch(ap) -> dict:
    """Structured verification of the S-A switch (never raises for bad bytes)."""
    try:
        ap = bytes(ap)
    except Exception:
        return {'ok': False, 'state': 'invalid', 'failed': ['input'], 'checks': [],
                'sha256': None, 'size': None}
    checks = []

    def chk(name: str, ok: bool, detail: str = '') -> None:
        checks.append({'name': name, 'ok': bool(ok), 'detail': detail})

    helper, layout = _assemble_switch_helper()
    chk('size', len(ap) == APFW_SIZE, f'{len(ap)} (expected {APFW_SIZE})')
    chk('speech_gate_patched', _slice(ap, AP_SPEECH_GATE, 8) == SPEECH_GATE_PATCHED,
        _slice(ap, AP_SPEECH_GATE, 8).hex())

    for name, at, stock, v3 in CLAMP_SPECS:
        cur = _slice(ap, at, 4)
        chk(f'clamp_{name}_stock', cur == stock,
            f'at 0x{at:x}: {cur.hex()} (stock {stock.hex()}, V3-clamped {v3.hex()})')

    for attr, at, stock in (('0x7d1', NOTIFY_0x7D1, NOTIFY_0x7D1_STOCK),
                            ('0x7d2', NOTIFY_0x7D2, NOTIFY_0x7D2_STOCK),
                            ('0x7d3', NOTIFY_0x7D3, NOTIFY_0x7D3_STOCK)):
        cur = _slice(ap, at, 8)
        chk(f'notify_{attr}_patched', cur == _tail_patch(at),
            f'at 0x{at:x}: {cur.hex()} (stock {stock.hex()})')

    seq_expected = _sequence_patch(layout['entry2_va'])
    chk('sequence_site_patched', _slice(ap, AP_SEQUENCE_SITE, 4) == seq_expected,
        f'at 0x{AP_SEQUENCE_SITE:x}: {_slice(ap, AP_SEQUENCE_SITE, 4).hex()} (expected {seq_expected.hex()})')

    chk('helper_exact', _slice(ap, AP_CAVE_VA, len(helper)) == helper,
        f'len={len(helper)} sha256={sha256(helper)}')
    chk('helper_size', len(helper) <= AP_CAVE_SIZE,
        f'{len(helper)} <= {AP_CAVE_SIZE}')
    chk('cave_bounds', AP_CAVE_VA + len(helper) <= AP_CAVE_VA + AP_CAVE_SIZE,
        f'0x{AP_CAVE_VA:x}..0x{AP_CAVE_VA + len(helper):x} <= 0x{AP_CAVE_VA + AP_CAVE_SIZE:x}')
    ext = len(helper) - V3_HELPER_LEN
    tail_at = AP_CAVE_VA + len(helper)
    tail_n = AP_CAVE_SIZE - len(helper)
    chk('cave_tail_stock', _slice(ap, tail_at, tail_n) == RPRIME_CAVE_TAIL[ext:ext + tail_n],
        f'0x{tail_at:x}..+{tail_n} remains stock dead-speech bytes')
    chk('entry2_in_cave', AP_CAVE_VA <= layout['entry2_va'] < AP_CAVE_VA + AP_CAVE_SIZE,
        f'entry2_va=0x{layout["entry2_va"]:x}')

    for at, expected in AP_CONTEXT_STOCK:
        cur = _slice(ap, at, len(expected))
        chk(f'context_0x{at:x}', cur == expected,
            f'{cur.hex()} (expected {expected.hex()})')

    failed = [c['name'] for c in checks if not c['ok']]
    state = classify_state(ap)
    return {
        'ok': not failed,
        'state': state,
        'failed': failed,
        'checks': checks,
        'sha256': sha256(ap),
        'size': len(ap),
        'helper': {
            'len': len(helper),
            'sha256': sha256(helper),
            'entry1_va': layout['entry1_va'],
            'entry1_len': layout['entry1_len'],
            'entry2_va': layout['entry2_va'],
            'entry2_len': layout['entry2_len'],
            'send_va': layout['send_va'],
            'send_len': layout['send_len'],
            'cave_end': layout['cave_end'],
            'cave_free': layout['cave_free'],
        },
    }


def verify(ap) -> dict:
    """Alias for :func:`verify_switch` (integrator-friendly name)."""
    return verify_switch(ap)


def active(ap) -> bool:
    """True iff the complete S-A switch is installed (all checks pass)."""
    return bool(verify_switch(ap)['ok'])


def assert_active(ap) -> dict:
    report = verify_switch(ap)
    if not report['ok']:
        raise ValueError('S-A switch is not installed: ' + ', '.join(report['failed']))
    return report


# ---------------------------------------------------------------------------
# R' input validation + apply
# ---------------------------------------------------------------------------
def _rprime_structural_problems(ap: bytes):
    problems = []
    if len(ap) != APFW_SIZE:
        problems.append(f'size {len(ap)} != {APFW_SIZE}')
        return problems
    layout = helper_layout()
    if _slice(ap, AP_SPEECH_GATE, 8) != SPEECH_GATE_PATCHED:
        problems.append('speech gate 0x17b07cc is not the V3 patched mov w0,#0; ret')
    for name, at, stock, v3 in CLAMP_SPECS:
        if _slice(ap, at, 4) != v3:
            problems.append(f'0x7d1 clamp {name} at 0x{at:x} is not V3-clamped (expected {v3.hex()})')
    if _slice(ap, NOTIFY_0x7D1, 8) != NOTIFY_0x7D1_STOCK:
        problems.append('0x7d1 notify tail 0x1c11ee0 is not stock (already hooked?)')
    if _slice(ap, NOTIFY_0x7D2, 8) != _tail_patch(NOTIFY_0x7D2):
        problems.append('0x7d2 notify tail is not hooked to AP_CAVE_VA')
    if _slice(ap, NOTIFY_0x7D3, 8) != _tail_patch(NOTIFY_0x7D3):
        problems.append('0x7d3 notify tail is not hooked to AP_CAVE_VA')
    if _slice(ap, AP_CAVE_VA, V3_HELPER_LEN) != V3_HELPER:
        problems.append('224 B V3 helper not found at 0x17b07fc')
    if _slice(ap, AP_CAVE_VA + V3_HELPER_LEN, len(RPRIME_CAVE_TAIL)) != RPRIME_CAVE_TAIL:
        problems.append('cave tail after the V3 helper is not stock dead-speech bytes')
    if _slice(ap, AP_SEQUENCE_SITE, 4) != _a64_bl(AP_SEQUENCE_SITE, V3_ENTRY2_VA):
        problems.append('sequence site 0x34c6628 is not the V3/R\' bl to old Entry 2')
    for at, expected in AP_CONTEXT_STOCK:
        if _slice(ap, at, len(expected)) != expected:
            problems.append(f'AP context window differs at 0x{at:x}')
    problems.extend(_rprime_signature_problems(ap))
    return problems


def validate_rprime(ap_rprime, *, strict: bool = True) -> dict:
    """Assert that ``ap_rprime`` is the R' candidate (or R' plus unrelated edits).

    ``strict=True`` (default) requires SHA-256 ``f7a1f651...``.  ``strict=False``
    requires the complete switch-relevant R' structure **and** the R' menu-move
    signature (page 0x36 entries 9..11, SR group count/children, 5 reloc
    r_offsets), which tolerates later edits outside those regions (e.g. V4-C
    row/option label edits).  Returns a small info dict or raises ValueError.
    """
    ap = bytes(ap_rprime)
    sha = sha256(ap)
    if strict and sha != RPRIME_SHA256:
        raise ValueError(f'input is not the R-prime candidate: sha256={sha}')
    problems = _rprime_structural_problems(ap)
    if problems:
        raise ValueError('input is not an R-prime-based candidate: ' + '; '.join(problems))
    return {'sha256': sha, 'size': len(ap), 'strict': strict}


def apply_switch(ap_rprime, *, strict: bool = True) -> bytes:
    """Apply the S-A switch to the R' candidate and return the full appFw.

    Pure function.  Does not write any file.  Asserts the R' input state
    (gate patched, clamps V3-clamped, 0x7d1 tail stock, 0x7d2/0x7d3 tails
    patched, old 224 B helper + stock cave tail, old sequence site, context
    windows, R' menu signature) and verifies the result before returning.
    """
    ap = bytes(ap_rprime)
    info = validate_rprime(ap, strict=strict)
    helper, layout = _assemble_switch_helper()
    out = bytearray(ap)

    # 1) 0x7d1 setter clamps -> stock pass-through.
    for _name, at, stock, _v3 in CLAMP_SPECS:
        out[at:at + len(stock)] = stock
    # 2) 0x7d1 notify tail -> b AP_CAVE_VA; nop.
    out[NOTIFY_0x7D1:NOTIFY_0x7D1 + 8] = _tail_patch(NOTIFY_0x7D1)
    # 3) replace the V3 helper with the S-A helper (stays inside the 368 B cave).
    out[AP_CAVE_VA:AP_CAVE_VA + len(helper)] = helper
    # 4) retarget the sequence-site bl to the new Entry 2.
    out[AP_SEQUENCE_SITE:AP_SEQUENCE_SITE + 4] = _sequence_patch(layout['entry2_va'])

    result = bytes(out)
    report = verify_switch(result)
    if not report['ok']:
        raise AssertionError('S-A switch self-check failed: ' + ', '.join(report['failed']))
    if strict and SA_CANDIDATE_SHA256 != 'PENDING' and sha256(result) != SA_CANDIDATE_SHA256:
        raise AssertionError(
            'S-A candidate SHA-256 drifted: ' + sha256(result) + ' != ' + SA_CANDIDATE_SHA256)
    if info['sha256'] == RPRIME_SHA256 and sha256(result) != SA_CANDIDATE_SHA256 and SA_CANDIDATE_SHA256 != 'PENDING':
        raise AssertionError('exact R-prime input must produce the frozen S-A candidate sha')
    return result

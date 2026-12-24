"""A7CR CP live engine (PR #123 head 3a9b6f95): layout, relocation, state table and Thumb-2 Unicorn tests."""
from __future__ import annotations

import struct
import unittest

import _helpers as H
import a7cr_sc_common as sc
import a7cr_live_cp as m

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR as LR, UC_ARM_REG_R0 as R0, UC_ARM_REG_R1 as R1, UC_ARM_REG_R2 as R2,
    UC_ARM_REG_R3 as R3, UC_ARM_REG_R4 as R4, UC_ARM_REG_R5 as R5, UC_ARM_REG_SP as SP,
)

STACK = H.STACK
BUF = H.BUF
SENTINEL = H.SENTINEL
OUT_B, OUT_G, OUT_R = 0x03009200, 0x03009201, 0x03009202
MAT2_PTR = H.MAT2_PTR
GAMMA_PTR = MAT2_PTR - 0x128
MSG = H.PAYLOAD                      # 16-byte fake BB message: dev at +8, value at +9
SLOT_TABLE = m.VPH_SLOT_CH_TABLE_VA
SLOT0_REQUEST = m.VPH_SLOT0_DIRTY_VA
ACTIVE = m.VPH_SLOT0_ACTIVE_VA
TICK_FN = 0xBE26C0                   # vph_refresh_tick (A7CR)
TICK_HELPERS = (0x558D34, 0x559728, 0x558A74)
GAIN_HOOK_VA = m.CP_BASE + 0x4516E2  # gain caller 1 (cave gain veneer)
MAT2_HOOK_VA = m.CP_BASE + 0x4515A8  # mat2 caller (cave mat2 veneer +8)
IPC_HOOK_VA = m.CP_BASE + m.CP_IPC_HOOK_FILE
IPC_ANSWER_VA = IPC_HOOK_VA + 4 + m.CP_IPC_REPLY_OFFSET   # 0x1C4600
TICK_HOOK_VA = m.CP_BASE + m.CP_TICK_HOOK_FILE


class LiveLayout(unittest.TestCase):
    """Static + relocation tests for the relocated head assembler."""

    def test_sizes_and_addresses(self):
        cave, code, meta = m.assemble_live_cp(None)
        self.assertEqual(len(cave), 176)
        self.assertEqual(len(code), m.LIVE_CODE_BYTES)
        self.assertEqual(len(code), 1044)
        self.assertEqual(meta['code_bytes'], 1044)
        self.assertEqual(meta['live_code_va'], m.LIVE_CODE_VA)
        self.assertEqual(meta['live_state_va'], m.LIVE_STATE_VA)
        self.assertEqual(m.LIVE_CODE_VA, 0xC2F4E0)
        # round 2: state moved off the AP=7 RO-X code page (0xC2F000) to the
        # AP=1 RW-XN page 0x10C000; file 0x4800 is 64 B of zero in both stock images.
        self.assertEqual(m.LIVE_STATE_VA, 0x10C800)
        self.assertEqual(m.LIVE_CODE_FILE, 0xB274E0)
        self.assertEqual(m.LIVE_STATE_FILE, 0x4800)
        self.assertEqual(m.LIVE_STATE_BYTES, 0x40)
        # no overlap: cave [0xC2F3E0,0xC2F490), code [0xC2F4E0,0xC2F8F4) in the
        # .text tail zero run; state [0x10C800,0x10C840) in its own RW page.
        self.assertLessEqual(m.CAVE_VA + m.CAVE_SIZE, m.LIVE_CODE_VA)
        self.assertLessEqual(m.LIVE_CODE_VA + len(code), m.ZERO_RUN_VA_END)
        self.assertLessEqual(m.LIVE_STATE_FILE + m.LIVE_STATE_BYTES, m.ZERO_RUN_FILE_START)
        self.assertNotEqual(m.LIVE_STATE_VA & ~0xFFF, m.LIVE_CODE_VA & ~0xFFF)
        # state page must be the AP=1 (RW) / XN=1 page from the boot+Main MMU replay
        self.assertEqual(m.LIVE_STATE_PAGE_VA, 0x10C000)
        self.assertEqual(m.LIVE_STATE_PAGE_FILE, 0x4000)
        self.assertEqual(m.LIVE_STATE_MMU_L2 & ~0xFFF, m.LIVE_STATE_PAGE_VA)
        self.assertEqual(((m.LIVE_STATE_MMU_L2 >> 4) & 3) | ((m.LIVE_STATE_MMU_L2 >> 7) & 4),
                         m.LIVE_STATE_MMU_AP)
        self.assertEqual(m.LIVE_STATE_MMU_AP, 1)
        self.assertTrue(m.LIVE_STATE_MMU_L2 & 1)
        self.assertIs(m.LIVE_STATE_MMU_XN, True)
        self.assertEqual(m.LIVE_STATE_MMU_L1, 0x1B8C011)
        self.assertEqual(meta['compute_va'], m.LIVE_CODE_VA)
        # internal entry order and offsets (head layout)
        offs = {k: meta[k] - meta['live_code_va'] for k in (
            'compute_va', 'ipc_handler_va', 'rgbgain_handler_va', 'mat2_gam49_handler_va',
            'tick_tail_va', 'temp_table_va', 'profile_table_va')}
        self.assertEqual(offs, {'compute_va': 0x0, 'ipc_handler_va': 0x64, 'rgbgain_handler_va': 0xD8,
                                'mat2_gam49_handler_va': 0x13C, 'tick_tail_va': 0x208,
                                'temp_table_va': 0x238, 'profile_table_va': 0x254})
        # Cave = 4 veneers + nops + 28 byte boot cfg
        for i, key in enumerate(('rgbgain_handler_va', 'mat2_gam49_handler_va',
                                 'ipc_handler_va', 'tick_tail_va')):
            self.assertEqual(cave[i * 8:i * 8 + 4], bytes.fromhex('dff800f0'))
            self.assertEqual(struct.unpack_from('<I', cave, i * 8 + 4)[0], meta[key] | 1)
        self.assertEqual(cave[148:], m.encode_boot_config(None))
        self.assertEqual(cave[m.CFG_FILE - m.CAVE_FILE + 3] & 0xF0, m.FLAG_LIVE_MAGIC)

    def test_demo_boot_config_changes_only_profile_table_and_cfg(self):
        cave0, code0, meta0 = m.assemble_live_cp(None)
        cave1, code1, meta1 = m.assemble_live_cp(H.DEMO)
        self.assertEqual(meta0, meta1)
        self.assertEqual(len(code0), len(code1))
        diff = [i for i, (a, b) in enumerate(zip(code0, code1)) if a != b]
        # Head profiles 1..14 are relative tweaks on the boot preset and the
        # temperature gains follow the boot preset tone, so both lookup tables may
        # differ; code before the temperature table must not.
        tbl = meta0['temp_table_va'] - meta0['live_code_va']
        self.assertTrue(diff)
        self.assertEqual(tbl, 0x238)
        self.assertTrue(all(tbl <= i < len(code0) for i in diff), (diff[0], diff[-1]))
        prof = meta0['profile_table_va'] - meta0['live_code_va']
        self.assertTrue(any(i >= prof for i in diff), 'profile table differs')
        self.assertEqual(cave0[:148], cave1[:148])
        self.assertNotEqual(cave0[148:], cave1[148:])

    def test_relocation_code_base_is_position_independent(self):
        _, code0, meta0 = m.assemble_live_cp(None)
        for alt in (m.CAVE_VA + 0x300, 0xC2FD00):
            _, code1, meta1 = m.assemble_live_cp(None, live_code_va=alt)
            self.assertEqual(code0, code1, hex(alt))
            self.assertEqual(meta1['live_code_va'], alt)
            self.assertEqual(meta1['compute_va'], alt)
            self.assertEqual(meta1['temp_table_va'] - alt, meta0['temp_table_va'] - meta0['live_code_va'])
            self.assertEqual(meta1['profile_table_va'] - alt, meta0['profile_table_va'] - meta0['live_code_va'])

    def test_relocation_state_literal_is_the_only_absolute_operand(self):
        _, code0, _ = m.assemble_live_cp(None)
        old_state, new_state = m.LIVE_STATE_VA, m.LIVE_STATE_VA - 0x80
        moved = m.assemble_live_cp(None, live_state_va=new_state)[1]
        expected = bytearray(code0)
        total = 0
        for rd in (1, 3, 4, 6):
            old = m._lit32(rd, old_state)
            new = m._lit32(rd, new_state)
            n = expected.count(old)
            if n:
                total += n
                expected = bytearray(bytes(expected).replace(old, new))
        self.assertEqual(total, 4, 'four state literals (compute/ipc/mat2/tick)')
        self.assertEqual(bytes(expected), moved)

    def test_state_zero_is_boot_state(self):
        d = m.decode_live_state(bytes(m.LIVE_STATE_BYTES))
        self.assertEqual(d['temp_idx'], 4)
        self.assertEqual(d['temp_ab'], 0.0)
        self.assertEqual(d['color_idx'], 7)
        self.assertEqual(d['display'], 8)
        self.assertEqual(d['profile_label_en'], 'Firmware Default')
        self.assertEqual(d['profile_label_zh'], '固件默认')
        self.assertEqual(d['dirty'], 0)
        # round 2: the 64 B state block at file 0x4800 / VA 0x10C800 is zero on
        # both stock images, and the candidate never changes those bytes.
        for name, img in (('studio211', H.studio_cp()), ('golden201', H.golden_cp())):
            with self.subTest(image=name):
                state = img[m.LIVE_STATE_FILE:m.LIVE_STATE_FILE + m.LIVE_STATE_BYTES]
                self.assertEqual(len(state), m.LIVE_STATE_BYTES)
                self.assertEqual(state, bytes(m.LIVE_STATE_BYTES))
                # the old 0xC2FFC0 block is zero too (it is simply unused now)
                self.assertEqual(img[0xB27FC0:0xB28000], bytes(0x40))
        cand = m.patch_cp_live(H.studio_cp(), None)
        self.assertEqual(cand[m.LIVE_STATE_FILE:m.LIVE_STATE_FILE + m.LIVE_STATE_BYTES],
                         bytes(m.LIVE_STATE_BYTES))

    def test_state_encode_decode_all_112_and_query_table(self):
        table = m.live_state_query_table()
        boot_norm = sc.normalize(H.DEMO)
        self.assertEqual(len(table), 112)
        for t in range(7):
            for c in range(16):
                raw = m.encode_live_state(t, c, 0)
                self.assertEqual(len(raw), m.LIVE_STATE_BYTES)
                self.assertEqual((raw[5], raw[6], raw[7]), (t ^ 4, c ^ 7, 0))
                d = m.decode_live_state(raw)
                self.assertEqual(d['temp_idx'], t)
                self.assertEqual(d['color_idx'], c)
                self.assertEqual(d['display'], 15 - c)
                self.assertEqual(d['dirty'], 0)
                cfg = m.compute_active_config(boot_norm, t, c)
                self.assertEqual(cfg[3] & 0xF0, m.FLAG_LIVE_MAGIC)
        self.assertEqual(len({(r['temp_idx'], r['color_idx']) for r in table}), 112)
        # V3: color_idx 7 -> display 8 = firmware default (BOOT_DEFAULT); every color_idx has 7 temp rows
        self.assertEqual(sum(1 for r in table if r['color_idx'] == 7), 7)
        self.assertTrue(all(r['display'] == 8 and r['profile_label_en'] == 'Firmware Default'
                            for r in table if r['color_idx'] == 7))
        self.assertEqual(sum(1 for r in table if r['display'] == 8), 7)

    def test_state_dirty_values(self):
        for dirty in (0, 1, 2):
            d = m.decode_live_state(m.encode_live_state(0, 0, dirty))
            self.assertEqual(d['dirty'], dirty)
            self.assertEqual(d['temp_idx'], 0)
            self.assertEqual(d['color_idx'], 0)

    def test_legacy_layout_is_rejected(self):
        # Old base candidate (hooked 0x5CBDCC) must be reported as legacy, not active.
        old = H.OLD_STUDIO_CAND_SHA
        self.assertTrue(old)
        # Build a synthetic legacy marker in a copy of stock: patch the legacy hook BL word.
        cp = bytearray(H.studio_cp())
        at = m.CP_LEGACY_IPC_HOOK_FILE
        cp[at:at + 4] = sc._bl(m.CP_BASE + at, m.CAVE_VA + 16)
        self.assertTrue(m.legacy_menu_present(bytes(cp)))
        self.assertFalse(m.legacy_menu_present(H.studio_cp()))


class LiveUnicorn(unittest.TestCase):
    """Thumb-2 Unicorn emulation of the relocated live engine entries (head semantics)."""

    @classmethod
    def setUpClass(cls):
        cls.boot = H.DEMO
        cls.boot_norm = sc.normalize(H.DEMO)
        cls.stock = H.studio_cp()
        cls.cand = m.patch_cp_live(cls.stock, cls.boot)
        cls.uc = H.build_uc(cls.cand)
        _, cls.code, cls.meta = m.assemble_live_cp(cls.boot)
        cls.captured = {'through': [], 'setgain': [], 'setmat2': [], 'ticktarget': [], 'forward': []}
        uc = cls.uc
        for addr in (0xBCEA70, 0xBE7348, 0xBE6CB0, 0xBE7412, 0xBE2D2A):
            uc.mem_write(addr, b'\x70\x47')  # bx lr
        # Forward target 0x1CE698: record + return to SENTINEL (ldr r1,[pc,#0]; bx r1; .word SENTINEL|1)
        uc.mem_write(m.CP_IPC_TARGET, struct.pack('<HH', 0x4900, 0x4708) + struct.pack('<I', SENTINEL | 1))
        for addr in TICK_HELPERS:
            uc.mem_write(addr, b'\x70\x47')
        for name, addr in (('through', 0xBE7348), ('setgain', 0xBE7412),
                           ('setmat2', 0xBE6CB0), ('ticktarget', 0xBE2D2A)):
            def cb(u, a, sz, _n, name=name):
                cls.captured[name].append(tuple(u.reg_read(r) for r in (R0, R1, R2, R3)))
            uc.hook_add(UC_HOOK_CODE, cb, begin=addr, end=addr)
        def _forward(u, a, sz, _n):
            cls.captured['forward'].append(tuple(u.reg_read(r) for r in (R0, R1, R2, R3)))
        uc.hook_add(UC_HOOK_CODE, _forward, begin=m.CP_IPC_TARGET, end=m.CP_IPC_TARGET)
        # Answer path of the real hook site returns to 0x1C4600: stop there.
        def _answer(u, a, sz, _n):
            u.emu_stop()
        uc.hook_add(UC_HOOK_CODE, _answer, begin=IPC_ANSWER_VA, end=IPC_ANSWER_VA)

    def setUp(self):
        for v in self.captured.values():
            v.clear()
        uc = self.uc
        uc.mem_write(m.LIVE_STATE_VA, bytes(m.LIVE_STATE_BYTES))
        uc.mem_write(SLOT_TABLE, struct.pack('<I', 1))
        uc.mem_write(SLOT0_REQUEST, struct.pack('<I', 0))
        uc.mem_write(ACTIVE, struct.pack('<I', 1))
        self._set_getter_stub((128, 128, 128))

    # ---- helpers ---------------------------------------------------------
    def _set_getter_stub(self, vals):
        """Patch VPH_GET_RGB_GAIN (0xBCEA70) to a B.W into a tiny write-out stub."""
        vb, vg, vr = vals
        code = struct.pack('<H', 0x2300 | vb) + struct.pack('<H', 0x7003)
        code += struct.pack('<H', 0x2300 | vg) + struct.pack('<H', 0x700B)
        code += struct.pack('<H', 0x2300 | vr) + struct.pack('<H', 0x7013) + b'\x70\x47'
        self.uc.mem_write(H.STUB, code)
        self.uc.mem_write(0xBCEA70, sc._b_w(0xBCEA70, H.STUB))
        self.uc.ctl_remove_cache(H.STUB, H.STUB + 16)

    def _state(self, t, c, dirty=0):
        self.uc.mem_write(m.LIVE_STATE_VA, m.encode_live_state(t, c, dirty))

    def _run(self, entry_va, until=SENTINEL, *, pre=None, lr=None):
        uc = self.uc
        uc.reg_write(SP, STACK)
        uc.reg_write(LR, (SENTINEL | 1) if lr is None else lr)
        if pre:
            pre(uc)
        uc.emu_start(entry_va | 1, until)
        self.assertEqual(uc.reg_read(SP), STACK, 'stack not restored')

    def _read_state(self):
        return bytes(self.uc.mem_read(m.LIVE_STATE_VA, m.LIVE_STATE_BYTES))

    def _run_compute(self, t, c):
        self._state(t, c, 0)
        self.uc.mem_write(BUF, bytes(28))
        self._run(self.meta['compute_va'], pre=lambda u: u.reg_write(R0, BUF))
        return bytes(self.uc.mem_read(BUF, 28))

    # ---- compute_active --------------------------------------------------
    def test_compute_active_all_112_matches_python(self):
        for t in range(7):
            for c in range(16):
                with self.subTest(t=t, c=c):
                    got = self._run_compute(t, c)
                    exp = m.compute_active_config(self.boot_norm, t, c)
                    self.assertEqual(got, exp)

    # ---- IPC handler (head: msg=r0; dev at +8; value at +9) --------------
    def _set_msg(self, dev, value):
        buf = bytearray(16)
        buf[8] = dev
        buf[9] = value
        self.uc.mem_write(MSG, bytes(buf))

    def _run_ipc_direct(self, dev, value):
        self._set_msg(dev, value)

        def pre(u):
            u.reg_write(R0, MSG)
            u.reg_write(R5, 0x55)
        # answer path adds 0x12 to the saved LR; forward path stub returns to SENTINEL
        self._run(self.meta['ipc_handler_va'], pre=pre, lr=(SENTINEL - m.CP_IPC_REPLY_OFFSET) | 1)

    def test_ipc_handler_direct_tags_clamp_and_sanitize(self):
        uc = self.uc
        # 0x7d2 value 1 -> temp_idx 1: state[5]=1^4=5, dirty=1, request=1
        self._run_ipc_direct(1, 0xA1)
        st = self._read_state()
        self.assertEqual(st[5], 1 ^ 4)
        self.assertEqual(st[7], 1)
        self.assertEqual(struct.unpack('<I', uc.mem_read(SLOT0_REQUEST, 4))[0], 1)
        self.assertEqual(uc.mem_read(MSG + 9, 1)[0], 0xA1, 'claimed message payload is left for Sony answer path')
        self.assertEqual(uc.reg_read(R5), 0, 'answer status r5 = 0')
        d = m.decode_live_state(st)
        self.assertEqual((d['temp_idx'], d['color_idx'], d['display']), (1, 7, 8))
        self.assertEqual(self.captured['forward'], [])

        # 0x7d3 value 6 -> profile 6 -> display 9
        self._run_ipc_direct(1, 0xB6)
        st = self._read_state()
        self.assertEqual(st[5], 1 ^ 4)
        self.assertEqual(st[6], 6 ^ 7)
        d = m.decode_live_state(st)
        self.assertEqual((d['color_idx'], d['display']), (6, 9))

        # unchanged selection -> answer without dirty (dirty stays 0, request stays 0)
        self._state(4, 7, 0)
        uc.mem_write(SLOT0_REQUEST, struct.pack('<I', 0))
        self._run_ipc_direct(1, 0xA4)
        st = self._read_state()
        self.assertEqual(st[7], 0)
        self.assertEqual(struct.unpack('<I', uc.mem_read(SLOT0_REQUEST, 4))[0], 0)
        self.assertEqual(self.captured['forward'], [])

        # untagged Sony payload: forwarded untouched
        before = self._read_state()
        self._run_ipc_direct(1, 0x05)
        self.assertEqual(self._read_state(), before)
        self.assertEqual(uc.mem_read(MSG + 9, 1)[0], 0x05)
        self.assertEqual(len(self.captured['forward']), 1)
        self.assertEqual(self.captured['forward'][0][0], MSG)

        # EVF (dev 2): forwarded untouched even when tagged
        before = self._read_state()
        self._run_ipc_direct(2, 0xA1)
        self.assertEqual(self._read_state(), before)
        self.assertEqual(uc.mem_read(MSG + 9, 1)[0], 0xA1)
        self.assertEqual(len(self.captured['forward']), 2)

        # temp value 7 is clamped to 6 before XOR: state[5]=6^4=2
        self._state(0, 0, 0)
        self._run_ipc_direct(1, 0xA7)
        self.assertEqual(self._read_state()[5], 6 ^ 4)
        self.assertEqual(m.decode_live_state(self._read_state())['temp_idx'], 6)

        # profile raw 15 -> display 0 (V3: absolute stock pass-through)
        self._run_ipc_direct(1, 0xBF)
        d = m.decode_live_state(self._read_state())
        self.assertEqual((d['color_idx'], d['display']), (15, 0))

    def test_ipc_active_guard(self):
        # LCD not active: dirty is recorded but the refresh request is not raised.
        uc = self.uc
        uc.mem_write(ACTIVE, struct.pack('<I', 0))
        self._state(4, 7, 0)
        self._run_ipc_direct(1, 0xA2)
        st = self._read_state()
        self.assertEqual(st[5], 2 ^ 4)
        self.assertEqual(st[7], 1)
        self.assertEqual(struct.unpack('<I', uc.mem_read(SLOT0_REQUEST, 4))[0], 0)
        self.assertEqual(self.captured['forward'], [])
        # And with active==1 the same selection raises the request.
        uc.mem_write(ACTIVE, struct.pack('<I', 1))
        self._state(4, 7, 0)
        self._run_ipc_direct(1, 0xA2)
        self.assertEqual(struct.unpack('<I', uc.mem_read(SLOT0_REQUEST, 4))[0], 1)

    def test_ipc_via_real_hook_site(self):
        uc = self.uc
        self._set_msg(1, 0xA3)

        def pre(u):
            u.reg_write(R0, MSG)
            u.reg_write(R5, 0x77)
        self._run(IPC_HOOK_VA, until=0, pre=pre, lr=SENTINEL | 1)
        st = self._read_state()
        self.assertEqual(st[5], 3 ^ 4)
        self.assertEqual(st[7], 1)
        self.assertEqual(struct.unpack('<I', uc.mem_read(SLOT0_REQUEST, 4))[0], 1)
        self.assertEqual(uc.reg_read(R5), 0)
        self.assertEqual(uc.reg_read(SP), STACK)
        self.assertEqual(self.captured['forward'], [])

    def test_ipc_via_real_hook_site_untagged_forwards(self):
        uc = self.uc
        self._set_msg(1, 0x05)
        before = self._read_state()

        def pre(u):
            u.reg_write(R0, MSG)
        self._run(IPC_HOOK_VA, until=SENTINEL, pre=pre, lr=SENTINEL | 1)
        self.assertEqual(self._read_state(), before)
        self.assertEqual(len(self.captured['forward']), 1)
        self.assertEqual(self.captured['forward'][0][0], MSG)

    # ---- rgbgain handler -------------------------------------------------
    def _run_gain(self, slot=0, vals=(128, 128, 128)):
        self._set_getter_stub(vals)
        uc = self.uc
        for a in (OUT_B, OUT_G, OUT_R):
            uc.mem_write(a, b'\0')

        def pre(u):
            u.reg_write(R0, OUT_B); u.reg_write(R1, OUT_G); u.reg_write(R2, OUT_R); u.reg_write(R3, slot)
        self._run(self.meta['rgbgain_handler_va'], pre=pre)
        return tuple(uc.mem_read(a, 1)[0] for a in (OUT_B, OUT_G, OUT_R))

    def test_gain_handler_direct_and_through_flag(self):
        self._state(1, 6, 0)
        got = self._run_gain(0)
        exp = m.compute_active_config(self.boot_norm, 1, 6)
        self.assertEqual(got, tuple(exp[:3]))
        self.assertEqual(self.captured['setgain'], [])
        self.assertEqual(len(self.captured['through']), 1)
        r0, r1, r2, r3 = self.captured['through'][0]
        self.assertEqual(r0 & 1, exp[3] & 1)
        self.assertEqual(r1, 1)  # hw_ch from slot table[0]

        # display 0 (V3: absolute stock pass-through; color_idx 15) -> neutral gains, through bit 1
        self.captured['through'].clear()
        self._state(4, 15, 0)
        got = self._run_gain(0)
        exp = m.compute_active_config(self.boot_norm, 4, 15)
        self.assertEqual(got, tuple(exp[:3]))
        self.assertEqual(exp[3] & 1, 1)
        self.assertEqual(got, (128, 128, 128))
        self.assertEqual(self.captured['through'][0][0] & 1, 1)
        # ... and display 8 (V3: BOOT_DEFAULT = the DEMO boot preset: gamma + tint; color_idx 7)
        # reproduces the installed boot cfg (not the neutral pass-through).
        self.captured['through'].clear()
        self._state(4, 7, 0)
        got = self._run_gain(0)
        exp = m.compute_active_config(self.boot_norm, 4, 7)
        self.assertEqual(got, tuple(exp[:3]))
        self.assertEqual(got, tuple(self.boot_norm['rgb_gain_q7']))
        self.assertEqual(exp[3] & 1, 1)
        self.assertEqual(self.captured['through'][0][0] & 1, 1)

    def test_gain_via_real_hook_site(self):
        self._state(1, 6, 0)
        self._set_getter_stub((128, 128, 128))
        for a in (OUT_B, OUT_G, OUT_R):
            self.uc.mem_write(a, b'\0')

        def pre(u):
            u.reg_write(R0, OUT_B); u.reg_write(R1, OUT_G); u.reg_write(R2, OUT_R); u.reg_write(R3, 0)
        self._run(GAIN_HOOK_VA, until=GAIN_HOOK_VA + 4, pre=pre)
        got = tuple(self.uc.mem_read(a, 1)[0] for a in (OUT_B, OUT_G, OUT_R))
        exp = m.compute_active_config(self.boot_norm, 1, 6)
        self.assertEqual(got, tuple(exp[:3]))

    def test_gain_evf_passthrough_and_hwch_guard(self):
        # slot 2 (EVF): handler must bx straight to the original getter.
        self._state(1, 6, 0)
        got = self._run_gain(2, (111, 112, 113))
        self.assertEqual(got, (111, 112, 113))
        self.assertEqual(self.captured['through'], [])

        # head: hw_ch >= 2 skips set_mat2_through (table only has ch 0..1); gain still applied.
        for hw in (2, 3):
            self.captured['through'].clear()
            self.uc.mem_write(SLOT_TABLE, struct.pack('<I', hw))
            self._state(1, 6, 0)
            got = self._run_gain(0)
            exp = m.compute_active_config(self.boot_norm, 1, 6)
            self.assertEqual(got, tuple(exp[:3]))
            self.assertEqual(self.captured['through'], [], f'hw_ch={hw}')

    # ---- mat2 / gamma49 handler -----------------------------------------
    def _fill_mat2(self, gamma=None):
        gamma = list(sc.FACTORY_GAMMA49) * 3 if gamma is None else gamma
        self.uc.mem_write(GAMMA_PTR, struct.pack('<147H', *gamma))
        self.uc.mem_write(MAT2_PTR, struct.pack('<9H', 0x1000, 0, 0, 0, 0x1000, 0, 0, 0, 0x100))

    def _read_mat2(self):
        gam = tuple(struct.unpack('<147H', self.uc.mem_read(GAMMA_PTR, 294)))
        mat = struct.unpack('<9H', self.uc.mem_read(MAT2_PTR, 18))
        return gam, mat

    def _run_mat2(self, slot=0, hw_ch=1):
        def pre(u):
            u.reg_write(R0, MAT2_PTR); u.reg_write(R1, hw_ch); u.reg_write(R4, slot)
        self._run(self.meta['mat2_gam49_handler_va'], pre=pre)

    def test_mat2_direct_dirty_refresh(self):
        self._state(1, 6, 1)
        self._fill_mat2()
        self._run_mat2(0)
        cfg = m.compute_active_config(self.boot_norm, 1, 6)
        d = H.decode_live_cfg(cfg)
        gam, mat = self._read_mat2()
        self.assertEqual(gam, sc.eval_gamma_curve(d['gamma_poly_q10']) * 3)
        self.assertEqual(tuple(sc._u10_to_s10(v) for v in mat), sc.matrix_to_hw(d['matrix2_q8']))
        self.assertEqual(self.uc.mem_read(m.LIVE_STATE_VA + 7, 1)[0], 0)  # dirty cleared
        # head order: VPH_SET_MAT2 first, then dirty path rewrites gains through VPH_SET_RGBGAIN
        self.assertEqual(self.captured['setmat2'][-1][:2], (MAT2_PTR, 1))
        self.assertEqual(self.captured['setgain'], [(cfg[0], cfg[1], cfg[2], 1)])
        self.assertEqual(len(self.captured['through']), 1)
        self.assertEqual(self.captured['through'][0][0] & 1, cfg[3] & 1)

    def test_mat2_via_real_hook_site_and_clean_refresh(self):
        # Real mat2 BL site with dirty=0: gains must NOT be rewritten, but gamma + matrix must.
        self._state(1, 6, 0)
        self._fill_mat2()

        def pre(u):
            u.reg_write(R0, MAT2_PTR); u.reg_write(R1, 1); u.reg_write(R4, 0)
        self._run(MAT2_HOOK_VA, until=MAT2_HOOK_VA + 4, pre=pre)
        self.assertEqual(self.captured['setgain'], [])
        self.assertEqual(self.captured['through'], [])
        self.assertEqual(len(self.captured['setmat2']), 1)
        self.assertEqual(self.captured['setmat2'][0][:2], (MAT2_PTR, 1))
        cfg = m.compute_active_config(self.boot_norm, 1, 6)
        d = H.decode_live_cfg(cfg)
        gam, mat = self._read_mat2()
        self.assertEqual(gam, sc.eval_gamma_curve(d['gamma_poly_q10']) * 3)
        self.assertEqual(tuple(sc._u10_to_s10(v) for v in mat), sc.matrix_to_hw(d['matrix2_q8']))
        self.assertEqual(self.uc.mem_read(m.LIVE_STATE_VA + 7, 1)[0], 0)

    def test_mat2_evf_passthrough(self):
        self._state(1, 6, 1)
        self._fill_mat2()
        before = self._read_mat2()
        self._run_mat2(2)
        self.assertEqual(self._read_mat2(), before)
        self.assertEqual(self.captured['setgain'], [])
        self.assertEqual(self.uc.mem_read(m.LIVE_STATE_VA + 7, 1)[0], 1)  # dirty untouched
        self.assertEqual(self.captured['setmat2'][-1][:2], (MAT2_PTR, 1))

    def test_mat2_hwch_guard_skips_gain_rewrite(self):
        # head: hw_ch >= 2 -> no VPH_SET_RGBGAIN and no through re-assert, Matrix2 still committed
        self._state(1, 6, 1)
        self._fill_mat2()
        self.uc.mem_write(SLOT_TABLE, struct.pack('<I', 2))
        self._run_mat2(0, hw_ch=2)
        self.assertEqual(len(self.captured['setmat2']), 1)
        self.assertEqual(self.captured['setgain'], [])
        self.assertEqual(self.captured['through'], [])
        self.assertEqual(self.uc.mem_read(m.LIVE_STATE_VA + 7, 1)[0], 0)

    # ---- refresh tick ----------------------------------------------------
    def _run_tick(self, slot=0, request=1):
        self.uc.mem_write(SLOT0_REQUEST, struct.pack('<I', request))
        self._run(TICK_FN, pre=lambda u: u.reg_write(R0, slot))
        return struct.unpack('<I', self.uc.mem_read(SLOT0_REQUEST, 4))[0]

    def test_tick_request_survives_one_extra_tick(self):
        # Real vph_refresh_tick(0) at 0xBE26C0, helpers + target stubbed.
        self._state(1, 6, 1)
        req = self._run_tick(0, request=1)
        self.assertEqual(req, 1, 'selection must survive one tick')
        self.assertEqual(self.uc.mem_read(m.LIVE_STATE_VA + 7, 1)[0], 2)
        self.assertEqual(len(self.captured['ticktarget']), 1)

        # second tick: dirty==2 -> tick_tail clears request and does not re-raise it
        req = self._run_tick(0, request=1)
        self.assertEqual(req, 0)
        self.assertEqual(self.uc.mem_read(m.LIVE_STATE_VA + 7, 1)[0], 2)
        self.assertEqual(len(self.captured['ticktarget']), 2)

        # clean state: request cleared
        self._state(1, 6, 0)
        req = self._run_tick(0, request=1)
        self.assertEqual(req, 0)
        self.assertEqual(self.uc.mem_read(m.LIVE_STATE_VA + 7, 1)[0], 0)

    def test_tick_other_slot_is_not_ours(self):
        self._state(1, 6, 1)
        before = self._read_state()
        self._run_tick(2, request=1)
        self.assertEqual(self._read_state(), before)
        self.assertEqual(self.captured['ticktarget'], [])
        self.assertEqual(struct.unpack('<I', self.uc.mem_read(SLOT0_REQUEST, 4))[0], 1)


if __name__ == '__main__':
    unittest.main()

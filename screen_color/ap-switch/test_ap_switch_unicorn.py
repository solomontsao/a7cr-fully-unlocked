"""Unicorn (AArch64) tests for the V4-A S-A helper on the real patched appFw.

Covers:
  * speech gate stays OFF;
  * Entry 1 (0x7d1 / 0x7d2 / 0x7d3 notify tails): 0x7d1/0x7d2/0x7d3 queue
    Sony's EVF sequence (NULL, 1, NULL) and then tail-call notify(attr); other
    attributes (including folded 0x1ce3) never queue; the value pointer [x0]
    is never dereferenced (NULL-safe);
  * Entry 2 (new VA 0x17b0844, reached through the retargeted `bl` at
    0x34c6628): On -> current temp/profile getters; Off -> temp 4 / profile
    15; both send two 10-byte 0x0164 dev=1 frames (0xA0/0xB0) and return
    Sony's original EVF-send result; the original EVF send is always called;
  * with the real EVF-send code (not stubbed) Sony's dev=2 frame is still
    emitted first, then the tagged frames, for both On and Off;
  * callee-saved x19..x29, x30 and SP are preserved on every path; every stub
    trashes x0..x18 so the helper cannot rely on caller-saved registers;
  * restored clamp instructions (0x1c11f00/0x2578868/0x2b2c5f0) pass the
    requested value through, while the R' clamps force it to 1.
"""
from __future__ import annotations

import struct
import unittest

import _helpers as H
import ap_switch as sw

SEQ_BODY = 0x034C6600            # Sony's sequence step that holds the hooked `bl`
TRASH_VALUE = 0xDEAD0000DEAD0000
RETAINED = tuple(range(19, 30))  # x19..x29


def make_env(image: bytes, *, stub_evf_send: bool):
    """Return (uc, calls, run) for an AArch64 Unicorn environment around image."""
    from unicorn import UC_HOOK_CODE
    from unicorn.arm64_const import (
        UC_ARM64_REG_W2, UC_ARM64_REG_W4, UC_ARM64_REG_X0, UC_ARM64_REG_X1,
        UC_ARM64_REG_X3, UC_ARM64_REG_X30, UC_ARM64_REG_SP,
    )
    import unicorn.arm64_const as a64

    uc = H.build_a64(image, stub_evf_send=stub_evf_send)
    calls = []
    watched = [H.QUEUE_FN, H.NOTIFY_FN, H.SEND_FN, H.EVF_SEND_FN]
    trash_at = {H.QUEUE_FN, H.NOTIFY_FN, H.SEND_FN}
    if stub_evf_send:
        trash_at.add(H.EVF_SEND_FN)

    def on_call(u, addr, size, _):
        x0 = u.reg_read(UC_ARM64_REG_X0)
        x1 = u.reg_read(UC_ARM64_REG_X1)
        x2 = u.reg_read(a64.UC_ARM64_REG_X2)
        rec = {'addr': addr, 'x0': x0, 'x1': x1, 'x2': x2, 'msg': b'', 'reply': b'',
               'w2': None, 'w4': None}
        if addr == H.SEND_FN:
            rec['w2'] = u.reg_read(UC_ARM64_REG_W2)
            rec['w4'] = u.reg_read(UC_ARM64_REG_W4)
            rec['msg'] = bytes(u.mem_read(x1, rec['w2']))
            rec['reply'] = bytes(u.mem_read(u.reg_read(UC_ARM64_REG_X3), 16))
        calls.append(rec)
        if addr in trash_at:
            # a callee may destroy every caller-saved register and return anything in x0
            for i in range(1, 19):
                u.reg_write(getattr(a64, 'UC_ARM64_REG_X%d' % i), TRASH_VALUE)
            u.reg_write(a64.UC_ARM64_REG_X8, TRASH_VALUE)
            u.reg_write(UC_ARM64_REG_X0, 0x7E57)

    for stub in watched:
        uc.hook_add(UC_HOOK_CODE, on_call, begin=stub, end=stub)

    def run(entry, x0, x1=0):
        for i, n in enumerate(RETAINED):
            uc.reg_write(getattr(a64, 'UC_ARM64_REG_X%d' % n), 0x1900 + i)
        uc.reg_write(UC_ARM64_REG_SP, H.STACK_TOP)
        uc.reg_write(UC_ARM64_REG_X0, x0)
        uc.reg_write(UC_ARM64_REG_X1, x1)
        uc.reg_write(UC_ARM64_REG_X30, H.SENTINEL)
        uc.mem_write(0x10000000, b'\xA5' * 0x8000)       # stack poison below STACK_TOP
        uc.emu_start(entry, H.SENTINEL)
        assert uc.reg_read(UC_ARM64_REG_SP) == H.STACK_TOP, 'stack pointer not restored'
        for i, n in enumerate(RETAINED):
            got = uc.reg_read(getattr(a64, 'UC_ARM64_REG_X%d' % n))
            assert got == 0x1900 + i, f'callee-saved x{n} clobbered: {got:#x}'
        assert uc.reg_read(UC_ARM64_REG_X30) == H.SENTINEL, 'x30 not restored'
        return uc

    return uc, calls, run


class SAHelperUnicorn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cand = H.switch_candidate()
        cls.rprime = H.rprime()
        cls.layout = sw.helper_layout()
        cls.entry2 = cls.layout['entry2_va']
        cls.uc, cls.calls, _run = make_env(cls.cand, stub_evf_send=True)
        cls.run_emu = staticmethod(_run)
        cls.uc_r, cls.calls_r, _run_r = make_env(cls.rprime, stub_evf_send=True)
        cls.run_rprime = staticmethod(_run_r)

    def setUp(self):
        self.calls.clear()

    # ---- helpers ---------------------------------------------------------
    def _notify(self, entry, attr, *, null_ptr=False, env=None):
        uc, calls, run = env if env is not None else (self.uc, self.calls, self.run_emu)
        calls.clear()
        uc.mem_write(H.VALUE_PTR, struct.pack('<i', 4))
        uc.mem_write(H.RECORD, struct.pack('<QQII', 0 if null_ptr else H.VALUE_PTR, 0, attr, 0))
        run(entry, H.RECORD)
        self.assertEqual(calls[-1]['addr'], H.NOTIFY_FN, 'original notify was not tail-called')
        self.assertEqual(calls[-1]['x0'], attr, 'notify(attr) argument differs')
        return calls[:-1]

    def _sequence(self, temp, profile, onoff, *, env=None, entry=SEQ_BODY):
        uc, calls, run = env if env is not None else (self.uc, self.calls, self.run_emu)
        calls.clear()
        uc.mem_write(H.ONOFF_CELL, struct.pack('<I', onoff & 0xFFFFFFFF))
        uc.mem_write(H.TEMP_CELL, struct.pack('<I', temp & 0xFFFFFFFF))
        uc.mem_write(H.PROFILE_CELL, struct.pack('<I', profile & 0xFFFFFFFF))
        run(entry, 0x10009200, 0x10009208)
        return calls

    def _assert_tagged_frame(self, rec, expected_value):
        self.assertEqual(rec['addr'], H.SEND_FN)
        self.assertEqual(rec['x0'] & 0xFFFFFFFF, 0x92840747)
        self.assertEqual(rec['w2'], 10)
        self.assertEqual(rec['w4'], 12)
        self.assertEqual(rec['reply'], bytes(16), 'reply buffer not zeroed')
        self.assertEqual(rec['msg'], struct.pack('<HHHHBB', 0x200D, 0x0164, 0x000A, 0x8001, 1, expected_value))

    def _assert_sony_dev2_frame(self, rec):
        self.assertEqual(rec['addr'], H.SEND_FN)
        self.assertEqual(rec['x0'] & 0xFFFFFFFF, 0x92840747)
        self.assertEqual((rec['w2'], rec['w4']), (10, 12))
        self.assertEqual(rec['msg'].hex(), '0d2064010a0001800208')

    # ---- static state -----------------------------------------------------
    def test_candidate_bytes_and_entry2_va(self):
        self.assertEqual(self.entry2, 0x17B0844)
        self.assertEqual(self.cand[0x34C6628:0x34C662C], bytes.fromhex('87a88b97'))
        self.assertEqual(self.cand[0x1C11EE0:0x1C11EE8], bytes.fromhex('477aee171f2003d5'))
        self.assertEqual(self.cand[sw.AP_CAVE_VA:sw.AP_CAVE_VA + 272], sw.assemble_switch_helper())
        self.assertEqual(self.cand[sw.AP_CAVE_VA:sw.AP_CAVE_VA + 4], bytes.fromhex('091040b9'))
        self.assertEqual(self.cand[self.entry2:self.entry2 + 4], bytes.fromhex('fd7bbea9'))
        self.assertEqual(self.cand[sw.AP_SPEECH_GATE:sw.AP_SPEECH_GATE + 8], sw.SPEECH_GATE_PATCHED)
        for _name, at, stock_b, _v3 in sw.CLAMP_SPECS:
            self.assertEqual(self.cand[at:at + 4], stock_b)
        self.assertTrue(sw.active(self.cand))

    # ---- speech gate ------------------------------------------------------
    def test_speech_gate_is_off(self):
        from unicorn.arm64_const import UC_ARM64_REG_W0
        self.run_emu(sw.AP_SPEECH_GATE, 0)
        self.assertEqual(self.uc.reg_read(UC_ARM64_REG_W0), 0)
        self.assertEqual(self.calls, [])

    # ---- Entry 1: notify tails --------------------------------------------
    def test_entry1_queues_7d1_7d2_7d3_then_notifies(self):
        for entry, attr in ((sw.NOTIFY_0x7D1, 0x7D1),
                            (sw.NOTIFY_0x7D2, 0x7D2),
                            (sw.NOTIFY_0x7D3, 0x7D3)):
            with self.subTest(attr=hex(attr)):
                rest = self._notify(entry, attr)
                self.assertEqual(len(rest), 1, rest)
                q = rest[0]
                self.assertEqual(q['addr'], H.QUEUE_FN)
                self.assertEqual((q['x0'], q['x1'], q['x2']), (0, 1, 0))
                self.assertEqual([c['addr'] for c in self.calls], [H.QUEUE_FN, H.NOTIFY_FN])
                self.assertEqual(self.calls[-1]['x0'], attr)

    def test_entry1_other_attrs_do_not_queue(self):
        for entry, attr in ((sw.NOTIFY_0x7D1, 0x7D4),
                            (sw.NOTIFY_0x7D1, 0x0),
                            (sw.NOTIFY_0x7D2, 0x1CE3),
                            (sw.NOTIFY_0x7D2, 0x7D0),
                            (sw.NOTIFY_0x7D2, 0x7D5),
                            (sw.NOTIFY_0x7D3, 0x1CE3),
                            (sw.NOTIFY_0x7D3, 0xFFFFFFFF)):
            with self.subTest(entry=hex(entry), attr=hex(attr)):
                rest = self._notify(entry, attr)
                self.assertEqual(rest, [], 'attribute must not queue the EVF sequence')
                self.assertEqual([c['addr'] for c in self.calls], [H.NOTIFY_FN])
                self.assertEqual(self.calls[-1]['x0'], attr)

    def test_entry1_never_reads_value_pointer(self):
        # boot_start_seq may carry [x0] == NULL; the helper must only read [x0+0x10].
        for entry, attr in ((sw.NOTIFY_0x7D1, 0x7D1),
                            (sw.NOTIFY_0x7D2, 0x7D2),
                            (sw.NOTIFY_0x7D3, 0x7D3),
                            (sw.NOTIFY_0x7D2, 0x1CE3)):
            with self.subTest(attr=hex(attr)):
                rest = self._notify(entry, attr, null_ptr=True)
                self.assertEqual([c['addr'] for c in rest], [H.QUEUE_FN] if attr in (0x7D1, 0x7D2, 0x7D3) else [])

    def test_rprime_0x7d1_tail_stays_stock_no_queue(self):
        rest = self._notify(sw.NOTIFY_0x7D1, 0x7D1, env=(self.uc_r, self.calls_r, self.run_rprime))
        self.assertEqual(rest, [])
        self.assertEqual([c['addr'] for c in self.calls_r], [H.NOTIFY_FN])

    # ---- Entry 2: sequence thread -----------------------------------------
    def test_entry2_on_sends_current_temp_and_profile(self):
        cases = ((1, 0, 0xA1, 0xB0), (4, 1, 0xA4, 0xB1), (4, 7, 0xA4, 0xB7),
                 (4, 8, 0xA4, 0xB8), (4, 15, 0xA4, 0xBF), (0, 0, 0xA0, 0xB0),
                 (6, 15, 0xA6, 0xBF), (3, 7, 0xA3, 0xB7),
                 (0xFFFFFFFF, 0xFFFFFFF0, 0xAF, 0xB0), (0x12345675, 0xABCDEF16, 0xA5, 0xB6))
        for temp, profile, want_temp, want_prof in cases:
            with self.subTest(temp=hex(temp), profile=hex(profile)):
                calls = self._sequence(temp, profile, 0)       # onoff = 0 -> On
                self.assertEqual([c['addr'] for c in calls], [H.EVF_SEND_FN, H.SEND_FN, H.SEND_FN])
                self.assertEqual((calls[0]['x0'], calls[0]['x1']), (0x10009200, 0x10009208))
                self._assert_tagged_frame(calls[1], want_temp)
                self._assert_tagged_frame(calls[2], want_prof)

    def test_entry2_off_sends_4_and_15(self):
        for temp, profile in ((0, 0), (1, 0), (4, 7), (6, 15), (4, 15), (0xFFFFFFFF, 0xFFFFFFF0)):
            with self.subTest(temp=hex(temp), profile=hex(profile)):
                calls = self._sequence(temp, profile, 1)       # onoff = 1 -> Off
                self.assertEqual([c['addr'] for c in calls], [H.EVF_SEND_FN, H.SEND_FN, H.SEND_FN])
                self.assertEqual((calls[0]['x0'], calls[0]['x1']), (0x10009200, 0x10009208))
                self._assert_tagged_frame(calls[1], 0xA4)      # temp raw 4
                self._assert_tagged_frame(calls[2], 0xBF)      # profile raw 15 -> V3 display 0
                self.assertEqual(sw.TAG_TEMP | sw.OFF_TEMP_RAW, 0xA4)
                self.assertEqual(sw.TAG_PROFILE | sw.OFF_PROFILE_RAW, 0xBF)

    def test_entry2_any_nonzero_onoff_is_off(self):
        for onoff in (1, 2, 0x7F, 0x100, 0x80000000, 0xFFFFFFFF):
            with self.subTest(onoff=hex(onoff)):
                calls = self._sequence(1, 0, onoff)
                self.assertEqual([c['addr'] for c in calls], [H.EVF_SEND_FN, H.SEND_FN, H.SEND_FN])
                self._assert_tagged_frame(calls[1], 0xA4)
                self._assert_tagged_frame(calls[2], 0xBF)

    def test_entry2_returns_original_evf_result(self):
        from unicorn.arm64_const import UC_ARM64_REG_X0
        for onoff in (0, 1):
            with self.subTest(onoff=onoff):
                self.calls.clear()
                self.uc.mem_write(H.ONOFF_CELL, struct.pack('<I', onoff))
                self.uc.mem_write(H.TEMP_CELL, struct.pack('<I', 1))
                self.uc.mem_write(H.PROFILE_CELL, struct.pack('<I', 0))
                self.run_emu(self.entry2, 0x10009200, 0x10009208)
                self.assertEqual([c['addr'] for c in self.calls], [H.EVF_SEND_FN, H.SEND_FN, H.SEND_FN])
                self.assertEqual(self.uc.reg_read(UC_ARM64_REG_X0), 0x7E57,
                                 'EVF send result not returned in x0')

    def test_entry2_real_evf_send_kept_on_and_off(self):
        # Not stubbing EVF send: Sony's own dev=2 frame is sent first, then the
        # two tagged frames, for both On and Off.  This proves Off still makes
        # Sony's original EVF call.
        uc, calls, run = make_env(self.cand, stub_evf_send=False)
        for onoff, want_profile in ((0, 0xB7), (1, 0xBF)):
            with self.subTest(onoff=onoff):
                calls.clear()
                uc.mem_write(0x10009200, struct.pack('<i', 4))       # Sony state struct -> class 4
                uc.mem_write(H.ONOFF_CELL, struct.pack('<I', onoff))
                uc.mem_write(H.TEMP_CELL, struct.pack('<I', 4))
                uc.mem_write(H.PROFILE_CELL, struct.pack('<I', 7))
                run(SEQ_BODY, 0x10009200, 0x10009208)
                self.assertEqual([c['addr'] for c in calls],
                                 [H.EVF_SEND_FN, H.SEND_FN, H.SEND_FN, H.SEND_FN])
                self.assertEqual((calls[0]['x0'], calls[0]['x1']), (0x10009200, 0x10009208))
                self._assert_sony_dev2_frame(calls[1])
                self._assert_tagged_frame(calls[2], 0xA4)
                self._assert_tagged_frame(calls[3], want_profile)

    def test_stock_sequence_sends_only_sonys_dev2_frame(self):
        # Stock baseline: sequence step calls the real EVF send once, no tagged frames.
        uc, calls, run = make_env(H.stock(), stub_evf_send=False)
        uc.mem_write(0x10009200, struct.pack('<i', 4))
        uc.mem_write(H.ONOFF_CELL, struct.pack('<I', 0))
        uc.mem_write(H.TEMP_CELL, struct.pack('<I', 4))
        uc.mem_write(H.PROFILE_CELL, struct.pack('<I', 7))
        run(SEQ_BODY, 0x10009200, 0x10009208)
        self.assertEqual([c['addr'] for c in calls], [H.EVF_SEND_FN, H.SEND_FN])
        self._assert_sony_dev2_frame(calls[1])

    def test_rprime_ignores_onoff_and_sends_current_selection(self):
        # R' (= V3 helper, no S-A): even with 0x7d1 = Off (1), Entry 2 sends the
        # current getters (temp 4 / profile 7), not the Off values 4/15.
        uc, calls, run = make_env(self.rprime, stub_evf_send=False)
        uc.mem_write(0x10009200, struct.pack('<i', 4))
        uc.mem_write(H.ONOFF_CELL, struct.pack('<I', 1))
        uc.mem_write(H.TEMP_CELL, struct.pack('<I', 4))
        uc.mem_write(H.PROFILE_CELL, struct.pack('<I', 7))
        run(SEQ_BODY, 0x10009200, 0x10009208)
        self.assertEqual([c['addr'] for c in calls],
                         [H.EVF_SEND_FN, H.SEND_FN, H.SEND_FN, H.SEND_FN])
        self._assert_sony_dev2_frame(calls[1])
        self._assert_tagged_frame(calls[2], 0xA4)
        self._assert_tagged_frame(calls[3], 0xB7)

    # ---- getters -----------------------------------------------------------
    def test_getters_return_the_three_sony_cells(self):
        from unicorn.arm64_const import UC_ARM64_REG_W0
        for onoff, temp, prof in ((0, 0, 0), (1, 1, 0x10), (0, 4, 7), (0xFFFFFFFF, 6, 0xF), (0, 0xFFFFFFFF, 0xFFFFFFF0)):
            with self.subTest(onoff=onoff, temp=temp, profile=prof):
                self.uc.mem_write(H.ONOFF_CELL, struct.pack('<I', onoff & 0xFFFFFFFF))
                self.uc.mem_write(H.TEMP_CELL, struct.pack('<I', temp & 0xFFFFFFFF))
                self.uc.mem_write(H.PROFILE_CELL, struct.pack('<I', prof & 0xFFFFFFFF))
                self.run_emu(sw.AP_GET_ONOFF_FN, 0)
                self.assertEqual(self.uc.reg_read(UC_ARM64_REG_W0), onoff & 0xFFFFFFFF)
                self.run_emu(sw.AP_GET_TEMP_FN, 0)
                self.assertEqual(self.uc.reg_read(UC_ARM64_REG_W0), temp & 0xFFFFFFFF)
                self.run_emu(sw.AP_GET_PROFILE_FN, 0)
                self.assertEqual(self.uc.reg_read(UC_ARM64_REG_W0), prof & 0xFFFFFFFF)
                self.assertEqual(self.calls, [])
        for at in (sw.AP_GET_ONOFF_FN, sw.AP_GET_TEMP_FN, sw.AP_GET_PROFILE_FN):
            self.assertEqual(self.cand[at:at + 12], H.stock()[at:at + 12])

    # ---- restored clamps: instruction-level proof --------------------------
    def _run_one(self, image: bytes, at: int, *, w0=None, w1=None, w19=None, x19=None, mem=None):
        from unicorn.arm64_const import (
            UC_ARM64_REG_W0, UC_ARM64_REG_W1, UC_ARM64_REG_W19, UC_ARM64_REG_X19,
        )
        env = H.build_a64(image, stub_evf_send=True)
        if w0 is not None:
            env.reg_write(UC_ARM64_REG_W0, w0)
        if w1 is not None:
            env.reg_write(UC_ARM64_REG_W1, w1)
        if w19 is not None:
            env.reg_write(UC_ARM64_REG_W19, w19)
        if x19 is not None:
            env.reg_write(UC_ARM64_REG_X19, x19)
        if mem is not None:
            for addr, data in mem:
                env.mem_write(addr, data)
        env.emu_start(at, at + 4)
        return env

    def test_restored_clamp_A_passes_w0_through(self):
        from unicorn.arm64_const import UC_ARM64_REG_W0, UC_ARM64_REG_W19
        for req in (0, 1, 0x5A, 0x12345678):
            with self.subTest(request=hex(req)):
                env = self._run_one(self.cand, sw.CLAMP_A_SITE, w0=req, w19=0xAA)
                self.assertEqual(env.reg_read(UC_ARM64_REG_W0), req)
                self.assertEqual(env.reg_read(UC_ARM64_REG_W19), req, 'stock mov w19,w0 must pass the value')
                env_r = self._run_one(self.rprime, sw.CLAMP_A_SITE, w0=req, w19=0xAA)
                self.assertEqual(env_r.reg_read(UC_ARM64_REG_W19), 1, 'R-prime clamp forces 1')

    def test_restored_clamp_B_passes_w1_through(self):
        from unicorn.arm64_const import UC_ARM64_REG_W19
        for req in (0, 1, 0x5A, 0x12345678):
            with self.subTest(request=hex(req)):
                env = self._run_one(self.cand, sw.CLAMP_B_SITE, w1=req, w19=0xAA)
                self.assertEqual(env.reg_read(UC_ARM64_REG_W19), req, 'stock mov w19,w1 must pass the value')
                env_r = self._run_one(self.rprime, sw.CLAMP_B_SITE, w1=req, w19=0xAA)
                self.assertEqual(env_r.reg_read(UC_ARM64_REG_W19), 1, 'R-prime clamp forces 1')

    def test_restored_clamp_C_passes_ldr_from_x19_through(self):
        from unicorn.arm64_const import UC_ARM64_REG_W1
        for req in (0, 1, 0x5A, 0x12345678):
            with self.subTest(request=hex(req)):
                env = self._run_one(self.cand, sw.CLAMP_C_SITE, x19=H.VALUE_PTR, w1=0xAA,
                                    mem=[(H.VALUE_PTR, struct.pack('<I', req))])
                self.assertEqual(env.reg_read(UC_ARM64_REG_W1), req, 'stock ldr w1,[x19] must pass the value')
                env_r = self._run_one(self.rprime, sw.CLAMP_C_SITE, x19=H.VALUE_PTR, w1=0xAA,
                                      mem=[(H.VALUE_PTR, struct.pack('<I', req))])
                self.assertEqual(env_r.reg_read(UC_ARM64_REG_W1), 1, 'R-prime clamp forces 1')

    # ---- callee-saved / SP -------------------------------------------------
    def test_callee_saved_and_sp_across_all_entry_paths(self):
        # make_env.run asserts x19..x29, x30 and SP after every emulation.  Run
        # all path shapes here explicitly: gate, three notify tails, other attr,
        # Entry 2 On/Off (direct and via the sequence body).
        self.run_emu(sw.AP_SPEECH_GATE, 0)
        for entry, attr in ((sw.NOTIFY_0x7D1, 0x7D1), (sw.NOTIFY_0x7D2, 0x7D2),
                            (sw.NOTIFY_0x7D3, 0x7D3), (sw.NOTIFY_0x7D2, 0x1CE3)):
            self.calls.clear()
            self.uc.mem_write(H.RECORD, struct.pack('<QQII', H.VALUE_PTR, 0, attr, 0))
            self.run_emu(entry, H.RECORD)
        for onoff in (0, 1):
            self._sequence(4, 7, onoff)

    def test_helper_entry1_entry2_layout(self):
        from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        e1 = list(md.disasm(self.cand[sw.AP_CAVE_VA:sw.AP_CAVE_VA + 72], sw.AP_CAVE_VA))
        e2 = list(md.disasm(self.cand[self.entry2:self.entry2 + 100], self.entry2))
        self.assertEqual(e1[-1].op_str, '#0x25071b4')
        self.assertEqual(e2[3].op_str, '#0x34e9068')
        self.assertEqual(e2[5].op_str, '#0x27795ac')
        self.assertEqual(e2[7].op_str, '#0x2779600')
        self.assertEqual(e2[14].op_str, '#0x277963c')
        self.assertEqual(e2[24].mnemonic, 'ret')


if __name__ == '__main__':
    unittest.main()

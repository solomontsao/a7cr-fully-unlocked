"""Anchor verification: every A7CR CP live-engine constant against both real cpapp images."""
from __future__ import annotations

import struct
import unittest

import _helpers as H
import a7cr_sc_common as sc
import a7cr_live_cp as m

BASE = sc.BASE


class CoreAnchors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.studio = H.studio_cp()
        cls.golden = H.golden_cp()
        cls.images = (('studio211', cls.studio), ('golden201', cls.golden))
        cls.anc = H.anchors()

    # ---- anchors.json is in sync with the module ---------------------------
    def test_anchors_json_matches_module_constants(self):
        self.assertEqual(self.anc['schema'], 'a7cr-screencolor-port/cp-live-anchors-head-v1')
        mc = self.anc['module_constants']
        self.assertEqual(int(mc['CP_IPC_HOOK_FILE'], 16), m.CP_IPC_HOOK_FILE)
        self.assertEqual(bytes.fromhex(mc['CP_IPC_ORIG_BL']), m.CP_IPC_ORIG_BL)
        self.assertEqual(int(mc['CP_IPC_TARGET'], 16), m.CP_IPC_TARGET)
        self.assertEqual(int(mc['CP_IPC_REPLY_OFFSET'], 16), m.CP_IPC_REPLY_OFFSET)
        self.assertEqual(int(mc['CP_LEGACY_IPC_HOOK_FILE'], 16), m.CP_LEGACY_IPC_HOOK_FILE)
        self.assertEqual(bytes.fromhex(mc['CP_LEGACY_IPC_ORIG_BL']), m.CP_LEGACY_IPC_ORIG_BL)
        self.assertEqual(int(mc['CP_TICK_HOOK_FILE'], 16), m.CP_TICK_HOOK_FILE)
        self.assertEqual(bytes.fromhex(mc['CP_TICK_ORIG_BL']), m.CP_TICK_ORIG_BL)
        self.assertEqual(int(mc['CP_TICK_TARGET'], 16), m.CP_TICK_TARGET)
        self.assertEqual(int(mc['VPH_SLOT0_DIRTY_VA'], 16), m.VPH_SLOT0_DIRTY_VA)
        self.assertEqual(int(mc['VPH_SLOT0_ACTIVE_VA'], 16), m.VPH_SLOT0_ACTIVE_VA)
        self.assertEqual(int(mc['CP_ACTIVE_FN_FILE'], 16), m.CP_ACTIVE_FN_FILE)
        self.assertEqual(int(mc['VPH_SLOT_CH_TABLE_VA'], 16), m.VPH_SLOT_CH_TABLE_VA)
        self.assertEqual(int(mc['VPH_SET_RGBGAIN_VA'], 16), m.VPH_SET_RGBGAIN_VA)
        self.assertEqual(self.anc['upstream']['head'], '3a9b6f9569ddaac17707aec5c056b212c0b30977')
        # live hook words
        hooks = [(int(h['file_offset'], 16), bytes.fromhex(h['orig']), bytes.fromhex(h['patched'])) for h in self.anc['live_hooks']]
        self.assertEqual(tuple(hooks), m._live_cp_hooks())
        # layout
        lay = self.anc['layout']
        self.assertEqual(int(lay['live_code']['va'], 16), m.LIVE_CODE_VA)
        self.assertEqual(int(lay['live_code']['file'], 16), m.LIVE_CODE_FILE)
        self.assertEqual(lay['live_code']['size'], m.LIVE_CODE_BYTES)
        self.assertEqual(int(lay['live_code']['end_va'], 16), m.LIVE_CODE_VA + m.LIVE_CODE_BYTES)
        # round7: anchors.json live-code hashes follow the new RGB /16-profile tables
        self.assertEqual(lay['live_code']['sha256_neutral'], H.sha256(m.assemble_live_cp(None)[1]))
        self.assertEqual(lay['live_code']['sha256_demo'], H.sha256(m.assemble_live_cp(H.DEMO)[1]))
        self.assertEqual(self.anc['round7_policy']['gain_order'], 'RGB')
        self.assertEqual(int(lay['live_state']['va'], 16), m.LIVE_STATE_VA)
        self.assertEqual(int(lay['live_state']['file'], 16), m.LIVE_STATE_FILE)
        self.assertEqual(lay['live_state']['size'], m.LIVE_STATE_BYTES)
        self.assertEqual(int(lay['live_state']['end_va'], 16), m.LIVE_STATE_VA + m.LIVE_STATE_BYTES)
        # round 2 relocation: 0xC2FFC0 (AP=7 RO-X page) -> 0x10C800 (AP=1 RW-XN page)
        self.assertEqual(int(lay['live_state']['va'], 16), 0x10C800)
        self.assertEqual(int(lay['live_state']['file'], 16), 0x4800)
        self.assertEqual(int(lay['live_state']['page_va'], 16), 0x10C000)
        self.assertEqual(int(lay['live_state']['page_file'], 16), 0x4000)
        self.assertEqual(int(lay['live_state']['mmu_l1_descriptor'], 16), m.LIVE_STATE_MMU_L1)
        self.assertEqual(int(lay['live_state']['mmu_l2_descriptor'], 16), m.LIVE_STATE_MMU_L2)
        self.assertEqual(lay['live_state']['mmu_ap'], m.LIVE_STATE_MMU_AP)
        self.assertEqual(lay['live_state']['mmu_ap'], 1)
        self.assertIs(lay['live_state']['mmu_xn'], True)
        self.assertEqual(lay['live_state']['old_va'], '0xc2ffc0')
        self.assertEqual(lay['live_state']['old_file'], '0xb27fc0')
        self.assertEqual(lay['live_state']['old_mmu_l2_descriptor'], '0xc2f63e')
        self.assertEqual(lay['live_state']['old_mmu_ap'], 7)
        self.assertIs(lay['live_state']['old_mmu_xn'], False)
        self.assertTrue(lay['live_state']['all_zero_golden'])
        self.assertTrue(lay['live_state']['all_zero_studio'])
        # the state is no longer inside the .text tail zero run
        self.assertLessEqual(m.LIVE_STATE_FILE + m.LIVE_STATE_BYTES, m.ZERO_RUN_FILE_START)
        mmu = self.anc['live_state_mmu']
        self.assertEqual(int(mmu['l2_descriptor_0x10c000'], 16), m.LIVE_STATE_MMU_L2)
        self.assertEqual(mmu['ap'], 1)
        self.assertIs(mmu['xn'], True)
        self.assertEqual(mmu['writes_to_new_state_0x10c800'], 0)
        self.assertEqual(mmu['writes_to_old_state_0xc2ffc0'], 0)

    def test_context_windows_match_both_binaries(self):
        ctx = self.anc['context_windows']
        self.assertEqual(len(ctx), 17)
        self.assertEqual(len(sc.CONTEXT), 10)
        self.assertEqual(len(m.CP_LIVE_CONTEXT), 17)
        for i, (c, (at, expected)) in enumerate(zip(ctx, m.CP_LIVE_CONTEXT)):
            with self.subTest(i=i, va=c['va']):
                self.assertEqual(int(c['file_offset'], 16), at)
                self.assertEqual(int(c['va'], 16), BASE + at)
                self.assertEqual(bytes.fromhex(c['bytes']), expected)
                self.assertTrue(c['golden_ok'] and c['studio_ok'])
                for name, img in self.images:
                    self.assertEqual(img[at:at + len(expected)], expected, name)

    # ---- the 0x0164 forwarder ------------------------------------------------
    def test_ipc_hook_word_target_and_callers(self):
        self.assertEqual(m.CP_IPC_HOOK_FILE, 0xBC5EA)
        self.assertEqual(BASE + m.CP_IPC_HOOK_FILE, 0x1C45EA)
        self.assertEqual(m.CP_IPC_ORIG_BL, bytes.fromhex('0af055f8'))
        self.assertEqual(m.CP_IPC_TARGET, 0x1CE698)
        self.assertEqual(m.CP_IPC_HOOK_FILE, 0xBC5CA + 0x20)  # A7C2 head file 0xbc5ca + 0x20
        for name, img in self.images:
            with self.subTest(image=name):
                at = m.CP_IPC_HOOK_FILE
                self.assertEqual(img[at:at + 4], m.CP_IPC_ORIG_BL)
                self.assertEqual(H.bl_target(img, BASE + at), m.CP_IPC_TARGET)
                self.assertEqual(H.bl_target(img, BASE + at), 0x1CE698)
                # the BL word exists exactly once in the image
                self.assertEqual(img.count(m.CP_IPC_ORIG_BL), 1)
                # and the handler it calls has exactly one caller: the hook site
                self.assertEqual(H.bl_map(img).get(0x1CE698), ('0x1c45ea',))
        # patched word
        self.assertEqual(m._live_cp_hooks()[5][2].hex(), '6af201df')
        self.assertEqual(m._live_cp_hooks()[5][2], sc._bl(0x1C45EA, sc.CAVE_VA + 16))

    def test_ipc_dispatch_chain_reaches_hook_only_for_message_0x0164(self):
        for name, img in self.images:
            with self.subTest(image=name):
                # classifier 0x1c5320: ldrh r3,[r4,#2]; sub.w r0,r3,#0x100; cmp r0,#0x73; tbh @0x1c5406
                self.assertEqual(img[0x1C5320 - BASE:0x1C5322 - BASE].hex(), 'f0b5')  # push {r4,r5,r6,r7,lr}
                self.assertEqual(img[0x1C53FC - BASE:0x1C5400 - BASE].hex(), 'a3f58070')  # sub.w r0, r3, #0x100
                self.assertEqual(img[0x1C5400 - BASE:0x1C5402 - BASE].hex(), '7328')       # cmp r0, #0x73
                self.assertEqual(img[0x1C5406 - BASE:0x1C540A - BASE].hex(), 'dfe810f0')   # tbh [pc, r0, lsl #1]
                # msg 0x0164 -> block that stores operation 0xac
                self.assertEqual(H.tb_target(img, 0x1C5406, 0x1C540A, 0x0164 - 0x100), 0x1C5970)
                self.assertEqual(img[0x1C5970 - BASE:0x1C5976 - BASE].hex(), 'ac20079044e0')  # movs r0,#0xac; str; b
                # dispatcher 0x1c4010: ldr r3,[r4]; sub.w r0,r3,#0x20; cmp r0,#0xc0; tbh @0x1c4032
                self.assertEqual(img[0x1C4010 - BASE:0x1C4016 - BASE].hex(), 'f0b503af4df8')
                self.assertEqual(img[0x1C401C - BASE:0x1C401E - BASE].hex(), 'e668')       # ldr r6, [r4, #0xc]
                self.assertEqual(img[0x1C4028 - BASE:0x1C402C - BASE].hex(), 'a3f12000')   # sub.w r0, r3, #0x20
                self.assertEqual(img[0x1C402C - BASE:0x1C402E - BASE].hex(), 'c028')       # cmp r0, #0xc0
                self.assertEqual(img[0x1C4032 - BASE:0x1C4036 - BASE].hex(), 'dfe810f0')   # tbh [pc, r0, lsl #1]
                # op 0xac -> the hook block
                self.assertEqual(H.tb_target(img, 0x1C4032, 0x1C4036, 0xAC - 0x20), 0x1C45E8)
                self.assertEqual(img[0x1C45E8 - BASE:0x1C45EE - BASE], bytes.fromhex('3046') + m.CP_IPC_ORIG_BL)
                self.assertEqual(H.bl_target(img, 0x1C45EA), m.CP_IPC_TARGET)
                # neighbours: 0xab -> another handler (bl 0x69f290), 0xad -> next handler (bl 0x1ce78c)
                self.assertEqual(H.tb_target(img, 0x1C4032, 0x1C4036, 0xAB - 0x20), 0x1C45C0)
                self.assertEqual(H.tb_target(img, 0x1C4032, 0x1C4036, 0xAD - 0x20), 0x1C460E)
                self.assertEqual(H.bl_target(img, 0x1C4610), 0x1CE78C)
                self.assertEqual(H.bl_target(img, 0x1C45C2), 0x69F290)
                # the classifier maps 0x0165 to op 0xad == the neighbour block
                self.assertEqual(H.tb_target(img, 0x1C5406, 0x1C540A, 0x0165 - 0x100), 0x1C5976)
                self.assertEqual(img[0x1C5976 - BASE:0x1C5978 - BASE].hex(), 'ad20')

    def test_reply_offset(self):
        self.assertEqual(m.CP_IPC_REPLY_OFFSET, 0x12)
        hook_va = BASE + m.CP_IPC_HOOK_FILE
        ret_va = hook_va + 4 + m.CP_IPC_REPLY_OFFSET
        self.assertEqual(ret_va, 0x1C4600)
        # handler entry: LR = hook+5 (thumb bit); LR + 0x12 = 0x1c4601 -> pc 0x1c4600
        self.assertEqual(((hook_va + 5) + m.CP_IPC_REPLY_OFFSET) & ~1, ret_va)
        ctx = bytes.fromhex('2268d8f80c002946d8f0c8f365e0')
        self.assertEqual(ctx[:2], bytes.fromhex('2268'))  # ldr r2, [r4]
        self.assertEqual(ctx[2:6], bytes.fromhex('d8f80c00'))  # ldr.w r0, [r8, #0xc]
        self.assertEqual(ctx[6:8], bytes.fromhex('2946'))  # mov r1, r5
        self.assertEqual(ctx[8:12], bytes.fromhex('d8f0c8f3'))  # bl 0x69cd9c
        self.assertEqual(ctx[12:14], bytes.fromhex('65e0'))  # b 0x1c46da
        for name, img in self.images:
            with self.subTest(image=name):
                self.assertEqual(img[ret_va - BASE:ret_va - BASE + 14], ctx)
                # the block before it is the r5 != 0 answer path (log + answer with status r5)
                self.assertEqual(img[0x1C45E6 - BASE:0x1C45E8 - BASE].hex(), '78e0')  # b 0x1c46da
                self.assertEqual(img[0x1C45EE - BASE:0x1C45F2 - BASE].hex(), '0546002d')
                self.assertEqual(img[0x1C45F2 - BASE:0x1C45F4 - BASE].hex(), '72d0')  # beq 0x1c46da
                # the answer service 0x69cd9c is shared with exactly one other answer site
                self.assertEqual(H.bl_map(img).get(0x69CD9C), ('0x1c4608', '0x1c507e'))
                self.assertEqual(H.bl_target(img, 0x1C4608), 0x69CD9C)
                # the context window in CP_LIVE_CONTEXT matches
                self.assertIn((m.CP_IPC_HOOK_FILE + 4 + m.CP_IPC_REPLY_OFFSET, ctx), m.CP_LIVE_CONTEXT)

    def test_legacy_hook(self):
        self.assertEqual(m.CP_LEGACY_IPC_HOOK_FILE, 0x5CBDCC)
        self.assertEqual(BASE + m.CP_LEGACY_IPC_HOOK_FILE, 0x6D3DCC)
        self.assertEqual(m.CP_LEGACY_IPC_ORIG_BL, bytes.fromhex('25f746f0'))
        for name, img in self.images:
            with self.subTest(image=name):
                at = m.CP_LEGACY_IPC_HOOK_FILE
                self.assertEqual(img[at:at + 4], m.CP_LEGACY_IPC_ORIG_BL)
                self.assertEqual(H.bl_target(img, BASE + at), 0x1F8E5C)
                self.assertEqual(img.count(m.CP_LEGACY_IPC_ORIG_BL), 1)
                # 0x1f8e5c is a shared panel-colour handler, not a 0x0164-only path
                self.assertGreaterEqual(len(H.bl_map(img).get(0x1F8E5C, ())), 20)
                # the old A7CR port patched this site to cave+16: word 5bf110f3 (MENU-REPORT §2.1)
                self.assertEqual(sc._bl(BASE + at, sc.CAVE_VA + 16).hex(), '5bf110f3')
                self.assertEqual(img[at:at + 4], m.CP_LEGACY_IPC_ORIG_BL)  # stock: never patched
                self.assertFalse(m.legacy_menu_present(img))

    def test_tick_hook_and_rejected_candidate(self):
        self.assertEqual(m.CP_TICK_HOOK_FILE, 0xADA6FA)
        self.assertEqual(BASE + m.CP_TICK_HOOK_FILE, 0xBE26FA)
        self.assertEqual(m.CP_TICK_ORIG_BL, bytes.fromhex('00f016fb'))
        self.assertEqual(m.CP_TICK_TARGET, 0xBE2D2A)
        for name, img in self.images:
            with self.subTest(image=name):
                at = m.CP_TICK_HOOK_FILE
                self.assertEqual(img[at:at + 4], m.CP_TICK_ORIG_BL)
                self.assertEqual(H.bl_target(img, BASE + at), m.CP_TICK_TARGET)
                # tick function = hook - 0x3a (same relation as A7C2 0xbe28a0 - 0x3a = 0xbe2866)
                tick_va = 0xBE26C0
                self.assertEqual(BASE + at - tick_va, 0x3A)
                self.assertEqual(img[tick_va - BASE:tick_va - BASE + 14].hex(), 'f0b503af4df804bd04464bf63020')
                # movs r1,#0xe8; movt r0,#0x229; mla r5,r4,r1,r0; ldr r0,[r5,#0xc0]!
                self.assertEqual(img[0xBE26CE - BASE:0xBE26D0 - BASE].hex(), 'e821')
                self.assertEqual(img[0xBE26D0 - BASE:0xBE26D4 - BASE].hex(), 'c0f22920')
                self.assertEqual(img[0xBE26D4 - BASE:0xBE26D8 - BASE].hex(), '04fb0105')
                self.assertEqual(img[0xBE26D8 - BASE:0xBE26DC - BASE].hex(), '55f8c00f')
                # movs r6,#0; ...; str r6,[r5]; ldr fp,[sp],#4; pop {r4,r5,r6,r7,pc}
                self.assertEqual(img[0xBE26EA - BASE:0xBE26EC - BASE].hex(), '0026')
                self.assertEqual(img[at + 4:at + 12].hex(), '2e605df804bbf0bd')
                # exact tick arithmetic
                slot_state_base, stride, req_off = 0x229BA30, 0xE8, 0xC0
                self.assertEqual(slot_state_base + 0 * stride + req_off, m.VPH_SLOT0_DIRTY_VA)
                self.assertEqual(m.VPH_SLOT0_DIRTY_VA, 0x0229BAF0)
                # 0xbe2d2a is called only by the tick
                self.assertEqual(H.bl_map(img).get(0xBE2D2A), ('0xbe26fa',))
                # rejected candidate 0xada8c0 is not a BL to 0xbe2ef0 (it is a BL to 0xbe6106 inside another fn)
                cand = 0xADA8C0
                self.assertEqual(img[cand:cand + 4].hex(), '03f021fc')
                self.assertEqual(H.bl_target(img, BASE + cand), 0xBE6106)
                self.assertNotEqual(H.bl_target(img, BASE + cand), 0xBE2EF0)
                # the tick tail context 2e605df804bbf0bd exists exactly at the real hook +4 (and at 0x45366a data)
                self.assertEqual(img.count(bytes.fromhex('2e605df804bbf0bd')), 2)
                self.assertEqual(img[at + 4:at + 12].hex(), '2e605df804bbf0bd')
                self.assertNotEqual(img[cand + 4:cand + 12].hex(), '2e605df804bbf0bd')
        self.assertEqual(m._live_cp_hooks()[6][2].hex(), '4cf07dfe')

    def test_active_state_getter_and_commit(self):
        self.assertEqual(m.CP_ACTIVE_FN_FILE, 0xAC1EB2)
        fn_va = BASE + m.CP_ACTIVE_FN_FILE
        self.assertEqual(fn_va, 0xBC9EB2)
        a7c2 = bytes.fromhex('4af2b401a822c0f2262100fb021080687047')
        a7cr = bytes.fromhex('49f69461a822c0f2262100fb021080687047')
        # identical to A7C2 head CP_ACTIVE_FN except the movw immediate (0xa0b4 -> 0x9e94 = -0x220)
        self.assertEqual(len(a7c2), len(a7cr))
        self.assertEqual(a7cr[4:], a7c2[4:])
        self.assertEqual(a7cr[:2], bytes.fromhex('49f6'))  # movw r1,#0x9e94 (A7C2: 4af2 movw r1,#0xa0b4)
        # movw r1,#0x9e94 ; movs r2,#0xa8 ; movt r1,#0x226 ; mla r0,r0,r2,r1 ; ldr r0,[r0,#8] ; bx lr
        self.assertEqual(m.VPH_SLOT0_ACTIVE_VA, 0x2269E94 + 0 * 0xA8 + 8)
        self.assertEqual(m.VPH_SLOT0_ACTIVE_VA, 0x0226A0BC - 0x220)  # A7C2 head value shifted
        for name, img in self.images:
            with self.subTest(image=name):
                self.assertEqual(img[m.CP_ACTIVE_FN_FILE:m.CP_ACTIVE_FN_FILE + len(a7cr)], a7cr)
                self.assertGreaterEqual(img.count(a7cr), 1)
                # commit function 0xbca860: ... mla r0,r5,#0xa8,sb; ldr r1,[r0,#0xc]; str r1,[r0,#8]
                self.assertEqual(img[0xBCA8C4 - BASE:0xBCA8CE - BASE].hex(), 'a82005fb0090c1688160')
                self.assertEqual(img[0xBCA86A - BASE:0xBCA870 - BASE].hex()[:4], '49f6')  # movw sb,#0x9e94
                # init 0xbca08e zeroes field +8 and stages 8 at +0: str.w r8,[r5,r6]; str.w fp,[r0,#8]
                self.assertEqual(img[0xBCA0BE - BASE:0xBCA0CA - BASE].hex(), '45f80680c0f808b080f82cb0')
                # the getter is called from many places (display modes), not only one
                self.assertGreaterEqual(len(H.bl_map(img).get(0xBC9EB2, ())), 20)
        # getter not at the old 0x226a0b4 base address anymore
        self.assertNotEqual(m.VPH_SLOT0_ACTIVE_VA, 0x0226A0BC)

    def test_slot_channel_table(self):
        self.assertEqual(m.VPH_SLOT_CH_TABLE_VA, 0x01A7D5B8)
        self.assertLess(len(self.studio) + BASE, m.VPH_SLOT_CH_TABLE_VA)  # runtime DDR, beyond the image
        for name, img in self.images:
            with self.subTest(image=name):
                t = 0xBE2D2A
                # movw r1,#0xd5b8; movs r2,#0; movt r1,#0x1a7; ldr.w r1,[r1,r4,lsl #2]; ldr.w r5,[r0,r4,lsl #3]
                self.assertEqual(img[t - BASE:t - BASE + 4].hex(), 'b0b502af')
                self.assertEqual(img[t + 4 - BASE:t + 8 - BASE].hex(), '4df2b851')
                self.assertEqual(img[t + 16 - BASE:t + 20 - BASE].hex(), 'c0f2a711')  # movt r1,#0x1a7
                self.assertEqual(img[t + 20 - BASE:t + 24 - BASE].hex(), 'c0f22920')  # movt r0,#0x229
                self.assertEqual(img[t + 24 - BASE:t + 28 - BASE].hex(), '51f82410')  # ldr.w r1,[r1,r4,lsl #2]
                # active-state init also reads the same table: movw sl,#0xd5b8; movt sl,#0x1a7
                self.assertEqual(img[0xBCA09C - BASE:0xBCA0A0 - BASE].hex(), '4df2b85a')
                self.assertEqual(img[0xBCA0B4 - BASE:0xBCA0B8 - BASE].hex(), 'c0f2a71a')
                self.assertEqual(img[0xBCA0B8 - BASE:0xBCA0BC - BASE].hex(), '5af82410')

    def test_static_hooks_and_vph_targets(self):
        self.assertEqual(sc.VPH_GET_RGB_GAIN, 0xBCEA70)
        self.assertEqual(sc.VPH_SET_MAT2, 0xBE6CB0)
        self.assertEqual(sc.VPH_SET_MAT2_THROUGH, 0xBE7348)
        self.assertEqual(m.VPH_SET_RGBGAIN_VA, 0xBE7412)
        self.assertEqual(sc.VPH_SLOT_CH_TABLE_VA, 0x01A7D5B8)
        for name, img in self.images:
            with self.subTest(image=name):
                for file_off, orig, kind in sc.HOOK_SPECS:
                    self.assertEqual(img[file_off:file_off + 4], orig, hex(file_off))
                    tgt = H.bl_target(img, BASE + file_off)
                    self.assertEqual(tgt, sc.VPH_GET_RGB_GAIN if kind == 'gain' else sc.VPH_SET_MAT2, hex(file_off))
                # unchanged VPH function heads (golden == studio, first 16 bytes)
                self.assertEqual(img[sc.VPH_GET_RGB_GAIN - BASE:sc.VPH_GET_RGB_GAIN - BASE + 2].hex(), 'f0b5')
                self.assertEqual(img[sc.VPH_SET_MAT2 - BASE:sc.VPH_SET_MAT2 - BASE + 2].hex(), 'b0b5')
                self.assertEqual(img[sc.VPH_SET_MAT2_THROUGH - BASE:sc.VPH_SET_MAT2_THROUGH - BASE + 8].hex(), '45f2f0324ff49663')
                self.assertEqual(img[m.VPH_SET_RGBGAIN_VA - BASE:m.VPH_SET_RGBGAIN_VA - BASE + 8].hex(), 'f0b503af4df804bd')
        self.assertEqual(self.golden[m.VPH_SET_RGBGAIN_VA - BASE:m.VPH_SET_RGBGAIN_VA - BASE + 16],
                         self.studio[m.VPH_SET_RGBGAIN_VA - BASE:m.VPH_SET_RGBGAIN_VA - BASE + 16])

    def test_binaries_match_anchors_metadata(self):
        b = self.anc['binaries']
        self.assertEqual(b['a7cr_201_golden']['sha256'], H.GOLDEN_CP_SHA)
        self.assertEqual(b['a7cr_201_golden']['size'], len(self.golden))
        self.assertEqual(b['a7cr_studio211']['sha256'], H.STUDIO_CP_SHA)
        self.assertEqual(b['a7cr_studio211']['size'], len(self.studio))
        self.assertTrue(self.anc['layout']['zero_run']['all_zero_golden'])
        self.assertTrue(self.anc['layout']['zero_run']['all_zero_studio'])
        self.assertTrue(self.anc['layout']['live_state']['all_zero_golden'])
        self.assertTrue(self.anc['layout']['live_state']['all_zero_studio'])
        for name, img in self.images:
            with self.subTest(image=name):
                self.assertEqual(img[m.LIVE_STATE_FILE:m.LIVE_STATE_FILE + m.LIVE_STATE_BYTES],
                                 bytes(m.LIVE_STATE_BYTES), 'state block is zero on stock')


if __name__ == '__main__':
    unittest.main()

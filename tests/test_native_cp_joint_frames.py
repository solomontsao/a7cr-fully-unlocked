"""Real producers, original collector, retained-frame ABA and whole recovery."""

import pytest

from tools.native_recipe.cp_joint_frames_probe import replay


@pytest.fixture(scope='module')
def source(frame_linked):
    cp, bundle = frame_linked
    assert {'timer','workspace','frame_pool','source','recovery'} <= bundle.images.keys()
    assert bundle.images['frame_pool'].base == 0x10E000
    assert bundle.images['timer'].base == 0x10D000
    assert bundle.images['workspace'].base == 0xC2F680
    assert bundle.images['residual'].base == 0x124800
    assert bundle.images['commit'].expanded_stage == bundle.images['frame_pool'].entries['nf_expanded_stage']
    assert bundle.report['passed'] and not bundle.report['capability_descriptor_issued']
    return cp, bundle


def test_retained_frames_survive_bank_reuse_repeated_slot_and_reset(source):
    report = replay(*source, 'reuse')
    rows = report['generations']
    assert report['retained_frames'] == 7
    assert [r['published_epoch'] for r in rows] == list(range(1, 8))
    assert [r['mode'] for r in rows] == [4, 4, 4, 4, 3, 2, 4]
    assert rows[2]['expected_sha256'] == rows[3]['expected_sha256']
    assert rows[0]['expected_sha256'] == rows[-1]['expected_sha256']
    assert rows[0]['scratch_overwritten_after_unlock']
    assert all(row['expanded_stores']==405 for row in rows)
    assert not report['installable']


def test_bad_expansion_refuses_ticket_then_rebuilds_native_and_same_custom_slot(source):
    report = replay(*source, 'recovery')
    rows = report['generations']
    assert report['retained_frames'] == 3
    assert [r['original_apply_bits'] for r in rows] == [3, 0, 3, 3]
    assert [r['published_epoch'] for r in rows] == [1, 1, 3, 4]
    assert rows[1]['expected_sha256'] == rows[-1]['expected_sha256']
    assert rows[2]['expected_sha256'] not in {rows[0]['expected_sha256'], rows[1]['expected_sha256']}
    assert rows[2]['stages'] == [6, 6, 0, 6, 6]
    assert rows[-1]['stages'] == [1, 1, 0, 1, 1]
    assert not report['full_parent_executed'] and not report['stage_success_stub']


def test_frame_built_inside_writer_never_inherits_a_previous_bank_stamp(source):
    from tools.native_recipe.cp_joint_frames_probe import JointFrames, DST, OWNER, MODE
    j=JointFrames(*source)
    j.generation(0)
    m=j.machine
    frame=j.pool.factory()
    assert frame
    ticket=m.call(j.publication['np_write_try'],2)
    assert ticket
    m.kernel.call(0x749C94,frame+DST,OWNER,MODE,0)
    assert m.call(j.publication['np_write_end'],2,ticket,0)==1
    assert j.pool.call('nf_frame_epoch',frame+DST)==0
    assert m.call(j.publication['np_frame_ready'],frame+0x14AF)==0
    m.kernel.call(0x749C94,frame+DST,OWNER,MODE,0)
    assert j.pool.call('nf_frame_epoch',frame+DST)==1
    j.verify_retained()


def install_ap_window(source, compiled, contract=2):
    """Feed actual AP output to the real workers, never a bootable image."""
    from test_sd_native_transaction import BIN, BIN7
    from tools.sd_lut.a7cr6 import A7CR6, build as build_legacy
    from tools.sd_lut.native_bin import build
    from tools.native_recipe.cp_expanded_probe import authored_grids
    from tools.native_recipe.cp_joint_workers_probe import authored_recipe
    grids = authored_grids()
    grids[4] = bytes(1215)
    slots = A7CR6.parse(BIN7).to_slots()
    for slot, grid in zip(slots, grids, strict=True):
        slot['table'] = grid
    recipes = [authored_recipe(i) if i not in (3,4) else None for i in range(6)]
    if contract == 3:
        from tools.native_recipe.schema import migrate_to_profile
        recipes = [migrate_to_profile(r) for r in recipes]
    package = build(build_legacy(slots,format_version=7), recipes, native_contract=contract)
    return replay_ap_inputs(source, compiled[0], contract, (package, BIN7, BIN, package))


def replay_ap_inputs(source, elf, contract, payloads):
    """Apply complete packages to a synthetic filesystem with a test-only descriptor."""
    from test_sd_native_contract import descriptor, expected_cp
    from test_sd_native_transaction import (CP, CAPABILITY, WINDOW, WINDOW_BYTES,
                                            capable_fixture, assert_clean, transaction_events)
    from tools.sd_lut.runtime.emulate import Machine
    cp, bundle = source
    languages, files = capable_fixture(elf)
    # Mirror only the initialized state interval. No CP executable fragments
    # are installed into the synthetic AP filesystem.
    data = bytearray(files[CP].data)
    data[WINDOW+7322:0xA000] = cp[WINDOW+7322:0xA000]
    for off,raw in bundle.fragments.items():
        if 0x9D00<=off<0xA000:
            assert off+len(raw)<=0xA000
            data[off:off+len(raw)] = raw
    data[CAPABILITY:CAPABILITY+64] = descriptor(contract)
    files[CP].data = bytes(data)
    for payload in payloads:
        before = bytes(files[CP].data)
        ap = Machine(elf,languages,files,payload)
        assert ap.run()['status']==0
        assert_clean(ap)
        after = bytes(ap.files[CP].data)
        assert after==expected_cp(before,payload)
        assert after[0x9D00:0xA000]==data[0x9D00:0xA000]
        repeated=Machine(elf,languages,ap.files,payload)
        assert repeated.run()['changed']==0 and not transaction_events(repeated)
        files = repeated.files
    return after[WINDOW:WINDOW+WINDOW_BYTES]


def test_ap_installed_v8_and_legacy_roundtrip_preserve_linked_cp_state(source, compiled):
    from tools.native_recipe.cp_joint_frames_probe import JointFrames
    joint = JointFrames(*source,ap_window=install_ap_window(source,compiled))
    assert joint.generation(5)['original_apply_bits']==3
    assert joint.generation(4)['stages']==[6,6,0,6,6]
    assert joint.generation(5)['original_apply_bits']==3
    joint.verify_retained()



@pytest.mark.parametrize('writer_first', [False, True])
def test_entire_frame_constructor_owns_generation_through_native_return(source, writer_first):
    """Run B0C242 with an authored frame size. No exposure or ISP is modeled."""
    from tools.native_recipe.cp_joint_frames_probe import JointFrames, DST
    j = JointFrames(*source)
    j.generation(5)
    m = j.machine
    u, k, a = m.u, m.kernel, m.a
    frame = j.pool.factory()
    assert frame
    # Original exit-handler mutex, default channel, accessors and inputs.
    assert k.call(0x61DDD0) == 0
    k.call(0xA08C2C)
    assert k.call(0x805932, 0x1504098) == 0x1504098
    assert k.call(0x8D0740) == m.read32(0x186DEB8) != 0
    m.write32(0x171E2B0 + 0xE4, 3840 | (2160 << 16))
    pub = j.publication
    count = 0x111E80 + 64
    assert m.read32(count) == 0
    ticket = m.call(pub['np_write_try'], 2) if writer_first else 0
    assert bool(ticket) == writer_first
    u.reg_write(a.UC_ARM_REG_R0, frame)
    u.reg_write(a.UC_ARM_REG_SP, k.stack)
    u.reg_write(a.UC_ARM_REG_LR, k.return_pc | 1)
    saved = [getattr(a, 'UC_ARM_REG_R'+str(i)) for i in range(4,12)]
    before = [u.reg_read(r) for r in saved]
    def run(start, stop):
        # A cached translated block can cross a new instruction stop.
        u.ctl_flush_tb()
        k.active = True
        try:
            u.emu_start(start | 1, stop, count=7_000_000)
        finally:
            k.active = False
        assert u.reg_read(a.UC_ARM_REG_PC) == stop
    # No synthetic stage success. Only scheduler boundaries are supplied.
    start = 0xB0C242
    for stop, outstanding in ((0xB0C2F4,1), (0x749CDA,2), (0xB0C2F8,1), (0xB0C7BC,1)):
        run(start, stop)
        assert m.read32(count) == outstanding
        snapshot = u.context_save()
        if writer_first and stop == 0xB0C2F4:
            # A writer finishes after outer owner reads but before the
            # inner copy. The constructor must revoke the inner credit.
            assert m.call(pub['np_write_end'], 2, ticket, 0) == 1
        assert m.call(pub['np_source_try'], 77) == 0
        assert m.call(pub['np_write_try'], 3) == 0
        assert m.call(pub['np_cancel'], 3) == 1
        if stop == 0xB0C7BC:
            # The constructor owns the kernel fixture stack. Use the other
            # task stack to avoid corrupting that suspended native frame.
            assert m.call(j.images['frame_pool'].entries['nf_frame_epoch'], frame + DST) == 1
        u.context_restore(snapshot)
        start = stop
    run(start, k.return_pc)
    assert u.reg_read(a.UC_ARM_REG_SP) == k.stack
    assert [u.reg_read(r) for r in saved] == before
    assert m.read32(count) == 0
    assert m.read32(frame + 0x30) == 3840 | (2160 << 16)
    assert j.pool.call('nf_frame_epoch', frame + DST) == int(not writer_first)
    assert m.call(pub['np_frame_ready'], frame + 0x14AF) == int(not writer_first)
    if not writer_first:
        assert m.call(pub['np_read_end']) == 1
        assert m.read32(frame + 0x33F4) == j.frames[-1][3]
    j.verify_retained()

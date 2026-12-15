"""Strict AP and CP profiles, including the actual offline Studio export.

The capability is synthesized in replay_ap_inputs. No install, native camera
startup, ISP latch, or image rendering is simulated by that precondition.
"""
import hashlib
import os
from pathlib import Path
import struct

import pytest

from test_native_cp_irq_schedule import ComparatorMachine, replay_irq
from test_native_cp_joint_frames import replay_ap_inputs
from tools.native_recipe.cp_absolute_profile_probe import profile21_recovery
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_frames_probe import JointFrames
from tools.native_recipe.cp_pack import PACK_BYTES, PROPOSED_VA, compile_pack
from tools.native_recipe.cp_memory import RECEIPT_VA
from tools.native_recipe.cp_policy import INVALID, NATIVE, RESET, RESIDUAL_ONLY
from tools.native_recipe.cp_runtime import build_runtime
from tools.native_recipe.schema import neutral_recipe
from tools.sd_lut.native_bin import NativeBIN, build as build_bin
from tools.sd_lut.runtime.build import build as build_ap

EXAMPLE = Path(__file__).resolve().parents[1]/'docs/examples/sd260/A7CR6.BIN'
DIGEST = 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3'


@pytest.fixture(scope='module')
def pair(tmp_path_factory):
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Pinned 2.53 CP fixture is required')
    cp = Path(path).read_bytes()
    bundle = build_bundle(cp, frames=True, sd260=True)
    elf, _, report = build_ap(tmp_path_factory.mktemp('sd260-linked'), sd260=True)
    assert report['sd260'] and report['native_transaction']['native_contracts'] == [2]
    assert bundle.report['sd_input'] == dict(target='2.60', format=8, native_contract=2,
                                            accepts_legacy=False, parameter21=False)
    assert not bundle.report['capability_descriptor_issued'] and not bundle.report['installable']
    return (cp, bundle), elf


@pytest.fixture(scope='module')
def studio(pair):
    linked, elf = pair
    raw = EXAMPLE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == DIGEST
    assert NativeBIN.parse(raw).active_mask == 63
    window = replay_ap_inputs(linked, elf, 2, [raw])
    return linked, dict(sd_bin=raw, ap_window=window)


def test_require_immutable_frame_pair():
    with pytest.raises(ValueError, match='immutable'):
        build_runtime(sd260=True)
    with pytest.raises(ValueError, match='frames'):
        build_bundle(b'', schedule=True, sd260=True)


def test_six_slot_studio_export_retains_previous_frames_through_failure(studio):
    linked, inputs = studio
    joint = JointFrames(*linked, **inputs)
    rows = [joint.generation(slot) for slot in range(6)]
    assert [row['published_epoch'] for row in rows] == [1, 2, 3, 4, 5, 6]
    assert all(row['mode'] == NATIVE and row['stages'] == [1, 1, 0, 1, 1] for row in rows)
    failed = joint.generation(4, fault=True)
    assert failed['published_epoch'] == 6 and failed['original_apply_bits'] == 0
    restored = joint.generation(4, recover=True)
    assert restored['published_epoch'] == 8 and restored['stages'] == [6, 6, 0, 6, 6]
    again = joint.generation(4, drain=True)
    assert again['published_epoch'] == 9 and again['expected_sha256'] == rows[4]['expected_sha256']
    assert again['expected_sha256'] != restored['expected_sha256']


def test_irq_while_gamma_active_and_upload_reuse(studio):
    linked, inputs = studio
    joint = JointFrames(*linked, **inputs, machine_factory=ComparatorMachine)
    replay_irq(*linked, joint, profile21=False)


def test_r2_parameter21_still_requires_complete_native_recovery(studio):
    linked, inputs = studio
    row = profile21_recovery(*linked, 'revision2', **inputs)
    assert row['first_failure'] == 14 and not row['first_eligible']
    assert row['published_epoch'] == 2 and row['recovery_status'] == [6, 6, 0, 6, 6]


def test_valid_r2_reset_is_not_a_blank_pack(pair):
    from tools.sd_lut.a7cr6 import build as legacy
    linked, elf = pair
    raw = EXAMPLE.read_bytes()
    doc = NativeBIN.parse(raw)
    slots = doc.legacy.to_slots()
    slots[1]['table'] = bytes(1215)
    mixed = build_bin(legacy(slots, format_version=7), [None]*6, native_contract=2)
    window = replay_ap_inputs(linked, elf, 2, [raw, mixed])
    joint = JointFrames(*linked, sd_bin=mixed, ap_window=window)
    assert joint.generation(0)['mode'] == RESIDUAL_ONLY
    assert joint.generation(1)['mode'] == RESET
    for slot in slots:
        slot['table'] = bytes(1215)
    reset = build_bin(legacy(slots, format_version=7), [None]*6, native_contract=2)
    window = replay_ap_inputs(linked, elf, 2, [raw, reset])
    joint = JointFrames(*linked, sd_bin=reset, ap_window=window)
    assert all(joint.generation(slot)['mode'] == RESET for slot in range(6))


def test_cp_rejects_empty_or_foreign_pack_despite_valid_old_mirror(studio):
    # Separate machine from other scenarios. Simulate independent boots by
    # resetting the validation receipt. Do not mutate a running generation.
    linked, inputs = studio
    cp, bundle = linked
    j = JointFrames(*linked, **inputs)
    m, validator, policy = j.machine, bundle.images['runtime'].entries, bundle.images['policy']
    out = 0x300E9000
    assert bytes(m.u.mem_read(0x110000, 4)) == b'A7L6'
    assert m.call(policy.entry, out, 5, count=12000000) == NATIVE
    for revision in (0, 1, 3):
        raw = (compile_pack(cp, [neutral_recipe(contract=revision)]*6, j.grids,
                            contract=revision)[0] if revision else bytes(PACK_BYTES))
        m.u.mem_write(PROPOSED_VA, raw)
        for receipt in (bytes(8), struct.pack('<I', 0x3256524E)+raw[64:68]):
            m.u.mem_write(RECEIPT_VA, receipt)
            assert not m.call(validator['nr_validate_full'], count=12000000)
            assert not m.call(validator['nr_validate_pack'], count=12000000)
            for slot in range(6):
                m.u.mem_write(out, b'\xa5'*24)
                assert m.call(policy.entry, out, slot, count=12000000) == INVALID
                assert m.u.mem_read(out, 24) == bytes(24)


def test_repeated_initialization_in_both_workers_including_recovery(studio, monkeypatch):
    from test_native_cp_hot_init import exercise_worker_restarts
    linked, inputs = studio
    exercise_worker_restarts(JointFrames(*linked, **inputs), monkeypatch)


def test_alternate_domains_retire_only_the_touched_frame_until_final_release(studio):
    """Changing back one pointer or repeating the colour slice is insufficient."""
    linked, inputs = studio
    exercise_alternate_retirement(linked, JointFrames(*linked, **inputs))


def exercise_alternate_retirement(linked, j):
    """Use the same native alternate consumers for each strict CP target."""
    from test_native_cp_publication_ack import exercise_alternates
    from test_native_cp_hot_init import check_restart
    from tools.native_recipe.cp_frame_pool_probe import BUFFER, TAIL, OLD_STRIDE
    from tools.native_recipe.cp_joint_frames_probe import DST, OWNER, MODE
    from tools.native_recipe.cp_publication_ack_probe import PRIMARY, HANDLE, TARGETS
    checked = []

    def verify(j, frame, pointer, epoch, observer):
        m, pool, k = j.machine, j.pool, j.machine.kernel
        link = TAIL + (frame-BUFFER)//OLD_STRIDE*4
        marked = m.read32(link)
        assert 1 <= (marked & 0x7fffffff) <= 56 and marked >> 31
        count = m.read32(pointer-12)
        assert count >= 3  # the bank, main frame, and this alternate
        assert pool.call('nf_frame_epoch', frame+DST) == 0

        def refused():
            observer.consumers.clear()
            observer.transfers.clear()
            m.u.mem_write(frame+0x14af, b'\x01'+bytes(72))
            m.u.mem_write(frame+0x14f7, b'\x00')
            m.write32(frame+0x930, HANDLE)
            m.write32(HANDLE+0x184, TARGETS[0])
            k.call(PRIMARY, frame, 6)
            assert bytes(m.u.mem_read(frame+0x14f7, 1)) == b'\x01'
            assert not observer.consumers and not observer.transfers
            assert m.read32(link) == marked and m.read32(pointer-12) == count
            assert not pool.call('nf_frame_epoch', frame+DST)
            j.verify_retained()

        refused()
        check_restart(j)
        m.write32(frame+0x33f4, pointer)
        refused()
        k.call(0x749C94, frame+DST, OWNER, MODE, 0)
        refused()
        pool.call(0x473F68, frame)
        pool.call(0x47400C, frame)
        assert m.read32(frame+4) == 1
        refused()
        pool.call(0x47400C, frame)
        assert m.read32(link) == 0 and m.read32(pointer-12) == count-1
        fresh = pool.factory()
        assert fresh == frame and m.read32(link) == 0
        assert m.read32(pointer-12) == count-1
        k.call(0x749C94, fresh+DST, OWNER, MODE, 0)
        assert pool.call('nf_frame_epoch', fresh+DST) == epoch
        assert m.read32(link) == (marked & 0x7fffffff)
        assert pool.payload(fresh) == j.frames[0][2]
        assert m.call(j.publication['np_frame_ready'], fresh+0x14af) == 1
        assert m.call(j.publication['np_read_end']) == 1
        assert m.read32(pointer-12) == count
        pool.call(0x47400C, fresh)
        assert not m.read32(link) and m.read32(pointer-12) == count-1
        j.verify_retained()
        checked.append(epoch)

    exercise_alternates(linked, j, slot=4, check_retired=verify)
    assert checked == [1]*5

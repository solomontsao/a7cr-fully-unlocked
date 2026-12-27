"""R2 transaction, restart, frame-of-reference comparison and CP admission.

Private filesystem simulations only. No executable, partition or DAT is
exported. The simulated reset boundary is deliberately short here. The
independent continuous schedules have their own trace parser and limits.
"""
from hashlib import sha256
import json
import os

import pytest
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM

from sd260_continuity_joint import components
from sd260_continuity_link import combined
from sd260_continuity_control import approved, before_reset, after_reset
from sd260_continuity_start import baseline, inputs, make_case
from sd260_handoff import DECLINED, SUCCESS
from sd260_session import sha, window
from test_sd260_boot_recovery import changed, torn, recovered_before_card
from test_sd260_continuity_sdk import BlockingWorker
from test_sd260_restart import interrupted_commit, assert_targets
from test_sd_native_transaction import CP, CP_BACK, JOURNAL, durable
from tools.native_recipe.cp_pack import CP_BASE
from tools.sd_lut.runtime.emulate import PowerCut


def record(record_property, group, **fields):
    record_property('continuity_reset', json.dumps(dict(
        case=group, camera_io=False, platform_ipc=False, installable=False,
        physical_storage=False, full_boot=False, **fields), sort_keys=True))


@pytest.fixture(scope='module')
def built(tmp_path_factory):
    if not os.getenv('A7CR_NATIVE_CP_SOURCE'):
        pytest.skip('Pinned local CP fixture required')
    return components(tmp_path_factory.mktemp('continuity-reset'))


@pytest.fixture(scope='module')
def session(built):
    return built[0]


@pytest.fixture(scope='module')
def ap_factory(built, baseline):
    def create(files, raw, **kw):
        return BlockingWorker(built[1], files, raw, durable(baseline), **kw)
    return create


def check_boundary(session, machine, final_ack):
    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.mem_map(CP_BASE, (len(session.cp)+4095) & ~4095)
    approval = before_reset(u, session, machine, final_ack=final_ack)
    checks = after_reset(u, approval)
    assert approval['packet_sha256'] == sha(machine.publish_result()[1])
    assert checks['full_state_unchanged'] and checks['packet_exact']
    # A change to the last embedded packet byte leaves the 16-byte header
    # and end sentinel intact. The full-state observer must still reject it.
    from sd260_continuity_ipc import STATE, STATE_SIZE
    tail = STATE+STATE_SIZE-1
    original = bytes(u.mem_read(tail, 1))
    u.mem_write(tail, bytes([original[0]^1]))
    with pytest.raises(AssertionError):
        after_reset(u, approval)
    u.mem_write(tail, original)
    assert after_reset(u, approval) == checks
    checks['corrupted_tail_refused'] = True
    assert not checks['controller_touched']
    assert approval['cp_sha256'] == sha(machine.files[CP].data)
    assert len(approval['transport']['frames']) == 12
    assert approval['transport']['ap_confirmed'] == (12 if final_ack == 'delivered' else 11)
    assert u.mem_read(CP_BASE, len(session.cp)) == machine.files[CP].data
    return dict(approval=approval, checks=checks)


def test_single_elf(built, tmp_path, record_property):
    s, _ = built
    report = combined(tmp_path, s.client, s.client_entries)
    assert report['combined_bytes'] == 5204 and report['private_state'] == 7240
    assert len(s.bundle.images['ack'].code) == 1056
    record(record_property, 'abi', link=report)


@pytest.mark.parametrize('case', ['activate', 'neutralize', 'empty-card', 'absent', 'retained'])
def test_actual_approval_only(built, baseline, inputs, case, record_property):
    s, app = built
    m, report = make_case(s, baseline, inputs, app, case, sdk=True)
    accepted = None
    if report['ap_status'] == 0:
        assert m.publish_result()[0] == SUCCESS and m.frozen is not None
        accepted = check_boundary(s, m, 'delivered')
    else:
        # lab_capture runs before guard_claim. Its diagnostic snapshot must
        # neither contain a BIN nor authorize the reader after AP rejection.
        assert m.frozen is not None and m.frozen.raw == b''
        assert m.frozen.files == durable(m.files) and m.publish_result() == (DECLINED, None)
        assert approved(m) is None and m.guard.status == -130
        with pytest.raises(ValueError, match='No accepted AP'):
            before_reset(None, s, m, final_ack='delivered')
        assert m.guard.returned and not m.control('claim')
        assert report['ap_status'] == -130 and not report['writes']
    record(record_property, case, ap=report, grant=accepted)


def matched(files, reference):
    return sum(f.data == files[p].data for p, f in reference.items())


def test_mid_copy_and_interrupted_undo(built, baseline, inputs, ap_factory, torn, record_property):
    session, app = built
    restored = 0

    def stop_ui(m, e):
        nonlocal restored
        if e['op'] == 'after_rename' and e['path'].endswith('.a7s2-back'):
            restored += 1
            if restored == 17:
                raise PowerCut()

    def stop_cp(m, e):
        if e['op'] == 'pwrite' and e['path'] == CP:
            return 4096
        if e['op'] == 'after_pwrite':
            raise PowerCut()

    state = torn
    before = matched(state, baseline)
    assert before == 0
    counts = [before]
    for stop, expected_count in ((stop_ui, 17), (stop_cp, 70)):
        m = ap_factory(state, inputs[1], fault=stop)
        m.boot(None)
        state = m.files
        assert not m.guard.returned and not m.control('claim') and m.frozen is None
        assert not any(e['op'].startswith('sd_') for e in m.events)
        assert state[JOURNAL].data == torn[JOURNAL].data
        assert state[CP_BACK].data == window(baseline[CP].data)
        counts.append(matched(state, baseline))
        assert counts[-1] == expected_count
    assert state[CP].data != torn[CP].data
    damaged = ap_factory(state, inputs[1][:-1])
    log = damaged.boot(-131, retry=True)
    assert log['initial_recovery_status'] == log['restore_mount_status'] == 0
    recovered_before_card(damaged)
    assert damaged.usr_ro and damaged.publish_result() == (DECLINED, None)
    assert durable(damaged.files) == durable(baseline)
    counts.append(matched(damaged.files, baseline))
    assert counts[-1] == 71
    for p, old in baseline.items():
        f = damaged.files[p]
        assert (f.ino, f.uid, f.gid, f.mode) == (old.ino, old.uid, old.gid, old.mode)
    absent = BlockingWorker(app, damaged.files, None, durable(baseline), sd_present=False)
    absent.boot(-130)
    assert absent.frozen is not None and absent.frozen.raw == b''
    assert absent.publish_result() == (DECLINED, None) and approved(absent) is None
    for rejected in (damaged, absent):
        with pytest.raises(ValueError, match='No accepted AP'):
            before_reset(None, session, rejected, final_ack='delivered')
    assert durable(absent.files) == durable(baseline)
    current = BlockingWorker(app, absent.files, inputs[0], durable(baseline))
    assert current.boot(0)['changed_targets'] == 0
    decision = check_boundary(session, current, 'late')
    record(record_property, 'torn-undo', returned=counts, declined=[-131, -130],
           ui_uid_mode_unchanged=True, mid_copy=40000, mid_undo=4096, grant=decision)


@pytest.mark.parametrize('marked', [False, True], ids=['rollback', 'commit'])
def test_marker_controls_complete_set(built, ap_factory, baseline, inputs, changed, marked,
                                      record_property):
    session, elf = built
    interrupted = interrupted_commit(ap_factory, baseline, changed, marked)
    expected = ({p:interrupted[p].data for p in baseline} if marked else durable(baseline))
    assert len(expected) == 71
    raw = changed if marked else inputs[0]
    m = BlockingWorker(elf, interrupted, raw, expected)
    log = m.boot(0, retry=True)
    assert log['changed_targets'] == log['initial_recovery_status'] == log['restore_mount_status'] == 0
    recovered_before_card(m)
    assert durable(m.files) == m.frozen.files == expected and m.usr_ro
    assert m.publish_result()[0] == SUCCESS and JOURNAL not in m.files
    if marked:
        assert_targets(m, baseline, raw, session)
    else:
        assert matched(m.files, baseline) == 71
    decision = check_boundary(session, m, 'lost' if marked else 'delivered')
    digest = sha256(json.dumps(sorted(sha(data) for data in expected.values())).encode()).hexdigest()
    record(record_property, 'commit' if marked else 'rollback', kept=marked, files=71,
           journal_first=True, file_digests=digest, grant=decision)

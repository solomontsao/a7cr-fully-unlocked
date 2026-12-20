"""Target-compiled application handoff with a host-only message transport.

The 2.60 AArch64 worker, Thumb decision, selected colour entry and first
uploads execute in RAM. The host supplies the identity, reference images,
message delivery and timing. There is no physical boot or IPC claim.
"""
from dataclasses import replace
import struct
from zlib import crc32

import pytest
from unicorn import UC_HOOK_MEM_READ

from sd260_boot_support import TMP, SD_LOG, ap_factory, baseline
from sd260_handoff import (
    Adapter, Frozen, Id, Worker, adapters, evidence, consume,
    DECLINED, PENDING, SPENT, SUCCESS, WRONG_CALLER, MAIL, REF, STACK, STATE,
)
from sd260_restart import reenter
from sd260_session import sha
from sd260_stream_support import streamed
from test_sd260_boot_recovery import changed, torn
from test_sd260_integrated import inputs, session, worker
from test_sd260_restart import assert_targets, interrupted_commit
from test_sd_native_transaction import BIN, BIN7, CP, JOURNAL, durable
from test_sd_native_contract import package
from tools.sd_lut import diagnostics
from tools.sd_lut.runtime.emulate import File


@pytest.fixture(scope='module')
def recovered(ap_factory, baseline, inputs, changed, adapters):
    # New CP contents are visible, but the committed marker does not exist.
    pending = interrupted_commit(ap_factory, baseline, changed, False)
    m = ap_factory(pending, inputs[0])
    worker = Worker(m, adapters, retry=True)
    key, app = worker.key, worker.app
    wrong = replace(key, owner=key.owner+1)
    assert app.call('ho_run', wrong, worker.worker) == WRONG_CALLER
    assert app.flags() == (0, 0, 0) and m.worker_runs == 0
    worker.run()
    assert app.call('ho_run', key, worker.worker) == SPENT and m.worker_runs == 1
    reenter(m)
    assert diagnostics.parse(m.files[TMP].data)['transaction_ok']
    assert durable(m.files) == durable(baseline)
    retired = next(i for i,e in enumerate(m.events)
                   if e['op'] == 'after_unlink' and e['path'] == JOURNAL)
    assert retired < next(i for i,e in enumerate(m.events) if e['op'].startswith('sd_'))
    frozen, proof = worker.capture()
    ref = Frozen.freeze(m, inputs[0], durable(baseline)).manifest(key)
    assert app.publish(wrong, proof, ref) == (WRONG_CALLER, None)
    returned_state = bytes(m.uc.mem_read(STATE, 24))
    status, packet = app.publish(key, proof, ref)
    assert status == SUCCESS and packet[8:-4] == frozen.manifest(key) == ref
    assert app.publish(key, proof, ref) == (SPENT, None)
    assert app.flags() == (1, 1, 1)
    for path in baseline:
        m.files[path].data = pending[path].data
        assert m.files[path].data != frozen.files[path]
    return key, frozen, packet, ref, proof, returned_state


def test_recovery_snapshot_and_separate_target_cpus(adapters, recovered, record_property):
    key, frozen, packet, ref, _, _ = recovered
    cp = Adapter(adapters[1], key)
    assert cp.choose(replace(key, owner=0), packet, ref) == WRONG_CALLER
    assert cp.flags() == (0, 0, 0)
    assert cp.choose(key, packet, ref) == SUCCESS and cp.flags() == (1, 1, 0)
    assert cp.choose(key, packet, ref) == SPENT
    evidence(record_property, accepted=True, targets=len(frozen.files), packet_bytes=len(packet),
             source_sha256=sha(frozen.raw), selected_sha256=sha(frozen.files[CP]),
             manifest_sha256=sha(ref), interrupted_before_marker=True, replaced_files=71)


def test_target_decision_before_cp_load_and_first_colour_entry(
        adapters, recovered, session, record_property):
    key, frozen, packet, ref, _, _ = recovered
    row = consume(session, adapters, key, packet, frozen)
    assert row['manifest_sha256'] == sha(ref) and not row['full_reset']
    evidence(record_property, route='recovered', **row)


@pytest.mark.parametrize('failure', ['early', 'short', 'extra', 'damaged', 'other-file',
                                     'previous-boot', 'old-owner', 'old-generation', 'start-first'])
def test_decision_is_permanent_and_session_bound(adapters, recovered, failure, record_property):
    key, _, packet, ref, _, _ = recovered
    current = {'previous-boot':replace(key, boot=key.boot+1),
               'old-owner':replace(key, owner=key.owner+1),
               'old-generation':replace(key, generation=key.generation+1)}.get(failure, key)
    cp = Adapter(adapters[1], current)
    # A missed decision cannot be retried even with the matching new packet.
    new_ref = current.packed()+ref[12:]
    new_packet = retag(packet, new_ref)
    assert Adapter(adapters[1], current).choose(current, new_packet, new_ref) == SUCCESS
    if failure == 'start-first':
        assert cp.enter(current, new_ref, 0) == DECLINED
    else:
        incoming = {'early': None, 'short': packet[:-1], 'extra': packet+b'!',
                    'damaged': change(packet, -1)}.get(failure, packet)
        supplied = change(new_ref, 124) if failure == 'other-file' else new_ref
        assert cp.choose(current, incoming, supplied) == DECLINED
    assert cp.choose(current, new_packet, new_ref) == SPENT
    assert cp.flags() == ((1, 2, 1) if failure == 'start-first' else (1, 0, 0))
    evidence(record_property, refusal=failure, late_retry=False, custom_task_started=False)


def change(data, index):
    raw = bytearray(data)
    raw[index] ^= 1
    return bytes(raw)


def retag(packet, manifest):
    # Standalone parser controls. No AP callback is claimed for this mutation.
    prefix = packet[:8]+manifest
    return prefix+struct.pack('<I', crc32(prefix))


@pytest.mark.parametrize('where,value', [(2,6), (2,7), (12,1), (12,3), (12,4)])
def test_cp_requires_only_v8_revision2_even_with_matching_fixture(
        adapters, recovered, where, value, record_property):
    key, _, packet, ref, _, _ = recovered
    altered = bytearray(ref)
    struct.pack_into('<I', altered, 16+4*where, value)
    struct.pack_into('<I', altered, 16+24, crc32(altered[16:16+24]))
    payload = bytes(altered)
    cp = Adapter(adapters[1], key)
    assert cp.choose(key, retag(packet, payload), payload) == DECLINED
    assert cp.choose(key, packet, ref) == SPENT
    evidence(record_property, matched_malformed_manifest=True, header_word=where,
             rejected_value=value, custom_task_started=False)


@pytest.mark.parametrize('early_entry', [False, True], ids=['duplicate-choice', 'early-entry'])
def test_reentry_while_thumb_decision_reads_offer(
        adapters, recovered, early_entry, record_property):
    """Two stacks, ordered by the host, no hardware scheduling assumption."""
    key, _, packet, ref, _, _ = recovered
    cp = Adapter(adapters[1], key)
    u = cp.u
    reads = []

    def hold(cpu, kind, at, width, value, data):
        reads.append(at)
        cpu.emu_stop()

    watch = u.hook_add(UC_HOOK_MEM_READ, hold, begin=MAIL, end=MAIL+3)
    u.mem_write(MAIL, packet)
    u.mem_write(REF, ref)
    # Stop upon the first access to the packet with the decision spent.
    from sd260_handoff import KEY, END
    u.mem_write(KEY, key.packed())
    for i, ptr in enumerate((STATE, KEY, MAIL, REF)):
        u.reg_write(cp.r0+i, ptr)
    u.reg_write(cp.sp, STACK)
    u.reg_write(cp.lr, END+1)
    u.emu_start(cp.image.entries['ho_choose'], END, count=1_000_000)
    u.hook_del(watch)
    assert reads == [MAIL] and cp.flags() == (1, 0, 0)
    parked = u.context_save()
    assert cp.call('ho_choose', key, 0, 0, stack=STACK-4096) == SPENT
    if early_entry:
        # No CP image has been supplied, so any attempted task fetch fails.
        assert cp.call('ho_enter', key, REF, 0x4B6E11, stack=STACK-4096) == DECLINED
        assert cp.flags() == (1, 2, 1)
    u.context_restore(parked)
    status = cp.drive(u.reg_read(cp.pc) | 1)
    assert status == (DECLINED if early_entry else SUCCESS)
    assert cp.flags() == ((1, 2, 1) if early_entry else (1, 1, 0))
    assert cp.choose(key, packet, ref) == SPENT
    if early_entry:
        assert cp.enter(key, ref, 0x4B6E11) == SPENT
    evidence(record_property, early_entry=early_entry, duplicate_refused=True,
             decision_accepted=status == SUCCESS, physical_parallelism=False)


def test_all_file_identities_bound_at_each_boundary(adapters, recovered, record_property):
    """Replay isolated copies of an actual post-return state for mutation tests."""
    key, frozen, packet, ref, proof, returned = recovered
    ap, cp = (Adapter(image, key) for image in adapters)
    cold = bytes(cp.u.mem_read(STATE, 2700))
    # Item zero binds the BIN. The remaining indices bind 71 targets.
    for i in range(72):
        off = 84+36*i+4
        altered = change(ref, off)
        ap.u.mem_write(STATE, returned)
        assert ap.publish(key, proof[:-len(ref)]+altered, ref) == (DECLINED, None)
        assert ap.publish(key, proof, ref) == (SPENT, None)
        cp.u.mem_write(STATE, cold)
        assert cp.choose(key, packet, altered) == DECLINED
        assert cp.choose(key, packet, ref) == SPENT
        cp.u.mem_write(STATE, cold)
        assert cp.choose(key, packet, ref) == SUCCESS
        assert cp.enter(key, altered, 0x4B6E11) == DECLINED
        assert cp.enter(key, ref, 0x4B6E11) == SPENT
    assert len(frozen.files) == 71
    evidence(record_property, isolated_mutations=True, sources=1, targets=len(frozen.files),
             ap_refusals=72, cp_refusals=72, before_entry_refusals=72)


def test_publisher_requires_fresh_successful_records(adapters, recovered, record_property):
    """Recompute record CRCs in semantic controls to separate the checks."""
    key, _, packet, ref, proof, returned = recovered
    ap = Adapter(adapters[0], key)
    # Bytes are offsets in the real A7CSTRT1, A7CSYN02 and A7CSDG01 records.
    controls = []
    for base, size, offsets in [(16, 64, (0, 8, 16, 24, 28, 32, 36, 40, 44)),
                                (80, 32, (0, 8, 12, 16, 20)),
                                (112, 256, (0, 8, 12, 16, 20, 24, 28, 32, 36, 40,
                                            44, 48, 52, 56, 60, 64, 112, 116, 120, 124,
                                            196, 200, 216, 236, 240, 244))]:
        for offset in offsets:
            bad = bytearray(change(proof, base+offset))
            struct.pack_into('<I', bad, base+size-4, crc32(bad[base:base+size-4]))
            controls.append(bytes(bad))
        controls.append(change(proof, base+size-1))
    controls.extend(change(proof, i) for i in (0, 4, 8, 12))
    for invalid in controls:
        ap.u.mem_write(STATE, returned)
        assert ap.publish(key, invalid, ref) == (DECLINED, None)
    ap.u.mem_write(STATE, returned)
    assert ap.publish(key, proof, ref) == (SUCCESS, packet)
    evidence(record_property, isolated_mutations=True, record_controls=len(controls),
             same_records_positive=True)


@pytest.mark.parametrize('operation', ['read', 'write'])
def test_cp_decides_during_unreturned_sdk_call(
        adapters, ap_factory, baseline, inputs, recovered, torn, operation, record_property):
    """Force the last scan and a pending call. Release it after CP decides."""
    key, _, old_packet, ref, prior, _ = recovered
    m = ap_factory(torn, inputs[0], sd_ready_after_scans=30, sd_drive='Z')
    w = Worker(m, adapters, key)
    app, cp = w.app, Adapter(adapters[1], key)
    site = m.symbols['a7cr_sd_'+operation]+m.slide
    w.run(site)
    parked = m.uc.context_save()
    reenter(m)
    assert app.call('ho_run', key, w.worker) == SPENT
    assert app.publish(key, prior, ref) == (PENDING, None)
    assert app.flags() == (1, 0, 0) and m.worker_runs == 1
    assert m.usr_ro and m.sd_scans == 31 and m.virtual_ns == 30_000_000_000
    assert len(m.sd_handles) == 1 and durable(m.files) == durable(baseline)
    log = diagnostics.parse(m.files[TMP].data)
    writing = operation == 'write'
    assert log['transaction_ok'] == writing
    assert log['lifecycle']['state'] == ('finished' if writing else 'running')
    assert any(e['op'] == 'munmap' for e in m.events) == writing
    assert not log['sd_io']['write_result_recorded']
    assert cp.choose(key, None, None) == DECLINED
    # No result was synthesized. Resume the original wrapper and let the
    # same worker produce a valid result from the modeled storage service.
    m.uc.context_restore(parked)
    assert app.drive(site, worker=True) == SUCCESS and app.flags() == (1, 1, 0)
    assert m.worker_runs == 1 and not m.sd_handles and not m.fds
    frozen, proof = w.capture()
    assert frozen.manifest(key) == ref
    status, late = app.publish(key, proof, ref)
    assert status == SUCCESS and late == old_packet
    assert cp.choose(key, late, ref) == SPENT and cp.flags() == (1, 0, 0)
    evidence(record_property, sdk_pause=operation, worker_returned_at_choice=False,
             tmp_completion_at_choice=writing, handles_at_choice=1,
             scans=m.sd_scans, requested_wait_ms=m.virtual_ns//1_000_000,
             resumed_by_host=True, late_offer_valid=True, custom_task_started=False)


@pytest.mark.parametrize('case,status', [
    ('v6', -90), ('v7', -90), ('v8r1', -90), ('v8r3', -90), ('no-card', -130),
    ('no-bin', -130), ('truncated', -131), ('stale-record', 0),
    ('restore-before-card', -184), ('restore-after-commit', -184),
])
def test_rejected_real_worker_result_cannot_authorize_cp(
        adapters, ap_factory, baseline, inputs, session, torn, recovered,
        case, status, record_property):
    refused = []

    def fault(m, event):
        if case.startswith('restore-') and event['op'] == 'mount' and event['flags'] & 1:
            refused.append('mount')
            return -16
        if case == 'stale-record' and event['op'] == 'open' and event['path'] == TMP:
            refused.append('tmp')
            return -13

    key, _, good, ref, prior, _ = recovered
    source = torn if case == 'restore-before-card' else baseline
    raw = {'v6':BIN, 'v7':BIN7, 'no-card':None, 'no-bin':None, 'truncated':inputs[0][:-1],
           'restore-after-commit':inputs[1]}.get(case, inputs[0])
    if case in ('v8r1', 'v8r3'):
        raw = package(int(case[-1]))
    m = ap_factory(source, raw, fault=fault, sd_present=case != 'no-card',
                   sd_files={SD_LOG:b'prior sd log'})
    if case == 'stale-record':
        m.files[TMP] = File(prior[112:368], 777)
        assert diagnostics.parse(m.files[TMP].data)['transaction_ok']
    w = Worker(m, adapters)
    w.run()
    reenter(m)
    log = diagnostics.parse(m.files['/tmp/jiritsu/a7cr.sd-diagnostic'].data)
    assert log['final_status'] == status and not m.fds and not m.sd_handles
    if case.startswith('restore-'):
        pre = case == 'restore-before-card'
        assert refused == ['mount']*(2 if pre else 1)
        assert not m.usr_ro and log['mount']['final_flags'] is None and m.sd_scans == int(not pre)
        assert m.sd_files[SD_LOG] == b'prior sd log'
        assert log['restore_mount_status'] == -182
        if not pre:
            session.verify(m.files[CP].data, inputs[1])
        else:
            assert durable(m.files) == durable(baseline)
    else:
        assert durable(m.files) == durable(baseline)
    if status == -130:
        assert m.sd_scans == 31 and len([x for x in m.events if x['op']=='sd_open']) == 806
    if case == 'stale-record':
        assert refused and set(refused) == {'tmp'} and m.files[TMP].data == prior[112:368]
    frozen, proof = w.capture()
    # Keep expected equal to actual here, so a reference mismatch alone
    # cannot explain a rejection of a stale log or a failed transaction.
    assert w.app.publish(key, proof, frozen.manifest(key)) == (DECLINED, None)
    assert w.app.publish(key, prior, ref) == (SPENT, None)
    cp = Adapter(adapters[1], key)
    assert cp.choose(key, None, None) == DECLINED
    assert cp.choose(key, good, ref) == SPENT
    evidence(record_property, worker_status=status, refusal=case, callback_returned=True,
             custom_task_started=False, sd_scans=m.sd_scans, mount_writable=not m.usr_ro,
             denied_mounts=refused.count('mount'))


def test_new_boot_reset_uses_new_identity_and_native_copy(
        adapters, ap_factory, baseline, inputs, session, recovered, record_property):
    previous, _, old, _, _, _ = recovered
    key = Id(boot=previous.boot+1, owner=previous.owner, generation=previous.generation+1)
    raw = inputs[1]
    m = ap_factory(baseline, raw)
    expected = durable(baseline) | {CP:session.expected(raw)}
    ref = Frozen.freeze(m, raw, expected).manifest(key)
    w = Worker(m, adapters, key)
    w.run()
    frozen, proof = w.capture()
    assert frozen.files == expected
    assert w.app.publish(previous, proof, ref) == (WRONG_CALLER, None)
    status, packet = w.app.publish(key, proof, ref)
    assert status == SUCCESS and packet != old
    stale = Adapter(adapters[1], key)
    assert stale.choose(key, old, ref) == DECLINED and stale.choose(key, packet, ref) == SPENT
    # A separate cold control gets the current message on its first turn.
    row = consume(session, adapters, key, packet, frozen, parameter=0)
    assert row['full_reset'] and all(t['ticket'] == 0 for t in row['uploads'])
    evidence(record_property, route='new-boot-reset', old_offer_rejected=True,
             old_caller_rejected=True, separate_cold_control=True, **row)


def test_new_transaction_with_stream_candidate_and_independent_resource_checks(
        adapters, ap_factory, baseline, inputs, changed, streamed, worker, record_property):
    """Test the separately compiled stream candidate on a 71-target commit."""
    raw = inputs[0]
    initial = dict(baseline)
    initial[CP] = replace(initial[CP], data=streamed.expected(raw))
    key = Id(boot=33, owner=12, generation=19)
    # Independent worker replay plus the resource oracle and CP reconstruction
    # supply the reference. The UI bytes depend on the same transformation.
    expected = durable(worker(initial, changed, changes=71))
    assert expected[CP] == streamed.expected(changed)
    m = ap_factory(initial, changed)
    ref = Frozen.freeze(m, changed, expected).manifest(key)
    w = Worker(m, adapters, key)
    w.run()
    frozen, proof = w.capture()
    assert frozen.files == expected
    assert_targets(m, initial, changed, streamed)
    status, packet = w.app.publish(key, proof, ref)
    assert status == SUCCESS
    row = consume(streamed, adapters, key, packet, frozen)
    assert not row['full_reset']
    evidence(record_property, route='stream-new-commit', changed_targets=71,
             names=408, icons=24, same_ui_transform_reference=True, **row)

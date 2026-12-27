"""Admission faults without a camera or a successful task stub.

Only the error cases use the synthetic manifest below. Its CP and UI entries
are inert markers, never provided to a loader. The positive test uses the
complete AP transaction and the executable itself.
"""
from dataclasses import replace
import hashlib
import json
import socket
import struct
from zlib import crc32

import pytest

from sd260_continuity_ipc import (
    Endpoint, PARTS, RX, TX, READY, LOADING, DRAINING, CLOSED, FOREIGN, SPENT,
    FREE, ACK_LEASE, LOAD_LEASE, NONE, PROTOCOL, EXPIRED, RESET, SEND_FAILED, MISMATCH)
from sd260_handoff import Id
from tools.native_recipe.cp_sd260_activation_probe import EXAMPLE

KEY = Id(boot=90, owner=11, generation=187)
OTHER = replace(KEY, generation=188)
ORIGIN = 0xfffffff8


def vector(*, key=KEY, revision=2):
    raw = bytearray(EXAMPLE.read_bytes())
    struct.pack_into('<I', raw, 48, revision)
    items = [struct.pack('<I', len(raw)) + hashlib.sha256(raw).digest()]
    items.extend(struct.pack('<I', 1) + hashlib.sha256(bytes([i])).digest() for i in range(70))
    items.append(struct.pack('<I', 18085024) + hashlib.sha256(b'inert fixture').digest())
    manifest = key.packed() + struct.pack('<I64sI', 71, raw[:64], crc32(raw)) + b''.join(items)
    offer = struct.pack('<II', 0x324f4843, 2688) + manifest
    tag = struct.pack('<I', crc32(offer))
    offer += tag
    assert len(offer) == 2688
    def encode(seq, *, ack):
        head = (b'CTA2' if ack else b'CTD2') + key.packed() + struct.pack('<II', seq, 0xc00e0) + tag
        body = b'' if ack else offer[seq*224:seq*224+224]
        return head + struct.pack('<I', crc32(head + body)) + body
    return manifest, [(encode(i, ack=False), encode(i, ack=True)) for i in range(PARTS)]


@pytest.fixture
def reader(request, record_property):
    c = Endpoint(KEY)
    yield c
    assert c.state()[0:2] == (CLOSED, FREE)
    assert c.begin(ORIGIN + 120, 60) == SPENT
    assert c.calls.count('ct_take') <= 1 and c.calls.count('ho_choose') <= 1
    assert c.calls.count('ho_enter') <= 1
    record_property('continuity_ipc_fault', json.dumps(dict(
        case=request.node.name, final_state=c.state(), claim_count=c.calls.count('ho_choose'),
        enter_checks=c.calls.count('ho_enter'), task_started=False, synthetic_manifest=True,
        hardware_ack=False, camera_io=False, platform_ipc=False), sort_keys=True))
    c.close()


def advance(c, count=PARTS):
    assert c.begin(ORIGIN, 60) == RX
    manifest, frames = vector()
    for i, (frame, ack) in enumerate(frames[:count]):
        assert c.receive(frame, ORIGIN + i) == TX and c.ack == ack
        assert c.state() == (TX, ACK_LEASE, NONE, i)
        assert c.sent(i, ORIGIN + i) == (READY if i == PARTS-1 else RX)
    return manifest, frames


@pytest.mark.parametrize('ordinal', [0, 5, 11])
@pytest.mark.parametrize('cause', ['timeout', 'reset', 'duplicate', 'refused'])
def test_tx_lease_retained_until_local_release(reader, ordinal, cause):
    c = reader
    manifest, frames = advance(c, ordinal)
    frame, ack = frames[ordinal]
    now = ORIGIN + ordinal
    assert c.receive(frame, now) == TX and c.ack == ack
    assert c.sent(ordinal, now, key=OTHER) == FOREIGN and c.ack == ack
    assert c.sent(ordinal+1, now) == FOREIGN and c.ack == ack
    assert c.claim(manifest, now) == SPENT
    if cause == 'refused':
        assert c.sent(ordinal, now, accepted=0) == CLOSED
        reason = SEND_FAILED
    else:
        if cause == 'reset':
            assert c.stop(now) == DRAINING
            reason = RESET
        elif cause == 'timeout':
            assert c.tick(ORIGIN + 60) == DRAINING
            reason = EXPIRED
        else:
            assert c.receive(frame, now) == DRAINING
            reason = PROTOCOL
        assert c.state() == (DRAINING, ACK_LEASE, reason, ordinal)
        assert c.sent(ordinal, now, key=OTHER) == FOREIGN
        assert c.loaded(manifest, now, ordinal=ordinal) == SPENT
        assert c.claim(manifest, now) == SPENT and c.ack == ack
        assert c.begin(now, 60) == SPENT and c.ack == ack
        assert c.sent(ordinal, ORIGIN + 100) == CLOSED
    assert c.state() == (CLOSED, FREE, reason, ordinal)
    assert c.sent(ordinal, ORIGIN + 110) == SPENT and 'ct_take' not in c.calls


@pytest.mark.parametrize('cause', ['stop', 'timeout', 'clock-back', 'late', 'wrong-image',
                                   'changed-ui', 'missing', 'wrong-boot'])
def test_loader_return_cannot_restore_revoked_admission(reader, cause):
    c = reader
    manifest, frames = advance(c)
    assert c.claim(manifest, ORIGIN + 24) == LOADING and c.chosen == manifest
    assert c.claim(manifest, ORIGIN + 25) == SPENT
    assert c.receive(frames[-1][0], ORIGIN + 25) == SPENT
    assert c.loaded(manifest, ORIGIN + 1000, key=OTHER) == FOREIGN
    assert c.loaded(manifest, ORIGIN + 1000, ordinal=11) == FOREIGN
    assert c.stop(ORIGIN + 1000, key=OTHER) == FOREIGN
    assert c.state() == (LOADING, LOAD_LEASE, NONE, PARTS)
    if cause in ('stop', 'timeout', 'clock-back'):
        if cause == 'stop':
            assert c.stop(ORIGIN + 26) == DRAINING
            reason = RESET
        else:
            assert c.tick(ORIGIN + (60 if cause == 'timeout' else 24)) == DRAINING
            reason = EXPIRED
        assert c.state() == (DRAINING, LOAD_LEASE, reason, PARTS)
        assert c.sent(PARTS, ORIGIN + 29) == SPENT
        assert c.loaded(manifest, ORIGIN + 30, key=OTHER) == FOREIGN
        assert c.chosen == manifest and c.begin(ORIGIN + 30, 60) == SPENT
        assert c.loaded(manifest, ORIGIN + 120) == CLOSED
    elif cause == 'late':
        assert c.loaded(manifest, ORIGIN + 60) == CLOSED
        reason = EXPIRED
    else:
        altered = bytearray(manifest)
        if cause != 'missing':
            index = {'wrong-image': -1, 'changed-ui': 124, 'wrong-boot': 0}[cause]
            altered[index] ^= 1
        assert c.loaded(None if cause == 'missing' else bytes(altered), ORIGIN + 30) == CLOSED
        reason = MISMATCH
    assert c.state() == (CLOSED, FREE, reason, PARTS)
    assert c.loaded(manifest, ORIGIN + 31) == SPENT
    assert c.calls.count('ho_enter') == int(reason == MISMATCH)


@pytest.mark.parametrize('cause', ['expired', 'reset', 'invalid-ref', 'missing-task', 'missing-ref'])
def test_ready_does_not_mean_load_or_start(reader, cause):
    c = reader
    manifest, frames = advance(c)
    assert c.state() == (READY, FREE, NONE, PARTS)
    if cause == 'reset':
        assert c.stop(ORIGIN + 12) == CLOSED
    elif cause == 'expired':
        assert c.claim(manifest, ORIGIN + 60) == CLOSED
    elif cause == 'invalid-ref':
        assert c.claim(OTHER.packed() + manifest[12:], ORIGIN + 15) == CLOSED
    elif cause == 'missing-task':
        assert c.claim(manifest, ORIGIN + 15, task=0) == CLOSED
    else:
        assert c.claim(None, ORIGIN + 15) == CLOSED
    assert c.claim(manifest, ORIGIN + 16) == SPENT
    assert c.receive(frames[-1][0], ORIGIN + 17) == SPENT
    assert 'ho_enter' not in c.calls


@pytest.mark.parametrize('bad', ['revision1', 'revision3', 'short', 'oversized', 'other-boot',
                                 'wrong-sequence', 'absent', 'reset', 'expired'])
def test_invalid_or_incomplete_input(reader, bad):
    c = reader
    now = ORIGIN
    assert c.begin(now, 60) == RX
    manifest, frames = vector()
    if bad.startswith('revision'):
        _, changed = vector(revision=int(bad[-1]))
        for i, (frame, _) in enumerate(changed[:-1]):
            assert c.receive(frame, now+i) == TX
            assert c.sent(i, now+i) == RX
        assert c.receive(changed[-1][0], now+11) == CLOSED
    elif bad == 'expired':
        assert c.tick(now + 60) == CLOSED
    elif bad == 'reset':
        assert c.stop(now) == CLOSED
    else:
        frame = frames[0][0]
        other = replace(KEY, boot=KEY.boot + 1)
        poison = {'short': frame[:-1], 'oversized': frame + b'x', 'absent': b'',
                  'other-boot': vector(key=other)[1][0][0], 'wrong-sequence': frames[1][0]}[bad]
        assert c.receive(poison, now+1) == CLOSED
    assert c.claim(manifest, now+20) == SPENT
    assert 'ct_take' not in c.calls and 'ho_choose' not in c.calls


def test_failed_nonblocking_host_send_after_final_validation(reader):
    c = reader
    _, frames = advance(c, 11)
    final, ack = frames[11]
    now = ORIGIN + 11
    ap, cp = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    with ap, cp:
        ap.setblocking(False)
        cp.setblocking(False)
        assert ap.send(final) == len(final)
        assert c.receive(cp.recv(257), now) == TX and c.ack == ack
        cp.close()
        with pytest.raises(OSError):
            cp.send(c.ack)
        assert c.sent(11, now, accepted=0) == CLOSED
    assert c.state() == (CLOSED, FREE, SEND_FAILED, 11)
    assert 'ct_take' not in c.calls


def test_fresh_receiver_isolated_from_previous_boot_while_loader_drains(reader):
    old = reader
    prior, _ = advance(old)
    assert old.claim(prior, ORIGIN + 16) == LOADING
    assert old.stop(ORIGIN + 17) == DRAINING
    key = replace(KEY, boot=KEY.boot + 1, generation=KEY.generation + 1)
    new = Endpoint(key)
    try:
        assert new.begin(0, 60) == RX
        manifest, frames = vector(key=key)
        for i, (frame, ack) in enumerate(frames):
            assert new.receive(frame, i) == TX and new.ack == ack
            assert new.sent(i, i, key=KEY) == FOREIGN and new.ack == ack
            assert new.sent(i, i) == (READY if i == PARTS-1 else RX)
        assert new.claim(manifest, 30) == LOADING
        assert new.loaded(prior, 31, key=KEY) == FOREIGN
        assert old.loaded(manifest, 32, key=key) == FOREIGN
        assert old.chosen == prior and new.chosen == manifest
        assert old.loaded(prior, ORIGIN + 100) == CLOSED
        assert new.state() == (LOADING, LOAD_LEASE, NONE, PARTS)
        assert new.chosen == manifest and new.loaded(None, 33) == CLOSED
        assert new.state() == (CLOSED, FREE, MISMATCH, PARTS)
        assert 'ho_enter' not in old.calls
    finally:
        new.close()


@pytest.mark.parametrize('ordinal', [0, 11])
def test_immediate_expiry_on_matching_local_completion(reader, ordinal):
    c = reader
    _, frames = advance(c, ordinal)
    assert c.receive(frames[ordinal][0], ORIGIN + ordinal) == TX
    assert c.sent(ordinal, ORIGIN + 60) == CLOSED
    assert c.state() == (CLOSED, FREE, EXPIRED, ordinal)
    assert 'ct_take' not in c.calls


@pytest.mark.parametrize('budget', [0, 0x80000000])
def test_invalid_budget_does_not_reopen(reader, budget):
    assert reader.begin(ORIGIN, budget) == CLOSED
    assert reader.state() == (CLOSED, FREE, PROTOCOL, 0)
    assert reader.begin(ORIGIN, 50) == SPENT

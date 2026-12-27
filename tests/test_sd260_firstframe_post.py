"""AP/CP exchange under explicit fault injection. Zero real I/O."""
from hashlib import sha256
import json
import os
from pathlib import Path
from struct import pack
from zlib import crc32

import pytest
import unicorn as U
from unicorn import arm_const as A

from sd260_firstframe_osal import LAB_RX, LAB_TX, Osal
from sd260_firstframe_post import (
    READY, OFFER, CHOSEN, SELECTED, SOFTWARE, CLOSED, UNCERTAIN, SENT,
    build, listener, key_of, Publisher, Receiver,
)
from sd260_handoff import Id
from test_sd260_integrated import EXAMPLE
from tools.sd_lut.runtime.emulate import elf_code

KEY = key_of(Id(), 4, 0x1324, 4567)
NATIVE = pack('<3I', 0x402F0005, 0x1324, 253)


def changed(data, offset):
    return data[:offset] + bytes([data[offset] ^ 1]) + data[offset+1:]


def packet(manifest):
    payload = pack('<2I', 0x324F4843, 2688) + manifest
    return payload + pack('<I', crc32(payload))


@pytest.fixture(scope='module')
def witness():
    # Only the source BIN is real here. Use deliberately artificial but
    # mutually distinct digest/length pairs for mismatched-manifest tests.
    raw = EXAMPLE.read_bytes()
    files = [len(raw), *range(1, 71), 18085024]
    data = KEY[:12] + pack('<I64sI', 71, raw[:64], crc32(raw))
    data += b''.join(pack('<I', n) + sha256(pack('<I', n)).digest() for n in files)
    assert len(data) == 2676
    return data


@pytest.fixture(scope='module')
def builds(tmp_path_factory, record_testsuite_property):
    out = {}
    for both in (False, True):
        for lto in (False, True):
            elf, report = build(tmp_path_factory.mktemp('post'), lto, both=both)
            key = ('dual' if both else 'single') + ('-lto' if lto else '-regular')
            record_testsuite_property(key, json.dumps({name:report[name] for name in
                ('sha256','code_bytes','margin','retained_entries','external_guard_bytes',
                 'camera_bindings_verified','installable')}, sort_keys=True))
            if both:
                assert report['margin'] < 0
            else:
                assert report['margin'] >= 0
                assert len(report['retained_entries']) == 10
                assert all(not name.startswith('ct_') for name in report['retained_entries'])
                out[lto] = elf_code(elf)
    return out


@pytest.fixture(scope='module')
def library():
    if not os.getenv('A7CR_TEST_PROGRAMS'):
        pytest.skip('Requires the local user-space library')
    return (Path(os.environ['A7CR_TEST_PROGRAMS']) / 'lib/libosal_uipc.so').read_bytes()


def controller(key=KEY):
    cpu = U.Uc(U.UC_ARCH_ARM, U.UC_MODE_ARM)
    cpu.ctl_set_cpu_model(A.UC_CPU_ARM_MAX)
    return Receiver(cpu, key)


def publication(library, image):
    api = Osal(library)
    start, at, data, entries = image
    assert start == at
    api.u.mem_map(at, (len(data)+4095) & ~4095)
    api.u.mem_write(at, data)
    return Publisher(api, entries['ff_poll'], KEY)


def awake(cp):
    result, msg = cp.step(READY, 1, value=2688, observed=6)
    assert result == READY and len(msg) == 40
    return msg


def choose(cp, data):
    assert cp.step(OFFER, 3, body=packet(data), loaded=data) == (CHOSEN, None)


def select(cp):
    assert cp.step(SELECTED, 4, body=NATIVE, observed=253, value=1) == (SELECTED, None)


def finish(cp, data):
    result, msg = cp.step(SOFTWARE, 5, observed=1, value=1, loaded=data)
    assert result == SOFTWARE and len(msg) == 40
    return msg


@pytest.mark.parametrize('lto', [False,True])
def test_mail(lto, library, builds, witness, record_property):
    tx, cp = publication(library, builds[lto]), controller()
    outgoing = packet(witness)
    assert tx.poll(awake(cp), 2, offer=outgoing) == SENT
    assert tx.api.sent == [outgoing] and not tx.api.owned
    assert tx.api.events[2][3] == 0
    choose(cp, witness)
    select(cp)
    assert tx.poll(finish(cp,witness), 6, expected=1) == SOFTWARE
    assert tx.poll(None, 7, expected=1) == 0
    assert cp.step(SOFTWARE, 6, observed=1, value=1, loaded=witness) == (0,None)
    assert cp.phase() == SOFTWARE and len(tx.api.sent) == 1
    assert not tx.api.owned and tx.api.freed == [(LAB_RX,LAB_TX,40)]*2
    record_property('post', json.dumps(dict(steps=cp.steps, ap=tx.steps,
        receiver=listener().report(), sizes=[40,2688,40], modeled=True, hardware_ack=False)))


@pytest.mark.parametrize('which', range(6))
def test_stale_identity_never_spends_owner(which, witness):
    cp = controller()
    bad = changed(KEY, 4*which)
    for op in (READY, OFFER, SELECTED, SOFTWARE, CLOSED):
        assert cp.step(op, 99, key=bad) == (0,None)
        assert cp.phase() == 0
    awake(cp)
    choose(cp,witness)
    select(cp)
    finish(cp,witness)


@pytest.mark.parametrize('stage', ('ready', 'offered', 'selected', 'done'))
@pytest.mark.parametrize('fault', ('timeout', 'rewind', 'out-of-order', 'duplicate', 'cancel'))
def test_one_terminal_decision(stage,fault,witness):
    cp = controller()
    if stage != 'ready':
        awake(cp)
    if stage in ('selected','done'):
        choose(cp,witness)
    if stage == 'done':
        select(cp)
    accepted = {'ready':READY,'offered':OFFER,'selected':SELECTED,'done':SOFTWARE}[stage]
    args = {READY:dict(observed=6,value=2688),OFFER:dict(loaded=witness,body=packet(witness)),
            SELECTED:dict(observed=253,value=1,body=NATIVE),
            SOFTWARE:dict(observed=1,value=1,loaded=witness)}[accepted]
    now = 5
    if fault == 'timeout':
        now = 64
    elif fault == 'rewind':
        now = 0
    elif fault == 'out-of-order':
        accepted = SOFTWARE if accepted != SOFTWARE else SELECTED
    elif fault == 'duplicate':
        if stage == 'ready':
            awake(cp)
        else:
            accepted = {'offered':READY,'selected':OFFER,'done':SELECTED}[stage]
    elif fault == 'cancel':
        accepted = CLOSED
    assert cp.step(accepted, now, **args) == (CLOSED,None)
    assert cp.step(READY, 6, value=2688, observed=6) == (0,None)
    assert cp.phase() == CLOSED


def test_no_other_format_or_contract(witness):
    assert witness[24:28] == pack('<I',8) and witness[64:68] == pack('<I',2)
    for offset, alternatives in [(24,(0,6,7,9)),(64,(0,1,3,0xFFFFFFFF))]:
        for value in alternatives:
            wrong = witness[:offset]+pack('<I',value)+witness[offset+4:]
            cp = controller()
            awake(cp)
            assert cp.step(OFFER, 3, body=packet(wrong), loaded=wrong) == (CLOSED,None)


def test_each_of_72_identities_checked_twice(witness):
    for pos in range(72):
        wrong = changed(witness, 84+36*pos+4)
        cp = controller()
        awake(cp)
        assert cp.step(OFFER, 3, body=packet(witness), loaded=wrong) == (CLOSED,None)
        cp = controller()
        awake(cp)
        choose(cp,witness)
        select(cp)
        assert cp.step(SOFTWARE, 5, observed=1, value=1, loaded=wrong) == (CLOSED,None)


def test_bad_body_or_producer_rejected(witness):
    offer = packet(witness)
    for data in (b'',offer[:-1], offer+b'0', changed(offer,55), changed(offer,2687)):
        cp = controller()
        awake(cp)
        assert cp.step(OFFER,3,body=data,loaded=witness) == (CLOSED,None)
    for body, result, field in [(changed(NATIVE, i),1,253) for i in range(12)] + [
            (NATIVE,0,253), (NATIVE,1,0), (NATIVE[:11],1,253)]:
        cp = controller()
        awake(cp)
        choose(cp,witness)
        assert cp.step(SELECTED, 4, body=body, value=result, observed=field) == (CLOSED,None)


@pytest.mark.parametrize('fault,expected', [('rcv_msg_tmo',CLOSED),('free_msg',UNCERTAIN),
                                             ('valloc_msg_wait',CLOSED),('snd_msg',CLOSED)])
def test_library_rejections(library,builds,witness,fault,expected):
    tx = publication(library, builds[False])
    tx.api.faults[fault] = -2
    note = awake(controller())
    assert tx.poll(note, 2, offer=packet(witness)) == expected
    assert tx.api.owned == (fault == 'free_msg')
    assert not tx.api.sent
    before = list(tx.api.events)
    assert tx.poll(None, 3, offer=packet(witness)) == 0 and tx.api.events == before
    if fault == 'snd_msg':
        assert tx.api.freed[-1] == (LAB_TX,LAB_RX,2688)


def test_delivery_and_expiry(library,builds,witness):
    for times,status,count in [([64],CLOSED,0),([2,64],CLOSED,0),([2,1],CLOSED,0),
                                ([2,3,64],CLOSED,0),([2,3,4,64],UNCERTAIN,1)]:
        tx = publication(library, builds[False])
        assert tx.poll(awake(controller()),times,offer=packet(witness)) == status
        assert len(tx.api.sent) == count and not tx.api.owned


def test_invalid_ready_or_capacity(library,builds,witness):
    note = awake(controller())
    for data,source in [(note[:39],LAB_TX),(note + b'x',LAB_TX),(note,LAB_RX),
                        (note[:28]+pack('<I',2687)+note[32:],LAB_TX),
                        (changed(note,4),LAB_TX),(changed(note,24),LAB_TX)]:
        tx = publication(library,builds[False])
        assert tx.poll(data,2,offer=packet(witness),source=source) == CLOSED
        assert not tx.api.owned and not tx.api.sent


def test_lost_confirmation_and_late_return(library,builds,witness):
    cp = controller()
    first = awake(cp)
    choose(cp,witness)
    select(cp)
    note = finish(cp,witness)
    for data in [changed(note,i) for i in range(40)] + [note[:-1],note+b'x',first]:
        tx = publication(library,builds[False])
        assert tx.poll(first,2,offer=packet(witness)) == SENT
        assert tx.poll(data,6,expected=1) == UNCERTAIN
        assert not tx.api.owned and tx.poll(note,7,expected=1) == 0
        assert len(tx.api.sent) == 1
    tx = publication(library,builds[False])
    assert tx.poll(first,2,offer=packet(witness)) == SENT
    assert tx.poll(None,64,expected=1) == UNCERTAIN
    assert tx.poll(note,65,expected=1) == 0

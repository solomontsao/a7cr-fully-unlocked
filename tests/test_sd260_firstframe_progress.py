"""Software publication diagnostics stop short of camera/video completion."""
import gc
import json
from struct import pack

import pytest

from sd260_firstframe_progress import Diagnostic, capture, LOGGED, UNCERTAIN
from sd260_firstframe_post import build, SENT, SELECTED
from sd260_firstframe_osal import LAB_TX
from test_sd260_firstframe_post import (awake, changed, choose, controller, finish, library,
                                        packet, publication, select, witness, elf_code)


@pytest.fixture(scope='module')
def linked(tmp_path_factory, record_testsuite_property):
    variants={}
    for lto in (False,True):
        elf,r=build(tmp_path_factory.mktemp('with_progress'),lto,progress=True)
        assert r['margin']>=0 and r['code_bytes']+r['margin']==32768
        assert len(r['retained_entries'])==11
        assert not r['installable'] and not r['camera_bindings_verified']
        variants[lto]=(elf_code(elf),r['sha256'])
        record_testsuite_property('linked-lto' if lto else 'linked-regular',json.dumps(
            {k:r[k] for k in ('margin','code_bytes','retained_entries','sha256',
                              'external_guard_bytes','camera_bindings_verified','installable')},
            sort_keys=True))
    return variants


def sample(action=4,bank=1,fields=None):
    # Synthetic state for isolated checks. Independent of the continuous replay.
    v={0:0x314c524e,1:1,6:4,7:4,8:bank,9:bank,24:1,25:1,32:0x31434e41,
       33:1,36:3,38:int(action==2),39:4,40:action,41:4,91:15,92:1,94:1,95:1,
       96:0x3150554e,109:1,144:1,145:1,148:490,153:6480,155+bank:1,162:1,188:6}
    v.update({i:(1 if action==4 else 6) for i in (55,56,58,59)})
    v.update(fields or {})
    state=pack('<192I',*(v.get(n,0) for n in range(192)))
    payload=bytes((i*17)&255 for i in range(1620)) if action==4 else b''
    src=0x1230 if action==4 else 0
    return capture(state,state,owners=1,epoch=1,has=int(action==4),action=action,
                   source=src,video=src,sealed_source=src,sealed=payload,
                   owned=payload,reference=payload)


def setup_exchange(linked,lto,library,witness):
    image,digest=linked[lto]
    tx=publication(library,image)
    cp=controller()
    assert tx.poll(awake(cp),2,offer=packet(witness))==SENT
    choose(cp,witness)
    select(cp)
    return Diagnostic(cp,tx,linked_entry=image[-1]['ff_read_progress'],linked_sha=digest)


@pytest.mark.parametrize('lto',[False,True])
@pytest.mark.parametrize('action',[2,4])
@pytest.mark.parametrize('bank',[0,1])
def test_first_notice(linked,lto,action,bank,library,witness,record_property):
    d=setup_exchange(linked,lto,library,witness)
    result=d.send_once(sample(action,bank),action)
    assert not result['final_completion'] and not result['isp_confirmed']
    assert d.rx.phase()==SELECTED
    record_property('first_progress',json.dumps(result,sort_keys=True))
    # The actual done mailbox is tested separately with an explicit fixture
    # consumption event. Neither side was advanced by ff_read_progress.
    assert d.tx.poll(finish(d.rx,witness),8,expected=1)==5


def test_wrong_states_and_bank_bytes(linked,library,witness):
    d=setup_exchange(linked,False,library,witness)
    data=sample()
    indices=(0,1,2,5,6,7,8,9,10,14,15,16,18,24,25,28,29,30,32,33,36,37,38,
             39,40,41,55,56,58,59,90,91,92,93,94,95,96,97,98,99,102,108,109,
             110,111,112,114,115,144,145,148,151,153,156,162,188)
    for i in indices:
        assert d.observe(changed(data,i*4),5) is None
        assert d.observe(sample(fields={i:0xffffffff if i!=153 else 6479}),5) is None, i
    for action in (2,4):
        data=sample(action)
        for off in [1536,1540,1544,1548,1552,1556,1560,
                    1564,3183,3184,4803,4804,6423]:
            assert d.observe(changed(data,off),5) is None, (action,off)
    assert d.observe(sample(fields={57:6}),5) is None
    assert d.observe(sample(fields={112:1,113:1}),5) is None
    assert d.observe(sample(fields={56:0,57:1,113:7}),5)


@pytest.mark.parametrize('lto',[False,True])
def test_truncated_and_stale(linked,lto,library,witness):
    d=setup_exchange(linked,lto,library,witness)
    msg=d.observe(sample(),5)
    assert len(msg)==48
    for i in range(48):
        for bit in range(8):
            corrupt=msg[:i]+bytes([msg[i]^(1<<bit)])+msg[i+1:]
            assert d.read(corrupt,4,6)==0
            assert not d.tx.api.owned and not d.tx.api.inbound
    assert msg[44:]==b'\xaa'*4
    for bit in range(32):
        for other in range(bit):
            tag=0xaaaaaaaa^(1<<bit)^(1<<other)
            assert d.read(msg[:44]+pack('<I',tag),4,6)==0
    for bad in (msg[:40],msg[:-1],msg+b'!',*(msg[:44]+pack('<I',n) for n in range(4))):
        assert d.read(bad,4,6)==0
    assert d.read(msg,4,6,source=LAB_TX)==0
    assert d.read(msg,2,6)==0
    assert d.read(msg,4,6)==LOGGED
    assert not d.tx.api.owned and not d.tx.api.inbound
    gc.collect()


def test_lost_release(linked,library,witness):
    d=setup_exchange(linked,False,library,witness)
    msg=d.observe(sample(),5)
    d.tx.api.faults['free_msg']=1
    assert d.read(msg,4,6)==UNCERTAIN
    assert d.tx.api.owned and d.rx.phase()==SELECTED
    from sd260_firstframe_progress import OUT_AP
    assert d.ap.mem_read(OUT_AP+24,4)==pack('<I',UNCERTAIN)



@pytest.mark.parametrize('tick',[0,3,6,64,0xffffffff])
def test_no_cold_revival(linked,library,witness,tick):
    from sd260_firstframe_progress import STATUS
    d=setup_exchange(linked,False,library,witness)
    assert d.observe(sample(fields={112:1}),7) is None
    assert d.observe(sample(),tick) is None
    assert d.cp.mem_read(STATUS+24,4)==pack('<I',11)
    assert d.observe(sample(),9) is None


@pytest.mark.parametrize('tick',[[6,5],[6,64],5,64,0])
def test_no_late_ap_progress(linked,library,witness,tick):
    from sd260_firstframe_progress import OUT_AP
    d=setup_exchange(linked,True,library,witness)
    msg=d.observe(sample(),5)
    assert d.read(msg[:-1],4,6)==0
    assert d.read(msg if isinstance(tick,list) else None,4,tick)==0
    assert d.ap.mem_read(OUT_AP+24,4)==pack('<I',11)
    assert d.read(msg,4,9)==0
    assert d.tx.api.inbound and not d.tx.api.owned
    assert d.rx.phase()==SELECTED



@pytest.mark.parametrize('when',[[6,5],[6,64],[6,31]])
def test_empty_poll_cannot_rewind(linked,library,witness,when):
    from sd260_firstframe_progress import OUT_AP
    d=setup_exchange(linked,True,library,witness)
    d.tx.api.faults['rcv_msg_tmo']=1  # simulated receive timeout, no buffer
    assert d.read(None,4,when)==0
    if when[1]==31:
        assert d.ap.mem_read(OUT_AP+32,4)==pack('<I',31)
        assert d.read(None,4,30)==0
    assert d.ap.mem_read(OUT_AP+24,4)==pack('<I',11)
    assert d.read(d.observe(sample(),5),4,9)==0
    assert d.tx.api.inbound and not d.tx.api.owned

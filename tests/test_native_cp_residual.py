"""Pinned A7L6 instructions with strict real classifier/commit callbacks."""
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_commit import STATE_VA
from tools.native_recipe.cp_commit_probe import CommitMachine,build_images
from tools.native_recipe.cp_lifecycle import STATE_VA as LIFE
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_residual import residual_patches,LEGACY_VERIFY


@pytest.fixture(scope='module')
def source():
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned CP; no device is read')
    return Path(path).read_bytes(),build_images()


@pytest.mark.parametrize('mode',range(5))
@pytest.mark.parametrize('slot',range(6))
def test_actual_classifier_and_native_descriptor_path(source,mode,slot):
    from unicorn.arm_const import UC_ARM_REG_CPSR
    cp,images=source
    m=CommitMachine(cp,images,mode,slot)
    m.admit()
    m.model_worker_boundary(1)
    pointer,tag=m.residual()
    assert m.u.reg_read(UC_ARM_REG_CPSR)&0xF0000000==0x20000000
    if mode in (0,2):
        assert (pointer,tag)==(m.native_grid,0x101)
        assert m.statuses()==[0,0,0,0,6]
    else:
        expected=0x110020+slot*1215 if mode==1 else 0x121400+slot*1215
        assert (pointer,tag)==(expected,0x201)
        assert m.statuses()==[0,0,0,0,1]
    assert m.invoke('nc_collector_mask',0)==12  # a residual alone is never a generation
    assert m.u.mem_read(0x1ACC337,1)==b'\0'
    assert m.u.mem_read(0x1AD32CD,1)==b'\0'


@pytest.mark.parametrize('mode',(1,3,4))
@pytest.mark.parametrize('damage',('fnv','range'))
def test_real_grid_bytes_reject_after_admission(source,mode,damage):
    cp,images=source
    m=CommitMachine(cp,images,mode)
    m.admit()
    m.model_worker_boundary(1)
    grid=m.read32(STATE_VA+84)
    original=m.u.mem_read(grid+19,1)[0]
    m.u.mem_write(grid+19,bytes([64 if damage=='range' else (original^1)]))
    assert m.residual()==(m.native_grid,0x101)
    assert m.statuses()[4]==5
    assert m.invoke('nc_collector_mask',0x120)==0x12C


@pytest.mark.parametrize('failure',('epoch','source','marker','not_running','recovery'))
def test_generation_binding_and_native_recovery(source,failure):
    cp,images=source
    m=CommitMachine(cp,images)
    m.admit()
    m.model_worker_boundary(1)
    if failure=='epoch': m.write32(LIFE+8,m.epoch+1)
    if failure=='source': m.write32(m.source,m.snapshot+4)
    if failure=='marker': m.u.mem_write(m.root+0x2E,b'\xFA')
    if failure=='not_running': m.write32(LIFE+28,2)
    if failure=='recovery': m.write32(LIFE+60,1)
    assert m.residual()==(m.native_grid,0x101)
    assert m.statuses()[4]==(6 if failure=='recovery' else 0)
    assert m.invoke('nc_collector_mask',0)==12


def test_residual_fragments_leave_original_verifier_and_uploader(source):
    cp,images=source
    patches=residual_patches(cp,images.residual)
    assert len(images.residual.code)==168
    for at,length in ((LEGACY_VERIFY,92),(0x42CF40,498),(0x78AC38,184)):
        assert all(not (offset<at-CP_BASE+length and offset+len(raw)>at-CP_BASE)
                   for offset,raw in patches.items())
    broken=bytearray(cp)
    broken[0]^=1
    with pytest.raises(ValueError): residual_patches(bytes(broken),images.residual)


def test_repeated_same_epoch_admission_cannot_erase_real_residual_failure(source):
    cp,images=source
    m=CommitMachine(cp,images)
    m.admit();m.model_worker_boundary(1)
    grid=m.read32(STATE_VA+84)
    old=bytes(m.u.mem_read(grid,1))
    m.u.mem_write(grid,b'\x40')
    assert m.residual()==(m.native_grid,0x101)
    m.u.mem_write(grid,old)
    before=bytes(m.u.mem_read(STATE_VA,256))
    assert m.invoke('nc_begin',m.owner,m.epoch,m.slot,m.snapshot)==0
    assert bytes(m.u.mem_read(STATE_VA,256))==before
    assert m.statuses()[4]==5 and m.invoke('nc_collector_mask',0)==12


@pytest.mark.parametrize('mode',range(5))
def test_actual_native_descriptor_without_verifier_is_accounted(source,mode):
    """Replay the real root[1]=0/env[6]=0/alternate-buffer=0 branch.

    These explicit local structures model the branch discovered in complete
    23CF10 execution. They do not stand in for that worker or buffer service.
    """
    from unicorn.arm_const import UC_ARM_REG_R5,UC_ARM_REG_R8,UC_ARM_REG_R9,UC_ARM_REG_R10
    cp,images=source
    m=CommitMachine(cp,images,mode)
    m.admit();m.model_worker_boundary(1)
    m.u.mem_write(m.root+1,b'\0')
    native_frame,alternate=0x30008000,0x30009000
    m.write32(native_frame+12,alternate)
    m.write32(alternate+0x6B0,0)
    native_state=0x2003518+0x19FC+0x664
    m.call(0xC2F490,1,1,m.native_grid,registers={UC_ARM_REG_R5:native_state,
        UC_ARM_REG_R8:native_frame,UC_ARM_REG_R9:m.context,UC_ARM_REG_R10:m.root})
    assert m.read32(native_state+0x184)==m.native_grid
    assert bytes(m.u.mem_read(native_state+0x188,2))==b'\x01\x01'
    assert m.read32(STATE_VA+80)==native_state
    assert m.read32(STATE_VA+20)==0
    assert m.statuses()[4]==(6 if mode in (0,2) else 5)
    assert m.invoke('nc_collector_mask',0)==12

"""Real native resource lifetimes in a private CPU, with authored OS replies."""
import os
from pathlib import Path
import struct

import pytest

from tools.native_recipe.cp_frame_pool import (
    CODE_VA, CODE_LIMIT, STATE_BYTES, STATE_RESERVED_BYTES,
    NEW_STRIDE, OLD_STRIDE, PAYLOAD_BYTES, build_frame_pool, initial_state,
    SLOT_COUNT,TAIL_BYTES,MIN_POOL_BYTES,MAIN_POOL_BYTES,
)
from tools.native_recipe.cp_frame_pool_probe import probe


@pytest.fixture(scope='module')
def report():
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    return probe(Path(path).read_bytes())


def test_frame_storage_has_no_unreserved_bytes():
    assert OLD_STRIDE==NEW_STRIDE==0x67B8
    assert TAIL_BYTES==93360 and SLOT_COUNT==56
    assert MAIN_POOL_BYTES-MIN_POOL_BYTES==3360
    assert initial_state()==bytes(STATE_BYTES)==bytes(STATE_RESERVED_BYTES)
    assert STATE_RESERVED_BYTES==64
    if not os.environ.get('A7CR_NATIVE_CP_SOURCE'):
        return
    image=build_frame_pool()
    assert image.base==CODE_VA and image.base+len(image.code)<=CODE_LIMIT
    assert len(image.entries)==len(set(image.entries.values()))==17
    assert all(not entry&1 and image.base<=entry<image.base+len(image.code)
               for entry in image.entries.values())


def test_both_capacity_boundaries_preserve_all_native_links(report):
    rows=report['capacity_cases']
    assert [row['original_count'] for row in rows]==[490,490,490,1,490]
    assert [row['ready'] for row in rows]==[False,True,False,False,True]
    for row in rows:
        assert row['stride']==(NEW_STRIDE if row['ready'] else OLD_STRIDE)
        assert row['every_link_in_bounds'] and row['native_count_preserved']
        assert row['original_count']==row['resulting_count']
        assert not row['report']['actual_device_capacity_known']


def test_real_factories_retain_reuse_close_and_reopen(report):
    row=report['lifetime']
    assert row['reused']==row['first']!=row['second']
    assert row['retained_frame_not_reused'] and row['final_reference_returns_original_pool']
    assert row['original_resource_close_validated'] and row['readiness_revoked_after_close']
    assert row['both_pool_segments_reopened'] and not row['after_reopen_frame_epoch']
    assert all(not x['result'] for x in row['report']['original_lock_returns'])


def test_boot_reservation_and_expansion_require_complete_service_response(report):
    short,exact,legacy=report['resources']
    assert [x['declared_bytes'] for x in (short,exact,legacy)]==[6479,6480,6480]
    assert not short['admitted'] and exact['admitted'] and not legacy['admitted']
    assert short['pack_sha256']==exact['pack_sha256']!=legacy['pack_sha256']
    assert short['actual_stride']==exact['actual_stride']==NEW_STRIDE
    assert legacy['actual_stride']==OLD_STRIDE
    for row in (short,exact,legacy):
        assert row['automatic_reservation'] and row['pack_unchanged']
        assert row['second_factory_uncredited']
        service=row['service']
        assert service['buffer_bytes']==row['declared_bytes']==service['requests'][0]['buffer_bytes']
        assert service['mapped_bytes']==8192 and not service['device_response_captured']
        assert service['original_reply_validator'] and not service['manual_work_pointer_write']


def test_real_worker_outputs_survive_repeated_slot_and_bank_reuse(report):
    row=report['payload_lifetime']
    assert row['original_worker_calls']==8
    assert [r['slot'] for r in row['cases']]==[1,2,3,3,4,5,6,1]
    assert len({r['snapshot'] for r in row['cases']})==2
    assert len({r['payload_sha256'] for r in row['cases']})==6
    assert all(r['numerical_oracle_equal'] for r in row['cases'])
    assert row['two_bank_snapshot_reused_while_old_frame_retained']
    assert row['old_frame_payload_preserved'] and row['reused_frame_epoch_cleared']
    assert row['native_expansion_slot_indices_executed']==[0]
    assert not row['native_stores_outside_slot_zero']
    assert not row['full_B0C242_or_749C94_executed']


def test_failed_recopy_and_same_address_rebind_do_not_resurrect_old_credit(report):
    row=report['revoke']
    assert (row['cold_epoch'],row['old_epoch'],row['new_epoch'])==(0,7,8)
    assert row['cold_payload_unchanged'] and row['failed_recopy_revoked']
    assert row['rejected_descriptor_offsets']==[8,12,16,24,28,32]
    assert row['original_close_and_rebind'] and row['stale_snapshot_uncredited']
    assert row['mutex_fault_blocks_work']
    assert len(row['service']['requests'])==2
    assert not report['admission_or_complete_frame_copy_proven']
    assert not report['installable'] and not report['camera_io']


def test_all_held_generations_pin_storage_and_delay_reuse_until_final_release(report):
    row=report['saturation']
    assert row['generations_held']==row['unique_slots']==56
    assert row['unchanged_full_frame_count']==490
    assert row['in_use_contents_unchanged'] and row['additional_frame_same_generation_shared']
    assert row['pressure_delayed_stage'] and row['retry_after_last_release']
    assert row['active_bank_survives_close_and_reopen'] and row['reopened_epoch']==99


def test_static_configured_capacity_matches_two_original_files_and_both_fat_copies():
    from tools.native_recipe.cp_frame_pool_capacity import audit
    path=os.environ.get('A7CR_NATIVE_N8_SOURCE')
    if not path and os.environ.get('A7CR_NATIVE_CP_SOURCE'):
        path=Path(os.environ['A7CR_NATIVE_CP_SOURCE']).with_name('n8.img')
    if not path or not Path(path).is_file():
        pytest.skip('Set A7CR_NATIVE_N8_SOURCE to the pinned offline 2.53 partition')
    original=Path(path).read_bytes()
    row=audit(original)
    assert row['both_fat_copies_equal'] and row['configured_free_tail']==96720
    assert row['unchanged_pool_bytes_remaining']==3360
    assert [r['configured_bytes'] for r in row['rows']]==[0xC80000,0xF000,0x1950]
    assert row['runtime_capacity_recheck_required'] and not row['device_reply_captured']
    for offset in (0x4000,0x1C000+0x490,0x230000):
        changed=bytearray(original)
        changed[offset]^=1
        with pytest.raises(ValueError):
            audit(changed)


def test_actual_collector_retries_full_pool_without_exposing_recycled_scratch():
    """Direct admission and pressure inputs. Real workers, collector and 749C94."""
    from tools.native_recipe.cp_bundle import build_bundle
    from tools.native_recipe.cp_expanded_probe import compact_expansion_oracle
    from tools.native_recipe.cp_frame_pool import CAPTURE_VA
    from tools.native_recipe.cp_frame_pool_probe import TAIL
    from tools.native_recipe.cp_joint_frames_probe import (
        JointFrames, MASTER, MODE, OWNER, DST, SIZE, run_collector,
    )
    from tools.native_recipe.cp_lifecycle import STATE_VA as LIFE
    from tools.native_recipe.cp_workers_probe import COLOUR_BANK, COLOUR_BYTES, SNAPSHOT
    from tools.native_recipe.cp_workers_services import BUFFER_VIRTUAL
    from tools.native_recipe.cp_workers_timer import STATE_VA as TIMER
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    cp=Path(path).read_bytes()
    bundle=build_bundle(cp,frames=True)
    joint=JointFrames(cp,bundle);m=joint.machine;x=joint.pool
    # Foreign timer events must not fabricate input ownership, pending
    # children, a producer return or a valid generation.
    timer=joint.images['timer'].entries
    desc=MODE+0x200
    prior=m.read32(TIMER+32)
    for name,args in (('nt_arm',(1,10,1,desc)),('nt_expire',(desc,10)),
                      ('nt_send',(0x1A69478,desc,367,0)),('nt_job',(desc,10,33))):
        m.u.mem_write(desc,struct.pack('<5I',0x63728D,0,0x4DC615,33,1))
        before=bytes(m.u.mem_read(LIFE,128))
        m.call(timer[name],*args)
        assert m.u.mem_read(LIFE,128)==before
    assert m.read32(TIMER+32)==prior+4
    before=m.selector();index=before^1
    bank=COLOUR_BANK+index*COLOUR_BYTES
    m.write32(SNAPSHOT+0x964,249);m.write32(MASTER+0x964,249)
    epoch=m.admit()
    assert m.call(joint.commit['nc_begin'],OWNER,epoch,0,SNAPSHOT,count=12000000)==4
    assert m.run_gamma()['counts']['0x42be40']==1
    m.run_colour();m.call('nl_dispatch_end',epoch)
    assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
    # Deliberate component-level pressure. These are native allocations and
    # real copy slices, without manufacturing any slot count or reader lease.
    held=[]
    for i in range(SLOT_COUNT):
        frame=joint.first_frame if i==0 else x.factory()
        x.copy_slice(frame,bank)
        assert x.call('nf_frame_copy',frame+DST,0)==1
        held.append(frame)
    assert not x.call('nf_snapshot_available')
    assert m.read32(CAPTURE_VA)==epoch and m.read32(CAPTURE_VA+4)==BUFFER_VIRTUAL
    m.u.mem_write(BUFFER_VIRTUAL,bytes([77])*SIZE)
    assert not x.call('nf_worker_capture')  # a returned worker cannot reseal
    old=bytes(m.u.mem_read(TAIL,TAIL_BYTES))
    deferred=run_collector(m)
    assert not deferred['error'] and deferred['commit_words'][4:6]==[1,0]
    assert deferred['outer_selectors']==[before,before] and deferred['actual_apply_return_bits']==0
    assert old==bytes(m.u.mem_read(TAIL,TAIL_BYTES))
    x.call(0x47400C,held[0]);assert x.call('nf_snapshot_available')
    accepted=run_collector(m)
    assert not accepted['error'] and accepted['commit_words'][4:6]==[3,0]
    assert accepted['outer_selectors']==[index,index] and accepted['actual_apply_return_bits']==3
    new=x.factory();m.kernel.call(0x749C94,new+DST,OWNER,MODE,0)
    assert x.call('nf_frame_epoch',new+DST)==epoch
    expected=compact_expansion_oracle(cp,joint.grids[0])
    assert x.payload(new)==expected
    for frame in held[1:]:
        assert x.call('nf_frame_epoch',frame+DST)==0 and x.payload(frame)==expected

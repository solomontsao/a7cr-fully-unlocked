"""Real native resource lifetimes in a private CPU, with authored OS replies."""
import os
from pathlib import Path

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

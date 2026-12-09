"""Strict 2.53 publication gates; disabled until exact final evidence is pinned.

No production 2.52 gate or release is relaxed or overwritten. CP/video execution
and AP/SD transaction execution have separate identities and acceptance scopes.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import quote, urljoin
import publish_firmware_252 as previous
from publish_firmware_247 import api,find_release,zip_files
from inspect_sd_lut import inspect
from audit_sd_firmware_253 import ROOT,BASE_AP,BASE_CP,BASE_PLAIN,CP_ALLOWED_RANGES,AP_VERSION_PATCHES,CP_BYTES
from verify_sd_historical_253 import HISTORICAL,case_specs

REPO='solomontsao/a7cr-fully-unlocked'
TAG='firmware-v2.53'
PUBLISH_ENABLED=True
TARGET_SHA='27b037f52d113d32f23a397dbaf7f063a4fbde7f79c781f73b4582021e22dadd'
TARGET_AP_SHA='d2d721f76d49a7104482ede1b8af6067d95feecc8c77b7433c051a1f2ccff06f'
TARGET_CP_SHA='1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c'
TARGET_WORKER_SHA='9e43754279f774418b9dd1e94d4e32423d3e892001452c7433e85a43e82047a2'
TARGET_SIZE=1140252120
BIN_SHA=previous.BIN_SHA
digest=previous.digest
require=previous.require
COUNT_SOURCE=previous.COUNT_SOURCE
validate_cases=previous.validate_cases
validate_ext2=previous.validate_ext2
DIAGNOSTIC_SCHEMA=previous.DIAGNOSTIC_SCHEMA
STARTUP_SCHEMA=previous.STARTUP_SCHEMA
RETRY_SCHEMA=previous.RETRY_SCHEMA
CP_SCHEMA=previous.CP_SCHEMA
DIAGNOSTIC_CASES=previous.DIAGNOSTIC_CASES
STARTUP_CASES=previous.STARTUP_CASES
RETRY_CASES=previous.RETRY_CASES
CP_CASES=previous.CP_CASES
PREVIOUS_CODE_SHA=previous.PREVIOUS_CODE_SHA
PREVIOUS_ELF_SHA=previous.PREVIOUS_ELF_SHA
PREVIOUS_RELEASES=previous.PREVIOUS_RELEASES|{'firmware-v2.52'}
COMPANION_TOOLS=previous.COMPANION_TOOLS
VIDEO_SCHEMA='a7cr-video-lut-runtime-validation-v1'
VIDEO_CASES=frozenset(['bank_changed_frame_0_after_copy_1_not_acknowledged', 'bank_changed_frame_0_after_copy_8_not_acknowledged', 'bank_changed_frame_1_after_copy_1_not_acknowledged', 'bank_changed_frame_1_after_copy_8_not_acknowledged', 'clang_assembly_matches_all_fixed_opcode_windows', 'cut_after_copy_1_before_callback_keeps_pending', 'cut_after_copy_8_before_callback_keeps_pending', 'effect_disabled_stays_disabled', 'empty_cache_does_not_enable_custom_upload', 'exact_branch_targets_and_preserved_shift', 'exact_inverse_and_unchanged_payload', 'failed_fnv_slot_249_old_success_descriptor_not_settled', 'failed_fnv_slot_250_old_success_descriptor_not_settled', 'failed_fnv_slot_251_old_success_descriptor_not_settled', 'failed_fnv_slot_252_old_success_descriptor_not_settled', 'failed_fnv_slot_253_old_success_descriptor_not_settled', 'failed_fnv_slot_254_old_success_descriptor_not_settled', 'four_destinations_ack_independently', 'gate_only_loses_dropped_submission', 'host_buffer_copy_does_not_ack_hardware', 'invalid_table_does_not_enable_custom_upload', 'legacy_252_reuploads_same_nc_three_times', 'native_repeat_bit_bypasses_custom_ack_tag', 'native_snapshot_flag_0_mode_1_domain_0_unchanged', 'native_snapshot_flag_1_mode_0_domain_11_unchanged', 'native_snapshot_flag_1_mode_0_domain_8_unchanged', 'native_snapshot_flag_1_mode_1_domain_11_unchanged', 'native_snapshot_flag_1_mode_1_domain_8_unchanged', 'non_custom_marker_0_native_fallback_unchanged', 'non_custom_marker_20_native_fallback_unchanged', 'non_custom_marker_248_native_fallback_unchanged', 'non_custom_marker_255_native_fallback_unchanged', 'published_owner_0_flip_ignores_stale_private_ack', 'published_owner_1_flip_ignores_stale_private_ack', 'rapid_slot_and_destination_switch_0', 'rapid_slot_and_destination_switch_1', 'rapid_slot_and_destination_switch_2', 'rapid_slot_and_destination_switch_3', 'slot_249_destination_0_delayed_once', 'slot_249_destination_1_delayed_once', 'slot_249_destination_2_delayed_once', 'slot_249_destination_3_delayed_once', 'slot_250_destination_0_delayed_once', 'slot_250_destination_1_delayed_once', 'slot_250_destination_2_delayed_once', 'slot_250_destination_3_delayed_once', 'slot_251_destination_0_delayed_once', 'slot_251_destination_1_delayed_once', 'slot_251_destination_2_delayed_once', 'slot_251_destination_3_delayed_once', 'slot_252_destination_0_delayed_once', 'slot_252_destination_1_delayed_once', 'slot_252_destination_2_delayed_once', 'slot_252_destination_3_delayed_once', 'slot_253_destination_0_delayed_once', 'slot_253_destination_1_delayed_once', 'slot_253_destination_2_delayed_once', 'slot_253_destination_3_delayed_once', 'slot_254_destination_0_delayed_once', 'slot_254_destination_1_delayed_once', 'slot_254_destination_2_delayed_once', 'slot_254_destination_3_delayed_once', 'successful_takeover_mode_0_bank_1_settles_native', 'successful_takeover_mode_1_bank_0_settles_native', 'successful_takeover_mode_1_bank_1_settles_native', 'unsupported_destination_f3b30000_native_fallback_no_ack', 'unsupported_destination_f3d30000_native_fallback_no_ack', 'unsupported_mode_does_not_enable_custom_upload', 'unsupported_owner_127_native_fallback_no_ack', 'unsupported_owner_255_native_fallback_no_ack', 'unsupported_owner_2_native_fallback_no_ack', 'unsupported_owner_3_native_fallback_no_ack', 'untagged_native_dirty_0_unchanged', 'untagged_native_dirty_127_unchanged', 'untagged_native_dirty_1_unchanged', 'untagged_native_dirty_64_unchanged'])
ENTRY_VIDEO_CASES=frozenset(['absent_device_retains_pending_for_later_consumer', 'bank_change_during_upload_o0_f0_copy1', 'bank_change_during_upload_o0_f0_copy8', 'bank_change_during_upload_o0_f1_copy1', 'bank_change_during_upload_o0_f1_copy8', 'bank_change_during_upload_o1_f0_copy1', 'bank_change_during_upload_o1_f0_copy8', 'bank_change_during_upload_o1_f1_copy1', 'bank_change_during_upload_o1_f1_copy8', 'config_copy_exact_order_0', 'config_copy_exact_order_1', 'config_copy_exact_order_10', 'config_copy_exact_order_11', 'config_copy_exact_order_12', 'config_copy_exact_order_13', 'config_copy_exact_order_14', 'config_copy_exact_order_15', 'config_copy_exact_order_2', 'config_copy_exact_order_3', 'config_copy_exact_order_4', 'config_copy_exact_order_5', 'config_copy_exact_order_6', 'config_copy_exact_order_7', 'config_copy_exact_order_8', 'config_copy_exact_order_9', 'consumer_full_upload_owner0_f3830000', 'consumer_full_upload_owner0_f3930000', 'consumer_full_upload_owner0_f3a30000', 'consumer_full_upload_owner0_f3c30000', 'consumer_full_upload_owner1_f3830000', 'consumer_full_upload_owner1_f3930000', 'consumer_full_upload_owner1_f3a30000', 'consumer_full_upload_owner1_f3c30000', 'direct_uploader_return_address_guard', 'exact_source_only_declared_ranges', 'host_copy_is_not_hardware_ack_bufferFalse', 'host_copy_is_not_hardware_ack_bufferTrue', 'native_fallback_no_ack_native_dirty', 'native_fallback_no_ack_owner_native', 'native_fallback_no_ack_reserved_destination', 'native_fallback_no_ack_stale_bank', 'override_copy_exact_order_0', 'override_copy_exact_order_1', 'override_copy_exact_order_10', 'override_copy_exact_order_11', 'override_copy_exact_order_12', 'override_copy_exact_order_13', 'override_copy_exact_order_14', 'override_copy_exact_order_15', 'override_copy_exact_order_2', 'override_copy_exact_order_3', 'override_copy_exact_order_4', 'override_copy_exact_order_5', 'override_copy_exact_order_6', 'override_copy_exact_order_7', 'override_copy_exact_order_8', 'override_copy_exact_order_9', 'real_fnv_failure_slot1_old_descriptor0', 'real_fnv_failure_slot1_old_descriptor201', 'real_fnv_failure_slot2_old_descriptor0', 'real_fnv_failure_slot2_old_descriptor201', 'real_fnv_failure_slot3_old_descriptor0', 'real_fnv_failure_slot3_old_descriptor201', 'real_fnv_failure_slot4_old_descriptor0', 'real_fnv_failure_slot4_old_descriptor201', 'real_fnv_failure_slot5_old_descriptor0', 'real_fnv_failure_slot5_old_descriptor201', 'real_fnv_failure_slot6_old_descriptor0', 'real_fnv_failure_slot6_old_descriptor201', 'successful_custom_only_settle_cross_product', 'unsupported_owner_127_native_fallback', 'unsupported_owner_255_native_fallback', 'unsupported_owner_2_native_fallback', 'unsupported_owner_3_native_fallback'])
NATIVE_VIDEO_CASES=frozenset(['all_256_native_dirty_values', 'consumer_copy_equivalence_0', 'consumer_copy_equivalence_1', 'consumer_copy_equivalence_10', 'consumer_copy_equivalence_11', 'consumer_copy_equivalence_12', 'consumer_copy_equivalence_13', 'consumer_copy_equivalence_14', 'consumer_copy_equivalence_15', 'consumer_copy_equivalence_2', 'consumer_copy_equivalence_3', 'consumer_copy_equivalence_4', 'consumer_copy_equivalence_5', 'consumer_copy_equivalence_6', 'consumer_copy_equivalence_7', 'consumer_copy_equivalence_8', 'consumer_copy_equivalence_9', 'consumer_override_copy_equivalence_0', 'consumer_override_copy_equivalence_1', 'consumer_override_copy_equivalence_10', 'consumer_override_copy_equivalence_11', 'consumer_override_copy_equivalence_12', 'consumer_override_copy_equivalence_13', 'consumer_override_copy_equivalence_14', 'consumer_override_copy_equivalence_15', 'consumer_override_copy_equivalence_2', 'consumer_override_copy_equivalence_3', 'consumer_override_copy_equivalence_4', 'consumer_override_copy_equivalence_5', 'consumer_override_copy_equivalence_6', 'consumer_override_copy_equivalence_7', 'consumer_override_copy_equivalence_8', 'consumer_override_copy_equivalence_9', 'destination_0', 'destination_f3830000', 'destination_f3930000', 'destination_f3a30000', 'destination_f3b30000', 'destination_f3c30000', 'destination_f3d30000', 'destination_ffffffff', 'native_uploader_f3830000', 'native_uploader_f3930000', 'native_uploader_f3a30000', 'native_uploader_f3c30000', 'owner_frame_copy_0', 'owner_frame_copy_1', 'owner_getter_0', 'owner_getter_1', 'owner_publication_0', 'owner_publication_1', 'producer_island_is_12_bytes_not_14'])
REQUIRED_NATIVE_TESTS=previous.REQUIRED_NATIVE_TESTS|{
    'tests/test_sd_publication_253.py','tests/test_sd_audit_253.py',
    'tests/test_sd_historical_253.py','tests/test_video_lut_runtime.py'}
REVIEW_RECORDS={f'research/sd-lut/2.53/reviews/{name}-review.json':f'sd_{name}'
                for name in ('delivery','entry','lifecycle')}
VIDEO_RECORDS={
    'research/sd-lut/2.53/validation/cp-video-validation.json':VIDEO_SCHEMA,
    'research/sd-lut/2.53/validation/entry-candidate-contract.json':'a7cr-video-candidate-independent-contract-v1',
    'research/sd-lut/2.53/validation/native-consumer-contract.json':'a7cr-video-native-consumer-contract-v1',
}
BIN_MODEL_REQUIRED_FILES=frozenset(['bin_studio/LICENSE.txt', 'bin_studio/__init__.py', 'bin_studio/__main__.py', 'bin_studio/assets/README.md', 'bin_studio/assets/default-A7CR6.BIN', 'bin_studio/conversion/LICENSE-UPSTREAM.txt', 'bin_studio/conversion/NOTICE.md', 'bin_studio/conversion/__init__.py', 'bin_studio/conversion/assets/rendering-model-v1.json', 'bin_studio/conversion/color.py', 'bin_studio/conversion/cube.py', 'bin_studio/conversion/dcp.py', 'bin_studio/conversion/fit.py', 'bin_studio/examples/README.zh-CN.md', 'bin_studio/examples/SHA256SUMS.txt', 'bin_studio/examples/appearance-look-tone.dcp', 'bin_studio/examples/generate.py', 'bin_studio/examples/identity.cube', 'bin_studio/examples/mild-warm.cube', 'bin_studio/gui.py', 'bin_studio/icons.py', 'bin_studio/project.py', 'requirements-bin-studio.txt'])
RESEARCH_REQUIRED_FILES=BIN_MODEL_REQUIRED_FILES|previous.RESEARCH_REQUIRED_FILES|REQUIRED_NATIVE_TESTS|set(REVIEW_RECORDS)|set(VIDEO_RECORDS)|{
    '.github/workflows/firmware-253.yml','scripts/audit_sd_firmware_253.py',
    'scripts/reconstruct_firmware_253.py','scripts/publish_firmware_253.py',
    'scripts/verify_sd_publication_253.py','scripts/verify_sd_historical_253.py',
    'scripts/verify_sd_loader_253.py','scripts/prepare_video_native_253.py','scripts/verify_video_lut_253.py',
    'tools/sd_lut/runtime/patch_ap_253.py','tools/video_lut/emulate.py','tools/video_lut/verify_runtime.py',
    'tools/video_lut/__init__.py','tools/video_lut/patch_cp.py','tools/video_lut/assembler.py',
    'tools/video_lut/clang_thumb.py','tools/video_lut/a7cr_253.json',
    'research/sd-lut/2.53/build-report.json','research/sd-lut/2.53/firmware-validation.json',
    'research/sd-lut/2.53/content-audit.json','research/sd-lut/2.53/runtime-validation.json',
    'research/sd-lut/2.53/diagnostics-validation.json','research/sd-lut/2.53/startup-validation.json',
    'research/sd-lut/2.53/startup-retry-validation.json','research/sd-lut/2.53/cp-staging-validation.json',
    'research/sd-lut/2.53/compatibility-250-253.json','research/sd-lut/2.53/compatibility-251-253.json',
    'research/sd-lut/2.53/compatibility-252-253.json','research/sd-lut/2.53/sd/A7CR6.BIN',
    'research/sd-lut/2.53/reconstruction/manifest.json','research/sd-lut/2.53/reconstruction/framed-xor.xz',
    'research/sd-lut/2.53/fixtures/legacy-252-worker.elf','research/sd-lut/2.53/fixtures/legacy-252-worker.json',
    'research/sd-lut/2.53/fixtures/source-252/sync_worker.c','research/sd-lut/2.53/fixtures/source-252/sync_factory.c',
    'research/sd-lut/2.53/fixtures/source-252/MANIFEST.json',
    'research/sd-lut/2.53/validation/entry-clang-assembly.json',
    'research/sd-lut/2.53/validation/ENTRY-CONTRACT.zh-CN.md',
    'research/sd-lut/2.53/validation/verify_a7cr_candidate_contract.py',
    'research/sd-lut/2.53/validation/verify_a7cr_consumer_contract.py',
    'research/sd-lut/2.53/validation/bin-video-review.json',
    'research/sd-lut/2.53/validation/BIN-VIDEO-REVIEW.zh-CN.md',
    'research/sd-lut/2.53/validation/bin-host-probes.json',
    'research/sd-lut/2.53/validation/bin-local-inventory.json',
    'research/sd-lut/2.53/validation/bin_model_probe.py',
    'research/sd-lut/2.53/VIDEO-ANALYSIS.zh-CN.md','research/sd-lut/2.53/field-evidence.json',
    'docs/FIRMWARE-2.53-SD.zh-CN.md','docs/FIRMWARE-2.53-VALIDATION.zh-CN.md',
    'docs/RELEASE-FIRMWARE-2.53.zh-CN.md',
}


def finalized_identity():
    require(all(isinstance(s,str) and re.fullmatch('[0-9a-f]{64}',s)
                for s in (TARGET_SHA,TARGET_AP_SHA,TARGET_CP_SHA,TARGET_WORKER_SHA))
            and CP_ALLOWED_RANGES and VIDEO_SCHEMA and VIDEO_CASES
            and ENTRY_VIDEO_CASES and NATIVE_VIDEO_CASES,
            '2.53 exact artifact identities or video case allowlists are not finalized')


def validate_scope(report,worker_sha,schema,label,target_ap):
    require(report.get('schema')==schema and report.get('ok') is True,label+' execution did not pass')
    require(report.get('code_sha256')==worker_sha and report.get('source_appFw_sha256')==target_ap,
            label+' is not bound to the final AP and worker')
    require(report.get('camera_io') is False and report.get('crc_acceleration') is False
            and report.get('hardware_acceptance')=='pending',label+' acceptance scope differs')


def validate_diagnostics(report,worker_sha,target_ap):
    validate_scope(report,worker_sha,DIAGNOSTIC_SCHEMA,'Diagnostics',target_ap)
    require(report.get('record_bytes')==256,'Diagnostic record layout differs')
    validate_cases(report,DIAGNOSTIC_CASES,'Diagnostics')


def validate_startup(report,worker_sha,target_ap):
    validate_scope(report,worker_sha,STARTUP_SCHEMA,'Factory startup',target_ap)
    require(report.get('target_appFw_sha256')==target_ap
            and report.get('actual_hook_bytes_match_target') is True
            and report.get('hook_count')==2 and report.get('slides')==[0,0x40000000],
            'Factory startup was not bound to both published hooks and relocation cases')
    validate_cases(report,STARTUP_CASES,'Factory startup')
    require(report.get('case_count')==34,'Factory startup count differs')
    handoffs={f'hook_{hook}_slide_{slide:x}_worker_handoff'
              for hook in (0,1) for slide in (0,0x40000000)}
    handoffs|={'create_retry_slide_0','concurrent_pthread_create_slide_0'}
    for case in report['cases']:
        require(case.get('actual_hook_instructions') is True and case.get('registers_preserved') is True
                and case.get('created_threads')==1 and case.get('state',{}).get('gate')==1,
                'Factory case did not preserve ABI or start exactly one worker')
        require(case.get('worker_handoff') is (case['name'] in handoffs),
                'Factory handoff case scope differs')
        if case['name'] in handoffs:
            require(case.get('all_71_transformed') is True and case.get('result',{}).get('status')==0
                    and case.get('result',{}).get('changed')==71,
                    'Factory callback did not complete the real-resource worker transaction')


def validate_retry(report,worker_sha,target_ap):
    validate_scope(report,worker_sha,RETRY_SCHEMA,'Startup retry',target_ap)
    validate_cases(report,RETRY_CASES,'Startup retry')
    binding=report.get('target_binding') or {}
    require(binding.get('appFw_sha256')==target_ap and binding.get('worker_byte_match') is True
            and binding.get('all_71_resources_match') is True,'Retry execution is not bound to target DAT')
    require(report.get('attempt_limit')==31 and report.get('wait_limit')==30
            and report.get('wait_ms')==1000,'Retry bound differs from the reviewed 31 attempts / 30 waits')


def validate_cp_staging(report,worker_sha,target_ap):
    validate_scope(report,worker_sha,CP_SCHEMA,'CP staging',target_ap)
    validate_cases(report,CP_CASES,'CP staging')
    binding=report.get('target_binding') or {}
    require(binding.get('appFw_sha256')==target_ap and binding.get('worker_byte_match') is True
            and binding.get('all_71_resources_match') is True,'CP staging is not bound to target DAT')
    require(report.get('case_count')==37 and report.get('legacy_251_elf_sha256')==PREVIOUS_ELF_SHA
            and report.get('legacy_251_code_sha256')==PREVIOUS_CODE_SHA
            and report.get('legacy_recompiled') is False
            and report.get('code_matches_published_AP') is True,
            'CP regression must reproduce the modeled failure using the exact archived 2.51 worker')
    for case in report['cases']:
        name=case['name'];result=case.get('result') or {};diagnostic=case.get('diagnostic') or {}
        calls=case.get('cp_directory_calls')
        require(type(calls) is int and calls>=0,'CP directory call evidence is missing')
        if name.startswith('legacy251_'):
            require(result.get('status')==-147 and diagnostic.get('failure_stage')==10
                    and diagnostic.get('failure_target')==70 and calls>0
                    and diagnostic.get('rollback_status')==diagnostic.get('restore_mount_status')==0,
                    'Archived 2.51 did not reproduce stage_files target 70 / -147')
            continue
        require(calls==0,'Fixed worker still depends on CP directory operations')
        if name.startswith(('v6_','v7_')):
            changed=71 if '_all71_' in name else 1 if '_cp_only_' in name else 70
            require(result.get('status')==0 and result.get('changed')==changed
                    and case.get('cp_file_barriers_preserved') is True,
                    'CP directory rejection must preserve all expected updates and file barriers')
        elif name.startswith('usr_stage_'):
            require(result.get('status')==-147 and diagnostic.get('failure_stage')==10
                    and diagnostic.get('failure_target')==70 and diagnostic.get('rollback_status')==0,
                    'Required /usr staging directory failure was ignored')
        elif name.startswith('cp_file_'):
            retained=name=='cp_file_fsync_always_retains_journal'
            require(result.get('status')==(-125 if retained else -148)
                    and diagnostic.get('primary_status')==-148 and diagnostic.get('failure_stage')==11
                    and diagnostic.get('failure_target')==70
                    and diagnostic.get('rollback_status')==(-125 if retained else 0)
                    and case.get('journal_retained') is retained,
                    'CP file barrier failure or recovery evidence differs')
        else:
            require(name.startswith('power_cut_') and result.get('status')==-130
                    and diagnostic.get('initial_recovery_status')==0
                    and case.get('power_cut') is True and case.get('recovery_without_BIN') is True
                    and case.get('committed_state_kept') is (name=='power_cut_committed_then_recovery'),
                    'CP interrupted transaction did not recover its exact prior or committed state')


def validate_previous_compatibility(report,worker_sha,version):
    identity=HISTORICAL[version]
    require(report.get('schema')=='a7cr-journal-compatibility-v253' and report.get('ok') is True,
            'Historical recovery execution did not pass')
    require(report.get('worker_code_sha256')==worker_sha and report.get('legacy_version')==version
            and report.get('current_version')=='2.53' and report.get('source_appFw_sha256')==identity['ap']
            and report.get('legacy_elf_sha256')==identity['elf'] and report.get('legacy_code_sha256')==identity['code'],
            'Historical recovery identity differs')
    require(report.get('legacy_code_matches_published_AP') is True and report.get('legacy_recompiled') is False
            and report.get('camera_io') is False and report.get('crc_acceleration') is False
            and report.get('hardware_acceptance')=='pending' and report.get('case_count')==5,
            'Historical recovery scope differs')
    validate_cases(report,frozenset(row[0] for row in case_specs(version)),'Historical recovery')


def video_cases(report,expected,label):
    require(expected,label+' named case allowlist is not final')
    rows=report.get('cases',[])
    names=[row.get('name',row.get('case')) for row in rows]
    require(report.get('case_count')==len(rows)==len(expected) and set(names)==set(expected)
            and all(row.get('ok') is True for row in rows),label+' case set differs')


def validate_video_runtime(runtime,root=None):
    root=Path(ROOT if root is None else root)
    require(runtime.get('schema')==VIDEO_SCHEMA and runtime.get('ok') is True
            and runtime.get('source_cp_sha256')==BASE_CP
            and runtime.get('target_cp_sha256')==TARGET_CP_SHA,'CP video execution identity differs')
    video_cases(runtime,VIDEO_CASES,'CP video execution')
    require(runtime.get('camera_io') is False and runtime.get('hardware_acceptance')=='pending',
            'Video evidence overstates physical acceptance')
    flags=('actual_controller','actual_fnv_checker','actual_native_table_builder','actual_consumer',
           'actual_uploader','actual_owner_getter','actual_native_frame_copy')
    require(all(runtime.get(k) is True for k in flags),'CP checks did not execute all required real instruction paths')
    sources=runtime.get('code_sha256') or {}
    expected={'patch_cp.py','assembler.py','clang_thumb.py','emulate.py','verify_runtime.py','a7cr_253.json'}
    require(set(sources)==expected and all(digest(root/'tools/video_lut'/name)==value for name,value in sources.items()),
            'CP video execution source changed')
    require(runtime.get('assembly_backend') in ('clang','zig'),'CP Clang reassembly was not executed')


def validate_native_video_inputs(inputs):
    from extract_sd_firmware import PINNED
    require(inputs.get('schema')=='a7cr-native-video-inputs-v253' and inputs.get('ok') is True
            and inputs.get('source_release')=='firmware-v2.52' and inputs.get('source_cp_sha256')==BASE_CP
            and inputs.get('target_cp_sha256')==TARGET_CP_SHA and inputs.get('CP_bytes')==CP_BYTES,
            'Native CP input identity differs')
    extraction=inputs.get('extraction') or {};patch=inputs.get('patch') or {}
    require(extraction.get('ok') is True and extraction.get('version')=='2.52'
            and (extraction.get('dat_sha256'),extraction.get('plaintext_sha256'))==PINNED['2.52']
            and extraction.get('camera_io') is False,'Native CP input was not extracted from completely verified 2.52 DAT')
    require(patch.get('ok') is True and patch.get('source_sha256')==BASE_CP
            and patch.get('target_sha256')==TARGET_CP_SHA and patch.get('file_bytes')==CP_BYTES
            and patch.get('window_count')==12 and patch.get('inverse_matches_source') is True
            and patch.get('outside_windows_unchanged') is True and patch.get('six_table_payload_unchanged') is True
            and patch.get('loader_descriptor_unchanged') is True and patch.get('new_ram_or_loaded_extent') is False,
            'Native CP input derivation differs from reviewed exact patch')
    require(inputs.get('camera_io') is False and inputs.get('hardware_acceptance')=='pending',
            'Native video input scope differs')


def validate_video_reports(runtime,entry,native,root=None):
    validate_video_runtime(runtime,root)
    require(entry.get('schema')=='a7cr-video-candidate-independent-contract-v1'
            and entry.get('ok') is True and entry.get('source_cp_sha256')==BASE_CP
            and entry.get('candidate_cp_sha256')==TARGET_CP_SHA,'Independent CP candidate identity differs')
    video_cases(entry,ENTRY_VIDEO_CASES,'Independent CP candidate')
    require(native.get('schema')=='a7cr-video-native-consumer-contract-v1'
            and native.get('ok') is True and native.get('cp_sha256')==BASE_CP
            and native.get('reference_is_fully_stock') is False,
            'Native CP consumer baseline identity or reference scope differs')
    video_cases(native,NATIVE_VIDEO_CASES,'Native CP consumer baseline')
    for report in (entry,native):
        require(report.get('camera_io') is False and report.get('hardware_acceptance')=='pending',
                'Video evidence overstates physical acceptance')


def validate_clang_archive(report,root=None):
    root=Path(ROOT if root is None else root)
    require(report.get('schema')=='a7cr-video-independent-clang-assembly-v1'
            and report.get('ok') is True and report.get('cp_sha256')==TARGET_CP_SHA
            and report.get('assembler_source_sha256')==digest(root/'tools/video_lut/assembler.py')
            and report.get('case_count')==12 and len(report.get('cases',[]))==12,
            'Archived independent Clang corroboration identity differs')
    manifest=json.loads((root/'tools/video_lut/a7cr_253.json').read_text(encoding='utf-8'))
    expected={row['name']:(row['offset'],row['bytes'],hashlib.sha256(bytes.fromhex(row['after'])).hexdigest())
              for row in manifest['windows']}
    observed={row['name']:(int(row['offset'],0),row['bytes'],row['sha256']) for row in report['cases']}
    require(observed==expected and all(row.get('ok') is True for row in report['cases'])
            and report.get('camera_io') is False and report.get('hardware_acceptance')=='pending',
            'Archived independent Clang window evidence differs')


def validate_packaging_readiness(root=None,tracked_files=None):
    finalized_identity()
    root=Path(ROOT if root is None else root).resolve()
    missing=[name for name in sorted(RESEARCH_REQUIRED_FILES)
             if not (root/name).is_file() or (root/name).is_symlink()
             or not (root/name).resolve().is_relative_to(root)]
    require(not missing,'Packaging readiness: missing or unsafe files: '+', '.join(missing))
    if tracked_files is None:
        tracked_files=subprocess.check_output(['git','ls-files','-z'],cwd=root).decode().split('\0')
    require(RESEARCH_REQUIRED_FILES<=set(tracked_files),'Packaging readiness: required files are not tracked')
    def read(name):return json.loads((root/name).read_text(encoding='utf-8'))
    metadata=read('research/sd-lut/2.53/build-report.json')
    require(metadata.get('ok') is True and metadata.get('version')=='2.53'
            and metadata.get('dat_sha256')==TARGET_SHA and metadata.get('bytes')==TARGET_SIZE
            and metadata.get('appFw_sha256')==TARGET_AP_SHA and metadata.get('cp_sha256')==TARGET_CP_SHA
            and metadata.get('base_appFw_sha256')==BASE_AP and metadata.get('base_cp_sha256')==BASE_CP
            and metadata.get('worker',{}).get('code_sha256')==TARGET_WORKER_SHA,
            'Packaging readiness: final firmware identities differ')
    sources=metadata['worker'].get('sources',{})
    require(set(sources)=={'sync_core.c','sync_worker.c','sync_factory.c','languages.c','link.ld'}
            and all(digest(root/'tools/sd_lut/runtime'/name)==value for name,value in sources.items()),
            'Packaging readiness: loader source differs from final DAT')
    require(metadata.get('camera_io') is False and metadata.get('hardware_acceptance')=='pending',
            'Packaging readiness: firmware acceptance scope differs')
    cp=read('tools/video_lut/a7cr_253.json')
    require(cp.get('schema')=='a7cr-cp-video-patch-manifest-v1' and cp.get('source_sha256')==BASE_CP
            and cp.get('target_sha256')==TARGET_CP_SHA and cp.get('file_bytes')==CP_BYTES
            and tuple(sorted((row['offset'],row['offset']+row['bytes']) for row in cp['windows']))==CP_ALLOWED_RANGES,
            'Packaging readiness: independent CP code ranges differ')
    video={name:read(name) for name in VIDEO_RECORDS}
    validate_video_reports(video['research/sd-lut/2.53/validation/cp-video-validation.json'],
                           video['research/sd-lut/2.53/validation/entry-candidate-contract.json'],
                           video['research/sd-lut/2.53/validation/native-consumer-contract.json'],root)
    validate_clang_archive(read('research/sd-lut/2.53/validation/entry-clang-assembly.json'),root)
    for name,script in [('entry-candidate-contract.json','verify_a7cr_candidate_contract.py'),
                        ('native-consumer-contract.json','verify_a7cr_consumer_contract.py')]:
        report=video['research/sd-lut/2.53/validation/'+name]
        require(report.get('verifier_sha256')==digest(root/'research/sd-lut/2.53/validation'/script),
                'Packaging readiness: independent video verifier source differs')
    reviews={};reviewed_sources={}
    for name,reviewer in REVIEW_RECORDS.items():
        report=read(name)
        require(report.get('ok') is True and report.get('reviewer')==reviewer
                and report.get('worker_code_sha256')==TARGET_WORKER_SHA and report.get('cp_sha256')==TARGET_CP_SHA
                and report.get('appFw_sha256')==TARGET_AP_SHA and not report.get('blocking_findings',[]) and not report.get('blockers',[])
                and report.get('camera_io') is False and report.get('hardware_acceptance')=='pending',
                'Packaging readiness: review is missing, failed or stale: '+name)
        for source,value in {**report.get('source_files',{}),**report.get('source_hashes',{})}.items():
            require((root/source).is_file() and not (root/source).is_symlink()
                    and (root/source).resolve().is_relative_to(root) and digest(root/source)==value,
                    'Packaging readiness: reviewed source changed: '+source)
            reviewed_sources[source]=value
        reviews[reviewer]={'path':name,'sha256':digest(root/name),'schema':report.get('schema')}
    critical={'tools/video_lut/patch_cp.py','tools/video_lut/assembler.py','tools/video_lut/clang_thumb.py',
              'tools/video_lut/a7cr_253.json','tools/sd_lut/runtime/patch_ap_253.py',
              'scripts/audit_sd_firmware_253.py','scripts/publish_firmware_253.py','scripts/verify_sd_publication_253.py',
              'scripts/prepare_video_native_253.py','scripts/verify_sd_lut_native.py',
              'tools/video_lut/emulate.py','tools/video_lut/verify_runtime.py'}
    require(critical<=set(reviewed_sources),'Packaging readiness: critical new sources lack independent review bindings')
    require(digest(root/'research/sd-lut/2.53/sd/A7CR6.BIN')==BIN_SHA,'Packaging readiness: default BIN changed')
    manifest=read('research/sd-lut/2.53/reconstruction/manifest.json');delta=root/'research/sd-lut/2.53/reconstruction/framed-xor.xz'
    require(manifest.get('target_sha256')==TARGET_SHA and manifest.get('target_bytes')==TARGET_SIZE
            and manifest.get('delta_file')==delta.name and manifest.get('delta_sha256')==digest(delta)
            and manifest.get('delta_bytes')==delta.stat().st_size,'Packaging readiness: public delta identity differs')
    from verify_sd_historical_253 import legacy_binding
    for version in HISTORICAL:legacy_binding(version,root/HISTORICAL[version]['path'])
    for name in ('FIRMWARE-2.53-SD.zh-CN.md','RELEASE-FIRMWARE-2.53.zh-CN.md'):
        text=(root/'docs'/name).read_text(encoding='utf-8')
        require(TARGET_SHA in text and 'TODO' not in text and 'PENDING_' not in text and '_PENDING' not in text,
                'Packaging readiness: guide contains unresolved identity')
    return {'schema':'a7cr-253-packaging-readiness-v1','ok':True,'required_files':sorted(RESEARCH_REQUIRED_FILES),
            'tracked_inventory_checked':True,'worker_code_sha256':TARGET_WORKER_SHA,'dat_sha256':TARGET_SHA,
            'target_appFw_sha256':TARGET_AP_SHA,'target_cp_sha256':TARGET_CP_SHA,'worker_sources':sources,
            'CP_manifest_sha256':digest(root/'tools/video_lut/a7cr_253.json'),'reviews':reviews,
            'video_receipts':{name:digest(root/name) for name in VIDEO_RECORDS},
            'camera_io':False,'hardware_acceptance':'pending'}


def validate_preflight(report,commit,worker_sha):
    finalized_identity()
    require(report.get('ok') is True and report.get('version')=='2.53'
            and report.get('source_commit')==commit and report.get('source_dirty') is False,
            'Preflight source/version differs or checkout was dirty')
    require(report.get('camera_io') is False and report.get('hardware_acceptance')=='pending','Preflight scope differs')
    rebuilt=report['reconstruction']['2.53']
    require(rebuilt['ok'] is True and rebuilt['sha256']==TARGET_SHA and rebuilt['bytes']==TARGET_SIZE
            and report['extraction']['2.53']['dat_sha256']==TARGET_SHA,'Exact DAT reconstruction differs')
    audit=report['content_audit']
    require(audit.get('ok') is True and audit.get('base_version')=='2.52'
            and audit.get('base_appFw_sha256')==BASE_AP and audit.get('tar_members')==142
            and audit.get('n15_files')==1031 and audit.get('changed_n15_files')==1 and audit.get('target_appFw_sha256')==TARGET_AP_SHA
            and audit.get('default_70_UI_resources_byte_identical') is True
            and audit.get('default_A7L6_complete_window_byte_identical') is True
            and audit.get('n15_outside_mapped_AP_patches_byte_identical') is True
            and audit.get('n8_outside_mapped_CP_patches_byte_identical') is True
            and audit.get('reproduced_AP_byte_exact') is True and audit.get('reproduced_CP_byte_exact') is True
            and audit.get('runtime_fixture_uses_final_AP_and_CP') is True,'Content audit differs')
    version=audit.get('AP_version_only') or {};cp=audit.get('CP_video_patch') or {}
    require(version.get('ok') is True and version.get('version_only') is True
            and version.get('transaction_code_unchanged') is True and version.get('RW_layout_unchanged') is True
            and version.get('factory_branches_unchanged') is True and version.get('instruction_count')==3
            and cp.get('ok') is True and cp.get('base_sha256')==BASE_CP and cp.get('target_sha256')==TARGET_CP_SHA
            and cp.get('A7L6_complete_window_unchanged') is True
            and tuple((int(a,0),int(b,0)) for a,b in cp.get('ranges',[]))==CP_ALLOWED_RANGES,
            'AP version/CP code boundary differs')
    regression=report['regression']
    require(REQUIRED_NATIVE_TESTS<=set(regression['test_files']) and regression['tests']['tests']>0
            and regression['tests']['failures']==regression['tests']['errors']==regression['tests']['skipped']==0
            and regression['test_count_source']==COUNT_SOURCE,'Full regression evidence incomplete')
    validate_ext2(report['ext2'],commit)
    require(worker_sha==TARGET_WORKER_SHA==report['runtime_code_sha256']==audit['compiled_worker']['code_sha256']
            and report['runtime_source_appFw_sha256']==TARGET_AP_SHA and report['runtime_crc_acceleration'] is False,
            'Runtime does not execute final AP/CP resources')
    validate_diagnostics(report['diagnostics_validation'],worker_sha,TARGET_AP_SHA)
    validate_startup(report['startup_validation'],worker_sha,TARGET_AP_SHA)
    validate_retry(report['retry_validation'],worker_sha,TARGET_AP_SHA)
    validate_cp_staging(report['cp_staging_validation'],worker_sha,TARGET_AP_SHA)
    for version,identity in HISTORICAL.items():
        number=version.replace('.','');validate_previous_compatibility(report[f'previous_{number}_compatibility'],worker_sha,version)
        old=audit[f'previous_{number}_worker']
        require(old['elf_sha256']==identity['elf'] and old['code_sha256']==identity['code']
                and old['appFw_sha256']==identity['ap'] and old['published_AP_byte_exact'] is True
                and old['recompiled'] is False,'Historical worker was not pinned to its actual AP')
    legacy=report['legacy_249_binding']
    require(report['runtime_case_count']==33 and legacy['journal_compatibility_cases']==5
            and legacy['elf_sha256']=='02faef48aab8f43da2ada55626a9a26bc85acf9fe3c9af00b6dc260b89b2ce9a'
            and legacy['published_249_code_sha256']=='3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0',
            'Actual 2.49 recovery gate differs')
    archived=audit['legacy_249_worker']
    require(archived['published_AP_byte_exact'] is True and archived['recompiled'] is False
            and archived['elf_sha256']==legacy['elf_sha256']
            and archived['code_sha256']==legacy['published_249_code_sha256']
            and archived['plaintext_sha256']=='a0c448f5da73e3986965a6e1669bf7155f4995d87c3f0f3cb80760af5b3e25ad'
            and archived['appFw_sha256']=='e7e57c6980ded8749e7d96db3ede30437d54fa0d26c2b1f1b104ba24232d4768',
            'Legacy compatibility is not bound to archived 2.49 DAT')
    require(report['runtime_target_binding']=={'ap_sha256':TARGET_AP_SHA,'worker_byte_match':True,'all_71_default_files_match':True},
            'Runtime target differs from final 71 files')
    validate_video_reports(report['video_validation'],report['independent_video_validation'],report['native_video_baseline'])
    validate_clang_archive(report['independent_clang_archive'])
    require(report.get('native_baseline_reexecuted') is False
            and report.get('independent_clang_archive_reexecuted') is False,
            'Archived private-reference/Clang evidence must not be represented as CI execution')
    for key,name in [('native_video_baseline','native-consumer-contract.json'),
                     ('independent_clang_archive','entry-clang-assembly.json')]:
        require(report[key]==json.loads((ROOT/'research/sd-lut/2.53/validation'/name).read_text(encoding='utf-8')),
                'Archived corroboration was altered during preflight')
    require(report['independent_video_validation'].get('verifier_sha256')==digest(ROOT/'research/sd-lut/2.53/validation/verify_a7cr_candidate_contract.py'),
            'CI independent CP verifier source differs')


def validate_native(result,system,commit,worker_sha):
    arch={'Darwin':'arm64','Windows':'amd64'}[system]
    require(result.get('ok') is True and result.get('os')==system and result.get('architecture','').lower()==arch,
            'Native platform identity differs')
    require(result.get('firmware_version')=='2.53' and result.get('source_commit')==commit
            and result.get('source_dirty') is False,'Native source differs')
    require(REQUIRED_NATIVE_TESTS<=set(result['test_files']) and result['tests']['tests']>0
            and result['tests']['failures']==result['tests']['errors']==result['tests']['skipped']==0
            and result['test_count_source']==COUNT_SOURCE,'Native regression evidence incomplete')
    require(worker_sha==TARGET_WORKER_SHA==result['runtime_build']['code_sha256']
            and result['sd']['sha256']==BIN_SHA and result['sd']['format_version']==7,'Native artifacts differ')
    ready=result.get('packaging_readiness') or {}
    require(ready.get('ok') is True and ready.get('tracked_inventory_checked') is True
            and ready.get('dat_sha256')==TARGET_SHA and ready.get('target_cp_sha256')==TARGET_CP_SHA
            and ready.get('worker_code_sha256')==worker_sha,'Native release prerequisites were not validated')
    validate_native_video_inputs(result.get('video_inputs') or {})
    validate_video_runtime(result.get('video_validation') or {})
    require(result.get('camera_io') is False and result.get('hardware_acceptance')=='pending','Native scope differs')




def copy_independent_evidence(evidence,root=None):
    root=Path(ROOT if root is None else root)
    allowed=set(REVIEW_RECORDS)|{name for name in RESEARCH_REQUIRED_FILES if name.startswith('research/sd-lut/2.53/validation/')}
    for name in sorted(allowed):
        source=root/name
        require(source.is_file() and not source.is_symlink() and source.resolve().is_relative_to(root.resolve()),'Missing or unsafe independent evidence: '+name)
        directory='reviews' if name in REVIEW_RECORDS else 'validation'
        destination='reviews' if directory=='reviews' else 'independent-review'
        target=Path(evidence)/destination/source.relative_to(root/'research/sd-lut/2.53'/directory)
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)


def package_companion(folder,release):
    """Bundle the BIN, guide and standalone offline log decoder with exact paths."""
    folder,release=Path(folder),Path(release)
    folder.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(release/'A7CR6.BIN',folder/'A7CR6.BIN')
    shutil.copyfile(release/'FIRMWARE-USAGE.zh-CN.md',folder/'README.zh-CN.md')
    for relative in COMPANION_TOOLS:
        destination=folder/relative;destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/relative,destination)
    paths=sorted(p for p in folder.rglob('*') if p.is_file())
    (folder/'SHA256SUMS.txt').write_text(''.join(
        f'{digest(p)}  {p.relative_to(folder).as_posix()}\n' for p in paths),encoding='utf-8')
    zip_files(release/'A7CR-2.53-SD-companion.zip',
              [(p,p.relative_to(folder).as_posix()) for p in sorted(folder.rglob('*')) if p.is_file()])


def previous_release_identities():
    """Snapshot immutable IDs, tag objects and digests of releases we preserve."""
    result={}
    for tag in sorted(PREVIOUS_RELEASES):
        release=api(f'repos/{REPO}/releases/tags/{tag}')
        require(release['tag_name']==tag and release['draft'] is False,'Previous release identity differs')
        assets=release['assets']
        require(len({a['name'] for a in assets})==len(assets),'Previous release has duplicate assets')
        result[tag]={'release_id':release['id'],
                     'tag_object':api(f'repos/{REPO}/git/ref/tags/{tag}')['object'],
                     'assets':[{k:a[k] for k in ('id','name','size','digest','state')}
                               for a in sorted(assets,key=lambda a:a['name'])]}
    return result


def verify_uploaded_release(release,release_id,expected,*,draft):
    require(release['id']==release_id and release['tag_name']==TAG
            and release['draft'] is draft and release['prerelease'] is True,
            'Release ID, tag or state differs')
    assets=release['assets']
    require(len(assets)==len(expected) and len({a['name'] for a in assets})==len(assets)
            and {a['name']:(a['size'],a['digest'],a['state']) for a in assets}==expected,
            'Server release attachments differ from verified payloads')
    return {k:release[k] for k in ('id','tag_name','name','body','target_commitish')}


def upload_and_publish(output,files,commit,notes,previous):
    """Use the creation response's immutable release ID throughout the draft."""
    require(PUBLISH_ENABLED,'2.53 publication is explicitly disabled')
    finalized_identity()
    expected={p.name:(p.stat().st_size,'sha256:'+digest(p),'uploaded') for p in files}
    require(previous_release_identities()==previous,'A previous release changed before upload')
    require(find_release(TAG) is None,'Existing release must be preserved')
    api(f'repos/{REPO}/git/refs','--method','POST','-f','ref=refs/tags/'+TAG,'-f','sha='+commit)
    require(api(f'repos/{REPO}/git/ref/tags/{TAG}')['object']=={'sha':commit,'type':'commit',
            'url':f'https://api.github.com/repos/{REPO}/git/commits/{commit}'},'Created tag points elsewhere')
    payload={'tag_name':TAG,'target_commitish':commit,
             'name':'A7CR 2.53 — native video LUT upload state fix',
             'body':notes,'draft':True,'prerelease':True,'make_latest':'false'}
    request=Path(output)/'release-create.json'
    request.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    created=api(f'repos/{REPO}/releases','--method','POST','--input',str(request))
    release_id=created['id']
    require(type(release_id) is int and release_id>0 and created['tag_name']==TAG
            and created['draft'] is True and created['prerelease'] is True,'Created draft identity differs')
    upload_url=created['upload_url'].split('{',1)[0]
    require(upload_url==f'https://uploads.github.com/repos/{REPO}/releases/{release_id}/assets',
            'Unexpected release upload endpoint')
    # Write this before uploading: interrupted uploads remain identifiable,
    # but this publisher never automatically overwrites/resumes a draft.
    (Path(output)/'draft-upload-request.json').write_text(json.dumps({
        'release_id':release_id,'tag':TAG,'source_commit':commit,
        'expected_assets':expected,'previous_releases':previous},indent=2)+'\n',encoding='utf-8')
    for path in files:
        uploaded=api(upload_url+'?name='+quote(path.name,safe=''),'--method','POST',
                     '-H','Content-Type: application/octet-stream','--input',str(path))
        require(uploaded['name']==path.name
                and (uploaded['size'],uploaded['digest'],uploaded['state'])==expected[path.name],
                'Uploaded attachment identity differs')
    endpoint=f'repos/{REPO}/releases/{release_id}'
    draft=api(endpoint)
    stable=verify_uploaded_release(draft,release_id,expected,draft=True)
    require(previous_release_identities()==previous,'A previous release changed during upload')
    api(endpoint,'--method','PATCH','-F','draft=false','-F','prerelease=true','-f','make_latest=false')
    published=api(endpoint)
    require(verify_uploaded_release(published,release_id,expected,draft=False)==stable,
            'Published release metadata differs')
    obj=api(f'repos/{REPO}/git/ref/tags/{TAG}')['object']
    require(obj['type']=='commit' and obj['sha']==commit,'Published tag points elsewhere')
    require(previous_release_identities()==previous,'A previous release changed after publication')
    return published


def main(output,preflight):
    require(PUBLISH_ENABLED,'2.53 publication is explicitly disabled')
    finalized_identity()
    require(len(TARGET_SHA)==64 and all(c in '0123456789abcdef' for c in TARGET_SHA),
            '2.53 artifact identity has not been pinned; publication is disabled')
    packaging=validate_packaging_readiness()
    require(os.environ.get('GITHUB_REPOSITORY')==REPO,'Unexpected publication repository')
    commit=os.environ['GITHUB_SHA'];run_id=int(os.environ['GITHUB_RUN_ID'])
    require(subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()==commit,'Checkout differs from CI commit')
    require(not subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip(),
            'Publication checkout must remain clean')
    output=Path(output).resolve();preflight=Path(preflight).resolve()
    preflight_report=json.loads((preflight/'preflight.json').read_text(encoding='utf-8'))
    metadata=json.loads((ROOT/'research/sd-lut/2.53/build-report.json').read_text(encoding='utf-8'))
    worker_sha=metadata['worker']['code_sha256'];validate_preflight(preflight_report,commit,worker_sha)
    require(find_release(TAG) is None,'Existing 2.53 release must be preserved; no overwrite/resume is automatic')
    previous=previous_release_identities()
    output.mkdir(parents=True,exist_ok=False)
    release=output/'release';release.mkdir();evidence=output/'validation';evidence.mkdir()
    native={}
    for runner,system in [('macos-15','Darwin'),('windows-2022','Windows')]:
        folder=evidence/runner
        subprocess.run(['gh','run','download',str(run_id),'--repo',REPO,'--name','sd-lut-253-'+runner,'--dir',str(folder)],check=True)
        result=json.loads((folder/'result.json').read_text(encoding='utf-8'))
        validate_native(result,system,commit,worker_sha)
        native[runner]={k:result[k] for k in ('os','release','architecture','python','source_commit','firmware_version','source_dirty','tests','test_count_source','pytest_summary','test_files','runtime_build','packaging_readiness','video_inputs','video_validation')}
    source_dat=preflight/'firmware-2.53/BODYDATA.DAT'
    require(source_dat.stat().st_size==TARGET_SIZE and digest(source_dat)==TARGET_SHA,'Preflight DAT changed')
    shutil.copyfile(source_dat,release/'BODYDATA.DAT')
    require(digest(release/'BODYDATA.DAT')==TARGET_SHA,'Staged DAT changed')
    sd=ROOT/'research/sd-lut/2.53/sd/A7CR6.BIN';sd_report=inspect(sd,require_release=True)
    require(sd_report['sha256']==BIN_SHA and sd_report['format_version']==7,'Wrong 2.53 companion')
    shutil.copyfile(sd,release/'A7CR6.BIN')
    guide=(ROOT/'docs/FIRMWARE-2.53-SD.zh-CN.md').read_text(encoding='utf-8')
    require('TODO' not in guide and '_PENDING' not in guide and TARGET_SHA in guide and BIN_SHA in guide,'Release guide has unresolved artifact identity')
    notes=(ROOT/'docs/RELEASE-FIRMWARE-2.53.zh-CN.md').read_text(encoding='utf-8')
    require('TODO' not in notes and '_PENDING' not in notes and TARGET_SHA in notes,'Release notes have unresolved artifact identity')
    portable=re.sub(r'\]\(([^)]+)\)',lambda m:']('+urljoin(f'https://github.com/{REPO}/blob/{TAG}/docs/',m[1])+')',guide)
    (release/'FIRMWARE-USAGE.zh-CN.md').write_text(portable,encoding='utf-8')
    for path in (ROOT/'research/sd-lut/2.53').glob('*.json'):shutil.copyfile(path,evidence/path.name)
    copy_independent_evidence(evidence)
    (evidence/'packaging-readiness.json').write_text(json.dumps(packaging,indent=2)+'\n',encoding='utf-8')
    for name,source in [('preflight.json',preflight/'preflight.json'),('ext2-transactions.json',preflight/'ext2-transactions.json'),
                        ('ci-content-audit.json',preflight/'audit/content-audit.json'),
                        ('ci-runtime-validation.json',preflight/'runtime/runtime-validation.json'),
                        ('ci-diagnostics-validation.json',preflight/'diagnostics-validation.json'),
                        ('ci-compatibility-250-253.json',preflight/'compatibility-250-253.json'),
                        ('ci-compatibility-251-253.json',preflight/'compatibility-251-253.json'),
                        ('ci-compatibility-252-253.json',preflight/'compatibility-252-253.json'),
                        ('ci-video-validation.json',preflight/'cp-video-validation.json'),
                        ('ci-independent-video-validation.json',preflight/'entry-candidate-contract.json'),
                        ('archived-native-video-baseline.json',preflight/'native-consumer-contract.json'),
                        ('ci-startup-validation.json',preflight/'startup-validation.json'),
                        ('ci-retry-validation.json',preflight/'retry-validation.json'),
                        ('ci-cp-staging-validation.json',preflight/'cp-staging-validation.json')]:
        shutil.copyfile(source,evidence/name)
    for name in ['pytest.xml','pytest.stdout.txt','pytest.stderr.txt']:
        shutil.copyfile(preflight/name,evidence/('linux-'+name))
    receipt={'schema':'a7cr-sd-publication/6','source_commit':commit,'tag':TAG,'build_run_id':run_id,'native_checks':native,
             'reconstruction':preflight_report['reconstruction']['2.53'],'worker_code_sha256':worker_sha,'linux_ext2':preflight_report['ext2'],
             'runtime_case_count':preflight_report['runtime_case_count'],'legacy_249_binding':preflight_report['legacy_249_binding'],
             'diagnostics_validation':preflight_report['diagnostics_validation'],
             'previous_250_compatibility':preflight_report['previous_250_compatibility'],
             'previous_251_compatibility':preflight_report['previous_251_compatibility'],
             'previous_252_compatibility':preflight_report['previous_252_compatibility'],
             'video_validation':preflight_report['video_validation'],
             'independent_video_validation':preflight_report['independent_video_validation'],
             'native_video_baseline':preflight_report['native_video_baseline'],
             'native_baseline_reexecuted':False,'independent_clang_archive_reexecuted':False,
             'CP_sha256':TARGET_CP_SHA,
             'startup_validation':preflight_report['startup_validation'],
             'retry_validation':preflight_report['retry_validation'],
             'cp_staging_validation':preflight_report['cp_staging_validation'],
             'packaging_readiness':packaging,
             'previous_releases':previous,
             'camera_io':False,'hardware_acceptance':'pending','app_version':'1.1.0-rc4','app_assets_changed':False}
    (evidence/'publication.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    zip_files(release/'VALIDATION.zip',[(p,str(p.relative_to(evidence)).replace('\\','/')) for p in evidence.rglob('*') if p.is_file()])
    package_companion(output/'companion',release)
    tracked=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().split('\0')
    required=RESEARCH_REQUIRED_FILES
    files=[name for name in tracked if name and (name in required or name.startswith(('research/sd-lut/','research/video-lut/','bin_studio/','tools/sd_lut/','tools/video_lut/','docs/','engine/vendor/','licenses/')) or name.startswith('scripts/') and ('sd_' in name or re.match(r'(?:reconstruct|audit|verify|publish)_.*firmware_|(?:verify|publish)_sd_publication_',Path(name).name) is not None) or name.startswith(('tests/test_sd_','tests/test_video_')) or name=='tests/test_firmware.py')]
    require(required<=set(files),'Research source package missing required fixed assets')
    zip_files(release/'A7CR-2.53-research.zip',[(ROOT/name,name) for name in files])
    receipt['assets']=[{'name':p.name,'bytes':p.stat().st_size,'sha256':digest(p)} for p in sorted(release.iterdir())]
    (release/'PUBLICATION.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    (release/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(release.iterdir())),encoding='utf-8')
    published=upload_and_publish(output,sorted(release.iterdir()),commit,notes,previous)
    result={'ok':True,'source_commit':commit,'run_id':run_id,'release_id':published['id'],
            'html_url':published['html_url'],'previous_releases_unchanged':True,
            'assets':[{k:a[k] for k in ('name','size','digest','browser_download_url')} for a in published['assets']]}
    (output/'published-assets.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path);p.add_argument('--preflight',type=Path)
    p.add_argument('--check-packaging',action='store_true',help='Only validate tracked local release prerequisites; no device or network access')
    a=p.parse_args()
    if a.check_packaging:
        if a.output is not None or a.preflight is not None:p.error('--check-packaging does not accept output/preflight')
        print(json.dumps(validate_packaging_readiness(),indent=2))
    else:
        if a.output is None or a.preflight is None:p.error('--output and --preflight are required for publication')
        main(a.output,a.preflight)

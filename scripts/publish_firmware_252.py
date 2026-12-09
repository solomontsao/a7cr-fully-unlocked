"""Publish immutable 2.52 artifacts after native and exact-firmware acceptance.

Every historical release is preserved. Create and inspect new drafts by release
ID, including upload verification; draft tag lookups are never required.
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
from reconstruct_firmware_252 import ROOT,TARGET_SHA,TARGET_SIZE,digest
from inspect_sd_lut import inspect
from publish_firmware_247 import api,find_release,zip_files
from publish_firmware_251 import validate_ext2,EXT2_CASES,EXT2_ISOLATION

REPO='solomontsao/a7cr-fully-unlocked'
TAG='firmware-v2.52'
BIN_SHA='56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3'
REQUIRED_NATIVE_TESTS={
 'tests/test_sd_lut.py','tests/test_sd_core_v7.py','tests/test_sd_runtime.py',
 'tests/test_sd_factory.py','tests/test_sd_factory_integration.py','tests/test_sd_startup_format.py',
 'tests/test_sd_startup.py','tests/test_sd_startup_252.py',
 'tests/test_sd_diagnostics.py','tests/test_sd_diagnostics_format.py','tests/test_sd_diagnostics_252.py',
 'tests/test_sd_250_251_compatibility.py','tests/test_sd_251_252_compatibility.py',
 'tests/test_sd_cp_staging.py',
 'tests/test_sd_publication.py','tests/test_sd_publication_249.py','tests/test_sd_publication_250.py',
 'tests/test_sd_publication_251.py','tests/test_sd_publication_252.py','tests/test_firmware.py'}
COUNT_SOURCE='JUnit testsuite aggregate attributes, including subtests'
DIAGNOSTIC_SCHEMA='a7cr-sd-diagnostics-validation-v1'
STARTUP_SCHEMA='a7cr-sd-factory-startup-validation-v1'
RETRY_SCHEMA='a7cr-sd-startup-retry-validation-v1'
CP_SCHEMA='a7cr-cp-staging-validation-v1'
CP_CASES=frozenset(
 {f'v{version}_{scope}_{fault}' for version in (6,7)
  for scope in ('all71','cp_only','cp_unchanged')
  for fault in ('dir_open_einval','dir_open_eloop','dir_fsync_einval')}
 | {f'legacy251_v{version}_{fault}' for version in (6,7)
    for fault in ('dir_open_einval','dir_open_eloop','dir_fsync_einval')}
 | {'usr_stage_dir_open_einval','usr_stage_dir_fsync_eio','usr_stage_dir_close_eio',
    'cp_file_fsync_once_rollback','cp_file_fsync_always_retains_journal',
    'cp_file_pwrite_once_rollback','cp_file_short_then_error_rollback',
    'cp_file_readback_failure_rollback','cp_file_close_once_rollback',
    'power_cut_cp_stage_then_recovery','power_cut_cp_partial_then_recovery',
    'power_cut_cp_full_then_recovery','power_cut_committed_then_recovery'})
# Independently reviewed case sets; empty means publication is disabled.
STARTUP_CASES=frozenset(
 {f'hook_{hook}_slide_{slide:x}_worker_handoff' for hook in (0,1) for slide in (0,0x40000000)}
 | {f'{failure}_retry_slide_{slide:x}' for failure in ('missing_symbol','attr_init','detach','stack','create') for slide in (0,0x40000000)}
 | {'missing_'+symbol+'_retry' for symbol in ('pthread_attr_init','pthread_attr_setdetachstate','pthread_attr_setstacksize','pthread_create','pthread_attr_destroy')}
 | {f'concurrent_{point}_slide_{slide:x}' for point in ('trace_write','pthread_create') for slide in (0,0x40000000)}
 | {f'old_once_{value:x}_ignored' for value in (1,0x12345678,0xffffffff)}
 | {'destroy_after_created','destroy_keeps_primary_error','repeated_create_failure_then_success',
    'trace_open_failure_nonfatal','trace_write_failure_nonfatal','trace_close_failure_nonfatal',
    'trace_eintr_bounded','trace_short_write_bounded'})
RETRY_CASES=frozenset({
 'bin_first_attempt','bin_second_attempt','bin_last_attempt','no_card_bounded',
 'bin_after_deadline_not_loaded','invalid_bin_no_retry','sd_read_failure_no_retry',
 'recovery_failure_no_retry','capacity_failure_no_retry','restore_failure_no_retry',
 'recovery_restored_before_wait','recovery_rechecked_after_wait','wait_eintr_then_success',
 'wait_eintr_exhausted','wait_error_stops','wait_invalid_remainder_stops',
 'missing_jiritsu_parent','tmp_logs_denied_nonfatal','tmp_log_eintr_bounded',
 'staged_snapshot_before_mount','staged_snapshot_before_bin','staged_snapshot_before_preflight',
 'staged_snapshot_before_commit','waiting_snapshot','allocation_snapshot','mount_failure_sd_probe',
 'no_bin_no_arbitrary_sd_log','log_failure_does_not_change_transaction','readonly_mount_waits',
 'rw_mount_waits','sd_open_positive_error_bounded','result_is_not_stale'})
DIAGNOSTIC_CASES=frozenset({
    'native_v7_success','same_bin_no_transaction','legacy_v6_success','missing_bin',
    'invalid_bin','sd_absent','sd_readonly','sd_open_null','sd_write_error',
    'sd_short_write','sd_close_error','tmp_log_denied','empty_proc_identifiers',
    'missing_proc_identifiers','mount_inspect_failure','capacity_rejection',
    'remount_failure','second_budget_failure','stage_failure_rollback',
    'commit_failure_rollback','rollback_failure_retains_primary','restore_failure_retains_primary',
    'cleanup_failure_then_recovery','power_cut_log_is_not_journal','allocation_failure',
    'alternate_bin_drive','log_truncates_to_bound','rw_mount_preserved',
    'primary_rollback_restore_failure','startup_journal_rejected','preflight_read_failure',
    'sidecars_rejected','journal_prepare_failure','verify_live_failure','commit_marker_failure',
})

PREVIOUS_AP_SHA='69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b'
PREVIOUS_ELF_SHA='9aa637a5224c5278d2b76da6d46e53c93bde6bda056249044ec5d3656bc759bb'
PREVIOUS_CODE_SHA='05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902'
HISTORICAL={
 '2.50':{'elf':'f7f4bf44ede0dbd9e38d0f165f920ef44447469c99afb21d8bf7850047644ffc',
         'code':'e5b71ff907c87c19505d815450f2d1d1a924fc2f4d000bb1fef8616e1d7f2595',
         'ap':'a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e'},
 '2.51':{'elf':PREVIOUS_ELF_SHA,'code':PREVIOUS_CODE_SHA,'ap':PREVIOUS_AP_SHA}}
PREVIOUS_COMPATIBILITY_CASES={version:frozenset({
 f'{version.replace(".","")}_prepared_image_to_252',f'{version.replace(".","")}_committed_cleanup_to_252',
 f'252_prepared_hardlink_to_{version.replace(".","")}',f'252_prepared_image_to_{version.replace(".","")}',
 f'252_committed_cleanup_to_{version.replace(".","")}'}) for version in HISTORICAL}
PREVIOUS_RELEASES=frozenset({'firmware-v2.50','firmware-v2.51','v1.1.0-rc4','bin-studio-v1.0.0-rc1'})
COMPANION_TOOLS=('scripts/inspect_sd_diagnostics.py','tools/sd_lut/diagnostics.py',
                 'scripts/inspect_sd_startup.py','tools/sd_lut/startup_diagnostics.py',
                 'tools/sd_lut/a7cr6.py','tools/sd_lut/__init__.py')


RESEARCH_REQUIRED_FILES={'README.md','.github/workflows/firmware-252.yml','tests/conftest.py','assets/sony-original-public.pem','assets/updater-research-pub.pem','engine/firmware.py','requirements-sd-lut.txt',
          'scripts/reconstruct_firmware_247.py','scripts/reconstruct_firmware_249.py','scripts/reconstruct_firmware_250.py','scripts/reconstruct_firmware_251.py','scripts/reconstruct_firmware_252.py',
          'scripts/audit_sd_firmware_251.py','scripts/audit_sd_firmware_252.py','scripts/publish_firmware_247.py','scripts/publish_firmware_251.py',
          'scripts/verify_sd_publication_252.py','scripts/publish_firmware_252.py','scripts/verify_sd_ext2_transactions.py',
          'scripts/inspect_sd_lut.py','scripts/inspect_sd_sync_result.py','scripts/inspect_sd_diagnostics.py',
          'scripts/verify_sd_diagnostics.py','tools/sd_lut/diagnostics.py','docs/SD-DIAGNOSTICS.zh-CN.md',
          'docs/FIRMWARE-2.52-SD.zh-CN.md',
          'scripts/verify_sd_250_252_compatibility.py','scripts/verify_sd_251_252_compatibility.py',
          'scripts/verify_sd_startup_252.py','scripts/verify_sd_startup.py',
          'scripts/inspect_sd_startup.py','tools/sd_lut/startup_diagnostics.py',
          'research/sd-lut/2.51/fixtures/legacy-250-worker.elf','research/sd-lut/2.51/fixtures/legacy-250-worker.json',
          'research/sd-lut/2.52/fixtures/legacy-251-worker.elf','research/sd-lut/2.52/fixtures/legacy-251-worker.json',
          'research/sd-lut/2.50/fixtures/legacy-249-worker.elf','research/sd-lut/2.50/fixtures/legacy-249-worker.json'}|REQUIRED_NATIVE_TESTS
REVIEW_RECORDS={
 'research/sd-lut/2.52/reviews/delivery-review.json':('a7cr-252-independent-source-review-v1','sd_delivery'),
 'research/sd-lut/2.52/reviews/entry-review.json':('a7cr-sd-entry-independent-review-v1','sd_entry'),
 'research/sd-lut/2.52/reviews/lifecycle-review.json':('a7cr-252-multi-agent-cross-review-v1','sd_lifecycle')}
VALIDATION_RECORDS={
 'research/sd-lut/2.52/validation/ap-space-sd-abi.json':'a7cr-sd-ap-space-sdk-abi-v252',
 'research/sd-lut/2.52/validation/sony-sd-wrapper-execution.json':'a7cr-sd-wrapper-execution-v252'}
WRAPPER_CASES=frozenset((name,slide) for name in (
 'open_read','open_create_truncate','open_create_append','open_error_81',
 'read_full','read_short','read_eof','read_error_82',
 'write_full','write_short','write_zero','write_error_82','close_full','close_error_51')
 for slide in ('0x0','0x40000000'))
CP_FIELD_FILES=frozenset({
 'README.md','probe_251.py','reconstruct_report_log.py','MANIFEST.json',
 'reported-log-reconstruction.json','reconstructed-report-log.bin',
 'legacy251-negative-controls.json','cp-open-251-diagnostic.bin','cp-fsync-251-diagnostic.bin',
 'cp-close-251-diagnostic.bin','usr-open-251-diagnostic.bin','usr-fsync-251-diagnostic.bin',
 'usr-close-251-diagnostic.bin'})
CP_FIELD_PREFIX='research/sd-lut/2.52/validation/cp-field-evidence/'
CP_FIELD_REPORT_SHA='62108612543150214daa7bcfde5f0abd8e6774f80dde92a6323181ca3857e53b'
CP_FIELD_LOG_SHA='5470a089d9cdbe97f0f043de6ce2184ef0298076276deda51f8d48b258c98e3e'
LIFECYCLE_BINDING='research/sd-lut/2.52/validation/lifecycle-target-binding.json'
RESEARCH_REQUIRED_FILES|=set(REVIEW_RECORDS)|set(VALIDATION_RECORDS)|set(COMPANION_TOOLS)|{
 'research/sd-lut/2.52/validation/verify_ap_space_sd_abi.py',
 'research/sd-lut/2.52/validation/AP-SPACE-SD-ABI.zh-CN.md',
 '.gitattributes','docs/RELEASE-FIRMWARE-2.52.zh-CN.md','docs/FIRMWARE-2.52-VALIDATION.zh-CN.md','docs/AI-AGENT-PROMPT.zh-CN.md',
 'research/sd-lut/2.52/README.md','research/sd-lut/2.52/FIELD-ANALYSIS.zh-CN.md',
 'research/sd-lut/2.52/CP-STAGING-ANALYSIS.zh-CN.md',
 'research/sd-lut/2.52/field-report-251-cp-original.zh-CN.md',
 'research/sd-lut/2.52/field-report-original.zh-CN.md',
 'research/sd-lut/2.52/build-report.json','research/sd-lut/2.52/firmware-validation.json',
 'research/sd-lut/2.52/content-audit.json','research/sd-lut/2.52/runtime-validation.json',
 'research/sd-lut/2.52/diagnostics-validation.json','research/sd-lut/2.52/startup-validation.json',
 'research/sd-lut/2.52/cp-staging-validation.json','scripts/verify_sd_cp_staging.py',
 'research/sd-lut/2.52/startup-retry-validation.json',
 'research/sd-lut/2.52/compatibility-250-252.json','research/sd-lut/2.52/compatibility-251-252.json',
 'research/sd-lut/2.52/reconstruction/manifest.json','research/sd-lut/2.52/reconstruction/framed-xor.xz',
 'research/sd-lut/2.52/sd/A7CR6.BIN','scripts/verify_sd_lut_native.py',
 'scripts/verify_sd_runtime_fixtures.py','scripts/extract_sd_firmware.py',
 'tools/sd_lut/runtime/build.py','tools/sd_lut/runtime/link.ld','tools/sd_lut/runtime/languages.c',
 'tools/sd_lut/runtime/sync_worker.c','tools/sd_lut/runtime/sync_factory.c','tools/sd_lut/runtime/sync_core.c',
 'tools/sd_lut/runtime/patch_ap.py','tools/sd_lut/runtime/patch_ap_252.py',
 'tools/sd_lut/runtime/emulate.py','tools/sd_lut/runtime/factory_emulate.py','tools/sd_lut/runtime/oracle.py'}
RESEARCH_REQUIRED_FILES|={CP_FIELD_PREFIX+name for name in CP_FIELD_FILES}|{LIFECYCLE_BINDING}


def require(ok,message):
    if not ok:raise ValueError(message)


def validate_cp_field_evidence(root=None):
    """Bind reconstructed report bytes and model probes without changing origin."""
    root=Path(ROOT if root is None else root)
    folder=root/CP_FIELD_PREFIX
    manifest=json.loads((folder/'MANIFEST.json').read_text(encoding='utf-8'))
    require(manifest.get('schema')=='a7cr-cp-field-evidence-manifest-v1' and manifest.get('ok') is True
            and manifest.get('source_report')=='../../field-report-251-cp-original.zh-CN.md'
            and manifest.get('source_report_sha256')==digest(root/'research/sd-lut/2.52/field-report-251-cp-original.zh-CN.md')==CP_FIELD_REPORT_SHA
            and manifest.get('reported_log_sha256')==manifest.get('reconstructed_log_sha256')==CP_FIELD_LOG_SHA
            and manifest.get('original_device_log_received') is False
            and manifest.get('proves_camera_provenance') is False
            and manifest.get('legacy_worker_code_sha256')==PREVIOUS_CODE_SHA
            and manifest.get('legacy_worker_elf_sha256')==PREVIOUS_ELF_SHA
            and manifest.get('negative_control_count')==6,
            'CP field evidence identity or origin differs')
    rows=manifest.get('files',{})
    require(set(rows)==CP_FIELD_FILES-{'MANIFEST.json'},'CP field evidence manifest inventory differs')
    for name,row in rows.items():
        source=folder/name
        require(source.is_file() and not source.is_symlink()
                and row.get('bytes')==source.stat().st_size and row.get('sha256')==digest(source),
                'CP field evidence payload differs: '+name)
    reconstructed=json.loads((folder/'reported-log-reconstruction.json').read_text(encoding='utf-8'))
    require(reconstructed.get('schema')=='a7cr-field-report-log-reconstruction-v1'
            and reconstructed.get('ok') is True and reconstructed.get('bytes')==256
            and reconstructed.get('report_file_sha256')==CP_FIELD_REPORT_SHA
            and reconstructed.get('reported_log_sha256')==reconstructed.get('reconstructed_log_sha256')==CP_FIELD_LOG_SHA
            and reconstructed.get('exact_sha_match') is True
            and reconstructed.get('independent_original_log_received') is False
            and reconstructed.get('proves_camera_provenance') is False,
            'A reconstructed report log must not be relabeled as an independently received camera log')
    from tools.sd_lut.diagnostics import parse
    record=parse((folder/'reconstructed-report-log.bin').read_bytes())
    require(record['record_sha256']==CP_FIELD_LOG_SHA and record['firmware_version']=='2.51'
            and record['final_status']==record['primary_status']==-147
            and record['failure_stage']==10 and record['failure_target']==70,
            'Reconstructed field record does not match the reported failure')
    controls=json.loads((folder/'legacy251-negative-controls.json').read_text(encoding='utf-8'))
    cases=controls.get('cases',[])
    require(controls.get('schema')=='a7cr-cp-stage251-independent-negative-control-v1'
            and controls.get('ok') is True and controls.get('legacy_elf_sha256')==PREVIOUS_ELF_SHA
            and controls.get('legacy_code_sha256')==PREVIOUS_CODE_SHA
            and controls.get('same_diagnostic_has_multiple_causes') is True
            and controls.get('camera_io') is False and controls.get('hardware_acceptance')=='pending'
            and len(cases)==6 and {c.get('name') for c in cases}==
                {path+' '+op for path in ('/cp','/usr/share/app') for op in ('open','fsync','close')},
            'CP field evidence needs six distinct archived-worker negative controls')
    for case in cases:
        failure=case.get('first_failure') or {};result=case.get('result') or {}
        require(case.get('ok') is True and result.get('status')==-147 and result.get('crc_accelerated') is False
                and failure.get('stage_id')==10 and (failure.get('target') or {}).get('index')==70
                and case.get('rollback_status')==case.get('restore_mount_status')==0
                and case.get('all71_original_bytes_preserved') is True,
                'Archived-worker negative control did not reproduce and recover the modeled failure')
    return {'ok':True,'manifest_sha256':digest(folder/'MANIFEST.json'),
            'report_sha256':CP_FIELD_REPORT_SHA,'reconstructed_log_sha256':CP_FIELD_LOG_SHA,
            'negative_control_count':6,'original_device_log_received':False,
            'proves_camera_provenance':False,'camera_io':False}


def validate_lifecycle_binding(root,worker_sha,target_ap):
    """Verify post-execution identity binding without substituting case results."""
    root=Path(root);folder=root/'research/sd-lut/2.52'
    binding=json.loads((root/LIFECYCLE_BINDING).read_text(encoding='utf-8'))
    resources=binding.get('resources',{})
    resource_sha=hashlib.sha256(json.dumps(resources,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    require(binding.get('schema')=='a7cr-252-post-execution-target-binding-v1'
            and binding.get('ok') is True and binding.get('code_sha256')==worker_sha
            and binding.get('source_appFw_sha256')==PREVIOUS_AP_SHA
            and binding.get('target_appFw_sha256')==target_ap
            and binding.get('resource_count')==len(resources)==71
            and binding.get('canonical_resource_manifest_sha256')==resource_sha
            and binding.get('all_71_resources_match') is True
            and binding.get('binding_performed_after_execution') is True
            and binding.get('camera_io') is False and binding.get('hardware_acceptance')=='pending',
            'Lifecycle final target/resource binding is missing, inconsistent or stale')
    expected={'cp-staging-validation.json':37,'startup-retry-validation.json':32,'diagnostics-validation.json':35}
    checks=binding.get('checks',[])
    require(len(checks)==3 and {row.get('report') for row in checks}==set(expected),
            'Lifecycle binding omits or duplicates an execution receipt')
    for row in checks:
        name=row['report'];report=json.loads((folder/name).read_text(encoding='utf-8'))
        reference=report.pop('target_binding_verification',{})
        require(reference.get('artifact')=='validation/lifecycle-target-binding.json'
                and reference.get('sha256')==digest(root/LIFECYCLE_BINDING)
                and reference.get('performed_after_execution') is True
                and row.get('worker_byte_match') is True
                and row.get('case_count')==len(report.get('cases',[]))==expected[name]
                and report.get('code_sha256')==worker_sha and report.get('crc_acceleration') is False
                and report.get('target_binding')=={'appFw_sha256':target_ap,'worker_byte_match':True,'all_71_resources_match':True},
                'Lifecycle report does not reference its exact final binding: '+name)
        if name=='diagnostics-validation.json':report.pop('target_binding')
        else:report['target_binding']=None
        original_sha=hashlib.sha256((json.dumps(report,indent=2)+'\n').encode()).hexdigest()
        require(original_sha==reference.get('execution_receipt_sha256')==row.get('execution_receipt_sha256'),
                'Lifecycle execution receipt changed during target binding: '+name)
    return {'ok':True,'sha256':digest(root/LIFECYCLE_BINDING),'execution_count':104,
            'canonical_resource_manifest_sha256':resource_sha,'camera_io':False}


def validate_packaging_readiness(root=None,tracked_files=None):
    """Cheap, local-only prerequisites; call before builds, DAT reads or uploads.

    The default inventory comes from git. Tests may provide an explicit source
    inventory, but no required path or evidence validator can be disabled.
    """
    root=Path(ROOT if root is None else root).resolve()
    missing=[]
    for name in sorted(RESEARCH_REQUIRED_FILES):
        path=root/name
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root):
            missing.append(name)
    require(not missing,'Packaging readiness: missing or unsafe required files: '+', '.join(missing))
    if tracked_files is None:
        tracked_files=subprocess.check_output(['git','ls-files','-z'],cwd=root).decode().split('\0')
    untracked=RESEARCH_REQUIRED_FILES-set(tracked_files)
    require(not untracked,'Packaging readiness: required files are not tracked: '+', '.join(sorted(untracked)))
    def read(name):return json.loads((root/name).read_text(encoding='utf-8'))
    metadata=read('research/sd-lut/2.52/build-report.json')
    require(metadata.get('ok') is True and metadata.get('version')=='2.52'
            and metadata.get('dat_sha256')==TARGET_SHA and metadata.get('bytes')==TARGET_SIZE
            and metadata.get('base_appFw_sha256')==PREVIOUS_AP_SHA
            and metadata.get('camera_io') is False and metadata.get('hardware_acceptance')=='pending',
            'Packaging readiness: final firmware metadata differs')
    worker=metadata['worker']['code_sha256'];target_ap=metadata['appFw_sha256']
    require(re.fullmatch('[0-9a-f]{64}',worker) and re.fullmatch('[0-9a-f]{64}',target_ap),
            'Packaging readiness: worker/AP identities are missing')
    sources=metadata['worker'].get('sources',{})
    require(set(sources)=={'sync_core.c','sync_worker.c','sync_factory.c','languages.c','link.ld'}
            and all(digest(root/'tools/sd_lut/runtime'/name)==sha for name,sha in sources.items()),
            'Packaging readiness: worker source files differ from the signed candidate')
    validate_cp_staging(read('research/sd-lut/2.52/cp-staging-validation.json'),worker,target_ap)
    field_evidence=validate_cp_field_evidence(root)
    lifecycle_binding=validate_lifecycle_binding(root,worker,target_ap)
    legacy=read('research/sd-lut/2.52/fixtures/legacy-251-worker.json')
    archived=root/'research/sd-lut/2.52/fixtures/legacy-251-worker.elf'
    require(legacy.get('artifact')==archived.name and legacy.get('bytes')==archived.stat().st_size==169648
            and legacy.get('sha256')==legacy.get('source_elf_sha256')==digest(archived)==PREVIOUS_ELF_SHA
            and legacy.get('code_sha256')==PREVIOUS_CODE_SHA and legacy.get('code_bytes')==23644
            and legacy.get('entry')=='0x3e96000' and legacy.get('source_version')=='2.51'
            and legacy.get('source_appFw_sha256')==PREVIOUS_AP_SHA
            and legacy.get('code_from_published_AP_byte_exact') is True
            and legacy.get('stripped') is False and legacy.get('recompiled') is False
            and legacy.get('camera_io') is False,
            'Packaging readiness: archived complete 2.51 ELF manifest differs')
    reviews={}
    for name,(schema,reviewer) in REVIEW_RECORDS.items():
        record=read(name)
        require(record.get('schema')==schema and record.get('reviewer')==reviewer
                and record.get('ok') is True and record.get('worker_code_sha256')==worker
                and not record.get('blocking_findings',[])
                and record.get('camera_io') is False and record.get('hardware_acceptance')=='pending',
                'Packaging readiness: independent review is missing, failed or stale: '+name)
        reviews[reviewer]={'path':name,'sha256':digest(root/name),'schema':schema}
    validation={}
    for name,schema in VALIDATION_RECORDS.items():
        record=read(name)
        require(record.get('schema')==schema and record.get('ok') is True
                and record.get('base_appFw_sha256')==PREVIOUS_AP_SHA
                and record.get('target_appFw_sha256')==target_ap
                and record.get('worker_code_sha256')==worker
                and record.get('camera_io') is False and record.get('hardware_acceptance')=='pending',
                'Packaging readiness: independent AP/SDK evidence is missing, failed or stale: '+name)
        if name.endswith('/sony-sd-wrapper-execution.json'):
            cases=record.get('cases',[])
            require(record.get('case_count')==len(cases)==28
                    and {(case.get('case'),case.get('ASLR_slide')) for case in cases}==WRAPPER_CASES
                    and all(case.get('ok') is True and case.get('arguments_verified') is True
                            and case.get('callee_saved_and_stack_preserved') is True for case in cases),
                    'Packaging readiness: 28 actual Sony wrapper cases are required')
        else:
            require(record.get('wrapper_case_count')==28 and record.get('only_allowed_ranges_changed') is True
                    and record.get('verifier_sha256')==digest(root/'research/sd-lut/2.52/validation/verify_ap_space_sd_abi.py'),
                    'Packaging readiness: AP audit does not bind all wrapper cases')
        validation[name]={'sha256':digest(root/name),'schema':schema}
    require(digest(root/'research/sd-lut/2.52/sd/A7CR6.BIN')==BIN_SHA,
            'Packaging readiness: companion BIN differs')
    manifest=read('research/sd-lut/2.52/reconstruction/manifest.json')
    delta=root/'research/sd-lut/2.52/reconstruction/framed-xor.xz'
    require(manifest.get('target_sha256')==TARGET_SHA and manifest.get('target_bytes')==TARGET_SIZE
            and manifest.get('delta_file')==delta.name and manifest.get('delta_sha256')==digest(delta)
            and manifest.get('delta_bytes')==delta.stat().st_size,
            'Packaging readiness: reconstruction delta identity differs')
    guide=(root/'docs/FIRMWARE-2.52-SD.zh-CN.md').read_text(encoding='utf-8')
    notes=(root/'docs/RELEASE-FIRMWARE-2.52.zh-CN.md').read_text(encoding='utf-8')
    require(all('TODO' not in text and '_PENDING' not in text and TARGET_SHA in text
                for text in (guide,notes)) and BIN_SHA in guide,
            'Packaging readiness: guide/notes contain unresolved artifact identities')
    return {'schema':'a7cr-252-packaging-readiness-v1','ok':True,
            'required_files':sorted(RESEARCH_REQUIRED_FILES),'tracked_inventory_checked':True,
            'worker_code_sha256':worker,'dat_sha256':TARGET_SHA,'target_appFw_sha256':target_ap,
            'worker_sources':sources,
            'cp_field_evidence':field_evidence,
            'lifecycle_binding':lifecycle_binding,
            'reviews':reviews,'validation':validation,'camera_io':False,'hardware_acceptance':'pending'}


def copy_independent_evidence(evidence,root=None):
    """Copy every required agent review and independent validation file."""
    root=Path(ROOT if root is None else root)
    allowed=set(REVIEW_RECORDS)|{name for name in RESEARCH_REQUIRED_FILES
                                if name.startswith('research/sd-lut/2.52/validation/')}
    for name in sorted(allowed):
        path=root/name
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),
                'Missing or unsafe independent evidence file: '+name)
        source='reviews' if name in REVIEW_RECORDS else 'validation'
        destination='reviews' if source=='reviews' else 'independent-review'
        target=Path(evidence)/destination/path.relative_to(root/'research/sd-lut/2.52'/source)
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,target)
    for name in REVIEW_RECORDS:
        require((Path(evidence)/'reviews'/Path(name).name).is_file(),
                'Packaged validation omits an independent agent review')


def validate_cases(report,expected,label):
    require(bool(expected),label+' case allowlist has not been finalized')
    cases=report.get('cases',[])
    require(len(cases)==len(expected) and {case['name'] for case in cases}==expected
            and all(case.get('ok') is True for case in cases),
            label+' evidence omits, duplicates or fails a required executable case')


def validate_scope(report,worker_sha,schema,label):
    require(report.get('schema')==schema and report.get('ok') is True,label+' execution did not pass')
    require(report.get('code_sha256')==worker_sha,label+' worker differs from DAT')
    require(report.get('source_appFw_sha256')==PREVIOUS_AP_SHA,label+' source AP differs')
    require(report.get('camera_io') is False and report.get('crc_acceleration') is False
            and report.get('hardware_acceptance')=='pending',label+' acceptance scope differs')


def validate_diagnostics(report,worker_sha):
    validate_scope(report,worker_sha,DIAGNOSTIC_SCHEMA,'Diagnostics')
    require(report.get('record_bytes')==256,'Diagnostic record layout differs')
    validate_cases(report,DIAGNOSTIC_CASES,'Diagnostics')


def validate_startup(report,worker_sha,target_ap):
    validate_scope(report,worker_sha,STARTUP_SCHEMA,'Factory startup')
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
    validate_scope(report,worker_sha,RETRY_SCHEMA,'Startup retry')
    validate_cases(report,RETRY_CASES,'Startup retry')
    binding=report.get('target_binding') or {}
    require(binding.get('appFw_sha256')==target_ap and binding.get('worker_byte_match') is True
            and binding.get('all_71_resources_match') is True,'Retry execution is not bound to target DAT')
    require(report.get('attempt_limit')==31 and report.get('wait_limit')==30
            and report.get('wait_ms')==1000,'Retry bound differs from the reviewed 31 attempts / 30 waits')


def validate_cp_staging(report,worker_sha,target_ap):
    validate_scope(report,worker_sha,CP_SCHEMA,'CP staging')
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


def validate_previous_compatibility(report,worker_sha,version='2.51'):
    number=version.replace('.','');identity=HISTORICAL[version]
    require(report.get('schema')==f'a7cr-{number}-252-journal-compatibility-v1'
            and report.get('ok') is True,'Historical journal compatibility did not pass')
    require(report.get('worker_code_sha256')==worker_sha
            and report.get(f'legacy_{number}_elf_sha256')==identity['elf']
            and report.get(f'legacy_{number}_code_sha256')==identity['code']
            and report.get('source_appFw_sha256')==identity['ap'],
            'Compatibility source or worker identities differ')
    require(report.get('camera_io') is False and report.get('crc_acceleration') is False
            and report.get('hardware_acceptance')=='pending','Compatibility acceptance scope differs')
    require(report.get('legacy_code_matches_published_AP') is True
            and report.get('legacy_recompiled') is False,'Actual archived worker was not executed')
    require(report.get('case_count')==5,'Historical compatibility case count differs')
    validate_cases(report,PREVIOUS_COMPATIBILITY_CASES[version],'Historical compatibility')


def validate_preflight(report,commit,worker_sha):
    require(report['ok'] is True and report['version']=='2.52' and report['source_commit']==commit
            and report['source_dirty'] is False,'Preflight source/version differs or checkout was dirty')
    require(report['camera_io'] is False and report['hardware_acceptance']=='pending','Preflight acceptance scope differs')
    rebuilt=report['reconstruction']['2.52']
    require(rebuilt['ok'] is True and rebuilt['sha256']==TARGET_SHA and rebuilt['bytes']==TARGET_SIZE,
            'Reconstruction identity differs')
    require(report['extraction']['2.52']['dat_sha256']==TARGET_SHA,'Extracted DAT identity differs')
    audit=report['content_audit']
    require(audit['ok'] is True and audit['n8_byte_identical'] is True and audit['changed_n15_files']==1
            and audit['default_71_resources_byte_identical'] is True
            and audit['n15_outside_mapped_AP_patches_byte_identical'] is True,'Content boundary audit differs')
    require(audit['base_version']=='2.51' and audit['base_appFw_sha256']==PREVIOUS_AP_SHA
            and audit['reproduced_AP_byte_exact'] is True and audit['old_250_worker_byte_identical'] is True,
            'Audit did not start from the exact published 2.51 AP')
    state=audit['dedicated_rw_state']
    require(state['header_offset']=='0xa0' and state['previous_memsz']=='0x46ea7b8'
            and state['target_memsz']=='0x46ea8e8' and state['extension_bytes']==304
            and state['state_address']=='0x98a1f00' and state['state_bytes']==256
            and state['outside_original_declared_memory'] is True and state['zero_fill_only'] is True,
            'Dedicated state mapping differs from the independently reviewed boundary')
    regression=report['regression']
    require(REQUIRED_NATIVE_TESTS<=set(regression['test_files']) and regression['tests']['tests']>0
            and regression['tests']['failures']==regression['tests']['errors']==regression['tests']['skipped']==0,
            'Deep preflight regression evidence is incomplete')
    require(regression['test_count_source']==COUNT_SOURCE,'Preflight count provenance differs')
    validate_ext2(report['ext2'],commit)
    require(report['runtime_code_sha256']==audit['compiled_worker']['code_sha256']==worker_sha,
            'Runtime/DAT worker identity differs')
    require(report['runtime_source_appFw_sha256']==PREVIOUS_AP_SHA
            and report['runtime_crc_acceleration'] is False,'Real-resource execution source differs')
    validate_diagnostics(report['diagnostics_validation'],worker_sha)
    validate_startup(report['startup_validation'],worker_sha,audit['target_appFw_sha256'])
    validate_retry(report['retry_validation'],worker_sha,audit['target_appFw_sha256'])
    validate_cp_staging(report['cp_staging_validation'],worker_sha,audit['target_appFw_sha256'])
    for version,identity in HISTORICAL.items():
        key=version.replace('.','')
        validate_previous_compatibility(report[f'previous_{key}_compatibility'],worker_sha,version)
        previous=audit[f'previous_{key}_worker']
        require(previous['elf_sha256']==identity['elf'] and previous['code_sha256']==identity['code']
                and previous['appFw_sha256']==identity['ap']
                and previous['published_AP_byte_exact'] is True and previous['recompiled'] is False,
                'Historical worker was not bound to the actual published AP')
    binding=report['legacy_249_binding']
    require(report['runtime_case_count']==33 and binding['journal_compatibility_cases']==5
            and binding['elf_sha256']=='02faef48aab8f43da2ada55626a9a26bc85acf9fe3c9af00b6dc260b89b2ce9a'
            and binding['published_249_code_sha256']=='3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0',
            'Real-resource case or legacy compatibility evidence differs')
    archived=audit['legacy_249_worker']
    require(archived['published_AP_byte_exact'] is True and archived['recompiled'] is False
            and archived['elf_sha256']==binding['elf_sha256']
            and archived['code_sha256']==binding['published_249_code_sha256']
            and archived['plaintext_sha256']=='a0c448f5da73e3986965a6e1669bf7155f4995d87c3f0f3cb80760af5b3e25ad'
            and archived['appFw_sha256']=='e7e57c6980ded8749e7d96db3ede30437d54fa0d26c2b1f1b104ba24232d4768',
            'Legacy compatibility is not bound to archived 2.49 DAT')
    require(report['runtime_target_binding']['worker_byte_match'] is True
            and report['runtime_target_binding']['all_71_default_files_match'] is True
            and report['runtime_target_binding']['ap_sha256']==audit['target_appFw_sha256'],
            'Runtime target binding differs')


def validate_native(result,system,commit,worker_sha):
    arch={'Darwin':'arm64','Windows':'amd64'}[system]
    require(result['ok'] is True and result['os']==system and result['architecture'].lower()==arch,'Native platform identity differs')
    require(result['firmware_version']=='2.52' and result['source_commit']==commit and result['source_dirty'] is False,'Native source/version differs')
    require(REQUIRED_NATIVE_TESTS<=set(result['test_files']),'Native evidence omits a required 2.52 test suite')
    require(result['tests']['tests']>0 and result['tests']['failures']==result['tests']['errors']==result['tests']['skipped']==0,'Native tests did not pass')
    require(result['test_count_source']==COUNT_SOURCE,'Native count provenance differs')
    require(result['runtime_build']['code_sha256']==worker_sha,'Native compiled worker differs')
    require(result['sd']['sha256']==BIN_SHA and result['sd']['format_version']==7,'Native companion differs')
    require(result['camera_io'] is False and result['hardware_acceptance']=='pending','Native acceptance scope differs')
    packaging=result.get('packaging_readiness') or {}
    require(packaging.get('ok') is True and packaging.get('tracked_inventory_checked') is True
            and packaging.get('worker_code_sha256')==worker_sha and packaging.get('dat_sha256')==TARGET_SHA,
            'Native run did not check exact tracked publication prerequisites')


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
    zip_files(release/'A7CR-2.52-SD-companion.zip',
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
    expected={p.name:(p.stat().st_size,'sha256:'+digest(p),'uploaded') for p in files}
    require(previous_release_identities()==previous,'A previous release changed before upload')
    require(find_release(TAG) is None,'Existing release must be preserved')
    api(f'repos/{REPO}/git/refs','--method','POST','-f','ref=refs/tags/'+TAG,'-f','sha='+commit)
    require(api(f'repos/{REPO}/git/ref/tags/{TAG}')['object']=={'sha':commit,'type':'commit',
            'url':f'https://api.github.com/repos/{REPO}/git/commits/{commit}'},'Created tag points elsewhere')
    payload={'tag_name':TAG,'target_commitish':commit,
             'name':'A7CR 2.52 — CP staging fix and SD startup recovery',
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
    require(len(TARGET_SHA)==64 and all(c in '0123456789abcdef' for c in TARGET_SHA),
            '2.52 artifact identity has not been pinned; publication is disabled')
    packaging=validate_packaging_readiness()
    require(os.environ.get('GITHUB_REPOSITORY')==REPO,'Unexpected publication repository')
    commit=os.environ['GITHUB_SHA'];run_id=int(os.environ['GITHUB_RUN_ID'])
    require(subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()==commit,'Checkout differs from CI commit')
    require(not subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip(),
            'Publication checkout must remain clean')
    output=Path(output).resolve();preflight=Path(preflight).resolve()
    preflight_report=json.loads((preflight/'preflight.json').read_text(encoding='utf-8'))
    metadata=json.loads((ROOT/'research/sd-lut/2.52/build-report.json').read_text(encoding='utf-8'))
    worker_sha=metadata['worker']['code_sha256'];validate_preflight(preflight_report,commit,worker_sha)
    require(find_release(TAG) is None,'Existing 2.52 release must be preserved; no overwrite/resume is automatic')
    previous=previous_release_identities()
    output.mkdir(parents=True,exist_ok=False)
    release=output/'release';release.mkdir();evidence=output/'validation';evidence.mkdir()
    native={}
    for runner,system in [('macos-15','Darwin'),('windows-2022','Windows')]:
        folder=evidence/runner
        subprocess.run(['gh','run','download',str(run_id),'--repo',REPO,'--name','sd-lut-252-'+runner,'--dir',str(folder)],check=True)
        result=json.loads((folder/'result.json').read_text(encoding='utf-8'))
        validate_native(result,system,commit,worker_sha)
        native[runner]={k:result[k] for k in ('os','release','architecture','python','source_commit','firmware_version','source_dirty','tests','test_count_source','pytest_summary','test_files','runtime_build','packaging_readiness')}
    source_dat=preflight/'firmware-2.52/BODYDATA.DAT'
    require(source_dat.stat().st_size==TARGET_SIZE and digest(source_dat)==TARGET_SHA,'Preflight DAT changed')
    shutil.copyfile(source_dat,release/'BODYDATA.DAT')
    require(digest(release/'BODYDATA.DAT')==TARGET_SHA,'Staged DAT changed')
    sd=ROOT/'research/sd-lut/2.52/sd/A7CR6.BIN';sd_report=inspect(sd,require_release=True)
    require(sd_report['sha256']==BIN_SHA and sd_report['format_version']==7,'Wrong 2.52 companion')
    shutil.copyfile(sd,release/'A7CR6.BIN')
    guide=(ROOT/'docs/FIRMWARE-2.52-SD.zh-CN.md').read_text(encoding='utf-8')
    require('TODO' not in guide and '_PENDING' not in guide and TARGET_SHA in guide and BIN_SHA in guide,'Release guide has unresolved artifact identity')
    notes=(ROOT/'docs/RELEASE-FIRMWARE-2.52.zh-CN.md').read_text(encoding='utf-8')
    require('TODO' not in notes and '_PENDING' not in notes and TARGET_SHA in notes,'Release notes have unresolved artifact identity')
    portable=re.sub(r'\]\(([^)]+)\)',lambda m:']('+urljoin(f'https://github.com/{REPO}/blob/{TAG}/docs/',m[1])+')',guide)
    (release/'FIRMWARE-USAGE.zh-CN.md').write_text(portable,encoding='utf-8')
    for path in (ROOT/'research/sd-lut/2.52').glob('*.json'):shutil.copyfile(path,evidence/path.name)
    copy_independent_evidence(evidence)
    (evidence/'packaging-readiness.json').write_text(json.dumps(packaging,indent=2)+'\n',encoding='utf-8')
    for name,source in [('preflight.json',preflight/'preflight.json'),('ext2-transactions.json',preflight/'ext2-transactions.json'),
                        ('ci-content-audit.json',preflight/'audit/content-audit.json'),
                        ('ci-runtime-validation.json',preflight/'runtime/runtime-validation.json'),
                        ('ci-diagnostics-validation.json',preflight/'diagnostics-validation.json'),
                        ('ci-compatibility-250-252.json',preflight/'compatibility-250-252.json'),
                        ('ci-compatibility-251-252.json',preflight/'compatibility-251-252.json'),
                        ('ci-startup-validation.json',preflight/'startup-validation.json'),
                        ('ci-retry-validation.json',preflight/'retry-validation.json'),
                        ('ci-cp-staging-validation.json',preflight/'cp-staging-validation.json')]:
        shutil.copyfile(source,evidence/name)
    for name in ['pytest.xml','pytest.stdout.txt','pytest.stderr.txt']:
        shutil.copyfile(preflight/name,evidence/('linux-'+name))
    receipt={'schema':'a7cr-sd-publication/5','source_commit':commit,'tag':TAG,'build_run_id':run_id,'native_checks':native,
             'reconstruction':preflight_report['reconstruction']['2.52'],'worker_code_sha256':worker_sha,'linux_ext2':preflight_report['ext2'],
             'runtime_case_count':preflight_report['runtime_case_count'],'legacy_249_binding':preflight_report['legacy_249_binding'],
             'diagnostics_validation':preflight_report['diagnostics_validation'],
             'previous_250_compatibility':preflight_report['previous_250_compatibility'],
             'previous_251_compatibility':preflight_report['previous_251_compatibility'],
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
    files=[name for name in tracked if name and (name in required or name.startswith(('research/sd-lut/','tools/sd_lut/','docs/','engine/vendor/','licenses/')) or name.startswith('scripts/') and ('sd_' in name or re.match(r'(?:reconstruct|audit|verify|publish)_.*firmware_|(?:verify|publish)_sd_publication_',Path(name).name) is not None) or name.startswith('tests/test_sd_') or name=='tests/test_firmware.py')]
    require(required<=set(files),'Research source package missing required fixed assets')
    zip_files(release/'A7CR-2.52-research.zip',[(ROOT/name,name) for name in files])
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

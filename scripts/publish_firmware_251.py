"""Publish immutable 2.51 attachments only after exact-artifact and native CI checks.

Uploads a draft, checks every server-side asset digest, then publishes it as a
prerelease. Existing tags/releases/assets are never replaced or deleted.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import urljoin
from reconstruct_firmware_251 import ROOT,TARGET_SHA,TARGET_SIZE,digest
from inspect_sd_lut import inspect
from publish_firmware_247 import api,find_release,publish_draft,zip_files

REPO='solomontsao/a7cr-fully-unlocked'
TAG='firmware-v2.51'
BIN_SHA='56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3'
REQUIRED_NATIVE_TESTS={'tests/test_sd_lut.py','tests/test_sd_core_v7.py','tests/test_sd_runtime.py',
                       'tests/test_sd_factory.py','tests/test_sd_diagnostics.py','tests/test_sd_diagnostics_format.py',
                       'tests/test_sd_250_251_compatibility.py',
                       'tests/test_sd_publication.py','tests/test_sd_publication_249.py',
                       'tests/test_sd_publication_250.py','tests/test_sd_publication_251.py','tests/test_firmware.py'}
COUNT_SOURCE='JUnit testsuite aggregate attributes, including subtests'
DIAGNOSTIC_SCHEMA='a7cr-sd-diagnostics-validation-v1'
# Deliberately independent of the verifier's CASE_NAMES: removing a verifier
# case must fail publication, rather than silently shrink this allowlist.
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
PREVIOUS_COMPATIBILITY_CASES=frozenset({
    '250_prepared_image_to_251','250_committed_cleanup_to_251',
    '251_prepared_hardlink_to_250','251_prepared_image_to_250',
    '251_committed_cleanup_to_250',
})
PREVIOUS_ELF_SHA='f7f4bf44ede0dbd9e38d0f165f920ef44447469c99afb21d8bf7850047644ffc'
PREVIOUS_CODE_SHA='e5b71ff907c87c19505d815450f2d1d1a924fc2f4d000bb1fef8616e1d7f2595'
PREVIOUS_AP_SHA='a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e'
EXT2_CASES={'hardlink_preserves_inode_and_payload','same_inode_rename_is_noop',
            'rename_preserves_open_old_inode','unlink_held_inode_retains_allocation',
            'close_held_inode_reclaims_allocation','directory_growth_persists_and_reuses'}
EXT2_ISOLATION={'created_temporary_image','attached_new_loop','verified_loop_backing',
                'verified_ext2_mount','unmounted','loop_detached','temporary_tree_removed'}
COMPANION_TOOLS=('scripts/inspect_sd_diagnostics.py','tools/sd_lut/diagnostics.py',
                 'tools/sd_lut/a7cr6.py','tools/sd_lut/__init__.py')

def require(ok,message):
    if not ok:raise ValueError(message)

def validate_ext2(report,commit):
    require(report['schema']=='a7cr-ext2-transactions-v1' and report['ok'] is True,'Linux Ext2 test did not pass')
    require(report['source_commit']==commit and report['source_dirty'] is False,'Ext2 source identity differs')
    require(report['platform']=='Linux' and report['block_size']==1024 and report['camera_io'] is False,'Ext2 test scope differs')
    require(report['script_sha256']==digest(ROOT/'scripts/verify_sd_ext2_transactions.py'),'Ext2 test script differs')
    require(set(report['isolation'])==EXT2_ISOLATION and all(v is True for v in report['isolation'].values()),'Ext2 image isolation or cleanup incomplete')
    require(len(report['cases'])==len(EXT2_CASES) and {c['name'] for c in report['cases']}==EXT2_CASES
            and all(c['ok'] is True for c in report['cases']),'Ext2 evidence omits or fails required semantics')

def validate_diagnostics(report,worker_sha):
    require(bool(DIAGNOSTIC_CASES),'2.51 diagnostic case allowlist has not been finalized')
    require(report['schema']==DIAGNOSTIC_SCHEMA and report['ok'] is True,'Diagnostic execution evidence did not pass')
    require(report['code_sha256']==worker_sha,'Diagnostic-tested worker differs from DAT worker')
    require(report['source_appFw_sha256']==PREVIOUS_AP_SHA and report['record_bytes']==256,
            'Diagnostic source resources or record layout differ')
    require(report['camera_io'] is False and report['crc_acceleration'] is False
            and report['hardware_acceptance']=='pending','Diagnostic acceptance scope differs')
    require(len(report['cases'])==len(DIAGNOSTIC_CASES)
            and {case['name'] for case in report['cases']}==DIAGNOSTIC_CASES
            and all(case['ok'] is True for case in report['cases']),
            'Diagnostic evidence omits, duplicates or fails a required executable case')

def validate_previous_compatibility(report,worker_sha):
    require(report['schema']=='a7cr-250-251-journal-compatibility-v1' and report['ok'] is True,
            'Published 2.50 compatibility evidence did not pass')
    require(report['worker_code_sha256']==worker_sha
            and report['legacy_250_elf_sha256']==PREVIOUS_ELF_SHA
            and report['legacy_250_code_sha256']==PREVIOUS_CODE_SHA
            and report['source_appFw_sha256']==PREVIOUS_AP_SHA,
            '2.50/2.51 compatibility source or worker identities differ')
    require(report['camera_io'] is False and report['crc_acceleration'] is False
            and report['hardware_acceptance']=='pending','Compatibility acceptance scope differs')
    require(report['legacy_code_matches_published_AP'] is True and report['legacy_recompiled'] is False,
            'Compatibility did not execute the actual archived 2.50 worker')
    require(report['case_count']==len(PREVIOUS_COMPATIBILITY_CASES)
            and len(report['cases'])==len(PREVIOUS_COMPATIBILITY_CASES)
            and {case['name'] for case in report['cases']}==PREVIOUS_COMPATIBILITY_CASES
            and all(case['ok'] is True for case in report['cases']),
            '2.50/2.51 compatibility omits, duplicates or fails a required executable case')

def validate_preflight(report,commit,worker_sha):
    require(report['ok'] and report['version']=='2.51' and report['source_commit']==commit and report['source_dirty'] is False,'Preflight source/version differs or checkout was dirty')
    require(report['camera_io'] is False and report['hardware_acceptance']=='pending','Preflight acceptance scope differs')
    rebuilt=report['reconstruction']['2.51']
    require(rebuilt['ok'] and rebuilt['sha256']==TARGET_SHA and rebuilt['bytes']==TARGET_SIZE,'Reconstruction identity differs')
    require(report['extraction']['2.51']['dat_sha256']==TARGET_SHA,'Extracted DAT identity differs')
    require(report['content_audit']['ok'] and report['content_audit']['n8_byte_identical'] is True and report['content_audit']['changed_n15_files']==1 and report['content_audit']['default_71_resources_byte_identical'] is True,'Content boundary audit differs')
    require(report['content_audit']['n15_outside_mapped_AP_patches_byte_identical'] is True,'n15 changed outside mapped AP regions')
    require(report['content_audit']['base_version']=='2.50'
            and report['content_audit']['base_appFw_sha256']=='a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e'
            and report['content_audit']['reproduced_AP_byte_exact'] is True
            and report['content_audit']['old_250_worker_byte_identical'] is True,
            '2.51 audit did not start from the exact published 2.50 AP')
    require(REQUIRED_NATIVE_TESTS<=set(report['regression']['test_files']) and report['regression']['tests']['tests']>0
            and report['regression']['tests']['failures']==report['regression']['tests']['errors']==report['regression']['tests']['skipped']==0,'Deep preflight regression evidence is incomplete')
    require(report['regression']['test_count_source']==COUNT_SOURCE,'Preflight count provenance differs')
    validate_ext2(report['ext2'],commit)
    require(report['runtime_code_sha256']==report['content_audit']['compiled_worker']['code_sha256']==worker_sha,'Runtime/DAT worker identity differs')
    require(report['runtime_source_appFw_sha256']==PREVIOUS_AP_SHA and report['runtime_crc_acceleration'] is False,
            'Transaction execution did not use the exact 2.50 resources and real CRC instructions')
    validate_diagnostics(report['diagnostics_validation'],worker_sha)
    validate_previous_compatibility(report['previous_250_compatibility'],worker_sha)
    previous=report['content_audit']['previous_250_worker']
    require(previous['elf_sha256']==PREVIOUS_ELF_SHA and previous['code_sha256']==PREVIOUS_CODE_SHA
            and previous['appFw_sha256']==PREVIOUS_AP_SHA
            and previous['published_AP_byte_exact'] is True and previous['recompiled'] is False,
            'Previous worker was not bound to the actual published 2.50 AP')
    binding=report['legacy_249_binding']
    require(report['runtime_case_count']==33 and binding['journal_compatibility_cases']==5
            and binding['elf_sha256']=='02faef48aab8f43da2ada55626a9a26bc85acf9fe3c9af00b6dc260b89b2ce9a'
            and binding['published_249_code_sha256']=='3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0','Real-resource case or legacy compatibility evidence differs')
    archived=report['content_audit']['legacy_249_worker']
    require(archived['published_AP_byte_exact'] is True and archived['recompiled'] is False
            and archived['elf_sha256']==binding['elf_sha256']
            and archived['code_sha256']==binding['published_249_code_sha256']
            and archived['plaintext_sha256']=='a0c448f5da73e3986965a6e1669bf7155f4995d87c3f0f3cb80760af5b3e25ad'
            and archived['appFw_sha256']=='e7e57c6980ded8749e7d96db3ede30437d54fa0d26c2b1f1b104ba24232d4768',
            'Legacy compatibility evidence is not bound to the actual archived 2.49 DAT')
    require(report['runtime_target_binding']['worker_byte_match'] is True
            and report['runtime_target_binding']['all_71_default_files_match'] is True
            and report['runtime_target_binding']['ap_sha256']==report['content_audit']['target_appFw_sha256'],'Runtime target binding differs')

def validate_native(result,system,commit,worker_sha):
    arch={'Darwin':'arm64','Windows':'amd64'}[system]
    require(result['ok'] and result['os']==system and result['architecture'].lower()==arch,'Native platform identity differs')
    require(result['firmware_version']=='2.51' and result['source_commit']==commit and result['source_dirty'] is False,'Native source/version differs or checkout was dirty')
    require(REQUIRED_NATIVE_TESTS<=set(result['test_files']),'Native evidence omits a required 2.51 test suite')
    require(result['tests']['tests']>0 and result['tests']['failures']==result['tests']['errors']==result['tests']['skipped']==0,'Native tests did not pass')
    require(result['test_count_source']==COUNT_SOURCE,'Native count provenance differs')
    require(result['runtime_build']['code_sha256']==worker_sha,'Native compiled worker differs')
    require(result['sd']['sha256']==BIN_SHA and result['sd']['format_version']==7,'Native companion differs')
    require(result['camera_io'] is False and result['hardware_acceptance']=='pending','Native acceptance scope differs')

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
    zip_files(release/'A7CR-2.51-SD-companion.zip',
              [(p,p.relative_to(folder).as_posix()) for p in sorted(folder.rglob('*')) if p.is_file()])

def main(output,preflight):
    require(len(TARGET_SHA)==64 and all(c in '0123456789abcdef' for c in TARGET_SHA),
            '2.51 artifact identity has not been pinned; publication is disabled')
    require(os.environ.get('GITHUB_REPOSITORY')==REPO,'Unexpected publication repository')
    commit=os.environ['GITHUB_SHA'];run_id=int(os.environ['GITHUB_RUN_ID'])
    require(subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()==commit,'Checkout differs from CI commit')
    output=Path(output).resolve();preflight=Path(preflight).resolve()
    preflight_report=json.loads((preflight/'preflight.json').read_text(encoding='utf-8'))
    metadata=json.loads((ROOT/'research/sd-lut/2.51/build-report.json').read_text(encoding='utf-8'))
    worker_sha=metadata['worker']['code_sha256'];validate_preflight(preflight_report,commit,worker_sha)
    require(find_release(TAG) is None,'Existing 2.51 release must be preserved; no overwrite/resume is automatic')
    output.mkdir(parents=True,exist_ok=False)
    release=output/'release';release.mkdir();evidence=output/'validation';evidence.mkdir()
    native={}
    for runner,system in [('macos-15','Darwin'),('windows-2022','Windows')]:
        folder=evidence/runner
        subprocess.run(['gh','run','download',str(run_id),'--repo',REPO,'--name','sd-lut-251-'+runner,'--dir',str(folder)],check=True)
        result=json.loads((folder/'result.json').read_text(encoding='utf-8'))
        validate_native(result,system,commit,worker_sha)
        native[runner]={k:result[k] for k in ('os','release','architecture','python','source_commit','firmware_version','source_dirty','tests','test_count_source','pytest_summary','test_files','runtime_build')}
    source_dat=preflight/'firmware-2.51/BODYDATA.DAT'
    require(source_dat.stat().st_size==TARGET_SIZE and digest(source_dat)==TARGET_SHA,'Preflight DAT changed')
    shutil.copyfile(source_dat,release/'BODYDATA.DAT')
    require(digest(release/'BODYDATA.DAT')==TARGET_SHA,'Staged DAT changed')
    sd=ROOT/'research/sd-lut/2.51/sd/A7CR6.BIN';sd_report=inspect(sd,require_release=True)
    require(sd_report['sha256']==BIN_SHA and sd_report['format_version']==7,'Wrong 2.51 companion')
    shutil.copyfile(sd,release/'A7CR6.BIN')
    guide=(ROOT/'docs/FIRMWARE-2.51-SD.zh-CN.md').read_text(encoding='utf-8')
    require('TODO' not in guide and TARGET_SHA in guide and BIN_SHA in guide,'Release guide has unresolved artifact identity')
    notes=(ROOT/'docs/RELEASE-FIRMWARE-2.51.zh-CN.md').read_text(encoding='utf-8')
    require('TODO' not in notes and TARGET_SHA in notes,'Release notes have unresolved artifact identity')
    portable=re.sub(r'\]\(([^)]+)\)',lambda m:']('+urljoin(f'https://github.com/{REPO}/blob/{TAG}/docs/',m[1])+')',guide)
    (release/'FIRMWARE-USAGE.zh-CN.md').write_text(portable,encoding='utf-8')
    for path in (ROOT/'research/sd-lut/2.51').glob('*.json'):shutil.copyfile(path,evidence/path.name)
    independent=ROOT/'research/sd-lut/2.51/validation'
    require(independent.is_dir(),'Independent AP-space/SD-ABI review is missing')
    for path in independent.rglob('*'):
        if path.is_file():
            destination=evidence/'independent-review'/path.relative_to(independent)
            destination.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(path,destination)
    for name,source in [('preflight.json',preflight/'preflight.json'),('ext2-transactions.json',preflight/'ext2-transactions.json'),
                        ('ci-content-audit.json',preflight/'audit/content-audit.json'),
                        ('ci-runtime-validation.json',preflight/'runtime/runtime-validation.json'),
                        ('ci-diagnostics-validation.json',preflight/'diagnostics-validation.json'),
                        ('ci-compatibility-250-251.json',preflight/'compatibility-250-251.json')]:
        shutil.copyfile(source,evidence/name)
    for name in ['pytest.xml','pytest.stdout.txt','pytest.stderr.txt']:
        shutil.copyfile(preflight/name,evidence/('linux-'+name))
    receipt={'schema':'a7cr-sd-publication/4','source_commit':commit,'tag':TAG,'build_run_id':run_id,'native_checks':native,
             'reconstruction':preflight_report['reconstruction']['2.51'],'worker_code_sha256':worker_sha,'linux_ext2':preflight_report['ext2'],
             'runtime_case_count':preflight_report['runtime_case_count'],'legacy_249_binding':preflight_report['legacy_249_binding'],
             'diagnostics_validation':preflight_report['diagnostics_validation'],
             'previous_250_compatibility':preflight_report['previous_250_compatibility'],
             'camera_io':False,'hardware_acceptance':'pending','app_version':'1.1.0-rc4','app_assets_changed':False}
    (evidence/'publication.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    zip_files(release/'VALIDATION.zip',[(p,str(p.relative_to(evidence)).replace('\\','/')) for p in evidence.rglob('*') if p.is_file()])
    package_companion(output/'companion',release)
    tracked=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().split('\0')
    required={'README.md','.github/workflows/firmware-251.yml','tests/conftest.py','assets/sony-original-public.pem','assets/updater-research-pub.pem','engine/firmware.py','requirements-sd-lut.txt',
              'scripts/reconstruct_firmware_249.py','scripts/reconstruct_firmware_250.py','scripts/reconstruct_firmware_251.py','scripts/audit_sd_firmware_251.py',
              'scripts/verify_sd_publication_251.py','scripts/publish_firmware_251.py','scripts/verify_sd_ext2_transactions.py',
              'scripts/inspect_sd_lut.py','scripts/inspect_sd_sync_result.py','scripts/inspect_sd_diagnostics.py',
              'scripts/verify_sd_diagnostics.py','tools/sd_lut/diagnostics.py','docs/SD-DIAGNOSTICS.zh-CN.md',
              'docs/FIRMWARE-2.51-SD.zh-CN.md',
              'scripts/verify_sd_250_251_compatibility.py',
              'research/sd-lut/2.51/fixtures/legacy-250-worker.elf','research/sd-lut/2.51/fixtures/legacy-250-worker.json',
              'research/sd-lut/2.50/fixtures/legacy-249-worker.elf','research/sd-lut/2.50/fixtures/legacy-249-worker.json'}|REQUIRED_NATIVE_TESTS
    files=[name for name in tracked if name and (name in required or name.startswith(('research/sd-lut/','tools/sd_lut/','docs/','engine/vendor/','licenses/')) or name.startswith('scripts/') and ('sd_' in name or re.match(r'(?:reconstruct|audit|verify|publish)_.*firmware_|(?:verify|publish)_sd_publication_',Path(name).name) is not None) or name.startswith('tests/test_sd_') or name=='tests/test_firmware.py')]
    require(required<=set(files),'Research source package missing required fixed assets')
    zip_files(release/'A7CR-2.51-research.zip',[(ROOT/name,name) for name in files])
    receipt['assets']=[{'name':p.name,'bytes':p.stat().st_size,'sha256':digest(p)} for p in sorted(release.iterdir())]
    (release/'PUBLICATION.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    (release/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(release.iterdir())),encoding='utf-8')
    files=sorted(release.iterdir());expected={p.name:(p.stat().st_size,'sha256:'+digest(p),'uploaded') for p in files}
    # An existing tag causes this creation to fail. No force-update, clobber, or delete.
    api(f'repos/{REPO}/git/refs','--method','POST','-f','ref=refs/tags/'+TAG,'-f','sha='+commit)
    require(api(f'repos/{REPO}/git/ref/tags/{TAG}')['object']['sha']==commit,'Created tag points elsewhere')
    subprocess.run(['gh','release','create',TAG,*map(str,files),'--repo',REPO,'--verify-tag','--draft','--prerelease','--latest=false',
                    '--title','A7CR 2.51 — SD diagnostics with recoverable LUT transactions',
                    '--notes-file',str(ROOT/'docs/RELEASE-FIRMWARE-2.51.zh-CN.md')],check=True)
    uploaded=find_release(TAG);require(uploaded is not None and uploaded['draft'] is True,'Uploaded draft missing')
    published=publish_draft(uploaded,expected)
    require(api(f'repos/{REPO}/git/ref/tags/{TAG}')['object']['sha']==commit,'Published tag points elsewhere')
    result={'ok':True,'source_commit':commit,'run_id':run_id,'html_url':published['html_url'],
            'assets':[{k:a[k] for k in ('name','size','digest','browser_download_url')} for a in published['assets']]}
    (output/'published-assets.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--preflight',type=Path,required=True)
    a=p.parse_args();main(a.output,a.preflight)

"""Publish immutable 2.50 attachments only after exact-artifact and native CI checks.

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
from reconstruct_firmware_250 import ROOT,TARGET_SHA,TARGET_SIZE,digest
from inspect_sd_lut import inspect
from publish_firmware_247 import api,find_release,publish_draft,zip_files

REPO='solomontsao/a7cr-fully-unlocked'
TAG='firmware-v2.50'
BIN_SHA='56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3'
REQUIRED_NATIVE_TESTS={'tests/test_sd_lut.py','tests/test_sd_core_v7.py','tests/test_sd_runtime.py',
                       'tests/test_sd_factory.py','tests/test_sd_publication.py','tests/test_sd_publication_249.py','tests/test_sd_publication_250.py','tests/test_firmware.py'}
COUNT_SOURCE='JUnit testsuite aggregate attributes, including subtests'
EXT2_CASES={'hardlink_preserves_inode_and_payload','same_inode_rename_is_noop',
            'rename_preserves_open_old_inode','unlink_held_inode_retains_allocation',
            'close_held_inode_reclaims_allocation','directory_growth_persists_and_reuses'}
EXT2_ISOLATION={'created_temporary_image','attached_new_loop','verified_loop_backing',
                'verified_ext2_mount','unmounted','loop_detached','temporary_tree_removed'}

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

def validate_preflight(report,commit,worker_sha):
    require(report['ok'] and report['version']=='2.50' and report['source_commit']==commit and report['source_dirty'] is False,'Preflight source/version differs or checkout was dirty')
    require(report['camera_io'] is False and report['hardware_acceptance']=='pending','Preflight acceptance scope differs')
    rebuilt=report['reconstruction']['2.50']
    require(rebuilt['ok'] and rebuilt['sha256']==TARGET_SHA and rebuilt['bytes']==TARGET_SIZE,'Reconstruction identity differs')
    require(report['extraction']['2.50']['dat_sha256']==TARGET_SHA,'Extracted DAT identity differs')
    require(report['content_audit']['ok'] and report['content_audit']['n8_byte_identical'] is True and report['content_audit']['changed_n15_files']==1 and report['content_audit']['default_71_resources_byte_identical'] is True,'Content boundary audit differs')
    require(report['content_audit']['n15_outside_mapped_AP_patches_byte_identical'] is True,'n15 changed outside mapped AP regions')
    require(REQUIRED_NATIVE_TESTS<=set(report['regression']['test_files']) and report['regression']['tests']['tests']>0
            and report['regression']['tests']['failures']==report['regression']['tests']['errors']==report['regression']['tests']['skipped']==0,'Deep preflight regression evidence is incomplete')
    require(report['regression']['test_count_source']==COUNT_SOURCE,'Preflight count provenance differs')
    validate_ext2(report['ext2'],commit)
    require(report['runtime_code_sha256']==report['content_audit']['compiled_worker']['code_sha256']==worker_sha,'Runtime/DAT worker identity differs')
    binding=report['legacy_249_binding']
    require(report['runtime_case_count']==33 and binding['journal_compatibility_cases']==5
            and binding['elf_sha256']=='02faef48aab8f43da2ada55626a9a26bc85acf9fe3c9af00b6dc260b89b2ce9a'
            and binding['published_249_code_sha256']=='3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0','Real-resource case or legacy compatibility evidence differs')
    require(report['runtime_target_binding']['worker_byte_match'] is True
            and report['runtime_target_binding']['all_71_default_files_match'] is True
            and report['runtime_target_binding']['ap_sha256']==report['content_audit']['target_appFw_sha256'],'Runtime target binding differs')

def validate_native(result,system,commit,worker_sha):
    arch={'Darwin':'arm64','Windows':'amd64'}[system]
    require(result['ok'] and result['os']==system and result['architecture'].lower()==arch,'Native platform identity differs')
    require(result['firmware_version']=='2.50' and result['source_commit']==commit and result['source_dirty'] is False,'Native source/version differs or checkout was dirty')
    require(REQUIRED_NATIVE_TESTS<=set(result['test_files']),'Native evidence omits a required 2.50 test suite')
    require(result['tests']['tests']>0 and result['tests']['failures']==result['tests']['errors']==result['tests']['skipped']==0,'Native tests did not pass')
    require(result['test_count_source']==COUNT_SOURCE,'Native count provenance differs')
    require(result['runtime_build']['code_sha256']==worker_sha,'Native compiled worker differs')
    require(result['sd']['sha256']==BIN_SHA and result['sd']['format_version']==7,'Native companion differs')
    require(result['camera_io'] is False and result['hardware_acceptance']=='pending','Native acceptance scope differs')

def main(output,preflight):
    require(os.environ.get('GITHUB_REPOSITORY')==REPO,'Unexpected publication repository')
    commit=os.environ['GITHUB_SHA'];run_id=int(os.environ['GITHUB_RUN_ID'])
    require(subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()==commit,'Checkout differs from CI commit')
    output=Path(output).resolve();preflight=Path(preflight).resolve()
    preflight_report=json.loads((preflight/'preflight.json').read_text(encoding='utf-8'))
    metadata=json.loads((ROOT/'research/sd-lut/2.50/build-report.json').read_text(encoding='utf-8'))
    worker_sha=metadata['worker']['code_sha256'];validate_preflight(preflight_report,commit,worker_sha)
    require(find_release(TAG) is None,'Existing 2.50 release must be preserved; no overwrite/resume is automatic')
    output.mkdir(parents=True,exist_ok=False)
    release=output/'release';release.mkdir();evidence=output/'validation';evidence.mkdir()
    native={}
    for runner,system in [('macos-15','Darwin'),('windows-2022','Windows')]:
        folder=evidence/runner
        subprocess.run(['gh','run','download',str(run_id),'--repo',REPO,'--name','sd-lut-250-'+runner,'--dir',str(folder)],check=True)
        result=json.loads((folder/'result.json').read_text(encoding='utf-8'))
        validate_native(result,system,commit,worker_sha)
        native[runner]={k:result[k] for k in ('os','release','architecture','python','source_commit','firmware_version','source_dirty','tests','test_count_source','pytest_summary','test_files','runtime_build')}
    source_dat=preflight/'firmware-2.50/BODYDATA.DAT'
    require(source_dat.stat().st_size==TARGET_SIZE and digest(source_dat)==TARGET_SHA,'Preflight DAT changed')
    shutil.copyfile(source_dat,release/'BODYDATA.DAT')
    require(digest(release/'BODYDATA.DAT')==TARGET_SHA,'Staged DAT changed')
    sd=ROOT/'research/sd-lut/2.50/sd/A7CR6.BIN';sd_report=inspect(sd,require_release=True)
    require(sd_report['sha256']==BIN_SHA and sd_report['format_version']==7,'Wrong 2.50 companion')
    shutil.copyfile(sd,release/'A7CR6.BIN')
    guide=(ROOT/'docs/FIRMWARE-2.50-SD.zh-CN.md').read_text(encoding='utf-8')
    require('TODO' not in guide and TARGET_SHA in guide and BIN_SHA in guide,'Release guide has unresolved artifact identity')
    notes=(ROOT/'docs/RELEASE-FIRMWARE-2.50.zh-CN.md').read_text(encoding='utf-8')
    require('TODO' not in notes and TARGET_SHA in notes,'Release notes have unresolved artifact identity')
    portable=re.sub(r'\]\(([^)]+)\)',lambda m:']('+urljoin(f'https://github.com/{REPO}/blob/{TAG}/docs/',m[1])+')',guide)
    (release/'FIRMWARE-USAGE.zh-CN.md').write_text(portable,encoding='utf-8')
    for path in (ROOT/'research/sd-lut/2.50').glob('*.json'):shutil.copyfile(path,evidence/path.name)
    for name,source in [('preflight.json',preflight/'preflight.json'),('ext2-transactions.json',preflight/'ext2-transactions.json'),('ci-content-audit.json',preflight/'audit/content-audit.json'),('ci-runtime-validation.json',preflight/'runtime/runtime-validation.json')]:shutil.copyfile(source,evidence/name)
    for name in ['pytest.xml','pytest.stdout.txt','pytest.stderr.txt']:
        shutil.copyfile(preflight/name,evidence/('linux-'+name))
    receipt={'schema':'a7cr-sd-publication/3','source_commit':commit,'tag':TAG,'build_run_id':run_id,'native_checks':native,
             'reconstruction':preflight_report['reconstruction']['2.50'],'worker_code_sha256':worker_sha,'linux_ext2':preflight_report['ext2'],
             'runtime_case_count':preflight_report['runtime_case_count'],'legacy_249_binding':preflight_report['legacy_249_binding'],
             'camera_io':False,'hardware_acceptance':'pending','app_version':'1.1.0-rc4','app_assets_changed':False}
    (evidence/'publication.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    zip_files(release/'VALIDATION.zip',[(p,str(p.relative_to(evidence)).replace('\\','/')) for p in evidence.rglob('*') if p.is_file()])
    companion=output/'companion';companion.mkdir()
    shutil.copyfile(release/'A7CR6.BIN',companion/'A7CR6.BIN');shutil.copyfile(release/'FIRMWARE-USAGE.zh-CN.md',companion/'README.zh-CN.md')
    (companion/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(companion.iterdir())),encoding='utf-8')
    zip_files(release/'A7CR-2.50-SD-companion.zip',[(p,p.name) for p in companion.iterdir()])
    tracked=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().split('\0')
    required={'README.md','assets/sony-original-public.pem','assets/updater-research-pub.pem','engine/firmware.py','requirements-sd-lut.txt',
              'scripts/reconstruct_firmware_249.py','scripts/reconstruct_firmware_250.py','scripts/audit_sd_firmware_250.py',
              'scripts/verify_sd_publication_250.py','scripts/publish_firmware_250.py','scripts/verify_sd_ext2_transactions.py',
              'scripts/inspect_sd_lut.py','scripts/inspect_sd_sync_result.py','docs/FIRMWARE-2.50-SD.zh-CN.md',
              'research/sd-lut/2.50/fixtures/legacy-249-worker.elf','research/sd-lut/2.50/fixtures/legacy-249-worker.json'}|REQUIRED_NATIVE_TESTS
    files=[name for name in tracked if name and (name in required or name.startswith(('research/sd-lut/','tools/sd_lut/','docs/','engine/vendor/','licenses/')) or name.startswith('scripts/') and ('sd_' in name or re.match(r'(?:reconstruct|audit|verify|publish)_.*firmware_|(?:verify|publish)_sd_publication_',Path(name).name) is not None) or name.startswith('tests/test_sd_') or name=='tests/test_firmware.py')]
    require(required<=set(files),'Research source package missing required fixed assets')
    zip_files(release/'A7CR-2.50-research.zip',[(ROOT/name,name) for name in files])
    receipt['assets']=[{'name':p.name,'bytes':p.stat().st_size,'sha256':digest(p)} for p in sorted(release.iterdir())]
    (release/'PUBLICATION.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    (release/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(release.iterdir())),encoding='utf-8')
    files=sorted(release.iterdir());expected={p.name:(p.stat().st_size,'sha256:'+digest(p),'uploaded') for p in files}
    # An existing tag causes this creation to fail. No force-update, clobber, or delete.
    api(f'repos/{REPO}/git/refs','--method','POST','-f','ref=refs/tags/'+TAG,'-f','sha='+commit)
    require(api(f'repos/{REPO}/git/ref/tags/{TAG}')['object']['sha']==commit,'Created tag points elsewhere')
    subprocess.run(['gh','release','create',TAG,*map(str,files),'--repo',REPO,'--verify-tag','--draft','--prerelease','--latest=false',
                    '--title','A7CR 2.50 — bounded-space SD transactions and v6/v7 artwork',
                    '--notes-file',str(ROOT/'docs/RELEASE-FIRMWARE-2.50.zh-CN.md')],check=True)
    uploaded=find_release(TAG);require(uploaded is not None and uploaded['draft'] is True,'Uploaded draft missing')
    published=publish_draft(uploaded,expected)
    require(api(f'repos/{REPO}/git/ref/tags/{TAG}')['object']['sha']==commit,'Published tag points elsewhere')
    result={'ok':True,'source_commit':commit,'run_id':run_id,'html_url':published['html_url'],
            'assets':[{k:a[k] for k in ('name','size','digest','browser_download_url')} for a in published['assets']]}
    (output/'published-assets.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--preflight',type=Path,required=True)
    a=p.parse_args();main(a.output,a.preflight)

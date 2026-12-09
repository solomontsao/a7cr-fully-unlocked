"""Release gates reject incomplete, stale, simulated-as-physical or wrong-CP evidence.

The dictionaries representing CI commit/platform provenance are unit fixtures;
real artifact, runtime and archived reports are loaded from reviewed research.
No synthetic receipt is written to research or publication directories.
"""
import copy
import hashlib
import json
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import publish_firmware_253 as pub
import publish_firmware_252 as old_pub
from verify_sd_publication_253 import export_video_inputs
from verify_sd_runtime_fixtures import read_fixture
from test_sd_publication_252 import ext2,COMMIT

R=pub.ROOT/'research/sd-lut/2.53'

def read(name):return json.loads((R/name).read_text(encoding='utf-8'))

def inputs():
    from extract_sd_firmware import PINNED
    return {'schema':'a7cr-native-video-inputs-v253','ok':True,'source_release':'firmware-v2.52',
        'source_cp_sha256':pub.BASE_CP,'target_cp_sha256':pub.TARGET_CP_SHA,'CP_bytes':pub.CP_BYTES,
        'extraction':{'ok':True,'version':'2.52','dat_sha256':PINNED['2.52'][0],
                      'plaintext_sha256':PINNED['2.52'][1],'camera_io':False},
        'patch':read('build-report.json')['cp_patch'],'camera_io':False,'hardware_acceptance':'pending'}


def native():
    return {'ok':True,'os':'Darwin','architecture':'arm64','firmware_version':'2.53',
        'source_commit':COMMIT,'source_dirty':False,'test_files':sorted(pub.REQUIRED_NATIVE_TESTS),
        'tests':{'tests':1,'failures':0,'errors':0,'skipped':0},'test_count_source':pub.COUNT_SOURCE,
        'runtime_build':read('build-report.json')['worker'],
        'sd':{'sha256':pub.BIN_SHA,'format_version':7},
        'packaging_readiness':{'ok':True,'tracked_inventory_checked':True,'dat_sha256':pub.TARGET_SHA,
                               'target_cp_sha256':pub.TARGET_CP_SHA,'worker_code_sha256':pub.TARGET_WORKER_SHA},
        'video_inputs':inputs(),'video_validation':read('validation/cp-video-validation.json'),
        'camera_io':False,'hardware_acceptance':'pending'}


def preflight():
    runtime=read('runtime-validation.json')
    report={'ok':True,'version':'2.53','source_commit':COMMIT,'source_dirty':False,
        'camera_io':False,'hardware_acceptance':'pending',
        'reconstruction':{'2.53':{'ok':True,'sha256':pub.TARGET_SHA,'bytes':pub.TARGET_SIZE}},
        'extraction':{'2.53':{'dat_sha256':pub.TARGET_SHA}},'content_audit':read('content-audit.json'),
        'regression':{'test_files':sorted(pub.REQUIRED_NATIVE_TESTS),'tests':{'tests':1,'failures':0,'errors':0,'skipped':0},
                      'test_count_source':pub.COUNT_SOURCE},'ext2':ext2(),
        'runtime_code_sha256':runtime['build']['code_sha256'],'runtime_source_appFw_sha256':runtime['source_ap_sha256'],
        'runtime_crc_acceleration':False,'runtime_case_count':len(runtime['cases']),
        'legacy_249_binding':runtime['legacy_249_binding'],'runtime_target_binding':runtime['target_binding'],
        'diagnostics_validation':read('diagnostics-validation.json'),
        'startup_validation':read('startup-validation.json'),'retry_validation':read('startup-retry-validation.json'),
        'cp_staging_validation':read('cp-staging-validation.json'),
        'video_validation':read('validation/cp-video-validation.json'),
        'independent_video_validation':read('validation/entry-candidate-contract.json'),
        'native_video_baseline':read('validation/native-consumer-contract.json'),
        'independent_clang_archive':read('validation/entry-clang-assembly.json'),
        'native_baseline_reexecuted':False,'independent_clang_archive_reexecuted':False}
    for n in ('250','251','252'):report[f'previous_{n}_compatibility']=read(f'compatibility-{n}-253.json')
    return report


def test_all_final_named_evidence_is_accepted():
    pub.validate_preflight(preflight(),COMMIT,pub.TARGET_WORKER_SHA)
    pub.validate_native(native(),'Darwin',COMMIT,pub.TARGET_WORKER_SHA)

@pytest.mark.parametrize('path,value',[
    (('source_commit',),'0'*40),(('source_dirty',),True),(('hardware_acceptance',),'passed'),
    (('content_audit','default_70_UI_resources_byte_identical'),False),
    (('content_audit','default_A7L6_complete_window_byte_identical'),False),
    (('content_audit','n8_outside_mapped_CP_patches_byte_identical'),False),
    (('content_audit','AP_version_only','transaction_code_unchanged'),False),
    (('content_audit','AP_version_only','RW_layout_unchanged'),False),
    (('content_audit','CP_video_patch','target_sha256'),'0'*64),
    (('runtime_crc_acceleration',),True),
    (('content_audit','legacy_249_worker','recompiled'),True),
    (('content_audit','previous_252_worker','published_AP_byte_exact'),False),
    (('previous_252_compatibility','legacy_recompiled'),True),
    (('cp_staging_validation','legacy_251_elf_sha256'),'0'*64),
    (('startup_validation','actual_hook_bytes_match_target'),False),
    (('retry_validation','attempt_limit'),32),
    (('native_baseline_reexecuted',),True),(('independent_clang_archive_reexecuted',),True),
    (('video_validation','assembly_backend'),None),(('video_validation','actual_uploader'),False),
    (('video_validation','target_cp_sha256'),pub.BASE_CP),
    (('independent_video_validation','candidate_cp_sha256'),pub.BASE_CP),
    (('native_video_baseline','reference_is_fully_stock'),True),
    (('regression','tests','skipped'),1),
])
def test_preflight_rejects_wrong_scope_or_identity(path,value):
    report=preflight();part=report
    for key in path[:-1]:part=part[key]
    part[path[-1]]=value
    with pytest.raises(ValueError):pub.validate_preflight(report,COMMIT,pub.TARGET_WORKER_SHA)

@pytest.mark.parametrize('key', ['video_validation','independent_video_validation','native_video_baseline',
    'startup_validation','diagnostics_validation','retry_validation','cp_staging_validation',
    'previous_250_compatibility','previous_251_compatibility','previous_252_compatibility'])
def test_missing_or_duplicated_named_case_is_rejected(key):
    report=preflight();rows=report[key]['cases'];rows[-1]=copy.deepcopy(rows[0])
    with pytest.raises(ValueError):pub.validate_preflight(report,COMMIT,pub.TARGET_WORKER_SHA)

@pytest.mark.parametrize('key,value', [('source_cp_sha256','0'*64),('target_cp_sha256',pub.BASE_CP),('CP_bytes',1)])
def test_native_requires_exact_prepared_cp_input(key,value):
    report=native();report['video_inputs'][key]=value
    with pytest.raises(ValueError):pub.validate_native(report,'Darwin',COMMIT,pub.TARGET_WORKER_SHA)

@pytest.mark.parametrize('mutation', ['unverified_dat','old_worker','skip','x86','missing_video_test','missing_video_case','modeled_fnv'])
def test_native_cannot_pass_with_partial_or_different_execution(mutation):
    report=native()
    if mutation=='unverified_dat':report['video_inputs']['extraction']['dat_sha256']='0'*64
    elif mutation=='old_worker':report['runtime_build']['code_sha256']=pub.previous.TARGET_SHA
    elif mutation=='skip':report['tests']['skipped']=1
    elif mutation=='x86':report['architecture']='x86'
    elif mutation=='missing_video_test':report['test_files'].remove('tests/test_video_lut_runtime.py')
    elif mutation=='missing_video_case':report['video_validation']['cases'].pop()
    else:report['video_validation']['actual_fnv_checker']=False
    with pytest.raises(ValueError):pub.validate_native(report,'Darwin',COMMIT,pub.TARGET_WORKER_SHA)


def test_readiness_fails_before_download_or_mutation(tmp_path,monkeypatch):
    monkeypatch.setattr(pub.subprocess,'check_output',lambda *a,**k:pytest.fail('Git must not run before missing-file check'))
    with pytest.raises(ValueError,match='missing or unsafe files'):pub.validate_packaging_readiness(tmp_path)
    assert not list(tmp_path.iterdir())


def test_publisher_disabled_guard_precedes_network_and_files(tmp_path,monkeypatch):
    monkeypatch.setattr(pub,'PUBLISH_ENABLED',False)
    monkeypatch.setattr(pub,'api',lambda *a,**k:pytest.fail('Disabled publisher made a request'))
    with pytest.raises(ValueError,match='explicitly disabled'):pub.main(tmp_path/'release',tmp_path/'preflight')
    with pytest.raises(ValueError,match='explicitly disabled'):pub.upload_and_publish(tmp_path,[],COMMIT,'',{})
    assert not list(tmp_path.iterdir())


def test_current_253_loader_does_not_pass_historical_252_production_gate():
    with pytest.raises(ValueError,match='worker source files differ'):
        old_pub.validate_packaging_readiness(pub.ROOT,tracked_files=old_pub.RESEARCH_REQUIRED_FILES)


def write_tiny_fixture(folder,cp):
    folder.mkdir();manifest={}
    for n in range(71):
        path='/cp/cpapp-b.bin' if n==70 else '/usr/'+str(n)
        data=cp if n==70 else bytes([n]);local=f'{n}.bin';(folder/local).write_bytes(data)
        manifest[path]={'local':local,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
    (folder/'files.json').write_text(json.dumps(manifest));(folder/'appFw.so').write_bytes(b'unit fixture AP')
    (folder/'appFw.sha256').write_text(hashlib.sha256(b'unit fixture AP').hexdigest())


def test_actual_read_fixture_wrappers_export_exact_cp_bytes(tmp_path):
    source=tmp_path/'source';target=tmp_path/'target'
    write_tiny_fixture(source,b'original CP\x00');write_tiny_fixture(target,b'candidate CP\xff')
    files,_,_,_=read_fixture(source)
    assert files['/cp/cpapp-b.bin'].data==b'original CP\x00'
    a,b=export_video_inputs(source,target,tmp_path/'video')
    assert a.read_bytes()==b'original CP\x00' and b.read_bytes()==b'candidate CP\xff'
    (target/'70.bin').write_bytes(b'corrupted')
    with pytest.raises(AssertionError):export_video_inputs(source,target,tmp_path/'corrupted-output')
    assert not (tmp_path/'corrupted-output').exists()

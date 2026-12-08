"""Reject cross-version, cross-architecture and stale-worker publication evidence."""
import copy
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import publish_firmware_250 as pub

COMMIT='1'*40
CODE='2'*64

def native():
    return {'ok':True,'os':'Windows','architecture':'AMD64','firmware_version':'2.50','source_commit':COMMIT,'source_dirty':False,
        'tests':{'tests':1,'failures':0,'errors':0,'skipped':0},'test_count_source':pub.COUNT_SOURCE,'test_files':sorted(pub.REQUIRED_NATIVE_TESTS),'runtime_build':{'code_sha256':CODE},
        'sd':{'sha256':pub.BIN_SHA,'format_version':7},'camera_io':False,'hardware_acceptance':'pending'}

def ext2():
    return {'schema':'a7cr-ext2-transactions-v1','ok':True,'source_commit':COMMIT,'source_dirty':False,
        'platform':'Linux','block_size':1024,'camera_io':False,
        'script_sha256':pub.digest(pub.ROOT/'scripts/verify_sd_ext2_transactions.py'),
        'isolation':{k:True for k in pub.EXT2_ISOLATION},
        'cases':[{'name':name,'ok':True,'details':{}} for name in sorted(pub.EXT2_CASES)]}

def test_native_requires_actual_platform_version_source_and_worker():
    result=native();pub.validate_native(result,'Windows',COMMIT,CODE)
    for field,value in [('architecture','ARM64'),('os','Darwin'),('source_commit','3'*40),('firmware_version','2.49'),('camera_io',True),('hardware_acceptance','complete'),('source_dirty',True),('test_count_source','JUnit testcase nodes')]:
        changed=copy.deepcopy(result);changed[field]=value
        with pytest.raises(ValueError):pub.validate_native(changed,'Windows',COMMIT,CODE)
    changed=copy.deepcopy(result);changed['runtime_build']['code_sha256']='3'*64
    with pytest.raises(ValueError):pub.validate_native(changed,'Windows',COMMIT,CODE)
    changed=copy.deepcopy(result);changed['tests']['skipped']=1
    with pytest.raises(ValueError):pub.validate_native(changed,'Windows',COMMIT,CODE)
    changed=copy.deepcopy(result);changed['test_files'].remove('tests/test_sd_core_v7.py')
    with pytest.raises(ValueError):pub.validate_native(changed,'Windows',COMMIT,CODE)
    changed=copy.deepcopy(result);changed['sd']['format_version']=6
    with pytest.raises(ValueError):pub.validate_native(changed,'Windows',COMMIT,CODE)

def test_publication_binds_reconstruction_audit_and_runtime():
    result={'ok':True,'version':'2.50','source_commit':COMMIT,'source_dirty':False,'camera_io':False,'hardware_acceptance':'pending',
        'reconstruction':{'2.50':{'ok':True,'sha256':pub.TARGET_SHA,'bytes':pub.TARGET_SIZE}},
        'extraction':{'2.50':{'dat_sha256':pub.TARGET_SHA}},
        'content_audit':{'ok':True,'n8_byte_identical':True,'changed_n15_files':1,'default_71_resources_byte_identical':True,'n15_outside_mapped_AP_patches_byte_identical':True,'target_appFw_sha256':'4'*64,'compiled_worker':{'code_sha256':CODE}},
        'ext2':ext2(),'runtime_code_sha256':CODE,'runtime_case_count':33,
        'legacy_249_binding':{'journal_compatibility_cases':5,'elf_sha256':'02faef48aab8f43da2ada55626a9a26bc85acf9fe3c9af00b6dc260b89b2ce9a','published_249_code_sha256':'3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0'},
        'runtime_target_binding':{'worker_byte_match':True,'all_71_default_files_match':True,'ap_sha256':'4'*64},
        'regression':{'test_files':sorted(pub.REQUIRED_NATIVE_TESTS),'test_count_source':pub.COUNT_SOURCE,'tests':{'tests':1,'failures':0,'errors':0,'skipped':0}}}
    pub.validate_preflight(result,COMMIT,CODE)
    for field,value in [('version','2.48'),('source_commit','3'*40),('runtime_code_sha256','3'*64)]:
        changed=copy.deepcopy(result);changed[field]=value
        with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['content_audit']['n8_byte_identical']=False
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['reconstruction']['2.50']['sha256']='0'*64
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['content_audit']['default_71_resources_byte_identical']=False
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['runtime_case_count']=13
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)

def test_ext2_requires_same_source_scope_all_cases_and_complete_cleanup():
    result=ext2();pub.validate_ext2(result,COMMIT)
    for field,value in [('source_commit','3'*40),('source_dirty',True),('platform','Darwin'),('block_size',4096),('camera_io',True),('script_sha256','3'*64)]:
        changed=copy.deepcopy(result);changed[field]=value
        with pytest.raises(ValueError):pub.validate_ext2(changed,COMMIT)
    for field in pub.EXT2_ISOLATION:
        changed=copy.deepcopy(result);changed['isolation'][field]=False
        with pytest.raises(ValueError):pub.validate_ext2(changed,COMMIT)
    changed=copy.deepcopy(result);changed['cases'].pop()
    with pytest.raises(ValueError):pub.validate_ext2(changed,COMMIT)
    changed=copy.deepcopy(result);changed['cases'][0]['ok']=False
    with pytest.raises(ValueError):pub.validate_ext2(changed,COMMIT)

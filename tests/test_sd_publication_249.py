"""Reject cross-version, cross-architecture and stale-worker publication evidence."""
import copy
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import publish_firmware_249 as pub

COMMIT='1'*40
CODE='2'*64

def native():
    return {'ok':True,'os':'Windows','architecture':'AMD64','firmware_version':'2.49','source_commit':COMMIT,'source_dirty':False,
        'tests':{'tests':1,'failures':0,'errors':0,'skipped':0},'test_files':sorted(pub.REQUIRED_NATIVE_TESTS),'runtime_build':{'code_sha256':CODE},
        'sd':{'sha256':pub.BIN_SHA,'format_version':7},'camera_io':False,'hardware_acceptance':'pending'}

def test_native_requires_actual_platform_version_source_and_worker():
    result=native();pub.validate_native(result,'Windows',COMMIT,CODE)
    for field,value in [('architecture','ARM64'),('os','Darwin'),('source_commit','3'*40),('firmware_version','2.48'),('camera_io',True),('hardware_acceptance','complete'),('source_dirty',True)]:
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
    result={'ok':True,'version':'2.49','source_commit':COMMIT,'source_dirty':False,'camera_io':False,'hardware_acceptance':'pending',
        'reconstruction':{'2.49':{'ok':True,'sha256':pub.TARGET_SHA,'bytes':pub.TARGET_SIZE}},
        'extraction':{'2.49':{'dat_sha256':pub.TARGET_SHA}},
        'content_audit':{'ok':True,'n8_byte_identical':True,'changed_n15_files':3,'compiled_worker':{'code_sha256':CODE}},
        'runtime_code_sha256':CODE,'regression':{'test_files':sorted(pub.REQUIRED_NATIVE_TESTS),'tests':{'tests':1,'failures':0,'errors':0,'skipped':0}}}
    pub.validate_preflight(result,COMMIT,CODE)
    for field,value in [('version','2.48'),('source_commit','3'*40),('runtime_code_sha256','3'*64)]:
        changed=copy.deepcopy(result);changed[field]=value
        with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['content_audit']['n8_byte_identical']=False
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['reconstruction']['2.49']['sha256']='0'*64
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)

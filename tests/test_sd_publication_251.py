"""Reject cross-version, cross-architecture and stale-worker publication evidence."""
import copy
import json
from pathlib import Path
import struct
import subprocess
import sys
import zipfile
import zlib
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import publish_firmware_251 as pub
from test_sd_runtime import compiled,synthetic,changed_bin
from tools.sd_lut.runtime.emulate import Machine,elf_languages
from tools.sd_lut.diagnostics import parse as parse_diagnostic,NOT_REACHED

COMMIT='1'*40
CODE='2'*64

@pytest.fixture(autouse=True)
def diagnostic_contract(monkeypatch):
    # This tests the publication validator. Real executable case names are
    # pinned separately after the diagnostic implementation is reviewed.
    monkeypatch.setattr(pub,'DIAGNOSTIC_CASES',frozenset({'success','log_write_failure'}))

def diagnostics():
    return {'schema':pub.DIAGNOSTIC_SCHEMA,'ok':True,'code_sha256':CODE,
        'source_appFw_sha256':pub.PREVIOUS_AP_SHA,'record_bytes':256,
        'camera_io':False,'crc_acceleration':False,'hardware_acceptance':'pending',
        'cases':[{'name':name,'ok':True} for name in sorted(pub.DIAGNOSTIC_CASES)]}

def previous_compatibility():
    return {'schema':'a7cr-250-251-journal-compatibility-v1','ok':True,
        'worker_code_sha256':CODE,'legacy_250_elf_sha256':pub.PREVIOUS_ELF_SHA,
        'legacy_250_code_sha256':pub.PREVIOUS_CODE_SHA,'source_appFw_sha256':pub.PREVIOUS_AP_SHA,
        'case_count':5,'camera_io':False,'crc_acceleration':False,'hardware_acceptance':'pending',
        'legacy_code_matches_published_AP':True,'legacy_recompiled':False,
        'cases':[{'name':name,'ok':True} for name in sorted(pub.PREVIOUS_COMPATIBILITY_CASES)]}

def native():
    return {'ok':True,'os':'Windows','architecture':'AMD64','firmware_version':'2.51','source_commit':COMMIT,'source_dirty':False,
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
    result={'ok':True,'version':'2.51','source_commit':COMMIT,'source_dirty':False,'camera_io':False,'hardware_acceptance':'pending',
        'reconstruction':{'2.51':{'ok':True,'sha256':pub.TARGET_SHA,'bytes':pub.TARGET_SIZE}},
        'extraction':{'2.51':{'dat_sha256':pub.TARGET_SHA}},
        'content_audit':{'ok':True,'n8_byte_identical':True,'changed_n15_files':1,'default_71_resources_byte_identical':True,'n15_outside_mapped_AP_patches_byte_identical':True,'target_appFw_sha256':'4'*64,'compiled_worker':{'code_sha256':CODE},
            'base_version':'2.50','base_appFw_sha256':'a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e','reproduced_AP_byte_exact':True,'old_250_worker_byte_identical':True,
            'previous_250_worker':{'elf_sha256':pub.PREVIOUS_ELF_SHA,'code_sha256':pub.PREVIOUS_CODE_SHA,
                'appFw_sha256':pub.PREVIOUS_AP_SHA,'published_AP_byte_exact':True,'recompiled':False},
            'legacy_249_worker':{'published_AP_byte_exact':True,'recompiled':False,
                'elf_sha256':'02faef48aab8f43da2ada55626a9a26bc85acf9fe3c9af00b6dc260b89b2ce9a',
                'code_sha256':'3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0',
                'plaintext_sha256':'a0c448f5da73e3986965a6e1669bf7155f4995d87c3f0f3cb80760af5b3e25ad',
                'appFw_sha256':'e7e57c6980ded8749e7d96db3ede30437d54fa0d26c2b1f1b104ba24232d4768'}},
        'diagnostics_validation':diagnostics(),
        'previous_250_compatibility':previous_compatibility(),
        'ext2':ext2(),'runtime_code_sha256':CODE,'runtime_case_count':33,
        'runtime_source_appFw_sha256':pub.PREVIOUS_AP_SHA,'runtime_crc_acceleration':False,
        'legacy_249_binding':{'journal_compatibility_cases':5,'elf_sha256':'02faef48aab8f43da2ada55626a9a26bc85acf9fe3c9af00b6dc260b89b2ce9a','published_249_code_sha256':'3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0'},
        'runtime_target_binding':{'worker_byte_match':True,'all_71_default_files_match':True,'ap_sha256':'4'*64},
        'regression':{'test_files':sorted(pub.REQUIRED_NATIVE_TESTS),'test_count_source':pub.COUNT_SOURCE,'tests':{'tests':1,'failures':0,'errors':0,'skipped':0}}}
    pub.validate_preflight(result,COMMIT,CODE)
    for field,value in [('version','2.48'),('source_commit','3'*40),('runtime_code_sha256','3'*64)]:
        changed=copy.deepcopy(result);changed[field]=value
        with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['content_audit']['n8_byte_identical']=False
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['reconstruction']['2.51']['sha256']='0'*64
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['content_audit']['default_71_resources_byte_identical']=False
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['runtime_case_count']=13
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['runtime_source_appFw_sha256']='0'*64
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['runtime_crc_acceleration']=True
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    for field,value in [('base_version','2.49'),('base_appFw_sha256','0'*64),('reproduced_AP_byte_exact',False),('old_250_worker_byte_identical',False)]:
        changed=copy.deepcopy(result);changed['content_audit'][field]=value
        with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    for field,value in [('published_AP_byte_exact',False),('recompiled',True),('plaintext_sha256','0'*64),('appFw_sha256','0'*64)]:
        changed=copy.deepcopy(result);changed['content_audit']['legacy_249_worker'][field]=value
        with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['diagnostics_validation']['code_sha256']='0'*64
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['previous_250_compatibility']['worker_code_sha256']='0'*64
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)
    changed=copy.deepcopy(result);changed['content_audit']['previous_250_worker']['published_AP_byte_exact']=False
    with pytest.raises(ValueError):pub.validate_preflight(changed,COMMIT,CODE)

def test_diagnostics_require_same_worker_all_named_cases_and_correct_scope(monkeypatch):
    result=diagnostics();pub.validate_diagnostics(result,CODE)
    for field,value in [('schema','unknown'),('ok',False),('code_sha256','3'*64),
                        ('source_appFw_sha256','3'*64),('record_bytes',32),
                        ('camera_io',True),('crc_acceleration',True),('hardware_acceptance','complete')]:
        changed=copy.deepcopy(result);changed[field]=value
        with pytest.raises(ValueError):pub.validate_diagnostics(changed,CODE)
    changed=copy.deepcopy(result);changed['cases'].pop()
    with pytest.raises(ValueError):pub.validate_diagnostics(changed,CODE)
    changed=copy.deepcopy(result);changed['cases'][1]=copy.deepcopy(changed['cases'][0])
    with pytest.raises(ValueError):pub.validate_diagnostics(changed,CODE)
    changed=copy.deepcopy(result);changed['cases'][0]['ok']=False
    with pytest.raises(ValueError):pub.validate_diagnostics(changed,CODE)
    monkeypatch.setattr(pub,'DIAGNOSTIC_CASES',frozenset())
    with pytest.raises(ValueError,match='not been finalized'):pub.validate_diagnostics(result,CODE)

def test_previous_compatibility_binds_both_executables_all_cases_and_scope():
    result=previous_compatibility();pub.validate_previous_compatibility(result,CODE)
    for field,value in [('schema','unknown'),('ok',False),('worker_code_sha256','3'*64),
                        ('legacy_250_elf_sha256','3'*64),('legacy_250_code_sha256','3'*64),
                        ('source_appFw_sha256','3'*64),('case_count',4),('camera_io',True),
                        ('crc_acceleration',True),('hardware_acceptance','complete'),
                        ('legacy_code_matches_published_AP',False),('legacy_recompiled',True)]:
        changed=copy.deepcopy(result);changed[field]=value
        with pytest.raises(ValueError):pub.validate_previous_compatibility(changed,CODE)
    changed=copy.deepcopy(result);changed['cases'].pop()
    with pytest.raises(ValueError):pub.validate_previous_compatibility(changed,CODE)
    changed=copy.deepcopy(result);changed['cases'][1]=copy.deepcopy(changed['cases'][0])
    with pytest.raises(ValueError):pub.validate_previous_compatibility(changed,CODE)
    changed=copy.deepcopy(result);changed['cases'][0]['ok']=False
    with pytest.raises(ValueError):pub.validate_previous_compatibility(changed,CODE)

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

def test_companion_keeps_decoder_import_tree_and_hashes_every_file(tmp_path,monkeypatch):
    source=tmp_path/'source';release=tmp_path/'release';release.mkdir()
    (release/'A7CR6.BIN').write_bytes(b'fixture-bin')
    (release/'FIRMWARE-USAGE.zh-CN.md').write_text('usage',encoding='utf-8')
    for relative in pub.COMPANION_TOOLS:
        path=source/relative;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('# '+relative+'\n',encoding='utf-8')
    monkeypatch.setattr(pub,'ROOT',source)
    folder=tmp_path/'companion';pub.package_companion(folder,release)
    with zipfile.ZipFile(release/'A7CR-2.51-SD-companion.zip') as archive:
        assert set(archive.namelist())=={'A7CR6.BIN','README.zh-CN.md','SHA256SUMS.txt',*pub.COMPANION_TOOLS}
        hashes=archive.read('SHA256SUMS.txt').decode().splitlines()
        assert len(hashes)==2+len(pub.COMPANION_TOOLS)
        for line in hashes:
            expected,relative=line.split('  ',1)
            assert expected==pub.digest(folder/relative)
            assert archive.read(relative)==(folder/relative).read_bytes()
    with pytest.raises(FileExistsError):pub.package_companion(folder,release)

def test_unpinned_dat_cannot_reach_publication_api(tmp_path,monkeypatch):
    monkeypatch.setattr(pub,'TARGET_SHA','')
    def forbidden(*args,**kwargs):raise AssertionError('Publication API must not run for an unpinned DAT')
    monkeypatch.setattr(pub,'api',forbidden)
    with pytest.raises(ValueError,match='not been pinned'):
        pub.main(tmp_path/'output',tmp_path/'preflight')

def test_extracted_companion_decoder_runs_with_bin_from_unrelated_directory(tmp_path):
    """The shipped import tree works independently of the research checkout."""
    release=tmp_path/'release';release.mkdir()
    data=(pub.ROOT/'research/sd-lut/2.50/sd/A7CR6.BIN').read_bytes()
    (release/'A7CR6.BIN').write_bytes(data)
    (release/'FIRMWARE-USAGE.zh-CN.md').write_text('offline test guide',encoding='utf-8')
    pub.package_companion(tmp_path/'companion',release)
    extracted=tmp_path/'extracted'
    with zipfile.ZipFile(release/'A7CR-2.51-SD-companion.zip') as archive:
        archive.extractall(extracted)
    record=bytearray(256);record[:8]=b'A7CSDG01'
    for offset,value in {8:1,12:256,16:0x251,20:7,36:0x7fffffff,40:0x7fffffff,
                         44:0xffffffff,48:0xffffffff,56:7,60:len(data),64:zlib.crc32(data),
                         68:ord('A'),208:0x7fffffff,212:0x7fffffff}.items():
        struct.pack_into('<I',record,offset,value)
    struct.pack_into('<QQ',record,112,0xc11,0xc11)
    for stage in range(18):
        struct.pack_into('<I',record,128+stage*4,0 if stage in (0,1,2,3,4,17) else 0x7fffffff)
    struct.pack_into('<I',record,252,zlib.crc32(record[:252]))
    log=tmp_path/'A7CRSYN.LOG';log.write_bytes(record)
    process=subprocess.run([sys.executable,'-I',str(extracted/'scripts/inspect_sd_diagnostics.py'),
                            str(log),'--bin',str(extracted/'A7CR6.BIN')],
                           cwd=tmp_path,capture_output=True,text=True)
    assert process.returncode==0,process.stderr+process.stdout
    report=json.loads(process.stdout)
    assert report['record_valid'] is True and report['transaction_ok'] is True
    assert report['bin_comparison']['matches'] is True
    assert report['bin_comparison']['local_sha256']==pub.BIN_SHA

def test_executable_log_bin_identity_and_reported_capacity_are_exact(compiled):
    """A wrong reported budget must fail at its own claimed admission boundary."""
    elf,core,_=compiled;languages=elf_languages(elf);_,files=synthetic(languages)
    data=changed_bin(7);before={p:f.data for p,f in files.items()}
    expected={p:core.transform(p,b,data) for p,b in before.items()}
    m=Machine(elf,languages,files,data,accelerate_crc=False,free_blocks=40000,free_inodes=1000)
    result=m.run();assert result['status']==0
    d=parse_diagnostic(m.files['/tmp/jiritsu/a7cr.sd-diagnostic'].data)
    assert d['bin']=={'validated':True,'format_version':7,'size':len(data),
                     'whole_crc32':f'{zlib.crc32(data):08x}','drive':'A'}
    assert d['changed_targets']==result['changed']==71
    assert d['mount']=={'known':True,'original_flags':0xc11,'final_flags':0xc11}
    assert [s['result'] for s in d['stages']]==[0]*15+[NOT_REACHED,0,0]
    capacity=d['capacity'];assert capacity['free_blocks']==40000 and capacity['free_inodes']==1000
    need=capacity['required_blocks'];inodes=capacity['required_inodes']
    assert 0<need<40000 and 0<inodes<1000
    for blocks,available_inodes,status in [(need,1000,0),(need-1,1000,-190),(need,inodes-1,-190)]:
        attempt=Machine(elf,languages,files,data,accelerate_crc=False,
                        free_blocks=blocks,free_inodes=available_inodes)
        actual=attempt.run();assert actual['status']==status
        log=parse_diagnostic(attempt.files['/tmp/jiritsu/a7cr.sd-diagnostic'].data)
        assert log['capacity']['required_blocks']==need and log['capacity']['required_inodes']==inodes
        assert log['final_status']==status
        assert {p:attempt.files[p].data for p in files}==(expected if status==0 else before)
        if status:
            assert log['first_failure']['stage']=='space_before'
            assert not any(e['op']=='pwrite' and e['path'].startswith('/cp/') for e in attempt.events)

def test_executable_image_failure_reports_exact_target_and_restores_all_resources(compiled):
    elf,_,_=compiled;languages=elf_languages(elf);_,files=synthetic(languages)
    before={p:f.data for p,f in files.items()};fired=[]
    def fail_image01(m,e):
        if e['op']=='rename' and e['path'].endswith('image_01_32_IPSX.uxc.a7s2-stage'):
            fired.append(e);return -5
    m=Machine(elf,languages,files,changed_bin(7),accelerate_crc=False,fault=fail_image01)
    assert m.run()['status']==-148 and len(fired)==1
    d=parse_diagnostic(m.files['/tmp/jiritsu/a7cr.sd-diagnostic'].data)
    assert d['first_failure']=={'stage_id':11,'stage':'commit_files','result':-148,
        'target':{'index':69,'kind':'image_bank','path':'/usr/share/app/image_01_32_IPSX.uxc'}}
    assert d['primary_status']==-148 and d['rollback_status']==0
    assert {p:m.files[p].data for p in files}==before
    assert not any('.a7s2-' in p or '.a7cr-sync2' in p for p in m.files)

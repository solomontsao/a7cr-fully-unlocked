"""Release-gate regression checks. Synthetic archives are never native evidence."""
from pathlib import Path
import hashlib
import json
import sys
import zipfile
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from bin_studio_release import (VERSION, included_source, junit_result, nsis_manifests,
                               nsis_literal, zip_files)
from publish_bin_studio import safe_members, unpack_distribution, inspect_native, inspect_native_payload, publish


@pytest.mark.parametrize('condition', ['accepted', 'missing', 'duplicate', 'published', 'changed_id', 'changed_tag'])
def test_publisher_resolves_only_the_new_draft_by_id(monkeypatch, condition):
    import publish_bin_studio as module
    from bin_studio_release import TAG
    item = {'id': 91, 'tag_name': TAG, 'draft': True, 'prerelease': True}
    collection = [dict(item)]
    detail = dict(item)
    if condition == 'missing': collection = []
    if condition == 'duplicate': collection.append(dict(item, id=92))
    if condition == 'published': collection[0]['draft'] = False
    if condition == 'changed_id': detail['id'] = 92
    if condition == 'changed_tag': detail['tag_name'] = 'another-tag'
    calls = []
    def fake_api(endpoint, *args):
        calls.append(endpoint)
        assert not args and not endpoint.startswith('releases/tags/')
        if endpoint == 'releases?per_page=100': return collection
        assert endpoint == 'releases/91'
        return detail
    monkeypatch.setattr(module, 'api', fake_api)
    if condition == 'accepted':
        assert module.created_draft() == item
        assert calls == ['releases?per_page=100', 'releases/91']
    else:
        with pytest.raises(ValueError): module.created_draft()


def test_source_manifest_includes_both_workflows_and_excludes_firmware():
    assert included_source('.github/workflows/bin-studio.yml')
    assert included_source('.github/workflows/publish-bin-studio.yml')
    assert included_source('bin_studio/examples/synthetic.cube')
    assert included_source('tools/native_recipe/assets/parameter0.json')
    assert included_source('tools/sd_lut/native_bin.py')
    assert included_source('tools/sd_lut/cli.py')
    assert included_source('scripts/inspect_sd_lut.py')
    assert included_source('docs/NATIVE-CONTRACT-MIGRATION.zh-CN.md')
    assert included_source('docs/validation/bin-studio/worker_replay.py')
    assert not included_source('engine/device.py')
    assert not included_source('research/sd-lut/2.51/BODYDATA.DAT')


@pytest.mark.parametrize('changed', [None, 'binary', 'project', 'inactive'])
def test_frozen_native_evidence_requires_exact_active_project(tmp_path, changed):
    from bin_studio.project import Project
    from tools.native_recipe.schema import neutral_recipe
    from verify_bin_studio_package import verify_native_outputs
    project = Project.new_neutral()
    recipe = neutral_recipe()
    recipe['matrix'][0][2][0] += 7
    project.apply_native_recipe(2, recipe, residual_table=bytes([9]) * 1215)
    if changed == 'inactive':
        project.clear_native_recipe(2)
    binary = tmp_path / 'native-A7CR6.BIN'
    binary.write_bytes(project.to_bin(format_version=8))
    if changed == 'project':
        project.set_strength(2, .5)
    project.save(tmp_path / 'native-project.a7crproject')
    if changed == 'binary':
        damaged = bytearray(binary.read_bytes()); damaged[-1] ^= 1
        binary.write_bytes(damaged)
    if changed:
        with pytest.raises(ValueError):
            verify_native_outputs(tmp_path)
    else:
        result = verify_native_outputs(tmp_path)
        assert result['native_export_format'] == 8
        assert result['native_export_bytes'] == 191452
        assert result['native_active_mask'] == 4
        assert result['native_project_roundtrip_byte_exact'] is True
        assert result['native_legacy_downgrade_rejected'] is True


@pytest.mark.parametrize('alteration', [None, 'empty_project', 'short_bin', 'other_project', 'claimed_mask'])
def test_publisher_reparses_native_bytes_even_when_reported_hash_matches(tmp_path, alteration):
    from bin_studio.project import Project
    from tools.native_recipe.schema import neutral_recipe
    project = Project.new_neutral()
    project.apply_native_recipe(0, neutral_recipe(), residual_table=bytes([3]) * 1215)
    binary = project.to_bin(format_version=8)
    path = tmp_path / 'project.a7crproject'
    if alteration == 'other_project':
        project.set_strength(0, .5)
    project.save(path)
    project_bytes = b'{}' if alteration == 'empty_project' else path.read_bytes()
    if alteration == 'short_bin':
        binary = b'fake' * 10
    frozen = {'native_active_mask': 2 if alteration == 'claimed_mask' else 1,
              'native_export_sha256': hashlib.sha256(binary).hexdigest()}
    archive = tmp_path / 'validation.zip'
    prefix = 'package/frozen/中文 self-test output/'
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr(prefix + 'native-A7CR6.BIN', binary)
        z.writestr(prefix + 'native-project.a7crproject', project_bytes)
    with zipfile.ZipFile(archive) as z:
        if alteration:
            with pytest.raises(ValueError):
                inspect_native_payload(z, frozen)
        else:
            result = inspect_native_payload(z, frozen)
            assert result['independently_reparsed'] and result['project_roundtrip_byte_exact']
            assert result['legacy_export_rejected'] and result['active_mask'] == 1


@pytest.mark.parametrize('attrs', ['tests="0"', 'tests="1" failures="1"',
                                  'tests="1" errors="1"', 'tests="1" skipped="1"'])
def test_no_empty_failed_or_skipped_junit_can_pass(tmp_path, attrs):
    report = tmp_path / 'junit.xml'
    report.write_text(f'<testsuites><testsuite {attrs}><testcase name="synthetic"/></testsuite></testsuites>')
    with pytest.raises(ValueError): junit_result(report)


def test_junit_counts_are_read_not_hardcoded(tmp_path):
    report = tmp_path / 'junit.xml'
    report.write_text('<testsuites><testsuite tests="2" failures="0" errors="0" skipped="0">'
                      '<testcase name="a"/><testcase name="b"/></testsuite></testsuites>')
    assert junit_result(report) == dict(tests=2,failures=0,errors=0,skipped=0,xml_testcase_elements=2)


@pytest.mark.parametrize('member', ['../escape', '/absolute', 'a/../escape', 'a//normalized', 'a\\b'])
def test_publisher_rejects_unsafe_zip_names(tmp_path, member):
    path = tmp_path / 'input.zip'
    # On Windows ZipInfo normalizes backslashes during *construction*. Craft
    # raw central/local header bytes so this is actually a malicious input ZIP.
    recorded = 'a/b' if member == 'a\\b' else member
    with zipfile.ZipFile(path, 'w') as archive: archive.writestr(recorded, b'never executable')
    if member == 'a\\b':
        data = path.read_bytes()
        assert data.count(b'a/b') == 2
        path.write_bytes(data.replace(b'a/b', b'a\\b'))
    with zipfile.ZipFile(path) as archive:
        with pytest.raises(ValueError): safe_members(archive)


def test_publisher_rejects_archive_symlink(tmp_path):
    path = tmp_path / 'input.zip'; member = zipfile.ZipInfo('escape')
    member.create_system = 3; member.external_attr = 0o120777 << 16
    with zipfile.ZipFile(path, 'w') as archive: archive.writestr(member, '../../outside')
    with zipfile.ZipFile(path) as archive:
        with pytest.raises(ValueError): safe_members(archive)


def test_creator_never_overwrites_existing_archives(tmp_path):
    target=tmp_path/'result.zip'; original=b'already exists';target.write_bytes(original)
    source=tmp_path/'source.txt';source.write_text('test')
    with pytest.raises(FileExistsError):zip_files(target,[(source,'source.txt')])
    assert target.read_bytes()==original


def _distribution(tmp_path, *, corrupt=False, extra=False):
    prefix=f'A7CR-BIN-Studio-{VERSION}-macOS-arm64'
    files={prefix+'-validation.zip':b'synthetic validation',prefix+'.dmg':b'synthetic image',
           f'A7CR-BIN-Studio-{VERSION}-source.zip':b'synthetic source','BIN-STUDIO-USAGE.zh-CN.txt':b'usage'}
    sums=''.join(hashlib.sha256(v).hexdigest()+'  '+k+'\n' for k,v in files.items())
    if corrupt: files[prefix+'.dmg']=b'changed after manifest'
    if extra:files['unexpected']=b'not allowed'
    path=tmp_path/'distribution.zip'
    with zipfile.ZipFile(path,'w') as archive:
        for name,data in files.items():archive.writestr(name,data)
        archive.writestr('SHA256SUMS.txt',sums)
    return path


@pytest.mark.parametrize('corrupt,extra',[(True,False),(False,True)])
def test_distribution_rejects_tamper_or_unlisted_file(tmp_path,corrupt,extra):
    archive=_distribution(tmp_path,corrupt=corrupt,extra=extra)
    with pytest.raises(ValueError):unpack_distribution(archive,tmp_path/'out','macOS-arm64')


def test_validation_rejects_falsely_successful_skipped_tests(tmp_path):
    info={'source_commit':'a'*40,'source_dirty':False,'app_version':VERSION,
          'platform':'macOS-arm64','camera_io':False,'hardware_acceptance':'pending','ok':True}
    path=tmp_path/f'A7CR-BIN-Studio-{VERSION}-macOS-arm64-validation.zip'
    with zipfile.ZipFile(path,'w') as archive:
        archive.writestr('provenance.json',json.dumps(info))
        archive.writestr('result.json',json.dumps(info))
        archive.writestr('pytest.xml','<testsuites><testsuite tests="1" skipped="1">'
                                     '<testcase name="synthetic"/></testsuite></testsuites>')
    with pytest.raises(ValueError, match='failure or skip'):
        inspect_native(tmp_path,'macOS-arm64','a'*40,{})


def test_nsis_manifest_limits_removal_to_known_files(tmp_path):
    app=tmp_path/'app';app.mkdir();internal=app/'_internal';internal.mkdir()
    (app/'A7CR BIN Studio.exe').write_bytes(b'test payload')
    (internal/'price$note.txt').write_text('test')
    install,remove=nsis_manifests(app,tmp_path)
    text=remove.read_text(encoding='utf-8-sig')
    lines = text.splitlines()
    assert set(lines[:-1]) == {'Delete "$INSTDIR\\A7CR BIN Studio.exe"',
        'Delete "$INSTDIR\\_internal\\price$$note.txt"'}
    assert len(lines) == 3 and lines[-1] == 'RMDir "$INSTDIR\\_internal"'
    # Platform-dependent Path ordering may reorder the two files, but every
    # exact file target must be deleted before the enclosing directory.
    assert 'price$$note.txt' in install.read_text(encoding='utf-8-sig')
    assert nsis_literal('a"$b')=='a$\\"$$b'
    with pytest.raises(ValueError):nsis_literal('a\nb')


def test_publication_names_alone_do_not_count_as_reviews(tmp_path,monkeypatch):
    monkeypatch.setenv('GITHUB_REPOSITORY','solomontsao/a7cr-fully-unlocked')
    request=tmp_path/'request.json'
    request.write_text(json.dumps({'schema':'a7cr-bin-studio-publication-request-v1',
        'version':VERSION,'tag':'bin-studio-v'+VERSION,'source_commit':'a'*40,
        'build_run_id':123,'reviewers':['one','two','three'],'artifacts':{}}))
    with pytest.raises(ValueError,match='bound review record'):
        publish(request,tmp_path/'output')
    assert not (tmp_path/'output').exists()


def _identity_probe_fixture(tmp_path,monkeypatch,overrides=None):
    """Mock the process transport only; do not label this a native signature test."""
    from types import SimpleNamespace
    import verify_bin_studio_package as package
    system=tmp_path/'Windows';shell=system/'System32/WindowsPowerShell/v1.0/powershell.exe'
    shell.parent.mkdir(parents=True);shell.write_bytes(b'synthetic system-shell placeholder')
    executable=tmp_path/'app.exe';executable.write_bytes(b'synthetic application placeholder')
    monkeypatch.setenv('SystemRoot',str(system))
    monkeypatch.setenv('PSMODULEPATH','incompatible PowerShell 7 modules')
    monkeypatch.setenv('WinPSModulePath','inherited parent module path')
    report=dict(file_version=VERSION,product_name='A7CR BIN Studio',authenticode_status='NotSigned',
                signer_present=False,powershell_version='5.1.20348.0',powershell_home=str(shell.parent),
                security_module_name='Microsoft.PowerShell.Security',process_execution_policy='Bypass')
    report.update(overrides or {})
    calls=[]
    def captured(argv,evidence,name,*,env):
        calls.append((argv,env));return SimpleNamespace(stdout=json.dumps(report).encode())
    monkeypatch.setattr(package,'command',captured)
    return package,executable,shell,calls


def test_windows_identity_isolates_system_powershell_without_mutating_parent(tmp_path,monkeypatch):
    import os
    package,executable,shell,calls=_identity_probe_fixture(tmp_path,monkeypatch)
    result=package.windows_identity(executable,tmp_path/'evidence','application')
    argv,environment=calls[0]
    assert argv[0]==shell
    assert argv[1:6]==['-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-Command']
    assert not any(k.casefold() in ('psmodulepath','winpsmodulepath') for k in environment)
    assert os.environ['PSMODULEPATH']=='incompatible PowerShell 7 modules'
    assert environment['BINSTUDIO_VERIFY_EXE']==str(executable.resolve())
    assert result['authenticode_status']=='NotSigned'
    assert (tmp_path/'evidence/application-identity-environment.json').is_file()


@pytest.mark.parametrize('changed',[
    {'file_version':'0.0.0'}, {'authenticode_status':'UnknownError'},
    {'signer_present':True}, {'powershell_version':'7.5.0'},
    {'security_module_name':'unexpected module'}, {'process_execution_policy':'Undefined'}])
def test_windows_identity_never_turns_bad_probe_into_unsigned_success(tmp_path,monkeypatch,changed):
    package,executable,shell,calls=_identity_probe_fixture(tmp_path,monkeypatch,changed)
    with pytest.raises(ValueError):package.windows_identity(executable,tmp_path/'evidence','application')


def test_windows_identity_module_error_propagates(tmp_path,monkeypatch):
    package,executable,shell,calls=_identity_probe_fixture(tmp_path,monkeypatch)
    def module_error(*args,**kwargs):raise RuntimeError('native module import failed')
    monkeypatch.setattr(package,'command',module_error)
    with pytest.raises(RuntimeError,match='module import failed'):
        package.windows_identity(executable,tmp_path/'evidence','application')


def test_portable_guides_have_identical_utf8_lf_bytes_on_both_host_defaults(tmp_path,monkeypatch):
    import build_bin_studio as builder
    source=tmp_path/'source';(source/'docs').mkdir(parents=True)
    text='使用说明\n第一行\n[关联说明](OTHER.zh-CN.md)\n\n最后一行\n'
    # Use raw bytes for source fixtures so only the actual bundling writes are
    # affected by the simulated platform default below.
    for name in builder.DOCS:(source/'docs'/name).write_bytes(text.encode('utf-8'))
    monkeypatch.setattr(builder,'ROOT',source)
    original=Path.write_text
    outputs=[]
    for host_default in ('\n','\r\n'):
        def platform_write(path,data,encoding=None,errors=None,newline=None):
            return original(path,data,encoding=encoding,errors=errors,
                            newline=host_default if newline is None else newline)
        monkeypatch.setattr(Path,'write_text',platform_write)
        destination=tmp_path/('lf-host' if host_default=='\n' else 'crlf-host')
        result=builder.write_portable_docs(destination)
        assert result==destination
        expected=text.replace('OTHER.zh-CN.md',
            f'https://github.com/solomontsao/a7cr-fully-unlocked/blob/bin-studio-v{VERSION}/docs/OTHER.zh-CN.md').encode('utf-8')
        content={}
        for name in builder.DOCS:
            md=(result/name).read_bytes();txt=(result/name.replace('.md','.txt')).read_bytes()
            assert md==expected
            assert txt==b'\xef\xbb\xbf'+expected
            assert b'\r' not in md and b'\r' not in txt
            content[name]=md;content[name+'.txt']=txt
        outputs.append(content)
    assert outputs[0]==outputs[1]

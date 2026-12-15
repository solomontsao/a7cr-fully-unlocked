"""Publish reviewed native BIN Studio artifacts; no rebuilding, tag moves or asset overwrite."""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from bin_studio_release import (APP_NAME, VERSION, TAG, REPOSITORY, ROOT, REQUIRED_GUI_CHECKS,
                               digest, require, save, included_source)

sys.path.insert(0, str(ROOT))


def api(path, *args):
    return json.loads(subprocess.check_output(['gh','api',f'repos/{REPOSITORY}/'+path,*args]))


def safe_members(archive, *, top_level=False):
    names = archive.namelist()
    require(len(names) == len(set(names)), 'Duplicate archive member')
    for entry in archive.infolist():
        p = PurePosixPath(entry.filename)
        require(entry.orig_filename == entry.filename and entry.filename == p.as_posix()
                and not p.is_absolute() and '..' not in p.parts and '\\' not in entry.filename
                and (not top_level or len(p.parts) == 1)
                and (entry.external_attr >> 16 & 0o170000) != 0o120000,
                'Unsafe or normalized archive member')
    return set(names)


def unpack_distribution(archive, output, label):
    prefix = f'A7CR-BIN-Studio-{VERSION}-{label}'
    expected = {prefix+'-validation.zip',f'A7CR-BIN-Studio-{VERSION}-source.zip',
                'BIN-STUDIO-USAGE.zh-CN.txt','SHA256SUMS.txt'}
    expected |= {prefix+'.dmg'} if label == 'macOS-arm64' else {prefix+'-portable.zip',prefix+'-Setup.exe'}
    output.mkdir()
    with zipfile.ZipFile(archive) as z:
        require(safe_members(z,top_level=True) == expected and z.testzip() is None, 'Distribution contents differ')
        z.extractall(output)
    checksums = {}
    for line in (output/'SHA256SUMS.txt').read_text().splitlines():
        match = re.fullmatch(r'([0-9a-f]{64})  ([^/\\]+)',line)
        require(match is not None and match[2] not in checksums, 'Invalid checksum entry')
        checksums[match[2]] = match[1]
    require(set(checksums) == expected-{'SHA256SUMS.txt'}, 'Incomplete checksum file')
    for name, sha in checksums.items(): require(digest(output/name) == sha, 'Distribution digest differs: '+name)
    return checksums


def inspect_native_payload(archive, frozen, *, prefix='package/frozen/中文 self-test output/'):
    """Reparse archive bytes independently of its self-reported success fields.

    Uses only standard-library project/codec modules, including on the Linux
    publication runner. Valid artifact provenance remains a separate gate.
    """
    from bin_studio.project import Project, MAX_PROJECT_BYTES
    from tools.sd_lut.native_bin import NativeBIN, FILE_SIZE
    binary_name = prefix + 'native-A7CR6.BIN'
    project_name = prefix + 'native-project.a7crproject'
    require(archive.getinfo(binary_name).file_size == FILE_SIZE
            and 0 < archive.getinfo(project_name).file_size <= MAX_PROJECT_BYTES,
            'Native archive payload sizes differ from the supported formats')
    binary, project_bytes = archive.read(binary_name), archive.read(project_name)
    parsed = NativeBIN.parse(binary)
    require(parsed.native_contract == 1 and parsed.active_mask != 0 and parsed.active_mask == frozen['native_active_mask']
            and hashlib.sha256(binary).hexdigest() == frozen['native_export_sha256'],
            'Native archive BIN differs from the frozen output identity')
    project = Project._from_project_bytes(project_bytes)
    require(project.to_bin(format_version=8) == binary,
            'Native archive project cannot recreate the exact BIN')
    try:
        project.to_bin(format_version=7)
    except ValueError:
        pass
    else:
        raise ValueError('Native archive project silently permits legacy export')
    return {'independently_reparsed': True, 'bytes': len(binary), 'active_mask': parsed.active_mask,
            'bin_sha256': hashlib.sha256(binary).hexdigest(),
            'project_sha256': hashlib.sha256(project_bytes).hexdigest(),
            'project_roundtrip_byte_exact': True, 'legacy_export_rejected': True}


def inspect_absolute_payload(archive, frozen, *, prefix='package/frozen/中文 self-test output/'):
    """Validate revision 2 from archive bytes, with no Qt or native package import."""
    from bin_studio.project import Project, MAX_PROJECT_BYTES
    from tools.sd_lut.native_bin import NativeBIN, FILE_SIZE, migrate_native_contract
    def read(name, limit, exact=False):
        size = archive.getinfo(prefix+name).file_size
        require(size == limit if exact else 0 < size <= limit,
                'Absolute archive payload size differs: '+name)
        return archive.read(prefix+name)
    original = read('native-A7CR6.BIN', FILE_SIZE, True)
    expected, receipt = migrate_native_contract(original)
    binary = read('absolute-A7CR6.BIN', FILE_SIZE, True)
    require(binary == expected, 'Absolute archive BIN is not the exact explicit revision 1 migration')
    require(json.loads(read('native-migration.json', 65536)) == receipt,
            'Absolute archive migration receipt differs from the actual BINs')
    project_bytes = read('absolute-project.a7crproject', MAX_PROJECT_BYTES)
    project = Project._from_project_bytes(project_bytes)
    previous = Project._from_project_bytes(read('native-project.a7crproject', MAX_PROJECT_BYTES))
    previous.migrate_native_contract()
    require(project.native_contract == 2 and project.to_bin() == binary and project.slots == previous.slots,
            'Absolute archive project changed its contract, base targets, assets or strength')
    require(project.slots[0]['base_native_recipe'] is not None,
            'Absolute archive lacks its native strength target')
    endpoints = {}
    for label, strength in (('reset', 0), ('full', 1)):
        changed = copy.deepcopy(project)
        changed.set_strength(0, strength)
        raw = read('absolute-'+label+'-A7CR6.BIN', FILE_SIZE, True)
        require(changed.to_bin() == raw and NativeBIN.parse(raw).native_contract == 2,
                'Absolute archive strength endpoint differs: '+label)
        if strength == 0:
            require(changed.slots[0]['native_recipe'] is None and changed.slots[0]['table'] == bytes(1215),
                    'Absolute archive zero strength failed to clear both components')
        else:
            require(NativeBIN.parse(raw).native_recipes[0] == project.slots[0]['base_native_recipe'],
                    'Absolute archive full strength differs from its imported native integers')
        for version in (6, 7):
            try:
                changed.to_bin(format_version=version)
            except ValueError:
                pass
            else:
                raise ValueError('Absolute archive project permits a legacy downgrade')
        endpoints[label] = hashlib.sha256(raw).hexdigest()
    binary_sha = hashlib.sha256(binary).hexdigest()
    require(frozen.get('absolute_native_contract') == 2
            and frozen.get('absolute_export_sha256') == binary_sha
            and frozen.get('absolute_endpoint_sha256') == endpoints
            and all(frozen.get(key) is True for key in ('absolute_migration_byte_exact',
                'absolute_project_roundtrip_byte_exact', 'absolute_strength_endpoints_verified',
                'absolute_legacy_downgrade_rejected'))
            and frozen.get('capability_descriptor_issued') is False,
            'Absolute archive identity differs from the frozen report')
    return {'independently_reparsed': True, 'native_contract': 2, 'bytes': len(binary),
            'bin_sha256': binary_sha, 'project_sha256': hashlib.sha256(project_bytes).hexdigest(),
            'migration_receipt_exact': True, 'project_roundtrip_byte_exact': True,
            'strength_endpoint_sha256': endpoints, 'legacy_downgrade_rejected': True,
            'capability_descriptor_issued': False}


def inspect_profile_payload(archive, frozen, *, prefix='package/frozen/中文 self-test output/'):
    """Validate migration from the actual frozen editor's absolute project."""
    from bin_studio.project import Project, MAX_PROJECT_BYTES
    from tools.sd_lut.native_bin import enable_profile21, FILE_SIZE
    def read(name, limit):
        require(0 < archive.getinfo(prefix+name).file_size <= limit,
                'Profile archive size differs: ' + name)
        return archive.read(prefix+name)
    old = Project._from_project_bytes(read('absolute-project.a7crproject', MAX_PROJECT_BYTES))
    current = Project._from_project_bytes(read('profile-project.a7crproject', MAX_PROJECT_BYTES))
    data = read('profile-A7CR6.BIN', FILE_SIZE)
    expected, _ = enable_profile21(read('absolute-A7CR6.BIN', FILE_SIZE))
    old.migrate_native_contract(profile21=True)
    digest_value = hashlib.sha256(data).hexdigest()
    require(data == expected == current.to_bin() and current.slots == old.slots
            and current.native_contract == 3 and frozen.get('profile21_migration_byte_exact') is True
            and frozen.get('profile21_export_sha256') == digest_value,
            'Revision 3 assets or recipe numbers changed during migration')
    return {'native_contract': 3, 'bin_sha256': digest_value, 'independently_reparsed': True}


def inspect_native(folder, label, commit, git_tree):
    prefix = f'A7CR-BIN-Studio-{VERSION}-{label}'
    with zipfile.ZipFile(folder/(prefix+'-validation.zip')) as z:
        names = safe_members(z); require(z.testzip() is None, 'Validation ZIP CRC differs')
        def record(name): return json.loads(z.read(name).decode('utf-8-sig'))
        provenance = record('provenance.json'); result = record('result.json')
        for item in (provenance,result):
            require(item['source_commit'] == commit and item['source_dirty'] is False
                    and item.get('app_version',item.get('version')) == VERSION
                    and item['platform'] == label and item['camera_io'] is False
                    and item['hardware_acceptance'] == 'pending', 'Native provenance differs')
        require(result['ok'] is True, 'Native build did not pass')
        tree = ET.fromstring(z.read('pytest.xml')); suites = list(tree.iter('testsuite'))
        require(suites and list(tree.iter('testcase')), 'Empty source test evidence')
        counts = {k:sum(int(s.get(k,'0')) for s in suites) for k in ('tests','failures','errors','skipped')}
        require(counts['tests']>0 and not any(counts[k] for k in ('failures','errors','skipped')), 'Native test failure or skip')
        require(counts['tests'] == len(list(tree.iter('testcase'))), 'JUnit testcase count differs')
        require(all(provenance['tests'][k] == counts[k] for k in counts), 'JUnit and provenance disagree')
        expected_tests = sorted(name for name in git_tree
                                if name.startswith('tests/test_bin') and name.endswith('.py'))
        modules = {str(case.get('classname', '')) for case in tree.iter('testcase')}
        require(expected_tests and provenance['test_files'] == expected_tests
                and all(any(value == Path(name).stem or value.startswith(Path(name).stem+'.')
                            or value == 'tests.'+Path(name).stem
                            or value.startswith('tests.'+Path(name).stem+'.') for value in modules)
                        for name in expected_tests)
                and all(provenance.get(key) is True for key in ('source_stable',
                    'source_test_scope_verified', 'external_pytest_plugins_disabled')),
                'Native source test scope or source stability is incomplete')
        package = record('package/result.json'); frozen = record('package/frozen/result.json')
        require(package['ok'] is True and package['source_commit'] == commit and package['source_dirty'] is False and package['platform']==label,
                'Actual frozen package evidence differs')
        require(frozen['ok'] is True and frozen['frozen'] is True
                and frozen['qt_platform'] == ('cocoa' if label == 'macOS-arm64' else 'windows')
                and REQUIRED_GUI_CHECKS <= set(frozen['gui_checks'])
                and all(x is True for x in frozen['gui_checks'].values())
                and frozen['project_roundtrip_byte_exact'] is True
                and frozen['existing_output_preserved'] is True and frozen['existing_output_exit_code'] == 2
                and frozen['empty_cwd_and_clean_environment'] is True
                and frozen['build_info']['source_commit']==commit and frozen['build_info']['app_version']==VERSION
                and frozen['build_info']['platform']==label and frozen['build_info']['source_dirty'] is False
                and frozen['export_format']==7 and frozen['export_bytes']==136026
                and frozen.get('native_export_format')==8 and frozen.get('native_export_bytes')==191452
                and type(frozen.get('native_active_mask')) is int and 0 < frozen['native_active_mask'] < 64
                and frozen.get('native_project_roundtrip_byte_exact') is True
                and frozen.get('native_legacy_downgrade_rejected') is True,
                'Actual native GUI, BIN or project checks are missing')
        require('package/frozen/中文 self-test output/gui.png' in names, 'Native GUI screenshot missing')
        native_path = 'package/frozen/中文 self-test output/native-A7CR6.BIN'
        native_project = 'package/frozen/中文 self-test output/native-project.a7crproject'
        require({native_path, native_project} <= names
                and hashlib.sha256(z.read(native_path)).hexdigest()==frozen.get('native_export_sha256'),
                'Frozen native files are missing or differ from the independently inspected BIN')
        native_payload = inspect_native_payload(z, frozen)
        absolute_payload = inspect_absolute_payload(z, frozen)
        profile_payload = inspect_profile_payload(z, frozen)
        if label == 'macOS-arm64':
            require(package['dmg_verified'] is True and package['dmg_application_byte_exact'] is True,
                    'Mounted DMG has not been compared with the tested application')
        else:
            installed=record('installer/result.json')
            require(installed['ok'] is True and installed['source_commit']==commit
                    and all(installed[k] is True for k in ('installed_payload_byte_exact','existing_destination_rejected',
                        'user_file_preserved','registry_and_shortcuts_removed','actual_uninstaller_process_waited',
                        'registered_installation_elsewhere_rejected','existing_installation_records_preserved')),
                    'Actual Windows installation or uninstallation failed')
            installed_frozen = record('installer/installed-frozen/result.json')
            require(installed['installed_frozen_workflow'] == installed_frozen
                    and all(installed_frozen.get(key) == frozen[key] for key in ('ok', 'frozen',
                        'qt_platform', 'build_info', 'gui_checks', 'project_roundtrip_byte_exact',
                        'existing_output_preserved', 'existing_output_exit_code',
                        'empty_cwd_and_clean_environment')),
                    'Installed frozen workflow differs from the verified package')
            installed_prefix = 'installer/installed-frozen/中文 self-test output/'
            require(inspect_native_payload(z, installed_frozen, prefix=installed_prefix) == native_payload
                    and inspect_absolute_payload(z, installed_frozen, prefix=installed_prefix) == absolute_payload
                    and inspect_profile_payload(z, installed_frozen, prefix=installed_prefix) == profile_payload,
                    'Installed native/absolute payloads differ from the portable package')
            package_files=record('package/package-manifest.json')
            with zipfile.ZipFile(folder/(prefix+'-portable.zip')) as portable:
                actual=safe_members(portable)
                require(actual=={APP_NAME+'/'+name for name in package_files}, 'Portable payload file set differs')
                for name,meta in package_files.items():
                    data=portable.read(APP_NAME+'/'+name)
                    require(meta['type']=='file' and len(data)==meta['bytes']
                            and hashlib.sha256(data).hexdigest()==meta['sha256'], 'Portable payload differs from native tested files')
        source_tree=provenance['source_tree']
        require(set(source_tree)=={name for name in git_tree if included_source(name)}, 'Incomplete source snapshot')
        with zipfile.ZipFile(folder/f'A7CR-BIN-Studio-{VERSION}-source.zip') as source:
            require(safe_members(source)=={'A7CR-BIN-Studio-source/'+n for n in source_tree}, 'Source archive file set differs')
            for name,meta in source_tree.items():
                data=source.read('A7CR-BIN-Studio-source/'+name)
                blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
                require(blob==git_tree[name]==meta['git_blob'] and hashlib.sha256(data).hexdigest()==meta['sha256'],
                        'Source archive differs from fixed Git commit: '+name)
    return {'source_tree':source_tree,'tests':counts,'pytest_summary':provenance['pytest_summary'],
            'native_payload_verification': native_payload,
            'absolute_payload_verification': absolute_payload,
            'profile_payload_verification': profile_payload,
            'test_files':provenance['test_files'],'package':package,'frozen':frozen}


def existing_identity(tag):
    release=api('releases/tags/'+tag)
    return {'tag_commit':api('git/ref/tags/'+tag)['object'], 'release_id':release['id'],
            'assets':[{k:a[k] for k in ('id','name','size','digest','state')} for a in release['assets']]}


def created_draft():
    # GitHub can return 404 for an unpublished release queried by tag.
    # Resolve the newly created draft through the authenticated collection,
    # then address its immutable ID; never select another tag or a public release.
    matches = [item for item in api('releases?per_page=100') if item['tag_name'] == TAG]
    require(len(matches) == 1 and matches[0]['draft'] is True,
            'Expected exactly one newly uploaded draft')
    draft = api(f'releases/{matches[0]["id"]}')
    require(draft['id'] == matches[0]['id'] and draft['tag_name'] == TAG
            and draft['draft'] is True and draft['prerelease'] is True,
            'Created draft identity changed')
    return draft


def publish(request, output):
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Wrong publication repository')
    review=json.loads(Path(request).read_text(encoding='utf-8'))
    require(review['schema']=='a7cr-bin-studio-publication-request-v1' and review['version']==VERSION
            and review['tag']==TAG, 'Publication request identity differs')
    commit=review['source_commit'];run_id=review['build_run_id']
    require(re.fullmatch('[0-9a-f]{40}',commit) and isinstance(run_id,int) and run_id>0, 'Invalid source/run')
    require(len(set(review['reviewers']))>=3 and all(isinstance(x,str) and x for x in review['reviewers']),
            'Record three independent reviews before publication')
    review_records = review.get('review_records', {})
    require(set(review_records) == set(review['reviewers']), 'Every reviewer needs a bound review record')
    reviews = {}
    for reviewer, item in review_records.items():
        path = Path(item['path'])
        require(not path.is_absolute() and '..' not in path.parts and path.suffix == '.json', 'Invalid review record path')
        source = ROOT / path
        require(source.resolve().is_relative_to(ROOT.resolve()) and source.is_file()
                and not source.is_symlink() and digest(source) == item['sha256'], 'Review record changed')
        record = json.loads(source.read_text(encoding='utf-8'))
        require(record.get('reviewer') == reviewer and record.get('source_commit') == commit
                and record.get('build_run_id') == run_id and record.get('ok') is True
                and record.get('artifacts') == review['artifacts'] and record.get('camera_io') is False
                and record.get('hardware_acceptance') == 'pending', 'Review did not accept these exact native artifacts')
        reviews[reviewer] = {'path':path.as_posix(), 'sha256':item['sha256'], 'record':record}
    run=api(f'actions/runs/{run_id}')
    require(run['head_sha']==commit and run['status']=='completed' and run['conclusion']=='success'
            and run['path']=='.github/workflows/bin-studio.yml', 'The exact native build run has not passed')
    jobs=api(f'actions/runs/{run_id}/jobs?per_page=100')['jobs']
    require({'macos','windows'}<={j['name'] for j in jobs if j['conclusion']=='success'}, 'Both native jobs must pass')
    git=api(f'git/trees/{commit}?recursive=1');require(git.get('truncated') is False,'Complete source tree required')
    git_tree={x['path']:x['sha'] for x in git['tree'] if x['type']=='blob'}
    for name, blob in git_tree.items():
        if not included_source(name): continue
        data = (ROOT / name).read_bytes()
        actual = hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
        require(actual == blob, 'Publication helper differs from native tested source: '+name)
    artifacts=api(f'actions/runs/{run_id}/artifacts?per_page=100')['artifacts']
    previous={tag:existing_identity(tag) for tag in ('firmware-v2.51','v1.1.0-rc4', 'bin-studio-v1.1.0-rc1', 'bin-studio-v1.1.0-rc2')}
    require(not any(r['tag_name']==TAG for r in api('releases?per_page=100')), 'Existing release is preserved')
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    combined=output/'release';combined.mkdir();native={};trees=[]
    for key,label in (('macos','macOS-arm64'),('windows','Windows-x64')):
        expected=review['artifacts'][key]
        require(expected['name']==f'bin-studio-{key}-{commit}' and re.fullmatch(r'sha256:[0-9a-f]{64}',expected['digest']),
                'Invalid reviewed artifact identity')
        matches=[a for a in artifacts if a['id']==expected['id'] and a['name']==expected['name']]
        require(len(matches)==1 and not matches[0]['expired'] and matches[0]['digest']==expected['digest'], 'Reviewed artifact changed')
        archive=output/(key+'.zip')
        with archive.open('xb') as f: subprocess.run(['gh','api',f'repos/{REPOSITORY}/actions/artifacts/{expected["id"]}/zip'],stdout=f,check=True)
        require('sha256:'+digest(archive)==expected['digest'],'Downloaded artifact hash differs')
        folder=output/key;checksums=unpack_distribution(archive,folder,label)
        result=inspect_native(folder,label,commit,git_tree);trees.append(result.pop('source_tree'));native[key]=result
        for name in checksums:
            target=combined/name
            if target.exists():
                if name.endswith('-source.zip'):continue # complete source trees are compared below
                require(digest(target)==digest(folder/name),'Shared usage bytes differ')
            else:shutil.copyfile(folder/name,target)
    require(trees[0]==trees[1], 'Two platform source snapshots differ')
    receipt={'schema':'a7cr-bin-studio-publication-v1','version':VERSION,'tag':TAG,
             'source_commit':commit,'build_run_id':run_id,'reviewers':review['reviewers'],
             'artifact_inputs':review['artifacts'],'reviews':reviews,'native':native,'previous_releases':previous,
             'camera_io':False,'hardware_acceptance':'pending',
             'assets':[{'name':p.name,'bytes':p.stat().st_size,'sha256':digest(p)} for p in sorted(combined.iterdir())]}
    save(combined/'PUBLICATION.json',receipt)
    (combined/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(combined.iterdir())),encoding='utf-8')
    files=sorted(combined.iterdir());expected={p.name:(p.stat().st_size,'sha256:'+digest(p),'uploaded') for p in files}
    api('git/refs','--method','POST','-f','ref=refs/tags/'+TAG,'-f','sha='+commit)
    require(api('git/ref/tags/'+TAG)['object']['sha']==commit,'New tag points elsewhere')
    notes=ROOT/'docs/BIN-STUDIO-RELEASE.zh-CN.md'
    subprocess.run(['gh','release','create',TAG,*map(str,files),'--repo',REPOSITORY,'--verify-tag','--draft',
                    '--prerelease','--latest=false','--title',APP_NAME+' '+VERSION+' — macOS + Windows',
                    '--notes-file',str(notes)],check=True)
    draft=created_draft()
    require(draft['draft'] is True and {a['name']:(a['size'],a['digest'],a['state']) for a in draft['assets']}==expected,
            'Uploaded draft differs from verified payloads')
    api(f'releases/{draft["id"]}','--method','PATCH','-F','draft=false','-F','prerelease=true','-f','make_latest=false')
    final=api('releases/tags/'+TAG)
    require(final['draft'] is False and final['prerelease'] is True
            and {a['name']:(a['size'],a['digest'],a['state']) for a in final['assets']}==expected,'Final release differs')
    require(api('git/ref/tags/'+TAG)['object']['sha']==commit,'Published tag moved')
    require({tag:existing_identity(tag) for tag in previous}==previous,'An existing firmware/app release changed')
    save(output/'published-assets.json',{'ok':True,'release_id':final['id'],'html_url':final['html_url'],
         'source_commit':commit,'build_run_id':run_id,'previous_releases_unchanged':True,
         'assets':[{k:a[k] for k in ('id','name','size','digest','state','browser_download_url')} for a in final['assets']]})
    print(json.dumps({'ok':True,'url':final['html_url'],'source_commit':commit,'asset_count':len(final['assets'])}))


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--request',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path);args=parser.parse_args();publish(args.request,args.output)

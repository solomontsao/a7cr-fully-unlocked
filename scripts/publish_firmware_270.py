"""Publish a fixed, independently reviewed 2.70 research artifact without signing.

The workflow verifies exact native evidence, reconstructs one hash-pinned DAT,
and audits its complete plaintext before creating a new prerelease. It cannot
author a different firmware, modify an existing release or operate a camera.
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
import sys
import tempfile
from urllib.parse import urljoin
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from publish_recipe_studio import api, records, release_identity, safe_members
from bin_studio_release import digest, require, save, zip_files, source_identity
from verify_firmware_270 import inspect_junit, test_scope

REPO = 'solomontsao/a7cr-fully-unlocked'
TAG = 'firmware-v2.70'
DATA = ROOT/'research/sd-lut/2.70'
NATIVE_SOURCE_COMMIT = '791230c66b49ce367d17fa63d20a3cf08250e249'
PUBLICATION_ONLY = frozenset({
    'scripts/publish_firmware_270.py',
    'tests/test_firmware_270_publication.py',
    '.github/workflows/publish-firmware-270.yml',
})
VARIANTS = {'macos': ('macos-15', 'regular', 'Darwin'),
            'windows': ('windows-2022', 'regular', 'Windows'),
            'windows-comparison': ('windows-2022', 'comparison', 'Windows')}


def critical(name):
    return (name.startswith(('tools/', 'recipe_studio/', 'bin_studio/', 'tests/', 'engine/', 'scripts/'))
            or name.startswith('requirements-') or name == '.github/workflows/firmware-270.yml')


def tracked_snapshot():
    names = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
    result = {}
    for name in (n for n in names if n):
        path = ROOT/name
        require(path.is_file() and not path.is_symlink(), 'Expected regular tracked source: '+name)
        result[name] = digest(path)
    return result


def check_source(source):
    """Keep the native closure fixed; publication has its own exact review."""
    for name, expected in source.items():
        if critical(name) and name not in PUBLICATION_ONLY:
            path = ROOT/name
            require(path.is_file() and not path.is_symlink() and digest(path) == expected,
                    'Previously verified software changed: '+name)
    current = set(tracked_snapshot())
    require({p for p in current if critical(p) and p not in PUBLICATION_ONLY}
            == {p for p in source if critical(p) and p not in PUBLICATION_ONLY},
            'Unexpected software files were added after native verification')


def check_publication_sources(expected):
    require(type(expected) is dict and set(expected) == PUBLICATION_ONLY,
            'Exactly three reviewed publication source files are required')
    require(PUBLICATION_ONLY <= set(tracked_snapshot()),
            'All reviewed publication source files must be tracked')
    for name, value in expected.items():
        path = ROOT/name
        require(type(value) is str and re.fullmatch(r'[0-9a-f]{64}', value)
                and path.is_file() and not path.is_symlink() and digest(path) == value,
                'Reviewed publication source differs: '+name)
    return dict(expected)


def check_review_publication_sources(record, expected):
    require(record.get('publication_source_sha256') == expected,
            'Review is not bound to the exact publication source files')


def check_native_evidence(folder, report):
    """Verify all extracted bytes, including the original Windows XML line endings."""
    snapshot = {}
    for path in folder.rglob('*'):
        require(not path.is_symlink(), 'Native evidence must not contain symbolic links')
        if path.is_file():
            snapshot[path.relative_to(folder).as_posix()] = digest(path)
        else:
            require(path.is_dir(), 'Native evidence must contain only regular files')
    require({'verification.json', 'inputs/inputs.json', 'tests.xml',
             'tests.stdout.txt', 'tests.stderr.txt'} <= set(snapshot),
            'Required original native evidence is missing')
    expected = report.get('evidence_sha256')
    require(type(expected) is dict
            and set(expected) == set(snapshot)-{'verification.json', 'inputs/inputs.json'}
            and all(snapshot[name] == value for name, value in expected.items()),
            'Original native evidence membership or digest differs')
    return snapshot


def inspect_native(folder, key, commit, build):
    report = json.loads((folder/'verification.json').read_text())
    before = check_native_evidence(folder, report)
    try:
        return _inspect_native(folder, key, commit, build, report)
    finally:
        require(check_native_evidence(folder, report) == before,
                'Original native evidence changed during inspection')


def _inspect_native(folder, key, commit, build, report):
    os_name, variant, platform_name = VARIANTS[key]
    require(report.get('schema') == 'a7cr-firmware-270-software-verification/1'
            and report.get('passed') is True and report.get('source_commit') == commit
            and report.get('source_dirty') is False and report.get('source_stable') is True
            and report.get('camera_io') is False and report.get('physical_sd_io') is False
            and report.get('hardware_acceptance') == 'pending'
            and report.get('platform') == platform_name
            and report.get('windows_comparison') is (variant == 'comparison')
            and report.get('firmware_target') == '2.70' and report.get('bin_version') == 9
            and report.get('native_contract') == 4 and report.get('test_returncode') == 0
            and report.get('full_source_scope_executed') is True
            and report.get('linked_image_verified') is True,
            'Native firmware evidence is incomplete or belongs to another build')
    require(report.get('machine', '').lower() in
            (('arm64',) if key == 'macos' else ('amd64', 'x86_64')), 'Native architecture differs')
    files = test_scope()
    require(report.get('test_files') == files, 'Required firmware test modules differ')
    # The frozen native verifier redacts hostnames and rewrites XML. It must
    # operate on a disposable copy so its host newline convention cannot
    # invalidate the original artifact's evidence_sha256 on another OS.
    with tempfile.TemporaryDirectory(prefix='firmware-270-junit-review-') as directory:
        copy = Path(directory)/'tests.xml'
        copy.write_bytes((folder/'tests.xml').read_bytes())
        counts, identities = inspect_junit(copy, files)
    require(counts == report.get('counts') and hashlib.sha256(json.dumps(
        identities, separators=(',', ':')).encode()).hexdigest() == report.get('test_identity_sha256'),
        'Native JUnit identities differ from their verification report')
    stderr = (folder/'tests.stderr.txt').read_bytes()
    require(len(stderr) == report['stderr_bytes'] and hashlib.sha256(stderr).hexdigest() == report['stderr_sha256'],
            'Native stderr was changed or omitted')
    if key == 'windows-comparison':
        require(not stderr and report.get('probe_comparison'), 'Windows comparison is incomplete')
    require(report['cp_image_sha256'] == build['cp_sha256']
            and report['ap_image_sha256'] == build['appFw_sha256']
            and report['ap_worker_code_sha256'] == build['worker_code_sha256']
            and report['reference']['files']['A7CR6.BIN']['sha256'] == build['companion_bin_sha256'],
            'Tested components differ from the fixed firmware artifact')
    check_source(report['source_sha256'])
    return report


def publish(args):
    require(__debug__ and os.environ.get('GITHUB_REPOSITORY') == REPO, 'Wrong publication environment')
    release_commit, dirty = source_identity(False)
    source_before = tracked_snapshot()
    require(PUBLICATION_ONLY <= set(source_before),
            'All reviewed publication source files must be tracked')
    for name in ('docs/FIRMWARE-2.70-RELEASE.zh-CN.md', 'docs/FIRMWARE-2.70.zh-CN.md',
                 'scripts/reconstruct_firmware_270.py', 'scripts/audit_firmware_270.py',
                 'research/sd-lut/2.70/reconstruction/manifest.json',
                 'research/sd-lut/2.70/reconstruction/framed-xor.xz'):
        require(name in source_before and (ROOT/name).stat().st_size > 0,
                'Publication prerequisite is missing from the fixed commit: '+name)
    request = json.loads(args.request.read_text())
    require(request.get('schema') == 'a7cr-firmware-270-publication-request/1'
            and request.get('tag') == TAG, 'Wrong fixed firmware publication request')
    publication_sources = check_publication_sources(request.get('publication_source_sha256'))
    commit, run_id = request['source_commit'], request['build_run_id']
    require(commit == NATIVE_SOURCE_COMMIT and type(run_id) is int and run_id > 0,
            'Invalid source commit or native workflow run')
    build = json.loads((DATA/'build-report.json').read_text())
    validation = json.loads((DATA/'firmware-validation.json').read_text())
    require(digest(DATA/'build-report.json') == request['build_report_sha256']
            and digest(DATA/'firmware-validation.json') == request['firmware_validation_sha256']
            and build['version'] == validation['version'] == '2.70'
            and build['dat_sha256'] == validation['sha256'] == request['dat_sha256']
            and validation['ok'] is True and validation['signature_valid'] is True
            and validation['checksums_valid'] is True and validation['hardware_acceptance'] == 'pending',
            'Fixed DAT provenance or validation differs')
    reviews = request['review_records']
    require(type(reviews) is dict and len(reviews) == 3, 'Three independent artifact reviews are required')
    for reviewer, entry in reviews.items():
        relative = Path(entry['path']); path = ROOT/relative
        require(not relative.is_absolute() and '..' not in relative.parts and path.is_file()
                and not path.is_symlink() and path.resolve().is_relative_to(ROOT)
                and digest(path) == entry['sha256'], 'Review file changed')
        record = json.loads(path.read_text())
        check_review_publication_sources(record, publication_sources)
        require(record.get('reviewer') == reviewer and record.get('ok') is True
                and record.get('source_commit') == commit and record.get('build_run_id') == run_id
                and record.get('artifacts') == request['artifacts']
                and record.get('dat_sha256') == build['dat_sha256']
                and record.get('camera_io') is False and record.get('hardware_acceptance') == 'pending',
                'Review is not bound to the exact DAT and native artifacts')
    run = api(f'actions/runs/{run_id}')
    require(run['head_sha'] == commit and run['status'] == 'completed' and run['conclusion'] == 'success'
            and run['path'] == '.github/workflows/firmware-270.yml', 'Complete native firmware workflow has not passed')
    jobs = api(f'actions/runs/{run_id}/jobs?per_page=100')['jobs']
    artifacts = api(f'actions/runs/{run_id}/artifacts?per_page=100')['artifacts']
    require(set(request['artifacts']) == set(VARIANTS), 'All three native runs are required')
    out = args.output.resolve(); out.mkdir(parents=True, exist_ok=False)
    evidence = out/'validation'; evidence.mkdir()
    native, native_snapshots = {}, {}
    for key, (os_name, variant, unused) in VARIANTS.items():
        require(any(j['name'] == f'CP and AP actual images on {os_name} ({variant})'
                    and j['conclusion'] == 'success' and os_name in j.get('labels', []) for j in jobs),
                'Native job is missing or did not pass')
        entry = request['artifacts'][key]
        require(entry['name'] == f'firmware-270-{os_name}-{variant}-{commit}', 'Unexpected artifact name')
        match = [a for a in artifacts if a['id'] == entry['id'] and a['name'] == entry['name']]
        require(len(match) == 1 and not match[0]['expired'] and match[0]['digest'] == entry['digest'],
                'Reviewed native artifact changed')
        archive = out/(key+'.zip')
        with archive.open('xb') as stream:
            subprocess.run(['gh', 'api', f'repos/{REPO}/actions/artifacts/{entry["id"]}/zip'], stdout=stream, check=True)
        require('sha256:'+digest(archive) == entry['digest'], 'Downloaded artifact digest differs')
        folder = evidence/key; folder.mkdir()
        with zipfile.ZipFile(archive) as zipped:
            safe_members(zipped); require(zipped.testzip() is None, 'Corrupt native evidence archive')
            zipped.extractall(folder)
        native[key] = inspect_native(folder, key, commit, build)
        native_snapshots[key] = check_native_evidence(folder, native[key])
        require('sha256:'+digest(archive) == entry['digest'],
                'Original native archive changed during inspection')
    reference = native['macos']
    for current in native.values():
        require(all(current[name] == reference[name] for name in ('source_sha256', 'test_identity_sha256',
                    'counts', 'component_code_sha256', 'cp_image_sha256', 'ap_image_sha256',
                    'ap_worker_code_sha256', 'reference')), 'Native hosts disagree on software or output bytes')
    ext2 = json.loads(args.ext2_result.read_text())
    from verify_sd_ext2_transactions import CASE_NAMES, SCHEMA, BLOCK_SIZE, IMAGE_BYTES
    require(ext2.get('schema') == SCHEMA and ext2.get('ok') is True and ext2.get('platform') == 'Linux'
            and ext2.get('camera_io') is False and ext2.get('source_dirty') is False
            and ext2.get('source_commit') == release_commit
            and ext2.get('script_sha256') == request['ext2_script_sha256'] == digest(ROOT/'scripts/verify_sd_ext2_transactions.py')
            and digest(args.ext2_result) == args.ext2_sha256
            and ext2.get('block_size') == BLOCK_SIZE and ext2.get('image_bytes') == IMAGE_BYTES
            and [case['name'] for case in ext2['cases']] == list(CASE_NAMES)
            and all(ext2.get('isolation', {}).get(key) is True for key in ('created_temporary_image',
                'attached_new_loop', 'verified_loop_backing', 'verified_ext2_mount',
                'unmounted', 'loop_detached', 'temporary_tree_removed'))
            and all(case.get('ok') is True for case in ext2['cases']), 'Real ext2 primitive evidence is incomplete')
    shutil.copyfile(args.ext2_result, evidence/'ext2.json')
    base = out/'base'; base.mkdir()
    subprocess.run(['gh', 'release', 'download', 'firmware-v2.53', '--repo', REPO,
                    '--pattern', 'BODYDATA.DAT', '--dir', str(base)], check=True)
    release = out/'release'; release.mkdir()
    from reconstruct_firmware_270 import reconstruct, extract_pair
    reconstructed = reconstruct(base/'BODYDATA.DAT', release/'BODYDATA.DAT')
    require(digest(release/'BODYDATA.DAT') == build['dat_sha256'] == request['dat_sha256']
            and (release/'BODYDATA.DAT').stat().st_size == build['bytes'], 'Reconstructed DAT is not the reviewed artifact')
    plain = out/'plain'; plain.mkdir()
    base_plain, target_plain = extract_pair(base/'BODYDATA.DAT', release/'BODYDATA.DAT', plain)
    require(digest(target_plain) == build['plaintext_sha256'] == validation['plaintext_sha256'],
            'Target plaintext is not the independently reviewed candidate')
    from audit_firmware_270 import audit
    audited = audit(base_plain, target_plain, out/'audit')
    require(audited.get('ok') is True, 'Complete fixed-artifact plaintext audit failed')
    save(evidence/'content-audit.json', audited)
    save(evidence/'reconstruction.json', reconstructed)
    shutil.copytree(DATA, evidence/'firmware-records', ignore=shutil.ignore_patterns('reconstruction'))
    for entry in reviews.values():
        shutil.copyfile(ROOT/entry['path'], evidence/Path(entry['path']).name)
    companion = out/'companion'; companion.mkdir()
    reference_files = reference['reference']['files']
    source_folder = ROOT/'docs/examples/sd270'
    require({p.name for p in source_folder.iterdir()} == set(reference_files) | {'reference.json'}
            and json.loads((source_folder/'reference.json').read_text()) == reference['reference'],
            'The companion directory differs from the tested default and reset projects')
    for name, meta in reference_files.items():
        source = source_folder/name
        require(source.is_file() and not source.is_symlink() and digest(source) == meta['sha256']
                and source.stat().st_size == meta['bytes'], 'Companion recovery asset differs: '+name)
        shutil.copyfile(source, companion/name)
    shutil.copyfile(source_folder/'reference.json', companion/'reference.json')
    package = companion/'A7CR6.BIN'
    require(digest(package) == build['companion_bin_sha256'], 'Companion BIN differs from the actual firmware')
    shutil.copyfile(package, release/'A7CR6.BIN')
    guide = (ROOT/'docs/FIRMWARE-2.70.zh-CN.md').read_text(encoding='utf-8')
    guide = re.sub(r'\]\(([^)]+)\)', lambda m: ']('+urljoin(
        f'https://github.com/{REPO}/blob/{TAG}/docs/', m[1])+')', guide)
    (release/'FIRMWARE-USAGE.zh-CN.md').write_text(guide, encoding='utf-8')
    (companion/'README.zh-CN.md').write_text(guide, encoding='utf-8')
    zip_files(release/'A7CR-2.70-SD-companion.zip', [(p, p.name) for p in companion.iterdir() if p.is_file()])
    for key, report in native.items():
        require(check_native_evidence(evidence/key, report) == native_snapshots[key],
                'Original native evidence changed before packaging')
    zip_files(release/'VALIDATION.zip', [(p, p.relative_to(evidence).as_posix())
                                      for p in evidence.rglob('*') if p.is_file()])
    subprocess.run(['git', 'archive', '--format=zip', '--prefix=A7CR-2.70-source/',
                    '--output='+str(release/'A7CR-2.70-source.zip'), release_commit], cwd=ROOT, check=True)
    previous = {str(item['id']): release_identity(item) for item in records('releases')}
    require(not any(item['tag_name'] == TAG for item in previous.values())
            and not any(ref['ref'] == 'refs/tags/'+TAG for ref in api('git/matching-refs/tags/'+TAG)),
            'Existing firmware tag or release is preserved')
    receipt = dict(schema='a7cr-firmware-270-publication/1', version='2.70', source_commit=commit,
        release_commit=release_commit, build_run_id=run_id, artifacts=request['artifacts'],
        publication_source_sha256=publication_sources,
        review_records=reviews, dat_sha256=build['dat_sha256'], bin_version=9, native_contract=4,
        native={key:{name:r[name] for name in ('counts','test_identity_sha256','cp_image_sha256',
            'ap_image_sha256','ap_worker_code_sha256','stderr_bytes','stderr_access_violation_count')}
            for key,r in native.items()}, content_audit=audited, reconstruction=reconstructed,
        ext2_sha256=args.ext2_sha256, ext2_script_sha256=ext2['script_sha256'],
        camera_io=False, hardware_acceptance='pending', actual_camera_accuracy_verified=False,
        previous_releases=previous)
    save(release/'PUBLICATION.json', receipt)
    (release/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n'
        for p in sorted(release.iterdir())), encoding='utf-8')
    files = sorted(release.iterdir())
    expected = {p.name:(p.stat().st_size, 'sha256:'+digest(p), 'uploaded') for p in files}
    require(source_identity(False) == (release_commit, dirty) and tracked_snapshot() == source_before,
            'Publication source or Git identity changed during acceptance')
    api('git/refs', '--method', 'POST', '-f', 'ref=refs/tags/'+TAG, '-f', 'sha='+release_commit)
    subprocess.run(['gh', 'release', 'create', TAG, *map(str, files), '--repo', REPO, '--verify-tag',
        '--draft', '--prerelease', '--latest=false', '--title', 'A7CR 2.70 — native recipe + residual SD BIN',
        '--notes-file', str(ROOT/'docs/FIRMWARE-2.70-RELEASE.zh-CN.md')], check=True)
    drafts = [r for r in records('releases') if r['tag_name'] == TAG]
    require(len(drafts) == 1, 'Expected one new draft')
    draft = api('releases/'+str(drafts[0]['id']))
    require(draft['draft'] is True and draft['prerelease'] is True
            and {a['name']:(a['size'],a['digest'],a['state']) for a in draft['assets']} == expected,
            'Draft upload differs from exact reviewed artifacts')
    api('releases/'+str(draft['id']), '--method', 'PATCH', '-F', 'draft=false', '-F', 'prerelease=true', '-f', 'make_latest=false')
    final = api('releases/tags/'+TAG)
    require(final['id'] == draft['id'] and final['draft'] is False and final['prerelease'] is True
            and {a['name']:(a['size'],a['digest'],a['state']) for a in final['assets']} == expected
            and api('git/ref/tags/'+TAG)['object']['sha'] == release_commit, 'Published artifact identity differs')
    require({key:release_identity(api('releases/'+key)) for key in previous} == previous,
            'An existing firmware or application release changed')
    save(out/'published-assets.json', dict(ok=True, source_commit=commit, release_commit=release_commit,
        release_id=final['id'], html_url=final['html_url'], previous_releases_unchanged=True,
        assets=[{k:a[k] for k in ('id','name','size','digest','state','browser_download_url')} for a in final['assets']]))
    print(json.dumps(dict(ok=True, url=final['html_url'], dat_sha256=build['dat_sha256'])))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--ext2-result', required=True, type=Path)
    parser.add_argument('--ext2-sha256', required=True)
    publish(parser.parse_args())

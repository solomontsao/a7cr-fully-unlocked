"""Complete only the pinned 1.1.0-rc1 draft after repeating the original checks.

The sole remote mutation is PATCH releases/479178634 to publish the existing
prerelease with make_latest=false. No tag, release or asset is created,
deleted, moved or uploaded. Authentication is delegated to gh in Actions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

from bin_studio_release import ROOT, REPOSITORY, VERSION, TAG, digest, require, save, included_source
from publish_bin_studio import api, existing_identity, safe_members, unpack_distribution, inspect_native
from finalize_bin_studio_draft import ASSET_NAMES, PREVIOUS_TAGS, asset_map, verified_reviews, verify_release

SOURCE = 'c9b0e8baebdc907a60d23b97a59d4b7501f0ce97'
SOURCE_TREE = '79b5665b82d609b7c2fb8c02ee85c405c144eb34'
BUILD_RUN = 48932767329
RELEASE_ID = 479178634
FIRST_RUN = 48934386044
FIRST_COMMIT = '44a35d391e712a7b878d776a0ee1cd6e1fbf78e0'
RECEIPT_ARTIFACT = 16599023019
RECEIPT_ARCHIVE_SHA256 = '870362bca98322d34e184c4d6df65be1beafc00d03fdf10a6d27a9febee230fd'
RECEIPT_SHA256 = '7bb61957d0f9859bfe8b0557a1df18cb92486850958c9c5ccce03d6212cd81a4'
SUMS_SHA256 = 'fa93b324d15cf578377edc07c4bf6c969c60e96567652c1f5e338be872dc0dc1'
REQUEST_SHA256 = 'cfb9500643463efeb665b46d0ed997d5dac182d872fbc890851013d0e65a9dc9'
ARTIFACTS = {
    'macos': {'id': 16599500096, 'name': 'bin-studio-macos-'+SOURCE,
              'digest': 'sha256:b00a1521e0b3138654cdcee5a99c9d8b651805324ad1873b50290b65693e056b'},
    'windows': {'id': 16599385795, 'name': 'bin-studio-windows-'+SOURCE,
                'digest': 'sha256:7402ef6f308b3ed9308334a8ac8c770925a6926fb0673b754e6e05c0cd4f4dd0'},
}


def download(endpoint, target, *, binary=False):
    """Stream to a new local file; never print authentication or response bytes."""
    command = ['gh', 'api', f'repos/{REPOSITORY}/'+endpoint]
    if binary:
        command += ['-H', 'Accept: application/octet-stream']
    with Path(target).open('xb') as handle:
        subprocess.run(command, stdout=handle, check=True, timeout=900)


def verify_tag():
    obj = api('git/ref/tags/'+TAG)['object']
    require(obj['type'] == 'commit' and obj['sha'] == SOURCE, 'Pinned lightweight tag moved')


def previous_releases():
    return {tag: existing_identity(tag) for tag in sorted(PREVIOUS_TAGS)}


def source_and_reviews():
    request = ROOT/'.github/bin-studio-publication.json'
    require(request.is_file() and not request.is_symlink() and digest(request) == REQUEST_SHA256,
            'Original publication request changed')
    publication = json.loads(request.read_text(encoding='utf-8'))
    require(publication['schema'] == 'a7cr-bin-studio-publication-request-v1'
            and publication['version'] == VERSION and publication['tag'] == TAG
            and publication['source_commit'] == SOURCE and publication['build_run_id'] == BUILD_RUN
            and publication['artifacts'] == ARTIFACTS, 'Pinned publication identity differs')
    reviews = verified_reviews(publication, SOURCE, BUILD_RUN)
    commit = api(f'git/commits/{SOURCE}')
    require(commit['sha'] == SOURCE and commit['tree']['sha'] == SOURCE_TREE,
            'Pinned commit tree differs')
    tree = api(f'git/trees/{SOURCE_TREE}?recursive=1')
    require(tree.get('truncated') is False and tree['sha'] == SOURCE_TREE,
            'Complete pinned source tree required')
    git_tree = {entry['path']: entry['sha'] for entry in tree['tree'] if entry['type'] == 'blob'}
    for name, expected in git_tree.items():
        if not included_source(name):
            continue
        source = ROOT/name
        require(source.is_file() and not source.is_symlink(), 'Source file missing or linked: '+name)
        raw = source.read_bytes()
        actual = hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        require(actual == expected, 'Helper or product differs from tested source: '+name)
    run = api(f'actions/runs/{BUILD_RUN}')
    require(run['head_sha'] == SOURCE and run['status'] == 'completed'
            and run['conclusion'] == 'success' and run['path'] == '.github/workflows/bin-studio.yml',
            'Pinned native build did not pass')
    jobs = api(f'actions/runs/{BUILD_RUN}/jobs?per_page=100')['jobs']
    require({'macos', 'windows'} <= {job['name'] for job in jobs if job['conclusion'] == 'success'},
            'Both native jobs must pass')
    return publication, reviews, git_tree


def original_receipt(output):
    run = api(f'actions/runs/{FIRST_RUN}')
    require(run['head_sha'] == FIRST_COMMIT and run['status'] == 'completed'
            and run['conclusion'] == 'failure' and run['path'] == '.github/workflows/publish-bin-studio.yml',
            'Original interrupted publication run differs')
    meta = api(f'actions/artifacts/{RECEIPT_ARTIFACT}')
    require(meta['id'] == RECEIPT_ARTIFACT and meta['expired'] is False
            and meta['name'] == 'bin-studio-publication-'+FIRST_COMMIT
            and meta['digest'] == 'sha256:'+RECEIPT_ARCHIVE_SHA256
            and meta['workflow_run']['id'] == FIRST_RUN
            and meta['workflow_run']['head_sha'] == FIRST_COMMIT,
            'Original receipt artifact identity differs')
    archive = output/'original-publication.zip'
    download(f'actions/artifacts/{RECEIPT_ARTIFACT}/zip', archive)
    require(archive.stat().st_size == meta['size_in_bytes'] and digest(archive) == RECEIPT_ARCHIVE_SHA256,
            'Original receipt archive bytes differ')
    with zipfile.ZipFile(archive) as z:
        require(safe_members(z) == {'release/PUBLICATION.json', 'release/SHA256SUMS.txt'}
                and z.testzip() is None, 'Original receipt archive contents differ')
        receipt_raw, sums_raw = z.read('release/PUBLICATION.json'), z.read('release/SHA256SUMS.txt')
    require(hashlib.sha256(receipt_raw).hexdigest() == RECEIPT_SHA256
            and hashlib.sha256(sums_raw).hexdigest() == SUMS_SHA256, 'Original receipt/checksums changed')
    return json.loads(receipt_raw.decode('utf-8')), receipt_raw, sums_raw


def recheck_native_artifacts(output, git_tree):
    available = api(f'actions/runs/{BUILD_RUN}/artifacts?per_page=100')['artifacts']
    payloads, native, trees = {}, {}, []
    for platform, label in (('macos', 'macOS-arm64'), ('windows', 'Windows-x64')):
        expected = ARTIFACTS[platform]
        matches = [a for a in available if a['id'] == expected['id'] and a['name'] == expected['name']]
        require(len(matches) == 1 and matches[0]['expired'] is False
                and matches[0]['digest'] == expected['digest'], 'Reviewed native artifact changed')
        archive = output/(platform+'.zip')
        download(f'actions/artifacts/{expected["id"]}/zip', archive)
        require(archive.stat().st_size == matches[0]['size_in_bytes']
                and 'sha256:'+digest(archive) == expected['digest'], 'Downloaded native artifact differs')
        folder = output/platform
        checksums = unpack_distribution(archive, folder, label)
        result = inspect_native(folder, label, SOURCE, git_tree)
        trees.append(result.pop('source_tree'))
        native[platform] = result
        for name in checksums:
            candidate = folder/name
            if name in payloads:
                if name.endswith('-source.zip'):
                    continue  # Original publisher retained the Mac ZIP; full trees are compared.
                require(digest(payloads[name]) == digest(candidate), 'Shared usage bytes differ')
            else:
                payloads[name] = candidate
    require(trees[0] == trees[1], 'Platform source snapshots differ')
    require(set(payloads) == ASSET_NAMES-{'PUBLICATION.json', 'SHA256SUMS.txt'},
            'Native payload set differs')
    return payloads, native


def preflight(output):
    publication, reviews, git_tree = source_and_reviews()
    receipt, receipt_raw, sums_raw = original_receipt(output)
    payloads, native = recheck_native_artifacts(output, git_tree)
    require(receipt['schema'] == 'a7cr-bin-studio-publication-v1' and receipt['version'] == VERSION
            and receipt['tag'] == TAG and receipt['source_commit'] == SOURCE
            and receipt['build_run_id'] == BUILD_RUN and receipt['artifact_inputs'] == ARTIFACTS
            and receipt['reviewers'] == publication['reviewers'] and receipt['reviews'] == reviews
            and receipt['native'] == native and receipt['camera_io'] is False
            and receipt['hardware_acceptance'] == 'pending', 'Original receipt evidence differs')
    expected_payloads = [{'name': name, 'bytes': path.stat().st_size, 'sha256': digest(path)}
                         for name, path in sorted(payloads.items())]
    require(receipt['assets'] == expected_payloads, 'Original receipt payloads differ from revalidated artifacts')
    expected = {a['name']: (a['bytes'], 'sha256:'+a['sha256'], 'uploaded') for a in expected_payloads}
    expected['PUBLICATION.json'] = (len(receipt_raw), 'sha256:'+RECEIPT_SHA256, 'uploaded')
    canonical_sums = ''.join(f'{value[1][7:]}  {name}\n' for name, value in sorted(expected.items())).encode()
    require(sums_raw == canonical_sums, 'Original checksums do not bind every original payload and receipt')
    expected['SHA256SUMS.txt'] = (len(sums_raw), 'sha256:'+SUMS_SHA256, 'uploaded')
    require(set(receipt['previous_releases']) == PREVIOUS_TAGS
            and previous_releases() == receipt['previous_releases'], 'An existing release changed')
    verify_tag()
    draft = api(f'releases/{RELEASE_ID}')
    assets = asset_map(draft['assets'])
    require({name: (a['size'], a['digest'], a['state']) for name, a in assets.items()} == expected,
            'Server draft assets differ from original verified payloads')
    stable = verify_release(draft, {'release_id': RELEASE_ID}, assets, draft=True)
    server = output/'server-assets'
    server.mkdir()
    for name, asset in sorted(assets.items()):
        downloaded = server/name
        download(f'releases/assets/{asset["id"]}', downloaded, binary=True)
        require(downloaded.stat().st_size == asset['size']
                and 'sha256:'+digest(downloaded) == asset['digest'], 'Server asset bytes differ: '+name)
    require((server/'PUBLICATION.json').read_bytes() == receipt_raw
            and (server/'SHA256SUMS.txt').read_bytes() == sums_raw, 'Server receipts differ from original run')
    return assets, stable, receipt['previous_releases']


def complete(output, *, check_only=False):
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Wrong completion repository')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    result = dict(schema='a7cr-bin-studio-completion-receipt-v1', ok=False,
        check_only=check_only, publication_attempted=False, published=False,
        source_commit=SOURCE, build_run_id=BUILD_RUN, release_id=RELEASE_ID,
        original_publication_run_id=FIRST_RUN, original_receipt_artifact_id=RECEIPT_ARTIFACT,
        original_receipt_archive_sha256=RECEIPT_ARCHIVE_SHA256,
        original_publication_sha256=RECEIPT_SHA256, original_checksums_sha256=SUMS_SHA256,
        completion_source_commit=os.environ.get('GITHUB_SHA'), camera_io=False,
        hardware_acceptance='pending')
    try:
        expected, stable, previous = preflight(output)
        # Recheck the object by ID immediately before the only remote write.
        require(verify_release(api(f'releases/{RELEASE_ID}'), {'release_id': RELEASE_ID},
                               expected, draft=True) == stable, 'Draft changed during validation')
        verify_tag()
        require(previous_releases() == previous, 'An existing release changed during validation')
        result.update(preflight_passed=True, downloaded_server_asset_count=len(expected),
                      assets=list(expected.values()), previous_releases_unchanged=True)
        if not check_only:
            result['publication_attempted'] = True
            result['publication_state'] = 'unverified_after_patch'
            api(f'releases/{RELEASE_ID}', '--method', 'PATCH', '-F', 'draft=false',
                '-F', 'prerelease=true', '-f', 'make_latest=false')
            final = api(f'releases/{RELEASE_ID}')
            require(verify_release(final, {'release_id': RELEASE_ID}, expected, draft=False) == stable,
                    'Published release metadata changed')
            verify_tag()
            require(previous_releases() == previous, 'An existing release changed after completion')
            result.update(published=True, publication_state='published_and_verified',
                          html_url=final['html_url'], assets_unchanged=True)
            save(output/'published-assets.json', dict(ok=True, release_id=RELEASE_ID,
                html_url=final['html_url'], source_commit=SOURCE, build_run_id=BUILD_RUN,
                previous_releases_unchanged=True, original_publication_run_id=FIRST_RUN,
                assets=[{key: asset[key] for key in ('id', 'name', 'size', 'digest', 'state', 'browser_download_url')}
                        for asset in final['assets']]))
        result['ok'] = True
    except Exception as exc:
        # gh receives credentials through its environment, never as argv.
        # Record only exception type; do not copy subprocess output into logs.
        result['error_type'] = type(exc).__name__
        raise
    finally:
        save(output/'completion-receipt.json', result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    result = complete(args.output, check_only=args.check_only)
    print(json.dumps({key: result[key] for key in ('ok', 'release_id', 'published', 'check_only')}))

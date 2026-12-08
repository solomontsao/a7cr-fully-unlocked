"""Publish one already uploaded, independently reviewed draft; never rebuild or upload."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from bin_studio_release import ROOT, REPOSITORY, TAG, VERSION, digest, require, save
from publish_bin_studio import api, existing_identity

ASSET_FIELDS = ('id', 'name', 'size', 'digest', 'state')
PREVIOUS_TAGS = {'firmware-v2.51', 'v1.1.0-rc4'}
PREFIX = f'A7CR-BIN-Studio-{VERSION}'
ASSET_NAMES = {PREFIX + suffix for suffix in (
    '-macOS-arm64.dmg', '-macOS-arm64-validation.zip', '-Windows-x64-portable.zip',
    '-Windows-x64-Setup.exe', '-Windows-x64-validation.zip', '-source.zip')}
ASSET_NAMES |= {'BIN-STUDIO-USAGE.zh-CN.txt', 'PUBLICATION.json', 'SHA256SUMS.txt'}


def asset_map(assets):
    require(isinstance(assets, list) and len(assets) == 9, 'Exactly nine reviewed assets are required')
    result = {}
    ids = set()
    for asset in assets:
        require(all(k in asset for k in ASSET_FIELDS), 'Incomplete asset identity')
        item = {k: asset[k] for k in ASSET_FIELDS}
        require(type(item['id']) is int and item['id'] > 0 and item['id'] not in ids
                and item['name'] in ASSET_NAMES and item['name'] not in result
                and type(item['size']) is int and item['size'] > 0
                and isinstance(item['digest'], str)
                and re.fullmatch(r'sha256:[0-9a-f]{64}', item['digest'])
                and item['state'] == 'uploaded', 'Invalid or duplicate asset identity')
        ids.add(item['id'])
        result[item['name']] = item
    require(set(result) == ASSET_NAMES, 'Release asset names differ')
    return result


def download_publication(asset):
    """Read only the small receipt by immutable asset ID, including while draft."""
    require(asset['size'] <= 2_000_000, 'Publication receipt exceeds expected size')
    return subprocess.check_output(
        ['gh', 'api', f'repos/{REPOSITORY}/releases/assets/{asset["id"]}',
         '-H', 'Accept: application/octet-stream'], timeout=180)


def verify_release(release, request, expected, *, draft):
    require(release['id'] == request['release_id'] and release['tag_name'] == TAG
            and release['draft'] is draft and release['prerelease'] is True,
            'Release ID, tag or publication state differs')
    require(asset_map(release['assets']) == expected, 'Server release assets differ')
    return {key: release[key] for key in ('id', 'tag_name', 'name', 'body', 'target_commitish')}


def verify_tag(commit):
    obj = api('git/ref/tags/' + TAG)['object']
    require(obj['type'] == 'commit' and obj['sha'] == commit, 'App source tag differs')


def verified_reviews(publication, commit, run_id):
    reviewers = publication['reviewers']
    require(isinstance(reviewers, list) and len(reviewers) == 3
            and len(set(reviewers)) == 3 and all(isinstance(x, str) and x for x in reviewers),
            'Three distinct review records are required')
    require(set(publication['review_records']) == set(reviewers), 'Review records are incomplete')
    reviews = {}
    for reviewer, item in publication['review_records'].items():
        path = Path(item['path'])
        require(not path.is_absolute() and '..' not in path.parts and path.suffix == '.json',
                'Invalid review path')
        source = ROOT / path
        require(source.resolve().is_relative_to(ROOT.resolve()) and source.is_file()
                and not source.is_symlink() and digest(source) == item['sha256'], 'Review record changed')
        record = json.loads(source.read_text(encoding='utf-8'))
        require(record.get('reviewer') == reviewer and record.get('source_commit') == commit
                and record.get('build_run_id') == run_id and record.get('ok') is True
                and record.get('artifacts') == publication['artifacts']
                and record.get('camera_io') is False and record.get('hardware_acceptance') == 'pending',
                'Review is not bound to these accepted native artifacts')
        reviews[reviewer] = {'path': path.as_posix(), 'sha256': item['sha256'], 'record': record}
    return reviews


def preflight(request):
    require(request['schema'] == 'a7cr-bin-studio-finalization-request-v1'
            and request['tag'] == TAG, 'Finalization request identity differs')
    commit, run_id = request['source_commit'], request['build_run_id']
    require(isinstance(commit, str) and re.fullmatch(r'[0-9a-f]{40}', commit)
            and type(run_id) is int and run_id > 0
            and type(request['release_id']) is int and request['release_id'] > 0, 'Invalid source, run or release ID')
    expected = asset_map(request['expected_assets'])
    require(expected['PUBLICATION.json']['digest'] == 'sha256:' + request['publication_receipt_sha256'],
            'Publication receipt hash differs from the reviewed asset')
    source = ROOT / '.github/bin-studio-publication.json'
    require(digest(source) == request['publication_request_sha256'], 'Original publication request changed')
    publication = json.loads(source.read_text(encoding='utf-8'))
    require(publication['schema'] == 'a7cr-bin-studio-publication-request-v1'
            and publication['tag'] == TAG and publication['version'] == VERSION
            and publication['source_commit'] == commit and publication['build_run_id'] == run_id,
            'Original publication request identity differs')
    reviews = verified_reviews(publication, commit, run_id)
    require(set(request['previous_releases']) == PREVIOUS_TAGS, 'Previous release scope differs')

    release = api(f'releases/{request["release_id"]}')
    stable_release = verify_release(release, request, expected, draft=True)
    verify_tag(commit)
    run = api(f'actions/runs/{run_id}')
    require(run['head_sha'] == commit and run['status'] == 'completed' and run['conclusion'] == 'success'
            and run['path'] == '.github/workflows/bin-studio.yml', 'Exact native build has not passed')
    jobs = api(f'actions/runs/{run_id}/jobs?per_page=100')['jobs']
    require({'macos', 'windows'} <= {j['name'] for j in jobs if j['conclusion'] == 'success'},
            'Both native jobs must pass')
    artifacts = api(f'actions/runs/{run_id}/artifacts?per_page=100')['artifacts']
    require(set(publication['artifacts']) == {'macos', 'windows'}, 'Native artifact scope differs')
    for platform, item in publication['artifacts'].items():
        require(item['name'] == f'bin-studio-{platform}-{commit}', 'Reviewed artifact name differs')
        matches = [a for a in artifacts if a['id'] == item['id'] and a['name'] == item['name']]
        require(len(matches) == 1 and matches[0]['expired'] is False
                and matches[0]['digest'] == item['digest'], 'Reviewed native artifact changed')

    raw = download_publication(expected['PUBLICATION.json'])
    require(len(raw) == expected['PUBLICATION.json']['size']
            and hashlib.sha256(raw).hexdigest() == request['publication_receipt_sha256'],
            'Downloaded publication receipt hash differs')
    receipt = json.loads(raw.decode('utf-8'))
    require(receipt['schema'] == 'a7cr-bin-studio-publication-v1' and receipt['version'] == VERSION
            and receipt['tag'] == TAG and receipt['source_commit'] == commit and receipt['build_run_id'] == run_id
            and receipt['reviewers'] == publication['reviewers'] and receipt['reviews'] == reviews
            and receipt['artifact_inputs'] == publication['artifacts']
            and receipt['previous_releases'] == request['previous_releases']
            and receipt['camera_io'] is False and receipt['hardware_acceptance'] == 'pending',
            'Uploaded publication receipt is not bound to the original accepted evidence')
    payloads = {name: (item['size'], item['digest']) for name, item in expected.items()
                if name not in {'PUBLICATION.json', 'SHA256SUMS.txt'}}
    require(len(receipt['assets']) == 7 and
            {a['name']: (a['bytes'], 'sha256:' + a['sha256']) for a in receipt['assets']} == payloads,
            'Uploaded publication receipt payload hashes differ')
    previous = {tag: existing_identity(tag) for tag in sorted(PREVIOUS_TAGS)}
    require(previous == request['previous_releases'], 'An existing firmware/app release changed')
    return expected, stable_release


def finalize(request_path, output, *, check_only=False):
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Wrong finalization repository')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    raw = Path(request_path).read_bytes()
    request = json.loads(raw.decode('utf-8'))
    finalize_commit = os.environ.get('GITHUB_SHA') or subprocess.check_output(
        ['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    require(re.fullmatch(r'[0-9a-f]{40}', finalize_commit), 'Invalid finalizer source commit')
    result = {'schema': 'a7cr-bin-studio-finalization-receipt-v1', 'ok': False,
              'check_only': check_only, 'publication_attempted': False, 'published': False,
              'app_source_commit': request.get('source_commit'), 'finalize_source_commit': finalize_commit,
              'build_run_id': request.get('build_run_id'), 'release_id': request.get('release_id'),
              'request_sha256': hashlib.sha256(raw).hexdigest(), 'camera_io': False,
              'hardware_acceptance': 'pending'}
    try:
        expected, stable_release = preflight(request)
        result.update(preflight_passed=True, assets=list(expected.values()),
                      publication_request_sha256=request['publication_request_sha256'],
                      publication_receipt_sha256=request['publication_receipt_sha256'],
                      previous_releases_unchanged=True)
        save(output / 'preflight.json', result)
        if not check_only:
            # This is the only mutation in this helper. No tag or asset endpoint is written.
            result['publication_attempted'] = True
            api(f'releases/{request["release_id"]}', '--method', 'PATCH',
                '-F', 'draft=false', '-F', 'prerelease=true', '-f', 'make_latest=false')
            for endpoint in (f'releases/{request["release_id"]}', 'releases/tags/' + TAG):
                final = api(endpoint)
                require(verify_release(final, request, expected, draft=False) == stable_release,
                        'Published release metadata changed')
            verify_tag(request['source_commit'])
            require({tag: existing_identity(tag) for tag in sorted(PREVIOUS_TAGS)} == request['previous_releases'],
                    'An existing firmware/app release changed after finalization')
            result.update(published=True, html_url=final['html_url'], assets_unchanged=True)
        result['ok'] = True
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        save(output / 'finalization-receipt.json', result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--check-only', action='store_true')
    args = parser.parse_args()
    print(json.dumps(finalize(args.request, args.output, check_only=args.check_only)))

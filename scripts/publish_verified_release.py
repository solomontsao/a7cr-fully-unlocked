"""Publish the two reviewed native builds without rebuilding or moving a tag.

This runs only in the publication workflow, after a reviewed approval record pins
the successful build run, source commit and both immutable artifact digests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

from release_common import digest, source_entry_included

REPOSITORY = 'solomontsao/a7cr-fully-unlocked'
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from common import VERSION
TAG = 'v' + VERSION


def api(path):
    return json.loads(subprocess.run(['gh', 'api', path], capture_output=True, check=True).stdout)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unzip_distribution(archive, folder, expected):
    with zipfile.ZipFile(archive) as source:
        names = source.namelist()
        require(all(item.orig_filename == item.filename for item in source.infolist()),
                'Distribution artifact contains a normalized or truncated member name')
        require(len(names) == len(set(names)) and set(names) == expected,
                'Distribution artifact file set differs')
        for name in names:
            require(PurePosixPath(name).name == name and '\\' not in name,
                    'Only named top-level distribution files are accepted')
        source.extractall(folder)
    lines = (folder / 'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines()
    checksums = {}
    for line in lines:
        match = re.fullmatch(r'([0-9a-f]{64})  ([^/\\]+)', line)
        require(match is not None and match[2] not in checksums, 'Invalid or duplicate checksum entry')
        checksums[match[2]] = match[1]
    require(set(checksums) == expected - {'SHA256SUMS.txt'}, 'Checksum file set differs')
    for name, expected_digest in checksums.items():
        require(digest(folder / name) == expected_digest, 'Payload checksum differs: ' + name)
    return checksums


def inspect_native(folder, prefix, commit, platform, git_tree):
    with zipfile.ZipFile(folder / (prefix + '-validation.zip')) as validation:
        names = validation.namelist()
        require(len(names) == len(set(names))
                and all(item.orig_filename == item.filename for item in validation.infolist())
                and all(not PurePosixPath(name).is_absolute()
                and '..' not in PurePosixPath(name).parts and '\\' not in name for name in names),
                'Duplicate or invalid validation archive entries')
        def record(name):
            return json.loads(validation.read(name).decode('utf-8-sig'))
        provenance = record('provenance.json')
        require(provenance['source_commit'] == commit and provenance['platform'] == platform,
                'Validation provenance differs')
        require(provenance['camera_io'] is False and provenance['hardware_acceptance'] == 'pending',
                'Offline evidence must not claim hardware acceptance')
        required = ['result.json'] + (['installer/result.json', 'frozen-entrypoints/result.json',
                                      'windows-permissions/result.json'] if platform == 'Windows-x64'
                                     else ['terminal-protocol/result.json'])
        for name in required:
            result = record(name)
            require(result.get('ok') is True and result.get('camera_io') is False,
                    'Required native acceptance failed: ' + name)
        summary = record('result.json')
        require(summary.get('version') == VERSION, 'Native package version differs')
        if platform == 'macOS-arm64':
            require(summary.get('dmg_verified') is True and summary.get('dmg_mounted_files_match') is True,
                    'Mounted DMG acceptance is missing')
        require('pytest.xml' in names, 'Native source test evidence missing')
        tests = ET.fromstring(validation.read('pytest.xml'))
        cases = list(tests.iter('testcase'))
        suites = list(tests.iter('testsuite'))
        require(tests.tag in {'testsuites', 'testsuite'} and bool(suites) and bool(cases)
                and any(case.find('skipped') is None for case in cases)
                and not list(tests.iter('failure')) and not list(tests.iter('error'))
                and all(int(suite.get('failures', 0)) == 0 and int(suite.get('errors', 0)) == 0
                        and int(suite.get('tests', 0)) > 0 for suite in suites),
                'Native source tests are empty or report failures/errors')
    asset_reference = json.loads((Path(__file__).resolve().parents[1] / 'docs/RELEASE-SOURCE-MANIFEST.json').read_text())
    restored = {'AppIcon.icns', 'assets/nflasha1.factory.bin', 'assets/nflasha1.pin.bin'}
    expected_source = {name for name in git_tree if source_entry_included(name)} | restored
    require(set(provenance['source_tree']) == expected_source, 'Source provenance does not cover the complete pinned source tree')
    with zipfile.ZipFile(folder / (prefix + '-source.zip')) as source:
        require(len(source.namelist()) == len(set(source.namelist())), 'Duplicate source entries')
        require(all(item.orig_filename == item.filename for item in source.infolist()),
                'Source archive contains a normalized or truncated member name')
        expected_names = {'A7CR-Firmware-Studio-source/' + name for name in provenance['source_tree']}
        require(set(source.namelist()) == expected_names, 'Source archive/provenance file set differs')
        for name, expected_digest in provenance['source_tree'].items():
            data = source.read('A7CR-Firmware-Studio-source/' + name)
            require(hashlib.sha256(data).hexdigest() == expected_digest, 'Source archive digest differs: ' + name)
            if name in restored:
                require(expected_digest == asset_reference[name], 'Restored fixed source asset differs: ' + name)
            else:
                object_sha = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
                require(git_tree.get(name) == object_sha, 'Source file differs from pinned Git commit: ' + name)
    return provenance['source_tree']


def publish(args):
    approval = json.loads(Path(args.approval).read_text(encoding='utf-8'))
    require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Unexpected publication repository')
    require(approval.get('version') == VERSION and approval.get('tag') == TAG, 'Unexpected release identity')
    commit = approval['source_commit']
    require(re.fullmatch(r'[0-9a-f]{40}', commit) is not None, 'Full reviewed commit is required')
    require(len(set(approval.get('reviewers', []))) >= 3, 'Three recorded independent reviews are required')
    run_id = approval['build_run_id']
    require(isinstance(run_id, int) and run_id > 0, 'Invalid build run ID')
    run = api(f'repos/{REPOSITORY}/actions/runs/{run_id}')
    require(run['head_sha'] == commit and run['status'] == 'completed' and run['conclusion'] == 'success',
            'Reviewed native build run has not succeeded for this source commit')
    require(run['path'] == '.github/workflows/cross-platform-native.yml', 'Wrong build workflow')
    jobs = api(f'repos/{REPOSITORY}/actions/runs/{run_id}/jobs')['jobs']
    require({job['name'] for job in jobs if job['conclusion'] == 'success'} >= {'macos', 'windows'},
            'Both native jobs must have passed')
    commit_record = api(f'repos/{REPOSITORY}/git/commits/{commit}')
    tree = api(f"repos/{REPOSITORY}/git/trees/{commit_record['tree']['sha']}?recursive=1")
    require(tree.get('truncated') is False, 'Complete pinned source tree is required')
    git_tree = {entry['path']: entry['sha'] for entry in tree['tree'] if entry['type'] == 'blob'}
    artifact_list = api(f'repos/{REPOSITORY}/actions/runs/{run_id}/artifacts?per_page=100')['artifacts']
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    combined = output / 'release'
    combined.mkdir()
    source_trees = []
    for short, platform in [('windows', 'Windows-x64'), ('macos', 'macOS-arm64')]:
        approved = approval['artifacts'][short]
        name = f'{short}-distribution-{commit}'
        artifacts = [item for item in artifact_list if item['name'] == name and item['id'] == approved['id']]
        require(len(artifacts) == 1, 'Reviewed immutable distribution artifact not found: ' + name)
        artifact = artifacts[0]
        require(not artifact['expired'] and artifact['digest'] == approved['digest'], 'Artifact digest changed or expired')
        archive = output / (short + '.zip')
        with archive.open('xb') as stream:
            subprocess.run(['gh', 'api', f"repos/{REPOSITORY}/actions/artifacts/{artifact['id']}/zip"],
                           stdout=stream, check=True)
        require('sha256:' + digest(archive) == approved['digest'], 'Downloaded artifact digest differs')
        folder = output / short
        folder.mkdir()
        prefix = f'A7CR-Firmware-Studio-{VERSION}-{platform}'
        payload = {prefix + '-source.zip', prefix + '-validation.zip', 'SHA256SUMS.txt'}
        payload |= ({prefix + '-Setup.exe', prefix + '-portable.zip', 'WINDOWS-USAGE.zh-CN.txt'}
                    if short == 'windows' else {prefix + '.dmg', 'MACOS-USAGE.zh-CN.txt'})
        checksums = unzip_distribution(archive, folder, payload)
        archive.unlink()
        source_trees.append(inspect_native(folder, prefix, commit, platform, git_tree))
        for filename in checksums:
            require(not (combined / filename).exists(), 'Duplicate cross-platform payload name')
            (folder / filename).replace(combined / filename)
    require(source_trees[0] == source_trees[1], 'The two platform archives must contain the same reviewed source')
    files = sorted(combined.iterdir())
    (combined / 'SHA256SUMS.txt').write_text(''.join(f'{digest(path)}  {path.name}\n' for path in files), encoding='utf-8')
    receipt = {'source_commit': commit, 'build_run_id': run_id, 'tag': TAG,
               'hardware_acceptance': 'pending', 'assets': [{'name': p.name, 'bytes': p.stat().st_size,
               'sha256': digest(p)} for p in sorted(combined.iterdir())]}
    (output / 'publication-verification.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, indent=2), flush=True)
    # Git ref creation is exclusive. An existing tag is never silently reused,
    # replaced or moved, including a tag that does not yet have a Release.
    subprocess.run(['gh', 'api', '--method', 'POST', f'repos/{REPOSITORY}/git/refs',
                    '-f', 'ref=refs/tags/' + TAG, '-f', 'sha=' + commit], check=True)
    tag = api(f'repos/{REPOSITORY}/git/ref/tags/{TAG}')
    require(tag['object']['type'] == 'commit' and tag['object']['sha'] == commit, 'Created tag differs from reviewed source')
    subprocess.run(['gh', 'release', 'create', TAG, *map(str, sorted(combined.iterdir())), '--repo', REPOSITORY,
                    '--verify-tag', '--prerelease', '--title', f'A7CR Firmware Studio {VERSION} — macOS + Windows',
                    '--notes-file', f'docs/RELEASE-{VERSION}.zh-CN.md'], check=True)
    published = api(f'repos/{REPOSITORY}/releases/tags/{TAG}')
    actual = {asset['name']: (asset['size'], asset['digest'], asset['state']) for asset in published['assets']}
    expected = {asset['name']: (asset['bytes'], 'sha256:' + asset['sha256'], 'uploaded') for asset in receipt['assets']}
    require(published['draft'] is False and actual == expected, 'Published release assets differ from verified payloads')
    require(api(f'repos/{REPOSITORY}/git/ref/tags/{TAG}')['object']['sha'] == commit,
            'Release tag changed during publication')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--approval', required=True)
    parser.add_argument('--output', required=True)
    publish(parser.parse_args())

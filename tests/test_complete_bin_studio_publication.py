"""Synthetic API/transport tests of recovery ordering, not native build evidence."""
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import complete_bin_studio_publication as completion
import finalize_bin_studio_draft as original_finalizer


def encoded(value):
    return json.dumps(value, sort_keys=True).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, raw in sorted(files.items()):
            z.writestr(name, raw)
    return output.getvalue()


@pytest.fixture
def recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(completion, 'ROOT', tmp_path)
    monkeypatch.setattr(original_finalizer, 'ROOT', tmp_path)
    monkeypatch.setenv('GITHUB_REPOSITORY', completion.REPOSITORY)
    monkeypatch.setenv('GITHUB_SHA', 'd'*40)
    source = tmp_path/'bin_studio/__init__.py'
    source.parent.mkdir()
    source.write_bytes(b'fixture source\n')
    source_blob = hashlib.sha1(b'blob '+str(source.stat().st_size).encode()+b'\0'+source.read_bytes()).hexdigest()
    metadata, downloads, payloads, native = {}, {}, {}, {}
    artifacts = deepcopy(completion.ARTIFACTS)
    for platform, label in (('macos', 'macOS-arm64'), ('windows', 'Windows-x64')):
        prefix = f'A7CR-BIN-Studio-{completion.VERSION}'
        names = {prefix+'-'+label+'-validation.zip', prefix+'-source.zip', 'BIN-STUDIO-USAGE.zh-CN.txt'}
        names |= {prefix+'-'+label+'.dmg'} if platform == 'macos' else {
            prefix+'-'+label+'-Setup.exe', prefix+'-'+label+'-portable.zip'}
        members = {name: ('synthetic '+name).encode() for name in names}
        payloads.update(members)
        members['SHA256SUMS.txt'] = ''.join(f'{sha(raw)}  {name}\n' for name, raw in sorted(members.items())).encode()
        raw = archive(members)
        artifacts[platform]['digest'] = 'sha256:'+sha(raw)
        item = artifacts[platform]
        metadata[item['id']] = {**item, 'expired': False, 'size_in_bytes': len(raw)}
        downloads[f'actions/artifacts/{item["id"]}/zip'] = raw
        native[platform] = {'synthetic_inspection': label}
    monkeypatch.setattr(completion, 'ARTIFACTS', artifacts)
    reviewers = ['native-macos-review', 'native-windows-review', 'native-recipe-contract-review']
    publication = dict(schema='a7cr-bin-studio-publication-request-v1', version=completion.VERSION,
        tag=completion.TAG, source_commit=completion.SOURCE, build_run_id=completion.BUILD_RUN,
        artifacts=artifacts, reviewers=reviewers, review_records={})
    reviews = {}
    for reviewer in reviewers:
        record = dict(reviewer=reviewer, source_commit=completion.SOURCE, build_run_id=completion.BUILD_RUN,
                      artifacts=artifacts, camera_io=False, hardware_acceptance='pending', ok=True)
        path = f'reviews/{reviewer}.json'
        target = tmp_path/path
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(encoded(record))
        item = {'path': path, 'sha256': sha(target.read_bytes())}
        publication['review_records'][reviewer] = item
        reviews[reviewer] = {**item, 'record': record}
    request = tmp_path/'.github/bin-studio-publication.json'
    request.parent.mkdir()
    request.write_bytes(encoded(publication))
    monkeypatch.setattr(completion, 'REQUEST_SHA256', sha(request.read_bytes()))
    previous = {tag: {'release_id': i, 'assets': [], 'tag_commit': {'type': 'commit', 'sha': 'e'*40}}
                for i, tag in enumerate(sorted(completion.PREVIOUS_TAGS), 100)}
    receipt = dict(schema='a7cr-bin-studio-publication-v1', version=completion.VERSION,
        tag=completion.TAG, source_commit=completion.SOURCE, build_run_id=completion.BUILD_RUN,
        reviewers=reviewers, reviews=reviews, artifact_inputs=artifacts, native=native,
        camera_io=False, hardware_acceptance='pending', previous_releases=deepcopy(previous),
        assets=[{'name': name, 'bytes': len(raw), 'sha256': sha(raw)} for name, raw in sorted(payloads.items())])
    receipt_raw = encoded(receipt)
    payloads['PUBLICATION.json'] = receipt_raw
    sums = ''.join(f'{sha(raw)}  {name}\n' for name, raw in sorted(payloads.items())).encode()
    payloads['SHA256SUMS.txt'] = sums
    receipt_archive = archive({'release/PUBLICATION.json': receipt_raw, 'release/SHA256SUMS.txt': sums})
    monkeypatch.setattr(completion, 'RECEIPT_ARCHIVE_SHA256', sha(receipt_archive))
    monkeypatch.setattr(completion, 'RECEIPT_SHA256', sha(receipt_raw))
    monkeypatch.setattr(completion, 'SUMS_SHA256', sha(sums))
    metadata[completion.RECEIPT_ARTIFACT] = dict(id=completion.RECEIPT_ARTIFACT,
        name='bin-studio-publication-'+completion.FIRST_COMMIT, expired=False,
        digest='sha256:'+sha(receipt_archive), size_in_bytes=len(receipt_archive),
        workflow_run={'id': completion.FIRST_RUN, 'head_sha': completion.FIRST_COMMIT})
    downloads[f'actions/artifacts/{completion.RECEIPT_ARTIFACT}/zip'] = receipt_archive
    assets = []
    for i, (name, raw) in enumerate(sorted(payloads.items()), 200):
        assets.append(dict(id=i, name=name, size=len(raw), digest='sha256:'+sha(raw), state='uploaded',
                           browser_download_url=f'https://example.invalid/{name}'))
        downloads[f'releases/assets/{i}'] = raw
    state = SimpleNamespace(root=tmp_path, calls=[], downloads=downloads, downloaded=[],
        metadata=metadata, previous=previous, inspected=[], source=source, request=request,
        release=dict(id=completion.RELEASE_ID, tag_name=completion.TAG, draft=True, prerelease=True,
                     name='Original reviewed draft', body='Original notes', target_commitish='main',
                     assets=assets, html_url='https://example.invalid/release'),
        tag={'object': {'type': 'commit', 'sha': completion.SOURCE}},
        race_before_patch=False, mutate_after_patch=False, release_reads=0)

    def api(endpoint, *args):
        state.calls.append((endpoint, args))
        if args:
            assert endpoint == f'releases/{completion.RELEASE_ID}'
            assert args == ('--method', 'PATCH', '-F', 'draft=false', '-F', 'prerelease=true', '-f', 'make_latest=false')
            state.release['draft'] = False
            if state.mutate_after_patch:
                state.release['assets'][0]['id'] += 1000
            return deepcopy(state.release)
        if endpoint == f'releases/{completion.RELEASE_ID}':
            state.release_reads += 1
            if state.race_before_patch and state.release_reads == 2:
                state.release['body'] = 'changed during download'
            return deepcopy(state.release)
        if endpoint == 'git/ref/tags/'+completion.TAG:
            return deepcopy(state.tag)
        if endpoint == f'git/commits/{completion.SOURCE}':
            return {'sha': completion.SOURCE, 'tree': {'sha': completion.SOURCE_TREE}}
        if endpoint == f'git/trees/{completion.SOURCE_TREE}?recursive=1':
            return {'sha': completion.SOURCE_TREE, 'truncated': False,
                    'tree': [{'path': 'bin_studio/__init__.py', 'type': 'blob', 'sha': source_blob}]}
        if endpoint in (f'actions/runs/{completion.BUILD_RUN}', f'actions/runs/{completion.FIRST_RUN}'):
            original = endpoint.endswith(str(completion.FIRST_RUN))
            return dict(head_sha=completion.FIRST_COMMIT if original else completion.SOURCE,
                        status='completed', conclusion='failure' if original else 'success',
                        path='.github/workflows/'+('publish-bin-studio.yml' if original else 'bin-studio.yml'))
        if endpoint.endswith('/jobs?per_page=100'):
            return {'jobs': [{'name': n, 'conclusion': 'success'} for n in ('macos', 'windows')]}
        if endpoint == f'actions/runs/{completion.BUILD_RUN}/artifacts?per_page=100':
            return {'artifacts': [deepcopy(metadata[x['id']]) for x in artifacts.values()]}
        if endpoint == f'actions/artifacts/{completion.RECEIPT_ARTIFACT}':
            return deepcopy(metadata[completion.RECEIPT_ARTIFACT])
        raise AssertionError('Unexpected endpoint: '+endpoint)

    def download(endpoint, target, *, binary=False):
        assert binary == endpoint.startswith('releases/assets/')
        state.downloaded.append(endpoint)
        with Path(target).open('xb') as handle:
            handle.write(state.downloads[endpoint])

    def inspect(folder, label, commit, git_tree):
        assert commit == completion.SOURCE and git_tree == {'bin_studio/__init__.py': source_blob}
        state.inspected.append(label)
        return {'source_tree': {'same': 'synthetic'}, 'synthetic_inspection': label}

    monkeypatch.setattr(completion, 'api', api)
    monkeypatch.setattr(completion, 'download', download)
    monkeypatch.setattr(completion, 'inspect_native', inspect)
    monkeypatch.setattr(completion, 'existing_identity', lambda tag: deepcopy(state.previous[tag]))
    return state


def execute(state, **kwargs):
    return completion.complete(state.root/'output', **kwargs)


def test_only_exact_release_is_patched_after_all_asset_bytes_are_verified(recovery):
    result = execute(recovery)
    assert result['ok'] and result['published'] and result['assets_unchanged']
    assert recovery.inspected == ['macOS-arm64', 'Windows-x64']
    assert sum(x.startswith('releases/assets/') for x in recovery.downloaded) == 9
    assert len(recovery.downloaded) == 12
    assert sum(bool(args) for _, args in recovery.calls) == 1
    assert all(not path.startswith('releases/tags/') for path, _ in recovery.calls)
    receipt = json.loads((recovery.root/'output/published-assets.json').read_text())
    assert receipt['release_id'] == completion.RELEASE_ID and len(receipt['assets']) == 9


def test_check_only_performs_full_validation_without_publication(recovery):
    result = execute(recovery, check_only=True)
    assert result['ok'] and not result['published'] and not result['publication_attempted']
    assert len(recovery.downloaded) == 12
    assert not any(args for _, args in recovery.calls)
    assert not (recovery.root/'output/published-assets.json').exists()


@pytest.mark.parametrize('fault', ['request', 'review', 'source', 'receipt_archive', 'native_archive',
                                   'server_bytes', 'tag', 'old_release', 'already_published'])
def test_changed_input_stops_before_any_remote_write(recovery, fault):
    if fault == 'request':
        recovery.request.write_bytes(recovery.request.read_bytes()+b' ')
    elif fault == 'review':
        (recovery.root/'reviews/native-macos-review.json').write_text('{}')
    elif fault == 'source':
        recovery.source.write_text('changed')
    elif fault == 'receipt_archive':
        recovery.downloads[f'actions/artifacts/{completion.RECEIPT_ARTIFACT}/zip'] += b' '
    elif fault == 'native_archive':
        recovery.downloads[f'actions/artifacts/{completion.ARTIFACTS["windows"]["id"]}/zip'] += b' '
    elif fault == 'server_bytes':
        recovery.downloads['releases/assets/200'] += b' '
    elif fault == 'tag':
        recovery.tag['object']['sha'] = 'f'*40
    elif fault == 'old_release':
        recovery.previous['firmware-v2.51']['release_id'] += 1
    elif fault == 'already_published':
        recovery.release['draft'] = False
    with pytest.raises(ValueError):
        execute(recovery)
    assert not any(args for _, args in recovery.calls)
    receipt = json.loads((recovery.root/'output/completion-receipt.json').read_text())
    assert receipt['ok'] is False and receipt['publication_attempted'] is False
    assert not (recovery.root/'output/published-assets.json').exists()


def test_draft_changed_during_download_is_rejected_before_patch(recovery):
    recovery.race_before_patch = True
    with pytest.raises(ValueError, match='Draft changed'):
        execute(recovery)
    assert len(recovery.downloaded) == 12 and not any(args for _, args in recovery.calls)


def test_post_patch_asset_replacement_cannot_issue_success_receipt(recovery):
    recovery.mutate_after_patch = True
    with pytest.raises(ValueError, match='assets differ'):
        execute(recovery)
    assert sum(bool(args) for _, args in recovery.calls) == 1
    result = json.loads((recovery.root/'output/completion-receipt.json').read_text())
    assert result['ok'] is False and result['publication_attempted'] is True
    assert result['publication_state'] == 'unverified_after_patch'
    assert not (recovery.root/'output/published-assets.json').exists()

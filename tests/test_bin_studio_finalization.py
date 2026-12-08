"""Synthetic API regressions for the final publication coordinator, not native evidence."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import finalize_bin_studio_draft as finalizer


def encoded(value):
    return json.dumps(value, sort_keys=True).encode('utf-8')


@pytest.fixture
def draft(tmp_path, monkeypatch):
    commit, run_id, release_id = 'a' * 40, 17, 19
    artifacts = {key: {'id': i, 'name': f'bin-studio-{key}-{commit}', 'digest': 'sha256:' + str(i) * 64}
                 for i, key in enumerate(('macos', 'windows'), 1)}
    previous = {tag: {'release_id': i, 'assets': [], 'tag_commit': {'type': 'commit', 'sha': 'c' * 40}}
                for i, tag in enumerate(sorted(finalizer.PREVIOUS_TAGS), 100)}
    publication = {'schema': 'a7cr-bin-studio-publication-request-v1', 'version': finalizer.VERSION,
                   'tag': finalizer.TAG, 'source_commit': commit, 'build_run_id': run_id,
                   'artifacts': artifacts, 'reviewers': ['one', 'two', 'three'], 'review_records': {}}
    reviews = {}
    for reviewer in publication['reviewers']:
        record = {'reviewer': reviewer, 'source_commit': commit, 'build_run_id': run_id, 'ok': True,
                  'artifacts': artifacts, 'camera_io': False, 'hardware_acceptance': 'pending'}
        path = f'reviews/{reviewer}.json'
        target = tmp_path / path
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(encoded(record))
        item = {'path': path, 'sha256': hashlib.sha256(target.read_bytes()).hexdigest()}
        publication['review_records'][reviewer] = item
        reviews[reviewer] = {**item, 'record': record}
    payloads = [{'name': name, 'bytes': len(name), 'sha256': hashlib.sha256(name.encode()).hexdigest()}
                for name in sorted(finalizer.ASSET_NAMES - {'PUBLICATION.json', 'SHA256SUMS.txt'})]
    receipt = {'schema': 'a7cr-bin-studio-publication-v1', 'version': finalizer.VERSION,
               'tag': finalizer.TAG, 'source_commit': commit, 'build_run_id': run_id,
               'reviewers': publication['reviewers'], 'reviews': reviews, 'artifact_inputs': artifacts,
               'previous_releases': previous, 'camera_io': False, 'hardware_acceptance': 'pending',
               'assets': payloads}
    receipt_bytes = encoded(receipt)
    assets = [{'id': i, 'name': p['name'], 'size': p['bytes'], 'digest': 'sha256:' + p['sha256'],
               'state': 'uploaded'} for i, p in enumerate(payloads, 200)]
    assets += [{'id': 208, 'name': 'PUBLICATION.json', 'size': len(receipt_bytes),
                'digest': 'sha256:' + hashlib.sha256(receipt_bytes).hexdigest(), 'state': 'uploaded'},
               {'id': 209, 'name': 'SHA256SUMS.txt', 'size': 856, 'digest': 'sha256:' + 'd' * 64, 'state': 'uploaded'}]
    (tmp_path / '.github').mkdir()
    pubpath = tmp_path / '.github/bin-studio-publication.json'
    pubpath.write_bytes(encoded(publication))
    request = {'schema': 'a7cr-bin-studio-finalization-request-v1', 'release_id': release_id,
               'tag': finalizer.TAG, 'source_commit': commit, 'build_run_id': run_id,
               'publication_request_sha256': hashlib.sha256(pubpath.read_bytes()).hexdigest(),
               'publication_receipt_sha256': hashlib.sha256(receipt_bytes).hexdigest(),
               'expected_assets': deepcopy(assets), 'previous_releases': deepcopy(previous)}
    state = SimpleNamespace(request=request, receipt=receipt_bytes, previous=previous, calls=[],
        root=tmp_path, tag={'object': {'type': 'commit', 'sha': commit}},
        release={'id': release_id, 'tag_name': finalizer.TAG, 'draft': True, 'prerelease': True,
                 'name': 'Reviewed BIN Studio', 'body': 'Original release notes', 'target_commitish': 'main',
                 'assets': assets, 'html_url': f'https://github.com/{finalizer.REPOSITORY}/releases/tag/{finalizer.TAG}'},
        run={'head_sha': commit, 'status': 'completed', 'conclusion': 'success', 'path': '.github/workflows/bin-studio.yml'},
        artifacts=[{**a, 'expired': False} for a in artifacts.values()], mutate_after_patch=False)

    def api(path, *args):
        state.calls.append((path, args))
        if args:
            assert path == f'releases/{release_id}'
            assert args == ('--method', 'PATCH', '-F', 'draft=false', '-F', 'prerelease=true', '-f', 'make_latest=false')
            state.release['draft'] = False
            if state.mutate_after_patch:
                state.release['assets'][0]['digest'] = 'sha256:' + 'f' * 64
            return deepcopy(state.release)
        if path.startswith('releases/'):
            return deepcopy(state.release)
        if path == 'git/ref/tags/' + finalizer.TAG:
            return deepcopy(state.tag)
        if path == f'actions/runs/{run_id}':
            return deepcopy(state.run)
        if path.endswith('/jobs?per_page=100'):
            return {'jobs': [{'name': p, 'conclusion': 'success'} for p in ('macos', 'windows')]}
        if path.endswith('/artifacts?per_page=100'):
            return {'artifacts': deepcopy(state.artifacts)}
        raise AssertionError('Unexpected API endpoint: ' + path)

    monkeypatch.setattr(finalizer, 'ROOT', tmp_path)
    monkeypatch.setattr(finalizer, 'api', api)
    monkeypatch.setattr(finalizer, 'download_publication', lambda asset: state.receipt)
    monkeypatch.setattr(finalizer, 'existing_identity', lambda tag: deepcopy(state.previous[tag]))
    monkeypatch.setenv('GITHUB_REPOSITORY', finalizer.REPOSITORY)
    monkeypatch.setenv('GITHUB_SHA', 'b' * 40)
    return state


def execute(state, *, check_only=False):
    request = state.root / 'request.json'
    request.write_bytes(encoded(state.request))
    return finalizer.finalize(request, state.root / 'output', check_only=check_only)


def test_check_only_verifies_receipt_and_records_no_mutation(draft):
    result = execute(draft, check_only=True)
    assert result['ok'] is True and result['check_only'] is True and result['published'] is False
    assert result['app_source_commit'] == 'a' * 40 and result['finalize_source_commit'] == 'b' * 40
    assert draft.release['draft'] is True
    assert not any(args for _, args in draft.calls)
    assert json.loads((draft.root / 'output/finalization-receipt.json').read_text()) == result


def test_finalization_only_patches_exact_release_and_rechecks_id_and_tag(draft):
    result = execute(draft)
    assert result['ok'] and result['published'] and result['assets_unchanged']
    writes = [(path, args) for path, args in draft.calls if args]
    assert len(writes) == 1 and writes[0][0] == 'releases/19'
    assert ('releases/tags/' + finalizer.TAG, ()) in draft.calls
    assert sum(path == 'releases/19' and not args for path, args in draft.calls) == 2


@pytest.mark.parametrize('fault', ['asset_hash', 'release_id', 'tag', 'published', 'source_tag',
                                  'native_failed', 'artifact_hash', 'review_bytes', 'receipt_bytes',
                                  'old_release', 'publication_request', 'receipt_hash'])
def test_bad_binding_is_rejected_before_any_mutation(draft, fault):
    if fault == 'asset_hash': draft.release['assets'][0]['digest'] = 'sha256:' + 'f' * 64
    elif fault == 'release_id': draft.release['id'] += 1
    elif fault == 'tag': draft.release['tag_name'] = 'unreviewed-tag'
    elif fault == 'published': draft.release['draft'] = False
    elif fault == 'source_tag': draft.tag['object']['sha'] = 'f' * 40
    elif fault == 'native_failed': draft.run['conclusion'] = 'failure'
    elif fault == 'artifact_hash': draft.artifacts[0]['digest'] = 'sha256:' + 'f' * 64
    elif fault == 'review_bytes': (draft.root / 'reviews/one.json').write_text('{}')
    elif fault == 'receipt_bytes': draft.receipt += b' '
    elif fault == 'old_release': draft.previous['firmware-v2.51']['release_id'] += 1
    elif fault == 'publication_request': draft.request['publication_request_sha256'] = 'f' * 64
    elif fault == 'receipt_hash': draft.request['publication_receipt_sha256'] = 'f' * 64
    with pytest.raises(ValueError): execute(draft)
    assert not any(args for _, args in draft.calls)
    result = json.loads((draft.root / 'output/finalization-receipt.json').read_text())
    assert result['ok'] is False and result['published'] is False and result['publication_attempted'] is False


def test_post_patch_asset_change_cannot_produce_success_receipt(draft):
    draft.mutate_after_patch = True
    with pytest.raises(ValueError, match='assets differ'): execute(draft)
    result = json.loads((draft.root / 'output/finalization-receipt.json').read_text())
    assert result['ok'] is False and result['published'] is False and result['publication_attempted'] is True
    assert sum(bool(args) for _, args in draft.calls) == 1

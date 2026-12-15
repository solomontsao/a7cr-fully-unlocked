import copy
import json

import pytest

from display_studio import project as storage
from display_studio.project import Project, canonical_bytes, sha256, strict_json_loads


def test_project_save_reopen_restore_and_stale_overwrite_protection(tmp_path):
    project = Project.new('Relative study')
    project.set_parameters({'temperature_mired': 12.5, 'tint_duv': .003, 'rgb_gain': [.9, .95, 1]})
    original = project.to_dict()
    path = tmp_path/'study.a7crdisplay'; first = project.save(path)
    loaded = Project.load(path)
    assert not loaded.is_dirty and loaded.file_sha256 == first
    assert loaded.to_dict() == original
    loaded.reset_parameters(); assert loaded.is_dirty
    loaded.set_parameters(original['payload']['parameters'])
    assert loaded.to_dict() == original
    with pytest.raises(FileExistsError): loaded.save(path)
    loaded.set_title('Changed')
    with pytest.raises(ValueError): loaded.save(path, overwrite=True)
    with pytest.raises(ValueError): loaded.save(path, overwrite=True, expected_sha256='0'*64)
    assert Project.load(path).to_dict() == original
    loaded.save(path, overwrite=True, expected_sha256=first)
    assert Project.load(path).title == 'Changed'


def test_invalid_edit_is_transactional_and_exposed_values_are_copies():
    project = Project.new(); previous = project.to_dict()
    for value in ({'contrast': 2}, {'hue_degrees': float('nan')}, {'unknown': 1}):
        with pytest.raises(ValueError): project.set_parameters(value)
        assert project.to_dict() == previous
    with pytest.raises(ValueError): project.set_title('')
    assert project.to_dict() == previous
    parameters = project.parameters; parameters['rgb_gain'][0] = .25
    document = project.to_dict(); document['payload']['target']['model'] = 'Other'
    assert project.to_dict() == previous


@pytest.mark.parametrize('raw', [b'{"x":1,"x":2}', b'{"nested":{"x":1,"x":2}}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e999}', b'\xff'])
def test_duplicate_nonfinite_and_bad_utf8_json_rejected(raw):
    with pytest.raises(ValueError): strict_json_loads(raw)


def test_schema_digest_target_and_claim_tampering_rejected(tmp_path):
    path = tmp_path/'tampered.json'
    for change in ('digest', 'target', 'claim', 'numeric-claim', 'schema', 'unknown'):
        data = Project.new().to_dict()
        if change == 'digest': data['payload']['title'] = 'Changed'
        elif change == 'target': data['payload']['target']['surface'] = 'capture'
        elif change == 'claim': data['payload']['verification']['hardware_verified'] = True
        elif change == 'numeric-claim': data['payload']['verification']['hardware_verified'] = 0
        elif change == 'schema': data['schema'] = 'foreign/1'
        else: data['payload']['extra'] = True
        if change != 'digest': data['payload_sha256'] = sha256(canonical_bytes(data['payload']))
        path.write_text(json.dumps(data))
        with pytest.raises(ValueError): Project.load(path)


def test_failed_atomic_replace_preserves_existing_file_and_cleans_temporaries(tmp_path, monkeypatch):
    project = Project.new(); path = tmp_path/'p.json'; digest = project.save(path)
    previous = path.read_bytes(); project.set_title('After')
    def fail(*unused): raise OSError('Injected replacement failure')
    monkeypatch.setattr(storage.os, 'replace', fail)
    with pytest.raises(OSError): project.save(path, overwrite=True, expected_sha256=digest)
    assert path.read_bytes() == previous
    assert {p.name for p in tmp_path.iterdir()} == {'p.json'}
    assert project.is_dirty


def test_no_overwrite_publish_race_and_links_are_safe(tmp_path, monkeypatch):
    path = tmp_path/'p.json'; original_link = storage.os.link
    def race(source, target):
        path.write_bytes(b'Another writer')
        return original_link(source, target)
    monkeypatch.setattr(storage.os, 'link', race)
    with pytest.raises(FileExistsError): Project.new().save(path)
    assert path.read_bytes() == b'Another writer'
    assert {p.name for p in tmp_path.iterdir()} == {'p.json'}


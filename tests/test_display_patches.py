import hashlib
import json
import struct
from types import SimpleNamespace

from PIL import Image
import pytest

from display_studio import patches
from display_studio.patches import generate_patches, patch_set, verify_patch_manifest


def test_profile_creation_time_is_stable_and_icc_id_recomputed(monkeypatch):
    # A repeat save must not change solely because LittleCMS used the clock.
    original = patches._reference_profile()
    first, second = bytearray(original), bytearray(original)
    first[24:36] = struct.pack('>6H', 2030, 1, 1, 0, 0, 0)
    second[24:36] = struct.pack('>6H', 2040, 2, 2, 2, 2, 2)
    second[84:100] = bytes.fromhex('aa' * 16)
    serializations = iter((bytes(first), bytes(second)))
    monkeypatch.setattr(patches.ImageCms, 'ImageCmsProfile', lambda unused: SimpleNamespace(tobytes=lambda: next(serializations)))
    rebuilt = patches._reference_profile()
    assert rebuilt == patches._reference_profile() == original
    assert rebuilt[24:36] == struct.pack('>6H', 2026, 12, 15, 0, 0, 0)
    identifier_input = bytearray(rebuilt)
    for start, end in ((44, 48), (64, 68), (84, 100)):
        identifier_input[start:end] = bytes(end - start)
    assert rebuilt[84:100] == hashlib.md5(identifier_input, usedforsecurity=False).digest()


@pytest.mark.parametrize('formats', [([],), ('png', 'png'), ('gif',), (True,), ()])
def test_invalid_format_lists_fail_before_creating_output(tmp_path, formats):
    with pytest.raises(ValueError):
        generate_patches(tmp_path / 'invalid', formats=formats)
    assert not list(tmp_path.iterdir())


def test_presets_are_independent_reference_samples_with_exact_counts():
    assert len(patch_set('standard30')) == 30
    gray = patch_set('gray17')
    assert len(gray) == 17 and gray[0]['rgb'] == [0, 0, 0] and gray[-1]['rgb'] == [255, 255, 255]
    assert len(patch_set('primaries6')) == 6
    edited = patch_set(); edited[0]['rgb'][0] = 255
    assert patch_set()[0]['rgb'][0] == 0


def test_actual_png_jpeg_pixels_profiles_hashes_and_complete_manifest(tmp_path):
    target = tmp_path/'patches'
    manifest = generate_patches(target, preset='primaries6', size=(32, 24))
    assert verify_patch_manifest(target) == manifest
    assert len(manifest['files']) == 13  # Twelve images plus the reference ICC.
    assert {p.name for p in target.iterdir()} == set(manifest['files']) | {'manifest.json'}
    assert manifest['camera_playback_verified'] is False
    for patch in manifest['patches']:
        with Image.open(target/(patch['id']+'.png')) as image:
            assert image.mode == 'RGB' and image.size == (32, 24)
            assert image.getpixel((0, 0)) == tuple(patch['rgb'])
            assert all(pair == (value, value) for pair, value in zip(image.getextrema(), patch['rgb']))
            assert image.info['icc_profile'] == (target/'reference-srgb.icc').read_bytes()


@pytest.mark.parametrize('rows', [
    [{'id': '../bad', 'rgb': [0, 0, 0]}],
    [{'id': 'A', 'rgb': [0, 0, 0]}, {'id': 'a', 'rgb': [1, 1, 1]}],
    [{'id': 'CON', 'rgb': [0, 0, 0]}],
    [{'id': 'a', 'rgb': [True, 0, 0]}],
    [{'id': 'a', 'rgb': [256, 0, 0]}],
])
def test_bad_patch_definitions_create_no_output(tmp_path, rows):
    with pytest.raises(ValueError): generate_patches(tmp_path/'bad', patches=rows)
    assert list(tmp_path.iterdir()) == []


def test_existing_output_and_interrupted_encoding_preserve_files(tmp_path, monkeypatch):
    target = tmp_path/'existing'; target.mkdir(); (target/'keep').write_bytes(b'keep')
    with pytest.raises(FileExistsError): generate_patches(target)
    assert (target/'keep').read_bytes() == b'keep'
    original_save = Image.Image.save
    calls = 0
    def failing_save(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2: raise OSError('Injected encoding failure')
        return original_save(*args, **kwargs)
    monkeypatch.setattr(Image.Image, 'save', failing_save)
    with pytest.raises(OSError): generate_patches(tmp_path/'new', preset='primaries6', size=(16, 16))
    assert {p.name for p in tmp_path.iterdir()} == {'existing'}


def test_atomic_directory_commit_does_not_replace_a_racing_directory(tmp_path, monkeypatch):
    destination = tmp_path/'race'; original = patches._commit_directory
    def racing(source, target):
        destination.mkdir(); (destination/'keep').write_bytes(b'other writer')
        original(source, target)
    monkeypatch.setattr(patches, '_commit_directory', racing)
    with pytest.raises((FileExistsError, OSError)):
        generate_patches(destination, preset='primaries6', size=(16, 16), formats=('png',))
    assert {p.name for p in destination.iterdir()} == {'keep'}
    assert {p.name for p in tmp_path.iterdir()} == {'race'}


def test_manifest_verifier_rejects_extra_missing_tampered_and_claimed_files(tmp_path):
    target = tmp_path/'bundle'; generate_patches(target, preset='primaries6', size=(16, 16), formats=('png',))
    (target/'extra').write_bytes(b'x')
    with pytest.raises(ValueError): verify_patch_manifest(target)
    (target/'extra').unlink()
    original = (target/'red.png').read_bytes(); (target/'red.png').write_bytes(original + b'x')
    with pytest.raises(ValueError): verify_patch_manifest(target)
    (target/'red.png').write_bytes(original)
    manifest = json.loads((target/'manifest.json').read_bytes()); manifest['camera_playback_verified'] = True
    (target/'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError): verify_patch_manifest(target)

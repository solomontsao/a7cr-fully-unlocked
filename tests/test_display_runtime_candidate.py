"""Portable configuration/resource and rejection checks; no firmware fixture."""
from pathlib import Path
import struct

import pytest

from tools.display_calibration.candidate import build_candidate, load_resource, restore_candidate
from tools.display_calibration.config import CONFIG_BYTES, make_config, parse_config, compose_fixed
from tests.test_display_runtime import native_fixture


def test_bundled_consumer_is_bound_to_its_exact_sources_and_both_layouts():
    code, manifest = load_resource()
    assert len(code) == manifest['resource_bytes']
    assert set(manifest['variants']) == {'2.53', '2.70'}
    assert manifest['memory_permissions_modified'] is False
    for variant in manifest['variants'].values():
        assert 'dc_rgb_entry' in variant['entries']
        assert 'dc_rgb_getter' not in variant['entries']


def test_corrupt_resource_is_rejected_without_assembling_any_firmware(monkeypatch):
    read = Path.read_bytes
    def altered(path):
        raw = read(path)
        return bytes([raw[0] ^ 1]) + raw[1:] if path.name == 'consumer-thumb-v1.bin' else raw
    monkeypatch.setattr(Path, 'read_bytes', altered)
    with pytest.raises(ValueError, match='identity'):
        load_resource()


def test_changed_consumer_source_is_rejected(monkeypatch):
    read = Path.read_bytes
    monkeypatch.setattr(Path, 'read_bytes', lambda p: read(p) + b'\n' if p.name == 'consumer.c' else read(p))
    with pytest.raises(ValueError, match='source differs'):
        load_resource()


@pytest.mark.parametrize('enabled', [False, True])
def test_identity_fixed_configuration_preserves_every_native_word(enabled):
    raw, report = make_config(enabled=enabled)
    assert len(raw) == CONFIG_BYTES
    assert report['effectful'] is False
    baseline = native_fixture()
    assert compose_fixed(baseline, raw) is baseline


def test_fixed_composition_preserves_offsets_and_is_repeatable():
    raw, report = make_config({'hue_degrees': 4, 'gamma_relative': 1.3, 'rgb_gain': [.7, .8, .9]})
    baseline = native_fixture()
    first = compose_fixed(baseline, raw)
    assert first != baseline
    assert first.matrix2_words[9:] == baseline.matrix2_words[9:]
    assert compose_fixed(baseline, raw) == first
    assert report['effectful']


@pytest.mark.parametrize('offset,value', [(4, 2), (8, 0), (12, 2), (16, 1), (20, 49), (24, 1),
                                         (28, 1), (32, 65537), (44, 262145)])
def test_malformed_fixed_headers_or_multipliers_rejected(offset, value):
    raw = bytearray(make_config()[0])
    struct.pack_into('<I', raw, offset, value)
    with pytest.raises(ValueError):
        parse_config(bytes(raw))


@pytest.mark.parametrize('changed', ['endpoints', 'range', 'ordering', 'truncated', 'trailing'])
def test_invalid_native_transfer_table_rejected(changed):
    raw = bytearray(make_config()[0])
    if changed == 'endpoints':
        struct.pack_into('<H', raw, 80, 1)
    elif changed == 'range':
        struct.pack_into('<H', raw, 80 + 100 * 2, 2048)
    elif changed == 'ordering':
        struct.pack_into('<H', raw, 80 + 100 * 2, 1)
    elif changed == 'truncated':
        raw.pop()
    else:
        raw.append(0)
    with pytest.raises(ValueError):
        parse_config(bytes(raw))


@pytest.mark.parametrize('cp,ap', [(b'', b''), (b'unknown CP', b'unknown AP'), (bytearray(b'CP'), b'AP')])
def test_unknown_images_never_create_a_candidate(cp, ap):
    with pytest.raises(ValueError):
        build_candidate(cp, ap)


@pytest.mark.parametrize('record', [None, {}, {'schema': 'other'}, {'schema': 'a7cr-display-cp-restoration/1'}])
def test_unknown_restoration_records_rejected(record):
    with pytest.raises(ValueError):
        restore_candidate(b'not a candidate', record)

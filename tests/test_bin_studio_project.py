import base64
import hashlib
import json
from pathlib import Path
import struct
from types import SimpleNamespace

import pytest

from bin_studio.icons import generate_icons, rgba_bytes
from bin_studio.project import DEFAULT_SHA256, Project, ProjectError, scale_table
from tools.sd_lut.a7cr6 import A7CR6, VIEW_KEYS, build, fnv1a32


def converted():
    values = ([-64, -63, -3, -1, 0, 1, 3, 62, 63] * 135)
    return SimpleNamespace(table=struct.pack('<1215b', *values),
                           source={'kind': 'cube', 'filename': 'Moved later.cube', 'sha256': 'a' * 64},
                           report={'quality': {'rmse': 0.014}, 'metrics_strength': 1.0})


def repack(document):
    raw = json.dumps(document['payload'], ensure_ascii=False, sort_keys=True,
                     separators=(',', ':'), allow_nan=False).encode()
    document['sha256'] = hashlib.sha256(raw).hexdigest()
    return json.dumps(document, ensure_ascii=False).encode()


def test_bundled_examples_round_trip_without_any_edit():
    p = Project.new_default()
    assert hashlib.sha256(p.to_bin()).hexdigest() == DEFAULT_SHA256
    assert [s['code'] for s in p.slots] == ['X1D', '5207', 'TEL', 'M9', 'NC', 'RN']


@pytest.mark.parametrize('version,size,icons', [(6, 83802, 12), (7, 136026, 24)])
def test_six_distinct_custom_slots_strictly_reparse(tmp_path, version, size, icons):
    p = Project.new_neutral()
    for index in range(6):
        p.rename_slot(index, f'My look {index + 1}', f'L{index + 1}')
        p.apply_conversion(index, converted(), strength=(index + 1) / 6)
    path = tmp_path / 'A7CR6.BIN'
    report = p.export_bin(path, format_version=version)
    parsed = A7CR6.load(path)
    assert len(path.read_bytes()) == size and len(parsed.icons) == icons
    assert parsed.long_names == [f'My look {i + 1}' for i in range(6)]
    assert len(set(t[0] for t in parsed.tables)) == 6
    assert parsed.raw == build(parsed.to_slots(), format_version=version)
    assert report['sha256'] == hashlib.sha256(parsed.raw).hexdigest()
    assert [int(s['cp_fnv1a32'], 16) for s in report['slots']] == [fnv1a32(t[0]) for t in parsed.tables]
    assert report['camera_io'] is False


def test_strength_rounding_and_return_to_original_are_not_cumulative():
    p = Project.new_neutral(); p.apply_conversion(0, converted())
    original = p.slots[0]['table']
    p.set_strength(0, .5)
    assert struct.unpack('<9b', p.slots[0]['table'][:9]) == (-32, -32, -2, 0, 0, 0, 2, 31, 32)
    p.set_strength(0, 0)
    assert p.slots[0]['table'] == bytes(1215)
    p.set_strength(0, 1)
    assert p.slots[0]['table'] == original
    assert p.slots[0]['report'] == converted().report


@pytest.mark.parametrize('strength', [-.1, 1.001, float('nan'), float('inf'), True, '0.5'])
def test_invalid_strength_preserves_valid_state(strength):
    p = Project.new_default(); before = p.to_bin(); rev = p.revision
    with pytest.raises(ProjectError): p.set_strength(0, strength)
    assert p.to_bin() == before and p.revision == rev


@pytest.mark.parametrize('name,code', [('', 'AA'), ('X' * 32, 'AA'), ('胶片', 'AA'), ('abc\n', 'AA'),
                                      ('Valid', 'aB'), ('Valid', 'A'), ('Valid', 'ABCDE'), ('Valid', 'A_')])
def test_invalid_label_never_changes_old_slot(name, code):
    p = Project.new_default(); before = p.to_bin()
    with pytest.raises(ValueError): p.rename_slot(0, name, code)
    assert p.to_bin() == before


def test_bad_conversion_preserves_previous_table_and_metadata():
    p = Project.new_default(); before = p.slots
    bad = converted(); bad.table = b'\x40' * 1215
    with pytest.raises(ValueError): p.apply_conversion(3, bad)
    assert p.slots == before


def test_project_is_self_contained_with_unicode_path_and_moved_source(tmp_path):
    p = Project.new_neutral(); p.apply_conversion(2, converted(), .7)
    p.rename_slot(2, 'Independent', 'IN3')
    project_path = tmp_path / '六槽 项目.a7crproject'
    p.save(project_path)
    q = Project.load(project_path)
    assert q.to_bin() == p.to_bin() and q.slots == p.slots
    assert not p.is_dirty and not q.is_dirty
    q.set_strength(2, .25); q.rename_slot(2, 'New label', 'NEW')
    q.export_bin(tmp_path / '结果.BIN')
    q.save(tmp_path / '另存.a7crproject')
    assert Project.load(tmp_path / '另存.a7crproject').slots == q.slots
    assert not any('Moved later.cube' == f.name for f in tmp_path.iterdir())


def test_slot_views_are_defensive_copies():
    p = Project.new_neutral(); old = p.to_bin()
    view = p.slots; view[0]['name'] = 'Changed outside API'; view[0]['source']['kind'] = 'other'
    assert p.to_bin() == old and p.slots[0]['source']['kind'] == 'neutral'


def test_output_overwrite_is_explicit_and_preserves_existing(tmp_path):
    p = Project.new_neutral(); destination = tmp_path / 'existing.BIN'; destination.write_bytes(b'keep me')
    with pytest.raises(FileExistsError): p.export_bin(destination)
    assert destination.read_bytes() == b'keep me'
    p.export_bin(destination, overwrite=True)
    assert destination.read_bytes() == p.to_bin()
    assert not list(tmp_path.glob('.a7cr-bin-*.tmp'))


def test_save_rejects_existing_project_until_explicit_overwrite(tmp_path):
    p = Project.new_neutral(); path = tmp_path / 'project.a7crproject'; p.save(path)
    original = path.read_bytes(); p.rename_slot(0, 'Changed', 'ED')
    with pytest.raises(FileExistsError): p.save(path)
    assert path.read_bytes() == original and p.is_dirty
    p.save(path, overwrite=True)
    assert Project.load(path).to_bin() == p.to_bin() and not p.is_dirty


def test_corruption_without_recomputed_digest_is_rejected(tmp_path):
    p = Project.new_neutral(); path = tmp_path / 'project.a7crproject'; p.save(path)
    obj = json.loads(path.read_bytes()); obj['payload']['slots'][0]['name'] = 'Tampered'
    path.write_text(json.dumps(obj))
    with pytest.raises(ProjectError, match='摘要'): Project.load(path)


@pytest.mark.parametrize('mutation', ['bad-coefficient', 'wrong-strength', 'wrong-generated-icon', 'extra-slot', 'truncated-icon', 'unknown-field'])
def test_recomputed_checksum_does_not_bypass_structural_checks(tmp_path, mutation):
    p = Project.new_neutral(); path = tmp_path / 'project.a7crproject'; p.save(path)
    obj = json.loads(path.read_bytes()); slot = obj['payload']['slots'][0]
    if mutation == 'bad-coefficient': slot['table'] = slot['base_table'] = base64.b64encode(b'\x40' * 1215).decode()
    elif mutation == 'wrong-strength':
        slot['base_table'] = base64.b64encode(b'\x01' * 1215).decode()
    elif mutation == 'wrong-generated-icon':
        raw = bytearray(base64.b64decode(slot['icon_compact'])); raw[20] ^= 1
        slot['icon_compact'] = base64.b64encode(raw).decode()
    elif mutation == 'extra-slot': obj['payload']['slots'].append(dict(slot))
    elif mutation == 'truncated-icon': slot['icon_sel'] = slot['icon_sel'][:-4]
    elif mutation == 'unknown-field': slot['load_external_path'] = '/not/read'
    path.write_bytes(repack(obj))
    with pytest.raises(ProjectError): Project.load(path)


def test_duplicate_fields_and_nonfinite_json_rejected(tmp_path):
    path = tmp_path / 'bad.a7crproject'
    for raw in [b'{"schema":"x","schema":"y"}', b'{"x":NaN}', b'[]', b'\xff']:
        path.write_bytes(raw)
        with pytest.raises(ProjectError): Project.load(path)


def test_copy_swap_and_reset_keep_generated_slot_numbers_consistent():
    p = Project.new_neutral(); p.rename_slot(0, 'Example', 'EX'); p.apply_conversion(0, converted())
    p.copy_slot(0, 4)
    assert p.slots[4]['table'] == p.slots[0]['table']
    assert p.slots[4]['icon_unsel'] != p.slots[0]['icon_unsel']
    p.swap_slots(0, 5)
    for index, slot in enumerate(p.slots):
        if slot['icon_origin'] == 'generated':
            assert {k:slot[k] for k in VIEW_KEYS} == generate_icons(slot['code'], index + 1)
    p.reset_slot(4); assert p.slots[4]['table'] == bytes(1215)
    A7CR6.parse(p.to_bin())


def test_text_generation_fits_four_characters_and_zero_padding():
    for code in ('IIII', 'MMMM', 'WWW1', '0123', 'Z9'):
        icons = generate_icons(code, 6)
        for key,raw in icons.items():
            small = key in VIEW_KEYS[2:]; width,height,stride = (58,30,64) if small else (70,35,80)
            assert len(rgba_bytes(raw, small=small)) == width * height * 4
            words = struct.unpack('<%dH' % (len(raw)//2), raw)
            assert all(v == 0 for y in range(height) for v in words[y*stride+width:(y+1)*stride])
            # Text is not blank and all visible pixels have opaque alpha.
            assert sum(v in (0xFFFF,0xF80F) for v in words) > 25
            assert all((v & 15) == 15 for y in range(height) for v in words[y*stride:y*stride+width])

"""Read-only local BIN/model probes; this is not a camera/video ISP emulator."""
import hashlib
import itertools
import json
from pathlib import Path
import sys
import numpy as np

root = Path(sys.argv[1]).resolve()
output = Path(sys.argv[2]).resolve()
sys.path.insert(0, str(root))
from tools.sd_lut.a7cr6 import A7CR6, FormatError, table_decode
from bin_studio.conversion.fit import decode, encode, interpolation, predict, model
from bin_studio.conversion import preview_table
from bin_studio.project import scale_table

sha = lambda data: hashlib.sha256(data).hexdigest()
inventory = json.loads((output / 'bin-local-inventory.json').read_text())
unique = {}
for row in inventory:
    unique.setdefault(row['sha256'], row)
files = []
tables = {}
for digest, row in unique.items():
    raw = Path(row['path']).read_bytes()
    assert sha(raw) == digest
    item = {'path': row['path'], 'sha256': digest, 'bytes': len(raw),
            'confirmed_incident_input': False}
    try:
        doc = A7CR6.parse(raw)
    except FormatError as exc:
        item.update(valid=False, error=str(exc))
    else:
        item.update(valid=True, version=doc.format_version,
                    payload_sha256=sha(raw[64:64 + 7290]), slots=[])
        for i, (table, planes) in enumerate(doc.tables):
            co = decode(table)
            assert encode(co) == table
            assert np.array_equal(co.T, np.array(planes))
            item['slots'].append({'slot': i + 1, 'code': doc.short_codes[i],
                'name': doc.long_names[i], 'table_sha256': sha(table),
                'minimum': int(co.min()), 'maximum': int(co.max()),
                'saturated_coefficients': int(np.count_nonzero((co == -64) | (co == 63))),
                'coefficient_count': 1215})
            tables.setdefault(sha(table), table)
    files.append(item)

accepted_bytes = []
for byte in range(256):
    raw = bytes([byte]) * 1215
    expected = byte < 64 or byte >= 192
    try:
        planes = table_decode(raw)
    except FormatError:
        assert not expected
    else:
        assert expected and planes[0][0] == (byte if byte < 128 else byte - 256)
        assert encode(decode(raw)) == raw
        accepted_bytes.append(byte)
assert len(accepted_bytes) == 128

rng = np.random.default_rng(252253)
samples = np.r_[rng.uniform(0, 1, (32768, 3)),
                np.repeat(np.linspace(0, 1, 4097)[:, None], 3, axis=1),
                np.array(list(itertools.product((0., 1.), repeat=3)))]
ids, weights = interpolation(samples)
assert ids.min() >= 0 and ids.max() <= 404
assert np.isfinite(weights).all() and weights.min() >= 0
assert np.max(np.abs(weights.sum(axis=1) - 1)) < 1e-12
for coefficient in [-64, 0, 63]:
    table = encode(np.full((405, 3), coefficient))
    tables.setdefault(sha(table), table)
alternating = encode(np.where(np.indices((405, 3)).sum(axis=0) % 2, 63, -64))
tables.setdefault(sha(alternating), alternating)

# 513 * 129 = 66177 pixels crosses preview_table's 65536-pixel split.
axis = np.linspace(0, 1, 129)
line = np.column_stack((axis, axis[::-1], np.full(129, .5)))
frame = np.repeat(line[None, :, :], 513, axis=0)
probes = []
for digest, table in tables.items():
    co = decode(table)
    predicted = predict(samples, co)
    assert np.isfinite(predicted).all() and predicted.min() >= 0 and predicted.max() <= 1
    permutation = rng.permutation(len(samples))
    permuted = predict(samples[permutation], co)
    perm_error = float(np.max(np.abs(permuted - predicted[permutation])))
    assert perm_error < 1e-12
    first = preview_table(frame, table)
    second = preview_table(frame, table)
    row_error = float(np.max(np.abs(first - first[0:1])))
    assert row_error < 1e-12 and np.array_equal(first, second)
    quantized = np.rint(first * 255).astype(np.uint8)
    assert np.array_equal(quantized, np.broadcast_to(quantized[0:1], quantized.shape))
    for strength in (0, .01, .37, .5, .99, 1):
        scaled = decode(scale_table(table, strength))
        assert scaled.min() >= -64 and scaled.max() <= 63
    probes.append({'table_sha256': digest, 'finite_bounded': True,
        'permutation_max_error': perm_error, 'row_max_error': row_error,
        'repeated_frame_byte_equal': True, 'all_rows_equal_after_8bit_quantization': True,
        'strength_values_checked': [0, .01, .37, .5, .99, 1]})

report = {'schema': 'a7cr-bin-video-host-probe-v1', 'ok': True,
    'source_commit': '808029f8a16a49db7727229ae33a647f2526f2eb',
    'numpy': np.__version__, 'scope': 'Host proxy model only; no Sony video ISP, sensor, DMA, encoder or frame-buffer execution.',
    'files': files, 'unique_file_count': len(files),
    'valid_file_count': sum(f['valid'] for f in files),
    'all_candidates_confirmed_incident_input': False,
    'signed7_encoding': {'accepted_byte_count': 128, 'rejected_byte_count': 128,
        'sign_extension_and_roundtrip': True},
    'interpolation': {'sample_count': len(samples), 'index_min': int(ids.min()),
        'index_max': int(ids.max()), 'weight_min': float(weights.min()),
        'distinct_nodes_touched': int(len(np.unique(ids))),
        'max_weight_sum_error': float(np.max(np.abs(weights.sum(axis=1) - 1)))},
    'model_sha256': model()[1], 'table_count_including_synthetic_extrema': len(probes),
    'frame_shape': list(frame.shape), 'frame_crosses_preview_chunk_boundary': True,
    'probes': probes, 'bottom_bar_reproduced': False,
    'interpretation': 'These inputs do not reproduce a position-locked or temporal artifact in the host model. Its pointwise stateless design cannot establish real camera video behavior.',
    'camera_io': False, 'hardware_acceptance': 'pending'}
(output / 'bin-host-probes.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({k: v for k, v in report.items() if k not in ('files', 'probes')}, ensure_ascii=False))

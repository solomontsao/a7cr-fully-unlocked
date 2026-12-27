"""Pure Python arithmetic and malformed sample checks. No CP binary required."""
import pytest
from tools.native_recipe import continuity_isp_audit as audit


def rows(post=False):
    # Synthetic invoices exercise the validator only. They are never evidence.
    cases = ({
        'absent': (10, 0, 0, 0, 16200, list(range(1, 11))),
        'stable': (1, 10, 1, 1, 3904, [1]),
        'once': (2, 10, 2, 2, 7208, [1, 6]),
        'every-loss': (10, 3, 3, 0, 16476, list(range(1, 11))),
    } if post else {
        'absent': (17, 0, 0, 0, 27540, list(range(1, 18))),
        'stable': (4, 17, 4, 1, 9280, [1, 2, 3, 4]),
        'once': (5, 17, 5, 2, 12584, [1, 2, 3, 4, 9]),
        'every-loss': (17, 6, 6, 0, 28092, list(range(1, 18))),
    })
    result = []
    uses = 10 if post else 17
    for slot in ((5,) if post else range(1, 7)):
        for case, (writes, queries, done, reads, total, at) in cases.items():
            row = dict(slot=slot, case=case, uses=uses, uploads=writes,
                       holds=uses - writes, queries=queries, completions=done,
                       readbacks=reads, write_at=at.copy(), format=8, revision=2,
                       parameter=21, write_bytes=1620 * writes, total_bytes=total,
                       service_bytes=total - 1620 * writes,
                       source_sha256=audit.SOURCE, payload_sha256=audit.PAYLOADS[slot - 1],
                       camera_io=False, hardware=False, physical_bandwidth=False,
                       device_enabled=False, **audit.BINDING)
            if not post:
                row['code'] = audit.CODES[slot - 1]
            result.append(row)
    return result


@pytest.mark.parametrize('post', [True, False])
def test_exact_cost_and_scope(post):
    check = audit.validate_post if post else audit.validate
    data = rows(post)
    result = check(data)
    assert check(data[::-1]) == result
    assert not any(result[k] for k in ('hardware', 'independent_isp_ack', 'device_enabled',
                    'physical_bandwidth', 'camera_io', 'skip_authorized', 'installable'))
    costs = result['cases']
    assert [costs[k]['total_bytes'] for k in ('absent', 'stable', 'once', 'every-loss')] == (
        [16200, 3904, 7208, 16476] if post else [165240, 55680, 75504, 168552])
    assert costs['stable']['saved_bytes'] == (12296 if post else 109560)
    assert costs['every-loss']['saved_bytes'] == (-276 if post else -3312)
    assert costs['stable']['uploads'] == (1 if post else 24)
    assert costs['stable']['holds'] == (9 if post else 78)


@pytest.mark.parametrize('field,value', [
    ('slot', True), ('slot', 7), ('case', 'future'), ('format', 7),
    ('revision', 1), ('revision', 3), ('parameter', 0), ('code', 'NC'),
    ('hardware', True), ('camera_io', 0), ('device_enabled', True),
    ('physical_bandwidth', True), ('holds', False), ('uses', 17.0),
    ('write_at', [True, 2, 3, 4]), ('write_at', [1, 2, 4, 3]),
    ('write_at', [1, 2, 3, 4, 5]), ('queries', 16), ('readbacks', True),
    ('completions', 3), ('readbacks', 0), ('write_bytes', 0),
    ('source_sha256', '0' * 64), ('payload_sha256', audit.PAYLOADS[1]),
    ('thumb_bytes', 0), ('service_bytes', -1), ('total_bytes', 9248),
    ('skip_authorized', True),
])
def test_partial_or_inconsistent_sample_rejected(field, value):
    data = rows()
    data[1][field] = value
    with pytest.raises(ValueError):
        audit.validate(data)


@pytest.mark.parametrize('post', [True, False])
def test_exact_coverage_and_unchanged_build_required(post):
    check = audit.validate_post if post else audit.validate
    data = rows(post)
    for invalid in ([], None, tuple(data), data[:-1], data + [data[0]],
                    [data[-1], *data[1:]], [None, *data[1:]], rows(not post)):
        with pytest.raises(ValueError):
            check(invalid)
    for key in data[0]:
        altered = rows(post)
        del altered[0][key]
        with pytest.raises(ValueError):
            check(altered)
    for key, original in audit.BINDING.items():
        invalid = rows(post)
        for row in invalid:
            row[key] = original + 4 if type(original) is int else '0' * 64
        with pytest.raises(ValueError):
            check(invalid)

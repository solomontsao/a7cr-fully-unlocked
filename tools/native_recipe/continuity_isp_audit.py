"""Check recorded R2 deferred-receiver samples with the Python standard library.

Only accepts the specific six-slot and POST test workloads. This checks the
internal consistency of offline results, not the provenance of a file, an
ISP acknowledgment, a device-side capability or a release decision.
"""
from __future__ import annotations

SOURCE = 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3'
CODES = ('X1D', '5207', 'TEL', 'M9', 'NC', 'RN')
PAYLOADS = (
    '835d5d75d07cdccbd65677572cf26bcd682c69d1905068946e094ace7fa41ebd',
    '76511ac1931826e897a35220a6630119986fc0e73c6d710b2d564f7d570785e9',
    '45eba1779a9e13ff9ce2942744b63b712fbac6587fe32bb99ed5e5452f2706d0',
    '590be6dd8227495a349286c4b9dd6faede1ea2ab36110569373db1e472075494',
    '668df64f35b376ea9f54644cf6b26ec481778d89ef86ad980dbfa65642e84918',
    '504d141810d3e44cdbf45c174b6f43642a53f49a433e366afe948595685bf9f1',
)
CASES = ('absent', 'stable', 'once', 'every-loss')
FLAGS = dict(hardware=False, device_enabled=False, camera_io=False, physical_bandwidth=False)
COUNTS = ('uses', 'uploads', 'holds', 'queries', 'completions', 'readbacks',
          'write_bytes', 'service_bytes', 'total_bytes')
# Pinned standalone pressure fixture. The separate route-1 joint build has
# a different adapter and is deliberately not interchangeable here.
BINDING = dict(
    thumb_bytes=1948, ack_bytes=1256,
    thumb_sha256='fce4854c18007903ae04bbb814c15b528f6aac250d843f6ebcb8085b40483aff',
    policy_sha256='a9fcb72a25df831b3713ecc4196fc58ea142e4843d7b0a734adedfadfe961f40',
    ack_sha256='6d3df2842bcb744be15f2ba043fde324b825e52876d3e84fe0626442379b7a4a',
    ap_output_sha256='eed67ecaefaa91ddd3abbf9521ffa4ac968ce3b8c90eaa5e284f4051dc8e25a2',
)


def require(condition, error):
    if not condition:
        raise ValueError(error)


def _expected(case, post):
    uses, initial, fault = (10, 1, 6) if post else (17, 4, 9)
    all_calls = list(range(1, uses + 1))
    first = all_calls[:initial]
    # Two consecutive unsuccessful reservations exhaust that channel's
    # monitoring budget without ever sampling a missing bank.
    writes, queries, done, reads = {
        'absent': (all_calls, 0, 0, 0),
        'stable': (first, uses, initial, 1),
        'once': (first + [fault], uses, initial + 1, 2),
        'every-loss': (all_calls, initial + 2, initial + 2, 0),
    }[case]
    upload = len(writes)
    output = upload * 405 * 4
    service = queries * (28 + 32) + done * 32 + reads * (32 + 405 * 4)
    return dict(uses=uses, write_at=writes, uploads=upload, holds=uses - upload,
                queries=queries, completions=done, readbacks=reads,
                write_bytes=output, service_bytes=service, total_bytes=output + service)


def _validate(rows, post):
    slots = (5,) if post else tuple(range(1, 7))
    remaining = {(case, slot) for case in CASES for slot in slots}
    require(type(rows) is list and len(rows) == len(remaining), 'incorrect sample count')
    totals = {case: dict.fromkeys(COUNTS, 0) for case in CASES}
    for row in rows:
        require(type(row) is dict and all(type(k) is str for k in row), 'invalid sample')
        case, slot = row.get('case'), row.get('slot')
        require(type(case) is str and type(slot) is int and (case, slot) in remaining,
                'unknown or duplicate sample')
        remaining.remove((case, slot))
        expected = dict(case=case, slot=slot, format=8, revision=2, parameter=21,
                        source_sha256=SOURCE, payload_sha256=PAYLOADS[slot - 1],
                        **FLAGS, **BINDING, **_expected(case, post))
        if not post:
            expected['code'] = CODES[slot - 1]
        require(row.keys() == expected.keys(), 'unexpected or missing field')
        require(type(row['write_at']) is list and
                all(type(n) is int for n in row['write_at']), 'invalid write index')
        for name, value in expected.items():
            require(type(row[name]) is type(value) and row[name] == value,
                    f'{case}/{slot} invalid {name}')
        for name in COUNTS:
            totals[case][name] += row[name]
    require(not remaining, 'incomplete samples')
    for result in totals.values():
        result['saved_bytes'] = totals['absent']['total_bytes'] - result['total_bytes']
    return dict(schema='a7cr-continuity-isp-1', workload='post' if post else 'pressure',
                samples=len(rows), cases=totals, **FLAGS, independent_isp_ack=False,
                installable=False, skip_authorized=False)


def validate(rows):
    """Validate exactly 24 decoded continuity_isp_pressure records."""
    return _validate(rows, False)


def validate_post(rows):
    """Validate the four independent continuity_isp_post records."""
    return _validate(rows, True)

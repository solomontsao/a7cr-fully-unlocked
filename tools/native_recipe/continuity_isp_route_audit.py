"""Standard-library accounting check for the corrected route-1 experiment.

Only the published offline workload and specific build are accepted. Stable
matching content does not establish the provenance of a file, a live ISP
completion, actual bandwidth or authorization to skip a camera transfer.
"""
if __package__:
    from .continuity_isp_audit import CODES, PAYLOADS, SOURCE
else:
    from continuity_isp_audit import CODES, PAYLOADS, SOURCE


SOURCE_VERSIONS = {
    'function_sha256': {
        'bridge': '4bae0d8bb5aa60ee7cf431e77d8d5bb0eaf587928f3071960f1a1902d7143243',
        'components': 'f3dadb96c03af5b7df5ffff8dc0f26f6ddedb1c9c8fbe56d52bac407da25b1f8'
    },
    'source_sha256': {
        'docs/validation/sd260-continuity/isp-route-pressure.py': '9d7db20c2d40b3138cb60beedade217a12055ac986823ea9f8f91e74935fe184',
        'tests/sd260_continuity_cpu.c': 'ab58aed7d85f677ab7eb00a44f9bf0ca17ad7c919a64161878ae74a438a92719',
        'tests/sd260_continuity_isp_client.c': '39d37474ab6bbbdffe13dbcd59f1467ff8d48d9ee19a41da9860352cb61a81d5',
        'tests/sd260_continuity_isp_support.py': '360821f88bd39a516a1f60f6558f0fb29d2b906752fe6dcfb7a23c90202ab8fb',
        'tests/sd260_continuity_judge.c': 'cd0391f72d4ee7792047443a3e3a34177298a30f340d2ab56cffd0c9cbb2d301',
        'tests/sd260_route1_oracle.py': 'a51ed5ffb7e059d61b58c5ca490b443485933e9fa3d11c175f79decbd1667e6d',
        'tests/sd260_route1_profile.py': '308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2',
        'tests/sd260_route1_support.py': '78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16',
        'tools/native_recipe/continuity_isp.c': 'a9fcb72a25df831b3713ecc4196fc58ea142e4843d7b0a734adedfadfe961f40',
        'tools/native_recipe/continuity_isp.h': '6ed9a89e5d88b2f604205684eccef5e869b98c59f5c0c4a4018fdcb893c4c45d',
        'tools/native_recipe/cp_publication_ack.c': 'a46db13a748b819115c53058b0686ff18ef393c656edb73b49f5f7b9deae208c'
    }
}
BINDING = dict(
    **SOURCE_VERSIONS, route=1, parameter=21, revision=2, format=8,
    source_bin=SOURCE,
    profile_sha256='160a1ec64af7b83e5258049561535f94fa84fc9cb608167d89706c888e9c59c8',
    cp_source_sha256='1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c',
    ap_code_sha256='eeeaf96b29fe5da916a952abf1b4b266d8070da774ecb1a74953f720479cfd78',
    ap_output_sha256='3813690ed23d1529d9758c07d39196e1e7ab80b411f2e3a1a0b1cf10340e7ff0',
    ack_bytes=1056,
    ack_sha256='b9247b18bceb0ff531f3791e6decff64deab57f06b7f2d3a931237b0fb63858c',
    client_bytes=2624,
    client_sha256='59bd86d47a5227380dd1c0c62417e1c438fdfae98c5901f4671c8048848b63b6',
    host_controlled_schedule=True, fresh_private_receiver_each_trial=True,
    cpu_serial_continuous_within_slot=True, host_supplied_launch=True,
    synthetic_capability=True, hardware=False, camera_io=False, physical_isp_ack=False,
    physical_bandwidth=False, primary_junit=False, installable=False,
)
CASES = ('absent', 'stable', 'once', 'reset', 'every-loss', 'reset-edge')


def _expected(case):
    writes = []
    queries = completions = readbacks = 0
    for n in range(1, 18):
        edge = case == 'reset-edge' and n == 9
        # An edge loss happens after the hold reply, before the CPU's
        # final check. Its forced write has no armed completion service.
        monitored = (case != 'absent' and not (case == 'every-loss' and n > 6)
                     and not (case == 'reset-edge' and n > 9))
        full = (n <= 4 or case in ('absent', 'every-loss')
                or (n == 9 and case in ('once', 'reset'))
                or (n >= 9 and case == 'reset-edge'))
        if full:
            writes.append(n)
        if monitored:
            queries += 1
            if full and not edge:
                completions += 1
            if not full and (n == 5 or (n == 10 and case in ('once', 'reset'))):
                readbacks += 1
    write = len(writes) * 405 * 4
    service = queries * (28 + 32) + completions * 32 + readbacks * (32 + 405 * 4)
    return dict(uses=17, write_at=writes, uploads=len(writes), queries=queries,
                completions=completions, readbacks=readbacks, holds=17 - len(writes),
                write_bytes=write, service_bytes=service, total_bytes=write + service)


def _same(actual, expected, field):
    if type(actual) is not type(expected):
        raise ValueError(field + ' has an incorrect type')
    if type(expected) is dict:
        if not all(type(k) is str for k in actual) or actual.keys() != expected.keys():
            raise ValueError(field + ' has a missing or extra key')
        for key, value in expected.items():
            _same(actual[key], value, field + '.' + key)
    elif type(expected) is list:
        if len(actual) != len(expected):
            raise ValueError(field + ' has the wrong number of entries')
        for i, value in enumerate(expected):
            _same(actual[i], value, field + '[' + str(i) + ']')
    elif actual != expected:
        raise ValueError(field + ' differs from the route-1 reference')


def validate_route(report):
    """Recompute all six workloads. Unknown builds and partial trials fail."""
    per_slot = {case: _expected(case) for case in CASES}
    transfers = sum(row['uploads'] for row in per_slot.values())
    slots = [dict(slot=i, code=CODES[i-1], payload_sha256=PAYLOADS[i-1],
                  consumers=17 * len(CASES), transfers=transfers)
             for i in (5, 1, 2, 3, 4, 6)]
    totals = {case: {key: value * len(slots) for key, value in row.items() if key != 'write_at'}
              for case, row in per_slot.items()}
    _same(report, dict(**BINDING, slots=slots, per_slot=per_slot, totals=totals), 'route')
    for row in totals.values():
        row['saved_bytes'] = totals['absent']['total_bytes'] - row['total_bytes']
    return dict(schema='a7cr-continuity-isp-route-1', workload='route1-pressure',
                format=8, revision=2, route=1, parameter=21, slot_count=len(slots),
                samples=len(slots)*len(CASES), cases=totals, hardware=False,
                device_enabled=False, camera_io=False, physical_bandwidth=False,
                independent_isp_ack=False, installable=False, skip_authorized=False)

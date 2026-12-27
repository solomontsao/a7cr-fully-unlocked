"""Portable semantic audit for this revision's SDK and video JUnit archives.

Does not use a camera, CP/AP binaries, pytest or Unicorn. Checks the recorded
observations, not provenance, real-time bounds or device interoperability.
"""
import gzip
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zlib

BIN = 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3'
AP_OUTPUT = 'fd59d986e02caaf750e40beb92e4b9ac1bb04c9272edd5db5246e7249ecedc02'
BUILDS = (
    (31912, 'eeeaf96b29fe5da916a952abf1b4b266d8070da774ecb1a74953f720479cfd78'),
    (32204, 'e4a2c65d602ae093ba17700343745e0f44a0c769d9eca9547691fb07dc74ac18'),
)
OPS = (
    ('sd_open', None, 'interrupt', -203, 5, 1),
    ('sd_open', None, 'late', -203, 5, 2),
    ('sd_read', 0, 'interrupt', -131, 10, 3),
    ('sd_read', 8256, 'interrupt', -131, 18, 5),
    ('sd_read', 191452, 'interrupt', -132, 110, 28),
    ('sd_read', 8256, 'late', -203, 18, 5),
    ('sd_close', None, 'mandatory', -203, 115, 28),
    ('sd_close', None, 'close-error', -133, 115, 28),
)


def need(ok, what):
    if not ok:
        raise ValueError('SDK/video archive mismatch: ' + str(what))


def unique(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, 'duplicate ' + key)
        result[key] = value
    return result


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def check(obj, **expected):
    for k, v in expected.items():
        # JSON False and numeric 0 must be distinguishable.
        need(k in obj and canonical(obj[k]) == canonical(v), k)


def props(node):
    group = node.findall('properties')
    need(len(group) <= 1, 'properties')
    if not group:
        return {}
    need(not group[0].attrib and len(group[0]), 'empty properties')
    for p in group[0]:
        need(p.tag == 'property' and not len(p) and set(p.attrib) == {'name', 'value'}, 'property')
    return unique((p.get('name'), p.get('value')) for p in group[0])


def load(folder, name, kind, count):
    with gzip.open(folder / (name + '.xml.gz'), 'rb') as f:
        data = f.read(1024 * 1024 + 1)
    need(len(data) <= 1024 * 1024 and '<!' not in data.decode('utf-8'), name)
    root = ET.fromstring(data)
    need(root.tag == 'testsuites' and root.attrib == {'name': 'pytest tests'} and len(root) == 1, name)
    need(not any((n.text or '').strip() or (n.tail or '').strip() for n in root.iter()), 'text')
    suite = root[0]
    need(suite.tag == 'testsuite' and set(suite.attrib) ==
         {'name', 'tests', 'errors', 'failures', 'skipped', 'time', 'timestamp'}, 'testsuite')
    check(suite.attrib, name='pytest', tests=str(count), errors='0', failures='0', skipped='0')
    need(all(n.tag in ('properties', 'testcase') for n in suite), 'unexpected suite child')
    header = props(suite)
    if kind == 'sdk':
        need(digest(header) == 'dd96cbbc5686e56ed9dbdda7f69aef676baa9c0e419ce69aae92ce6ca68e94c0',
             'synthetic descriptors and source IDs')
    else:
        need(not header, 'unexpected suite properties')
    cases = {}
    module = 'test_sd260_continuity_' + kind
    for c in suite.findall('testcase'):
        need(set(c.attrib) == {'classname', 'name', 'file', 'line', 'time'}, 'testcase')
        source = 'test_sd260_compact' if kind == 'sdk' and 'compact' in props(c) else module
        check(c.attrib, classname='tests.' + module, file='tests/' + source + '.py')
        key = c.get('name')
        need(key not in cases and all(n.tag == 'properties' for n in c), key)
        cases[key] = {k: json.loads(v, object_pairs_hook=unique) for k, v in props(c).items()}
    need(len(cases) == count, name)
    return cases


def sdk(cases):
    builds = cases['test_worker_layout_and_paths']['sdk_builds']
    need(len(builds) == 2, 'builds')
    for i, (size, sha) in enumerate(BUILDS):
        b = builds[i]
        check(b, lto=bool(i), code_bytes=size, margin=32768-size, sha256=sha,
              bss_bytes=0, extra_allocated_bytes=0, external_guard_bytes=36,
              camera_bindings_verified=False, installable=False, elf_is_offline_container=True)
        need(len(set(b['retained_entries'])) == 15, 'retained entries')
        need(digest(b['sources']) == '984786c2f01a3c7ec76af1aae609c86776a4c25e817a47939aad209ebfe942fb',
             'SDK sources')
    for op, offset, mode, status, stamp, n in OPS:
        name = f'test_interrupt_and_retirement[{op}-{offset}-{mode}-{status}]'
        t = cases[name]['sdk_continuity']
        late = mode in ('late', 'close-error')
        sequence = [5] + [4*j+2 for j in range(2, n)] + ([4*n+3] if n > 1 else [])
        close = 2147483647 if n == 1 else (-5 if mode == 'close-error' else 0)
        check(t, operation=op, offset=offset, mode=mode, stamp=stamp, stamps=sequence,
              lto=late, code_sha256=BUILDS[late][1], status=status, host_blocking_pipe=True,
              host_pipe_wake=mode == 'interrupt', pending_wake_released_buffers=False,
              callback_returned=True, host_thread_joined=True, active_at_return=False,
              post_cancel_delivery=False, sdk_interruption_on_camera=False, camera_thread_exit=False,
              camera_io=False, installable=False, device_timeout_bound=False)
        check(t['guard'], boot=34, generation=11, owner=2, started=1, returned=1,
              decision=1, status=status, bin_close=close)
    compact = unique((c['compact']['case'], c['compact']) for c in cases.values() if 'compact' in c)
    need(len(compact) == 19, 'compact')
    for case, c in compact.items():
        offered = case.startswith(('complete-', 'transport-'))
        publish = 1 if offered else (0 if case.startswith('no-context-missing-') else 2)
        decision = (1 if case.startswith(('no-context-', 'cancel-before', 'cancel-read')) else
                    3 if case in ('cancel-stage', 'cancel-live') else 5 if case == 'cancel-capture' else 6)
        check(c, readonly=True, host_snapshot=True, host_shared_memory=True, hardware_ack=False,
              camera_io=False, installable=False, platform_ipc=False, targets=71,
              offer_bytes=2688 if offered else 0, publish_status=publish,
              code=builds[case == 'transport-lto-True'])
        check(c['guard'], decision=decision, started=1, returned=1, status=-203 if decision in (1, 3) else 0)
        if case.startswith('no-context-'):
            check(c, recovered=True, no_sdk=True, prior_committed=case.endswith('True'))
        if case.startswith('transport-'):
            check(c, bin_sha256=BIN, cp_sha256=AP_OUTPUT, frame_count=12, data_bytes=3072, ack_bytes=384)
    # Bind auxiliary observations, profile variants, and property-free rejection cases.
    # Timing, order, XML whitespace and test source lines are deliberately excluded.
    need(digest(cases) == 'f0dfdac0297cf44d84aea26ab8261d9178d6046fa08a6b254d8dfc021ac44290', 'SDK outcomes')


def video_case(cases, name, prop, **specific):
    row = cases[name]
    need(set(row) == {prop}, name)
    expected = dict(source_sha256=BIN, ap_output_sha256=AP_OUTPUT, format=8, native_contract=2,
                    hardware_latch_confirmed=False, camera_io=False, host_schedule=True,
                    external_notification_consumed=False, **specific)
    need(canonical(row[prop]) == canonical(expected), name)


def migrations(cases):
    order = [75, 85, 169, 166, 94, 168, 107]
    origins, targets = [4, 1, 1, 4, 1, 1, 4], [4, 1, 1, 4, 4, 4, 4]
    requests = [[tid, src, dst, 273+src] for tid, src, dst in zip(order, origins, targets)]
    extra = [169, 166, 94, 168, 107]
    for state, early in [('early-wake', True), ('blocked', False)]:
        video_case(cases, f'test_ready_post_migrations[{state}]', 'continuity_video',
                   parameter=21, slot=5, epoch=1, physical_multicore=False, synthetic_capability=True,
                   frame_sha256='668df64f35b376ea9f54644cf6b26ec481778d89ef86ad980dbfa65642e84918',
                   managers=[277, 274], requests=requests, blocked_requests=[] if early else order,
                   receiver_entries=[147, 160, 85, 75, 158, 156, 92, 86, 91, 114, 89, 105] + extra,
                   extra_receivers_waiting=extra, wake_before_wait=early,
                   affinity_results=[[tid, 0] for tid in order], bindings_before=origins,
                   bindings_after=[4, 4, 4, 4, 1, 1, 4], source_lease=0, post_returned=True,
                   application_messages=16, application_returns=16, cpu_uploads=10,
                   notification_pending=8, mpidr_reads=[777 if early else 791, 0, 0, 17])


def notices(cases):
    for signal, high in [('low', False), ('high', True)]:
        calls = ['0x56c3f4', '0x56c458', '0x56c45c', '0x56c464']
        if high:
            calls.extend(['0x56c468', '0xbeef00', '0xbeeed2'])
        sender = dict(sender=195, sender_name='PCIEIF_SND', channel=0,
                      gpio_test_input=high, observed_ready=int(high), wait_returned=True,
                      consumers_parked=[147, 160, 92], observed_calls=calls,
                      dequeued=int(high), first_descriptor_bytes=[32, 4, 4] if high else [],
                      linked_before=8, stop_pc='0xbee5aa' if high else '0x56c456',
                      submit_executed=False, physical_io=False, peer_receipt=False,
                      resources_returned=False)
        video_case(cases, f'test_native_notifications[peer-{signal}]', 'continuity_notices',
                   messages=8, senders=[147]*4 + [86, 85, 85, 158],
                   message_bytes=[20]*5 + [208, 208, 20], native_linked_list=True,
                   initial_by_head={'0x1748060': 8}, sender_boundary=sender,
                   sender_written_bytes=[20]*4 + [18, 208, 208, 20])


def validate(folder: Path) -> dict:
    """Check this release's three de-identified archives or raise ValueError."""
    try:
        folder = Path(folder)
        s = load(folder, 'sdk-tests', 'sdk', 36)
        m = load(folder, 'video-migrations', 'video', 2)
        n = load(folder, 'video-notifications', 'video', 2)
        sdk(s)
        migrations(m)
        notices(n)
        return dict(sdk_tests=len(s), video_tests=len(m)+len(n), blocked_operations=len(OPS),
                    migration_requests=7*len(m), notification_messages_per_replay=8,
                    hardware_receipt=False, camera_io=False, installable=False)
    except (LookupError, TypeError, AttributeError, RecursionError, OverflowError,
            OSError, EOFError, zlib.error, ET.ParseError) as exc:
        raise ValueError('Invalid SDK/video archive: ' + str(exc)) from exc

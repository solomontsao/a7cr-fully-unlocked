"""Offline application memory accounting. No target code, images or device services."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / 'tools/native_recipe'
RUNTIME = ROOT / 'tools/sd_lut/runtime'
PAPER = ROOT / 'docs/validation/sd260-firstframe'
RECORD = PAPER / 'resources.json'
AP_CODE_LIMIT = 32768
FLAGS = ('-std=c11', '-Os', '-fPIC', '-Wall', '-Wextra', '-Werror', '-fstack-usage')
MODULES = {
    'poll': 'firstframe_post', 'progress': 'firstframe_progress', 'notify': 'firstframe_notify',
    'step': 'firstframe_post', 'manifest': 'colour_handoff', 'observe': 'firstframe_progress',
    'isp': 'continuity_isp', 'colour': 'firstframe_colour', 'budget': 'firstframe_budget',
    'sink': 'continuity_sink',
}
LIBRARIES = {
    'ap_poll': ['poll'],
    'ap_progress': ['poll', 'progress'],
    'ap_scheduler': ['poll', 'notify'],
    'ap_scheduler_progress': ['poll', 'progress', 'notify'],
    'cp_receiver': ['step', 'manifest'],
    'cp_observer': ['observe'],
    'cp_pair': ['step', 'manifest', 'observe'],
    'cp_colour': ['isp', 'colour'],
    'cp_colour_policy': ['isp', 'colour', 'budget'],
    'cp_pair_colour': ['step', 'manifest', 'observe', 'isp', 'colour'],
    'receiver_gate_only': ['sink'],
}
RUNTIME_INPUTS = ('sync_core.c', 'sync_worker.c', 'sync_factory.c', 'sd260_compact.c',
                  'sd260_guard.h', 'continuity_sdk.py', 'firstframe_stream.py')


def require(ok, label):
    if not ok:
        raise ValueError(label)


def source_hashes():
    paths = [RUNTIME / name for name in RUNTIME_INPUTS]
    paths += [NATIVE / (stem + ext) for stem in sorted(set(MODULES.values())) for ext in ('.h', '.c')]
    paths.append(NATIVE / 'colour_receipt.h')
    paths.append(ROOT / 'tests/sd260_firstframe_colour.c')
    return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
            for p in paths}


def align(n, unit):
    return (n + unit - 1) // unit * unit


def layout(pointer):
    """All records are natural-alignment C structs. No host-native Python packing."""
    require(pointer in (4, 8), 'Pointer width')
    rows = {}
    word = (4, 4)
    pointer_field = (pointer, pointer)
    wide = (8, 8)

    def words(count):
        return 4 * count, 4

    def pointers(count):
        return pointer * count, pointer

    def record(name, *fields):
        total = 0
        most = 1
        for width, alignment in fields:
            most = max(most, alignment)
            total = align(total, alignment) + width
        rows[name] = align(total, most)
        return rows[name], most

    key = record('FfKey', words(6))
    manifest = record('Manifest', words(3 + 1 + 16 + 1 + 72 * 9))
    proof = record('Evidence', words(4 + 16 + 8 + 64), manifest)
    offer = record('Offer', words(2), manifest, word)
    reader = record('Reader', words(6), manifest)
    record('struct CompactContext', words(6 + 3), proof, manifest, offer, word)
    record('struct StartupState', words(64))
    record('struct Context', (191452 + 65536 + 32 + 71 * 16, 1),
           pointers(2), words(6), wide, words(3), (256, 1))
    state = record('FfState', key, words(2))
    ap = record('FfAp', state, words(2))
    record('FfMailbox', words(2), pointers(8))
    record('FfNotify', ap, pointers(2), wide)
    record('FfNote', key, words(4))
    record('FfProgress', key, words(6))
    record('FfReceiver', state, reader, words(2))
    record('FfEvent', key, words(5))
    record('FfCapture', words(2 * 192 + 7), (3 * 1620, 1))
    query = record('CRQuery', words(7))
    record('CRDone', words(8))
    record('CRReply', words(8))
    record('FFCBarrier', words(8))
    record('FFCEnd', query, words(2))
    sample = record('CISPSample', query, word, words(405))
    port = record('CISPPort', words(4), pointers(3), word)
    client = record('CISPState', words(7 + 6), pointers(4), words(4 * 4), sample)
    image = record('FFCImage', words(4), pointer_field, word)
    provider = record('FFCPort', port, pointers(2), word)
    controller = record('FFC', client, pointer_field, provider, image, pointer_field, words(7 + 4 * 4))
    record('FFBudget', controller, controller, pointer_field, words(9))
    record('CSinkEvent', words(2), query, word)
    sink = record('CSink', words(10), query, words(4 * 4), pointers(2))
    record('Device', sink, words(7), words(9 * 7), words(4 * 405 + 4), words(8 + 9))
    return rows


def _struct(file, name):
    source = (RUNTIME / file).read_text(encoding='utf-8')
    return re.search(r'struct ' + name + r' \{[^{}]*\};', source).group()


def probe_source():
    # Extract only data declarations. Never compile or execute the production worker.
    fixture = (ROOT / 'tests/sd260_firstframe_colour.c').read_text(encoding='utf-8')
    source = ['#include <stdio.h>', '#include "firstframe_notify.h"',
              '#include "firstframe_progress.h"', '#include "firstframe_budget.h"',
              '#include "continuity_sink.h"', re.search(r'typedef struct \{[^{}]*\} Device;', fixture).group(),
              'typedef unsigned char u8; typedef unsigned int u32; typedef unsigned long long u64;',
              '#define MAX_BIN_SIZE 191452', '#define JLEN (32 + 71 * 16)',
              _struct('sync_worker.c', 'Context'), _struct('sync_factory.c', 'StartupState'),
              _struct('sd260_compact.c', 'CompactContext'), 'int main(void) {']
    source += [f'printf("{name}=%zu\\n", sizeof({name}));' for name in layout(8)]
    return '\n'.join(source + ['return 0;', '}', ''])


def host_measure(cc):
    """Fresh macOS C11 application-only builds. A temporary C probe prints sizeof."""
    require(platform.system() == 'Darwin' and platform.machine() == 'arm64', 'Use arm64 macOS for --host')
    with tempfile.TemporaryDirectory(prefix='r2-host-size-') as local:
        temp = Path(local)

        def run(*args):
            return subprocess.check_output(args, cwd=temp, text=True)

        (temp / 'sizes.c').write_text(probe_source(), encoding='utf-8')
        run(cc, *FLAGS, '-I', NATIVE, 'sizes.c', '-o', 'sizes')
        values = dict(row.split('=') for row in run(temp / 'sizes').splitlines())
        sizes = {name: int(v) for name, v in values.items()}
        require(sizes == layout(8), 'Host struct measurements disagree with LP64')
        frames, sections = {}, {}
        for key, stem in MODULES.items():
            ap = ['-DHANDOFF_AP=1'] if key in ('poll', 'progress', 'notify') else []
            run(cc, *FLAGS, *ap, '-c', NATIVE / (stem + '.c'), '-o', key + '.o')
            frames[key] = {}
            for row in (temp / (key + '.su')).read_text(encoding='utf-8').splitlines():
                loc, size, kind = row.split('\t')
                require(kind == 'static', 'Non-static frame in ' + key)
                frames[key][loc.rsplit(':', 1)[1]] = int(size)
        for key, parts in LIBRARIES.items():
            name = key + '.dylib'
            run(cc, '-dynamiclib', *(item + '.o' for item in parts), '-o', name)
            stats = run('size', '-m', name)
            sections[key] = {k: int(n) for k, n in re.findall(r'Section (__\w+): (\d+)', stats)}
            require(sections[key].get('__text', 0) > 0, 'Missing text section ' + key)
        return dict(compiler=run(cc, '--version').splitlines()[0], arch=platform.machine(),
                    flags=list(FLAGS), sizes=sizes, sections=sections, static_frames=frames)


def _links(snapshot):
    # These are closed alternatives. The dual case retains the old segmented
    # protocol in addition to poll, and does NOT retain the progress reader.
    stream = json.loads((PAPER / 'stream-tests.json').read_bytes())['rows']['builds']['layout']
    require(len(stream) == 2 and all(x['external_guard_bytes'] == 40 and x['entries'] == 15
            and not x['camera_bindings_verified'] and x['code_bytes'] + x['margin'] == AP_CODE_LIMIT
            for x in stream), 'Independent single-card comparison')
    variants = dict(snapshot['ap_retained'])
    require(set(variants) == {'single_poll', 'single_poll_progress', 'segmented_and_poll'},
            'AP variant names')
    variants['segmented'] = dict(entries=15, guard_bytes=40,
                                 regular=stream[0]['code_bytes'], lto=stream[1]['code_bytes'])
    expected = {'single_poll': 10, 'single_poll_progress': 11,
                'segmented': 15, 'segmented_and_poll': 16}
    result = {}
    for mode in ('regular', 'lto'):
        group = {}
        for key, row in variants.items():
            require(row['entries'] == expected[key] and row['guard_bytes'] == 40
                    and type(row[mode]) is int and row[mode] > 0, 'AP link fields ' + key)
            group[key] = dict(entries=row['entries'], code=row[mode],
                              margin=AP_CODE_LIMIT - row[mode], external_guard=row['guard_bytes'])
        progress = group['single_poll_progress']['code'] - group['single_poll']['code']
        require(group['segmented_and_poll']['margin'] < 0 < group['single_poll_progress']['margin']
                and progress > 0, 'AP link alternatives')
        result[mode] = dict(variants=group, added_progress=progress)
    cp = json.loads((PAPER / 'colour-cp.json').read_bytes())
    require(cp['controller_bytes'] == 4096 and cp['installable'] is False
            and cp['target_execution'] == 'isolated CP interpreter'
            and all(record['controller_bytes'] == cp['controller_bytes']
                    for record in cp['post'].values()), 'CP colour controller record')
    data = snapshot['cp_separate']
    require(data['capture_bytes'] == layout(4)['FfCapture']
            and data['progress_bytes'] == layout(4)['FfProgress'], 'CP linked sizes')
    return dict(ap_code_limit=AP_CODE_LIMIT, ap=result, cp_separate=dict(
        receiver=data['receiver_bytes'], observer=data['observer_bytes'],
        colour_lab=cp['controller_bytes']), cp_joint_link=None)


def workspace():
    """Named records under explicit lifetime assumptions, never device high-water marks."""
    app, cp = layout(8), layout(4)
    core = (RUNTIME / 'sync_core.c').read_text(encoding='utf-8')
    factory = (RUNTIME / 'sync_factory.c').read_text(encoding='utf-8')
    worker = (RUNTIME / 'sync_worker.c').read_text(encoding='utf-8')
    guard_source = (RUNTIME / 'firstframe_stream.py').read_text(encoding='utf-8')
    require('#define MAX_BIN_SIZE BIN_SIZE_V8' in core and '#define BIN_SIZE_V8 191452u' in core
            and '#define MAX_FILE (32u*1024u*1024u)' in core
            and '#define COUNT 71' in worker and '#define JLEN (32+COUNT*16)' in worker
            and 'size=MAX_FILE+sizeof(struct Context)' in worker and 'GUARD_BYTES=40' in guard_source,
            'Review the changed worker allocation model')
    requested_stack = int(re.search(r'stack\(attr,(0x[\da-f]+)\)', factory).group(1), 16)
    file_bytes = 32 * 1024 * 1024
    mapping = file_bytes + app['struct Context']
    return dict(
        ap=dict(file_buffer=file_bytes, worker_context=app['struct Context'], worker_request=mapping,
                if_4096_granularity=align(mapping, 4096), thread_stack_requested=requested_stack,
                publish_context=app['struct CompactContext'], guard=40, startup=app['struct StartupState'],
                poll_progress_with_two_mailboxes=app['FfAp'] + app['FfProgress'] + 2 * app['FfMailbox'],
                largest_primary_message=app['Offer'], primary_wire_total=app['Offer'] + 2 * app['FfNote'],
                diagnostic_message=app['FfProgress']),
        cp=dict(offer_arguments=sum(cp[k] for k in ('FfReceiver', 'FfEvent', 'Offer', 'Manifest')),
                completion_arguments=sum(cp[k] for k in ('FfReceiver', 'FfEvent', 'Manifest', 'FfNote')),
                observer_arguments=sum(cp[k] for k in ('FfReceiver', 'FfCapture', 'FfProgress')),
                sample_inside_controller=cp['CISPSample'], controller=cp['FFC'],
                optional_policy=cp['FFBudget'],
                colour_publish_with_port=cp['FFC'] + cp['FFCPort'] + cp['FFCImage'] + 1620 + 16,
                optional_publish_with_port=cp['FFBudget'] + cp['FFCPort'] + cp['FFCImage'] + 1620 + 16),
        desktop_fixture_only=dict(receiver=app['Device'], banks_in_receiver=4 * 405 * 4,
                                  table_corpus=6 * 8 * 405 * 4,
                                  separate_read_input=app['CISPSample']),
        measured_stack_peak=None, sdk_frame_limit=None, queue_capacity=None, total_device_ram=None)


def stack_chains(frames):
    """Static frame sums along selected source paths on the recorded host only."""
    def path(*steps):
        return sum(frames[module][fn] for module, fn in steps)
    poll = path(('poll', 'ff_poll'), ('poll', 'deliver'))
    begin = path(('colour', 'ffc_begin'), ('isp', 'cisp_begin'), ('isp', 'compare_held'))
    finish = path(('colour', 'ffc_finish'), ('isp', 'cisp_finish'))
    return dict(poll_deliver=poll,
                notified_poll_clock=poll + path(('notify', 'ff_notify_event'), ('notify', 'checked_clock')),
                progress=path(('progress', 'ff_read_progress')),
                offer_check=path(('step', 'ff_step'), ('manifest', 'ho_choose'), ('manifest', 'matches')),
                observer=path(('observe', 'ff_observe_bank'), ('observe', 'ff_fill_progress')),
                read_held=begin, completion=finish,
                policy_read_held=begin + path(('budget', 'ffb_begin')),
                policy_completion=finish + path(('budget', 'ffb_finish')))


def report():
    data = json.loads(RECORD.read_bytes())
    require(data['schema'] == 'sd260-firstframe-resources-1'
            and all(data[key] is False for key in
                    ('firmware_linked', 'platform_memory_verified', 'hardware_accepted')),
            'Resource record scope')
    require(data['reviewed_sources_sha256'] == source_hashes(), 'Reviewed application source drift')
    host = data['desktop']
    notify = json.loads((PAPER / 'notify-host.json').read_bytes())
    sections = host['sections']
    require(host['sizes'] == layout(8) and host['flags'] == list(FLAGS)
            and host['arch'] == notify['arch'] and host['compiler'] == notify['compiler']
            and set(sections) == set(LIBRARIES)
            and sections['ap_poll'] == notify['poll']
            and sections['ap_scheduler'] == notify['poll_with_scheduler'],
            'Independent host comparison')
    require({**host['static_frames']['poll'], **host['static_frames']['notify']} ==
            notify['static_frames'], 'Static host frames')
    return dict(links=_links(data), workspace=workspace(),
                host_only=dict(text={k: v['__text'] for k, v in sections.items()},
                               selected_frame_sums=stack_chains(host['static_frames'])),
                camera_io=False, real_sdk_bound=False, installable=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', metavar='CC', help='Optional fresh arm64 macOS C11 host measurement')
    opts = parser.parse_args(argv)
    result = report()
    if opts.host:
        fresh = host_measure(opts.host)
        result['host_only']['fresh'] = fresh
        result['host_only']['matches_archived_build'] = fresh == json.loads(RECORD.read_bytes())['desktop']
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()

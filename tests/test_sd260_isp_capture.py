"""Independent-window checks on synthetic data only. No hardware or firmware inputs."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from tools.native_recipe import isp_capture as capture
from tools.native_recipe import isp_observation as paired


def records(d):
    return d['manifest']['entries'], d['cpu']['requests'], d['samples']['samples']


def deny(d, reason):
    with pytest.raises(ValueError, match=reason):
        capture.compare(**d)


def no_authority(report):
    assert report['offline_only'] is True
    for field in ('camera_io', 'hardware_latch_confirmed', 'hardware_acceptance',
                  'hardware_timing_validated', 'autonomous_reset_detection',
                  'installable', 'provenance_verified', 'completeness_verified',
                  'cpu_receipt_reuse'):
        assert report[field] is False


@pytest.mark.parametrize('source', ['peripheral_model', 'external_unverified'])
def test_two_channels_across_reset_never_enable_hardware(source, record_property):
    d = capture.example()
    for doc in d.values():
        doc['source'] = source
    result = capture.compare(**d)
    assert result['consistent'] and result['transfers'] == 4
    assert result['frames'] == 2 and result['resets'] == 1
    assert result['channels'] == [0, 2] and result['bytes_compared'] == 6480
    no_authority(result)
    record_property('isp_capture', json.dumps(result, sort_keys=True))


@pytest.mark.parametrize('edit', ['drop_first', 'drop_middle', 'drop_last', 'relabel', 'frame_gap',
                                  'both_luts', 'both_times'])
def test_manifest_refuses_consistent_but_incomplete_or_mislabeled_pairs(edit):
    d = capture.example()
    _, cpu, samples = records(d)
    for stream in (cpu, samples):
        if edit.startswith('drop'):
            stream.pop({'drop_first': 0, 'drop_middle': 2, 'drop_last': -1}[edit])
        if edit == 'relabel':
            for item in stream:
                item['channel'] = 2 - item['channel']
        if edit == 'frame_gap':
            for item in stream[2:]:
                item['frame'] += 1
    if edit == 'both_luts':
        for request, sample in zip(cpu, samples, strict=True):
            request['expected_hex'] = sample['active_hex'] = 'bd'*1620
    if edit == 'both_times':
        cpu[-1]['consume'] = samples[-1]['sampled'] = 41
    # The v1 pair comparator has no third-party expectation against which
    # to check these coherent changes. Retain the historical behavior.
    before = [{k: v for k, v in item.items() if k not in ('issued', 'completed_ticket', 'status')}
              for item in cpu]
    assert paired.compare(dict(format=paired.FORMAT, source='peripheral_model',
                               requests=before, samples=samples))['consistent']
    deny(d, 'expected exactly|mismatch|differs|consumption time')


def test_joint_changes_to_all_three_documents_remain_unverified():
    d = capture.example()
    for stream in records(d):
        for item in stream:
            item['channel'] = 2 - item['channel']
    report = capture.compare(**d)
    assert report['consistent']
    no_authority(report)


def test_multiple_receivers_in_one_frame_and_later_epoch():
    d = capture.example()
    d['manifest'].update(channels=[0], first_frame=10, last_frame=11)
    entries, cpu, samples = records(d)
    for i, triplet in enumerate(zip(entries, cpu, samples, strict=True)):
        for record in triplet:
            record.update(channel=0, epoch=4+i//2)
        entries[i]['sequence'] = samples[i]['sequence'] = i+20
        if i >= 2:
            entries[i]['expected_hex'] = cpu[i]['expected_hex'] = samples[i]['active_hex'] = 'cd'*1620
    assert capture.compare(**d)['bytes_compared'] == 6480
    for stream in records(d):
        stream[-1]['epoch'] = 6
    deny(d, 'mixed publications')


def test_manifest_itself_must_declare_complete_frames_and_channels():
    d = capture.example()
    for stream in records(d):
        stream[1]['channel'] = 0
    entries, _, samples = records(d)
    for i in (1, 2):
        entries[i]['sequence'] = samples[i]['sequence'] = i
    deny(d, 'incomplete reset generation')
    d['manifest']['resets'] = d['samples']['resets'] = []
    for stream in records(d):
        for item in stream:
            item['generation'] = 3
    deny(d, 'frame gap or missing channel')
    d = capture.example()
    for stream in records(d):
        stream[-1]['frame'] = 13
    deny(d, 'frame gap')
    d = capture.example()
    d['manifest']['last_frame'] = 10
    deny(d, 'incomplete final frame')
    d = capture.example()
    d['manifest']['channels'] = [0, 0]
    deny(d, 'duplicate channels')


def test_immutable_publication_and_non_reusable_epoch_across_reset():
    d = capture.example()
    entries, cpu, samples = records(d)
    entries[-1]['expected_hex'] = cpu[-1]['expected_hex'] = samples[-1]['active_hex'] = 'ff'*1620
    deny(d, 'changed immutable LUT')
    for epoch in (0, 0xffffffff, 3):
        d = capture.example()
        for stream in records(d):
            stream[2]['epoch'] = epoch
        deny(d, 'invalid publication')


def test_valid_payload_length_and_all_segment_boundaries(record_property):
    d = capture.example()
    last = d['samples']['samples'][-1]
    payload = last['active_hex']
    for i in range(1620):
        last['active_hex'] = payload[:2*i]+'00'+payload[2*i+2:]
        deny(d, 'active LUT differs')
    for invalid in ('', payload[:-2], payload+'ff', payload.upper(), 'az'*1620, True):
        last['active_hex'] = invalid
        deny(d, 'invalid active_hex')
    record_property('active_byte_mismatch_controls', 1620)


@pytest.mark.parametrize('position', [26, 27, 28, 29, 30])
def test_reset_during_issue_close_latch_or_consumption(position):
    d = capture.example()
    for role in ('manifest', 'samples'):
        d[role]['resets'] = [position]
    deny(d, 'transfer crosses reset')


def test_reset_events_must_match_and_both_generations_need_coverage():
    d = capture.example()
    for bad in ([], [24], [25, 25], [25, 23], [True]):
        d['samples']['resets'] = bad
        deny(d, 'reset')
    for tick in (1, 45):
        d = capture.example()
        d['manifest']['resets'] = d['samples']['resets'] = [tick]
        for stream in records(d):
            for item in stream:
                item['generation'] = 4 if tick == 1 else 3
        deny(d, 'incomplete .*generation')
    d = capture.example()
    for stream in records(d):
        stream[2]['generation'] = 3
    deny(d, 'wrong reset generation')


def test_reset_cannot_reuse_old_ticket_return_or_latch():
    d = capture.example()
    entries, cpu, samples = records(d)
    cpu[2]['completed_ticket'] = cpu[0]['ticket']
    deny(d, 'stale or failed CPU completion')
    cpu[2]['completed_ticket'] = cpu[2]['ticket']
    samples[2]['latched'] = samples[0]['latched']
    deny(d, 'late latch')
    samples[2]['latched'] = 29
    entries[2]['sequence'] = samples[2]['sequence'] = 0
    deny(d, 'sequence gap or replay')
    for ticket in (0, 5, 6, 8, 0xffffffff):
        d = capture.example()
        for stream in records(d):
            stream[2]['ticket'] = ticket
        deny(d, 'ticket gap or replay')
    d = capture.example()
    d['cpu']['requests'][0]['status'] = 1
    deny(d, 'failed CPU completion')


def test_skipped_observation_and_reported_loss_cannot_pass():
    d = capture.example()
    d['manifest']['entries'][2]['sequence'] = d['samples']['samples'][2]['sequence'] = 2
    deny(d, 'sequence gap')
    for role in ('cpu', 'samples'):
        d = capture.example()
        d[role]['dropped_records'] = 1
        deny(d, role+' lost records')


def test_reordered_calls_and_consumer_before_or_after_sample():
    for tick in (39, 41):
        d = capture.example()
        d['samples']['samples'][-1]['sampled'] = tick
        deny(d, 'wrong consumption time')
    d = capture.example()
    d['cpu']['requests'][1]['issued'] = 8
    deny(d, 'overlapping transfer')
    d = capture.example()
    entries, cpu, samples = records(d)
    d['manifest']['resets'] = d['samples']['resets'] = []
    for stream in records(d):
        for item in stream:
            item['generation'] = 3
    entries[0]['consume'] = cpu[0]['consume'] = samples[0]['sampled'] = 26
    deny(d, 'channel still in use')


def test_incomplete_identity_and_false_authority_are_rejected():
    for field in ('segment', 'clock', 'boot', 'source'):
        d = capture.example()
        d['samples'][field] = 'external_unverified'
        deny(d, 'mixed '+field)
    for role in capture.ROLES:
        d = capture.example()
        d[role]['hardware_latch_confirmed'] = True
        deny(d, 'unexpected field')
        d = capture.example()
        d[role]['source'] = 'cpu'
        deny(d, 'unknown source')
    for i in range(3):
        d = capture.example()
        records(d)[i][0]['channel'] = False
        deny(d, 'unsigned integer')
    d = capture.example()
    d['samples']['samples'][0]['sampled'] = 10.0
    deny(d, 'unsigned integer')
    d = capture.example()
    d['manifest']['end'] = 2**64
    deny(d, 'unsigned integer')


def test_loader_rejects_duplicate_fields_invalid_utf8_and_oversize(tmp_path, monkeypatch):
    p = tmp_path/'bad.json'
    for raw in (b'{"nested":{"n":1,"n":2}}', bytes([255]), b'null null'):
        p.write_bytes(raw)
        with pytest.raises(ValueError, match='manifest input error'):
            capture.load(p, 'manifest')
    monkeypatch.setattr(capture, 'MAX_BYTES', 4)
    p.write_bytes(b'null ')
    with pytest.raises(ValueError, match='exceeds'):
        capture.load(p, 'cpu')


def test_standalone_examples_and_cli_exit_codes(tmp_path):
    script = Path(capture.__file__)
    def run(*options, expected=0):
        p = subprocess.run([sys.executable, '-I', '-B', '-S', str(script), *options],
                           cwd=tmp_path, capture_output=True, encoding='utf-8', timeout=15)
        assert p.returncode == expected, p.stderr
        return json.loads(p.stdout) if p.stdout else None

    args = []
    for role in capture.ROLES:
        path = tmp_path/(role+'.json')
        doc = run('--example', role)
        assert doc == capture.example()[role]
        path.write_text(json.dumps(doc), encoding='utf-8')
        args.extend(('--'+role, str(path)))
    baseline = {p.name:p.read_bytes() for p in tmp_path.iterdir()}
    result = run(*args)
    assert result == capture.compare(**capture.example())
    no_authority(result)
    bad = run(*args[:-1], args[3], expected=1)
    assert not bad['consistent'] and 'samples' in bad['error']
    no_authority(bad)
    run(*args[:4], expected=2)
    run(*args, '--example', 'cpu', expected=2)
    assert baseline == {p.name:p.read_bytes() for p in tmp_path.iterdir()}

"""Offline payload arithmetic, strict three-log input, and standalone CLI."""
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from tools.native_recipe import isp_budget as budget, isp_capture as capture


def records(frames, reset_before=()):
    """Synthetic, equally sized LUTs with independently selectable epochs."""
    common = dict(format=capture.FORMAT, source='external_unverified',
                  boot='B', segment='cut', clock='synthetic')
    channels = sorted({c for _, order in frames for c in order})
    count = sum(len(order) for _, order in frames)
    plan = dict(common, role='manifest', first_frame=1, last_frame=len(frames),
                first_ticket=1, last_ticket=count, initial_generation=0, channels=channels,
                start=0, end=10*count, entries=[], resets=[])
    cpu = dict(common, role='cpu', requests=[], dropped_records=0)
    observed = dict(common, role='samples', samples=[], resets=[], dropped_records=0)
    seq = Counter()
    lut = 'ab'*1620
    for frame, (epoch, order) in enumerate(frames, 1):
        if frame in reset_before:
            plan['resets'].append(10*len(plan['entries']))
            observed['resets'].append(10*len(observed['samples']))
        for ch in order:
            seq[ch] += 1
            i = len(plan['entries'])
            ident = dict(boot='B', generation=len(plan['resets']), channel=ch, frame=frame,
                         epoch=epoch, ticket=i+1)
            plan['entries'].append(dict(ident, consume=i*10+7, sequence=seq[ch],
                                        expected_hex=lut))
            cpu['requests'].append(dict(ident, consume=i*10+7, expected_hex=lut, status=0,
                                        completed_ticket=i+1, issued=i*10+1, closed=i*10+4))
            observed['samples'].append(dict(ident, sequence=seq[ch], active_hex=lut,
                                            latched=i*10+6, sampled=i*10+7))
    return plan, cpu, observed


def save(folder, docs):
    paths = []
    for doc in docs:
        path = folder / (doc['role']+'.json')
        path.write_bytes((json.dumps(doc)+'\r\n').encode('ascii'))
        paths.append(path)
    return paths


def limits(result):
    assert result['format'] == 'sd260-r2-budget-1'
    assert all(result[k] is v for k, v in capture.FLAGS.items())
    assert result['physical_bandwidth_measured'] is False and result['hypothetical_only'] is True
    assert result['skip_authorized'] is False and result['hardware_ack_source'] is None
    assert result['runtime_refresh'] == 'each_eligible_receiver'


@pytest.mark.parametrize('losses,expected', [
    (0, 83064), (6, 102504), (25, 164064), (26, 167304), (78, 335784),
])
def test_six_slot_workload_matches_record_path(tmp_path, losses, expected, record_property):
    demo = budget.demo(losses)
    frames = [(epoch, [0, 1, 2, 3]+[3]*13) for epoch in range(1, 7)]
    actual = budget.read(*save(tmp_path, records(frames)), losses=losses)
    assert actual['capture_checked'] and actual['source'] == 'external_unverified'
    assert not demo['capture_checked'] and demo['independent_sessions'] == 6
    for k in demo.keys() & actual.keys() - {'source', 'mode', 'capture_checked'}:
        assert demo[k] == actual[k]
    for result in (demo, actual):
        limits(result)
        assert result['uses'] == 102 and result['baseline_bytes'] == 165240
        assert result['required_uploads'] == 24 and result['repeat_opportunities'] == 78
        assert result['estimated_holds'] == 78-losses and result['estimated_uploads'] == 24+losses
        assert result['write_bytes'] == result['readback_bytes'] == (24+losses)*1620
        assert result['query_bytes'] == 2448 and result['reply_bytes'] == 2856
        assert result['protocol_bytes'] == 5304 and result['modeled_total_bytes'] == expected
        assert result['bytes_saved'] == 165240-expected
        assert result['saves_bytes'] == (expected < 165240) and result['savings_possible']
        assert result['max_losses_for_savings'] == 25
        assert result['min_holds_for_savings'] == 53 and result['break_even_losses'] is None
        assert [r['repeat_opportunities'] for r in result['per_channel']] == [0, 0, 0, 78]
    record_property('budget_demo', json.dumps(demo, sort_keys=True))


def test_interleaved_channels_and_identical_bytes_across_reset_and_epoch(tmp_path, record_property):
    trace = records([(5, [0, 2]), (5, [2, 0]), (5, [0, 2]), (6, [2, 0, 2])],
                    reset_before={3})
    paths = save(tmp_path, trace)
    result = budget.read(*paths)
    limits(result)
    assert result['channels'] == [0, 2] and result['frames'] == 4 and result['resets'] == 1
    assert result['uses'] == 9 and result['required_uploads'] == 6
    assert result['repeat_opportunities'] == 3
    assert result['per_channel'] == [
        dict(channel=0, uses=4, required_uploads=3, repeat_opportunities=1),
        dict(channel=2, uses=5, required_uploads=3, repeat_opportunities=2)]
    assert result['max_losses_for_savings'] is None and not result['savings_possible']
    assert result['min_holds_for_savings'] > result['repeat_opportunities']
    assert budget.read(*paths, losses=3)['estimated_uploads'] == 9
    with pytest.raises(ValueError):
        budget.read(*paths, losses=4)
    record_property('budget_records', json.dumps(result, sort_keys=True))


def test_exact_integer_tie_is_not_a_saving(tmp_path, record_property):
    # 405 uses pay 21,060 protocol bytes. 196 write/read pairs bring
    # modeled payload to exactly the 656,100-byte refresh baseline.
    paths = save(tmp_path, records([(1, [0]*405)]))
    tie = budget.read(*paths, losses=195)
    assert tie['baseline_bytes'] == tie['modeled_total_bytes'] == 656100
    assert tie['break_even_losses'] == 195 and tie['max_losses_for_savings'] == 194
    assert tie['min_holds_for_savings'] == 210
    assert tie['saves_bytes'] is False and tie['bytes_saved'] == 0
    assert budget.read(*paths, losses=194)['bytes_saved'] == 3240
    assert budget.read(*paths, losses=196)['bytes_saved'] == -3240
    record_property('budget_tie', json.dumps(tie, sort_keys=True))


@pytest.mark.parametrize('losses', [-1, 79, False, True, 2.0, '5', None])
def test_only_feasible_whole_losses(losses):
    with pytest.raises(ValueError, match='losses'):
        budget.demo(losses)


@pytest.mark.parametrize('fault', [
    'deleted-pair', 'dual-channel', 'old-ticket', 'missed-reset', 'stale-generation',
    'before-latch', 'wrong-bytes', 'reported-loss', 'wrong-source', 'extra-authority',
    'invalid-utf8', 'duplicate-json-key',
])
def test_bad_evidence_never_returns_an_estimate(tmp_path, fault):
    plan, cpu, samples = records([(1, [0, 2]), (1, [0, 2])], {2})
    req = cpu['requests']
    obs = samples['samples']
    if fault == 'deleted-pair':
        del req[1], obs[1]
    elif fault == 'dual-channel':
        req[1]['channel'] = obs[1]['channel'] = 0
    elif fault == 'old-ticket':
        req[2]['completed_ticket'] -= 1
    elif fault == 'missed-reset':
        samples['resets'] = []
    elif fault == 'stale-generation':
        req[2]['generation'] = obs[2]['generation'] = 0
    elif fault == 'before-latch':
        obs[2]['sampled'] = obs[2]['latched']-1
    elif fault == 'wrong-bytes':
        obs[1]['active_hex'] = '00'*1620
    elif fault == 'reported-loss':
        samples['dropped_records'] = 1
    elif fault == 'wrong-source':
        cpu['source'] = 'peripheral_model'
    elif fault == 'extra-authority':
        plan['hardware_acceptance'] = True
    paths = save(tmp_path, (plan, cpu, samples))
    if fault == 'invalid-utf8':
        paths[2].write_bytes(b'\xff\xfe')
    if fault == 'duplicate-json-key':
        paths[0].write_bytes(b'{"boot":"B",'+paths[0].read_bytes()[1:])
    with pytest.raises(ValueError):
        budget.read(*paths)


def cli(folder, *args, code=0):
    program = folder/'包 2.60'/'isp_budget.py'
    if not program.exists():
        program.parent.mkdir()
        shutil.copyfile(budget.__file__, program)
    proc = subprocess.run([sys.executable, '-I', '-B', '-S', str(program), *args],
                          cwd=folder, capture_output=True)
    assert proc.returncode == code and not proc.stderr
    result = json.loads(proc.stdout)
    assert result['ok'] == (code == 0)
    limits(result)
    if code:
        assert result['error'] and 'modeled_total_bytes' not in result
    return result


def test_isolated_sibling_only_and_capture_example(tmp_path):
    assert cli(tmp_path, '--demo') == budget.demo()
    assert cli(tmp_path, '--demo', '--losses', '25') == budget.demo(25)
    assert 'help' in cli(tmp_path, '--help')
    example = capture.example()
    paths = save(tmp_path, [example[role] for role in capture.ROLES])
    args = [arg for role, p in zip(capture.ROLES, paths, strict=True)
            for arg in ('--'+role, p.name)]
    (tmp_path/'isp_capture.py').write_text('raise RuntimeError()', encoding='ascii')
    assert 'isp_capture.py' in cli(tmp_path, *args, code=1)['error']
    shutil.copyfile(capture.__file__, tmp_path/'包 2.60'/'isp_capture.py')
    actual = cli(tmp_path, *args)
    assert actual['capture_checked'] and actual['uses'] == actual['required_uploads'] == 4
    assert not actual['repeat_opportunities'] and actual['modeled_total_bytes'] == 13168
    assert not actual['savings_possible']
    cli(tmp_path, *args, '--losses', '1', code=1)
    example['cpu']['requests'][2]['completed_ticket'] -= 1
    save(tmp_path, [example[role] for role in capture.ROLES])
    assert 'stale' in cli(tmp_path, *args, code=1)['error']


@pytest.mark.parametrize('args,code', [
    ([], 2), (['--demo', '--demo'], 2), (['--demo', '--cpu', 'c'], 2),
    (['--manifest', 'm', '--samples', 's'], 2), (['--unexpected'], 2),
    (['--demo', '--losses', '-1'], 2), (['--demo', '--losses', '1.5'], 2),
    (['--demo', '--losses', '0', '--losses', '1'], 2), (['--demo', '--losses', '79'], 1),
])
def test_cli_errors_are_json(tmp_path, args, code):
    cli(tmp_path, *args, code=code)

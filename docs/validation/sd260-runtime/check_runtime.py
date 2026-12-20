"""Check archived offline evidence, or compare a fresh, complete local run.

The test manifest records software observations. It cannot certify a DAT, an
ISP latch, camera startup, rendered colour or exhaustive coverage of video.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from scripts.check_sd_260 import inspect_bin

COUNTS = dict(native_cp_hot_init=14, native_cp_frame_pool=9, native_cp_irq_schedule=1,
              native_cp_publication_ack=37, sd_260=62, sd_260_check=5, sd_260_example=3,
              native_cp_sd260=8, sd260_start=9, sd260_frame_validity=2,
              sd260_activation=37, sd260_integrated=14, sd260_receipt=16,
              sd260_receipt_integrated=6, sd260_entry_sequence=2)
FILES = ['tests/test_'+name+'.py' for name in COUNTS]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name):
    return json.loads((HERE/name).read_bytes())


def results(file):
    root = ET.parse(file)
    suite = list(root.iter('testsuite'))
    assert suite and not sum(int(r.attrib[k]) for r in suite for k in ('errors','failures','skipped'))
    cases = list(root.iter('testcase'))
    assert len(cases) == sum(int(r.attrib['tests']) for r in suite)
    assert all(not any(r.find(k) is not None for k in ('error','failure','skipped')) for r in cases)
    counts = Counter(r.attrib['classname'] for r in cases)
    assert counts == {'tests.test_'+k:v for k,v in COUNTS.items()}, counts
    keyed = {(r.attrib['classname'], r.attrib['name']):r for r in cases}
    assert len(keyed) == len(cases)
    titles = {k[1] for k in keyed}
    assert 'test_unannounced_target_loss_between_distinct_frames_is_not_observable' in titles
    assert 'test_full_ui_transaction_restores_each_target' in titles
    assert 'test_named_video_readers_recheck_service_at_use' in titles
    return {k: {p.attrib['name']:p.attrib['value'] for p in v.iter('property')}
            for k,v in keyed.items()}


def check():
    if not __debug__:
        raise RuntimeError('Run without -O')
    manifest = read('manifest.json')
    assert manifest['target'] == '2.60' and manifest['offline_only'] is True
    for name, expected in manifest['files'].items():
        assert digest(ROOT/name) == expected, name
    for name in FILES + ['tests/sd260_session.py','scripts/check_sd_260.py']:
        assert name in manifest['files'], name
    data = results(HERE/'tests.xml')
    layout = read('cp-layout.json')
    activation = read('activation.json')
    receipt = read('receipt.json')
    desk = read('desktop.json')
    kit = ROOT/'docs/examples/sd260'
    assert desk['passed'] and desk['bin_studio'] == '1.1.0-rc3'
    assert desk['zip_sha256'] == digest(kit/'A7CR-2.60-offline-kit.zip')
    assert desk['page_sha256'] == digest(ROOT/'docs/tools/A7CR-2.60-check.html')
    assert desk['mask_range'] == [0,63] and desk['accepted_cases'] == 69 and len(desk['rejected_cases']) == 10
    bins = [inspect_bin((kit/name).read_bytes()) for name in ('A7CR6.BIN','six-reset-r2.BIN')]
    assert bins[0]['all_native'] and bins[1]['full_reset']
    assert all(x['runtime_profile21_verified'] is None for x in bins)
    assert layout['passed'] and activation['passed'] and layout['cp_sha256'] == activation['cp_sha256']
    for flag in ('installable','camera_io','all_reader_entries_covered','hardware_latch_confirmed',
                 'joint_runtime_accepted','capability_descriptor_issued','cp_file_written'):
        assert layout[flag] is False, flag
    assert layout['sd_input'] == activation['input'] == dict(target='2.60', format=8,
        native_contract=2, accepts_legacy=False, parameter21=False)
    policy = layout['runtime_policy']
    assert policy == activation['activation'] and policy['eligible_parameters'] == [0,21]
    assert not policy['verified_camera_mode_mapping'] and not policy['file_migration']
    assert activation['bin_sha256'] == bins[0]['sha256']
    for name, expected in layout['source_sha256'].items():
        assert digest(ROOT/'tools/native_recipe'/name) == expected, name
    code = {r['name']:r['sha256'] for r in layout['code']}
    assert len(code) == 16 and code == activation['component_code_sha256']
    assert len(layout['fragments']) == 129 and layout['total_component_code_bytes'] == 24804
    assert activation['arithmetic']['case_count'] == 402
    assert len({r['fault'] for r in activation['rejected']}) == 12
    for r in activation['rejected']:
        assert not r['first_eligible'] and r['published_epoch'] == 2
        assert r['recovery_status'] == [6,6,0,6,6]
    props = [v for v in data.values() if v]
    full, = [r for r in props if 'components' in r]
    assert (full['components'],full['fragments']) == ('16','129')
    assert full['active_full_ram_sha256'] != full['zero_full_ram_sha256']
    slots = [json.loads(r['consumer']) for r in props if 'consumer' in r]
    assert len(slots) == 9
    assert {(s['parameter'],s['slot'],s['full_reset']) for s in slots} == (
        {(21,i,False) for i in range(1,7)} | {(0,5,False),(0,5,True),(21,5,True)})
    for row in slots:
        if row['full_reset']:
            assert row['source_bin_sha256'] == bins[1]['sha256'] and row['stages'] == [6,6,0,6,6]
        else:
            assert row == activation['scheduled'][str(row['parameter'])][row['slot']-1]
    entry = [json.loads(r['entry_control']) for r in props if 'entry_control' in r]
    assert len(entry) == 2 and {r['zero'] for r in entry} == {False,True}
    assert all(r['scheduled_retries'] == 5 and r['retained_after_duplicate'] and
               not r['full_os_boot'] and not r['hardware_ack'] for r in entry)
    assert receipt['controls'] == COUNTS['sd260_receipt']
    assert not any(receipt[k] for k in ('hardware_latch_confirmed','camera_io','live_video_verified','installable'))
    records = sorted((json.loads(r['r2_video']) for r in props if 'r2_video' in r), key=lambda r:r['slot'])
    assert records == receipt['parameter21']['records'] and len(records) == 6
    words = 0
    for i, r in enumerate(records):
        ref = activation['native_oracle'][i]
        assert r['code'] == bins[0]['slots'][i]['code'] and r['slot'] == i+1
        assert r['ap_output_sha256'] == full['active_full_ram_sha256']
        assert (r['direct_sites'],r['queue_callbacks'],r['subsequent_receivers']) == (15,10,13)
        assert ref['consumer_output_matches_native_reference']
        for p in ('0','21'):
            s = activation['scheduled'][p][i]
            assert s['frame_sha256'] == ref['expanded_sha256'] and s['published_epoch'] == 1
            assert s['stages'] == [1,1,0,1,1] and s['apply_mask'] == 3 and s['first_error'] == 0
        assert [x['ticket'] for x in r['receipts']] == [1,2,3,4]
        assert len({x['target'] for x in r['receipts']}) == 4
        for x in r['receipts']:
            assert x['payload_sha256'] == ref['expanded_sha256'] and x['cpu_stores_match']
            assert x['cpu_lut_segments'] == 8 and x['cpu_lut_words'] == 405 and x['cpu_gate_values'] == [0,1,0]
            assert x['emulated_window_reads'] == 0 and not x['hardware_latch_confirmed']
            words += x['cpu_lut_words']
    assert words == receipt['parameter21']['cpu_words'] == 9720
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument('--junit', type=Path, help='Compare complete fresh pytest XML, junit_family=legacy')
    choice.add_argument('--fixtures', type=Path, help='Re-run using a directory of four existing 2.53 inputs')
    args = parser.parse_args()
    baseline = check()
    if args.junit:
        assert results(args.junit) == baseline, 'Fresh results differ from the recorded controls'
    if args.fixtures:
        env = os.environ.copy()
        for k in ('PYTEST_ADDOPTS','PYTEST_PLUGINS','PYTHONOPTIMIZE'):
            env.pop(k, None)
        for name, filename in [('CP','cpapp-b.bin'), ('AP','appFw.so'), ('N8','n8.img'), ('N15','n15.img')]:
            src = (args.fixtures/filename).resolve(strict=True)
            if not src.is_file():
                raise ValueError('Missing input '+filename)
            env['A7CR_NATIVE_'+name+'_SOURCE'] = str(src)
        env.update(A7CR_THUMB_ASSEMBLER='zig', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1')
        with tempfile.TemporaryDirectory() as folder:
            temp = Path(folder)
            env.update(ZIG_LOCAL_CACHE_DIR=str(temp/'local'), ZIG_GLOBAL_CACHE_DIR=str(temp/'global'))
            report = temp/'tests.xml'
            subprocess.run([sys.executable, '-B', '-m', 'pytest', '-p', 'no:cacheprovider', '-q',
                            '--tb=short', '-o', 'junit_family=legacy', '--junitxml='+str(report), *FILES],
                           cwd=ROOT, env=env, check=True)
            assert results(report) == baseline, 'Fresh results differ from the recorded controls'
    print(json.dumps(dict(offline_consistency=True, cases=len(baseline),
                          replayed=bool(args.fixtures), external_junit=bool(args.junit),
                          camera_io=False, installable=False, hardware_latch_confirmed=False,
                          exhaustive_video_coverage=False, dat_built=False)))


if __name__ == '__main__':
    main()

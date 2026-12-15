"""Read-only consistency checks across the published 2.60 offline evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from scripts.check_sd_260 import OLD_DAT, inspect_bin
from scripts.package_sd_260 import PREFIX, SRC, HTML, build
from scripts.verify_sd_260_studio import ASSETS


def read(name):
    return json.loads((HERE/name).read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check():
    project = SRC/'six-slot-r2.a7crproject'
    active = inspect_bin((SRC/'A7CR6.BIN').read_bytes())
    blank = inspect_bin((SRC/'six-reset-r2.BIN').read_bytes())
    desk, browser = read('desktop-review.json'), read('browser.json')
    assert desk['studio'] == '1.1.0-rc3' and desk['format_version'] == 8 and desk['native_contract'] == 2
    assert desk['project_sha256'] == sha(project.read_bytes()) and desk['bin_sha256'] == active['sha256']
    assert active['all_native'] and all(row['nonzero_residual'] for row in active['slots'])
    assert blank['full_reset'] and not blank['all_native']
    assert browser['matches_python'] and browser['network_requests'] == 0
    assert sha(HTML.read_bytes()) == browser['page_sha256'] and len(browser['cases']) == 30
    assert {case['case'] for case in browser['cases'] if case['accepted']} == {
        'six', 'mixed', 'reset', 'all-residual'}
    archive = SRC/PREFIX.replace('/', '.zip')
    assert sha(archive.read_bytes()) == '5ac9028fb6041f65c28115f09bedd9a3e14a56213c5435ea5a1e0001b71f8caf'
    # Compare the uncompressed contents across hosts, independent of zlib version.
    import io
    with zipfile.ZipFile(archive) as z, zipfile.ZipFile(io.BytesIO(build())) as expected:
        assert sorted(z.namelist()) == sorted(expected.namelist())
        assert all(z.read(p) == expected.read(p) for p in z.namelist())
    for host in ('darwin','windows'):
        studio = read('studio-'+host+'.json')
        asset, _, digest = ASSETS[(studio['host'],studio['machine'])]
        assert studio['schema'] == 'a7cr-sd260-packaged-cli/1'
        assert studio['passed'] and studio['asset'] == asset and studio['asset_sha256'] == digest
        assert studio['operations'] == 19 and studio['project_sha256'] == desk['project_sha256']
        assert studio['cli'] and not studio['gui'] and not studio['camera_io']
        assert [row['step'] for row in studio['exports']] == ['original','reset','restore']
        for item, ref in zip(studio['exports'], (active, blank, active), strict=True):
            assert all(item[k] == ref[k] for k in ('sha256','native_contract','active_mask','full_reset'))

    gui = read('studio-gui.json')
    assert gui['source_zip_sha256'] == desk['source_zip_sha256']
    assert gui['project_sha256'] == desk['project_sha256'] and gui['passed'] and not gui['packaged_gui']
    assert [(e['step'], e['native_contract'], e['active_mask']) for e in gui['exports']] == [
        ('original', 2, 63), ('reset', 2, 0), ('reset-reopened', 2, 0), ('restore', 2, 63),
        ('enable-21', 3, 63), ('fresh-v8', 1, 0), ('migrated', 2, 0)]
    assert [e['sha256'] for e in gui['exports'][:4]] == [
        active['sha256'], blank['sha256'], blank['sha256'], active['sha256']]

    ap, cp = read('ap-build.json'), read('cp-layout.json')
    fs, consumer = read('ap-resource-review.json'), read('strict-consumer-review.json')
    for folder, entries in [('tools/sd_lut/runtime',ap['sources']),
                            ('tools/native_recipe',cp['source_sha256'])]:
        assert all(sha((ROOT/folder/name).read_bytes()) == digest for name,digest in entries.items())
    assert cp['sd_input'] == consumer['components']['sd_input'] == {
        'target':'2.60','format':8,'native_contract':2,'accepts_legacy':False,'parameter21':False}
    assert ap['sd260'] and ap['native_transaction']['native_contracts'] == [2]
    assert ap['code_sha256'] == fs['worker_sha256'] and ap['code_bytes'] == fs['worker_code_bytes']
    assert ap['diagnostics'] == dict(firmware_version='2.60', firmware_bcd='0x00000260',
                                     startup_schema=1, sd_schema=3)
    assert fs['target'] == '2.60' and fs['source_firmware'] == '2.53'
    assert fs['sd_diagnostic'] == dict(firmware_version='2.60', firmware_bcd='0x00000260',
                                       schema_version=3)
    for case in fs['cases']:
        if case.get('interrupted'):
            assert not case.get('diagnostic')
            continue
        diagnostic = case['diagnostic']
        assert all(diagnostic[k] == v for k, v in fs['sd_diagnostic'].items())
        assert diagnostic['tmp_sha256'] and bool(diagnostic['sd_sha256']) == (case['status'] != -130)
    assert active['sha256'] == fs['example_sha256'] == consumer['binary']['sha256']
    assert blank['sha256'] == fs['zero_strength_sha256']
    assert cp['cp_sha256'] == fs['source_cp_sha256'] == consumer['cp_sha256']
    assert not fs['installable'] and not cp['installable'] and not consumer['deployment_ready']
    assert not cp['capability_descriptor_issued'] and not cp['hardware_latch_confirmed']
    assert not cp['all_reader_entries_covered'] and not cp['joint_runtime_accepted']
    assert fs['source_ui_files'] == 70 and len(fs['cases']) == 9
    initial = fs['cases'][0]
    assert not initial['synthetic_capability_read'] and initial['status'] == -88
    assert initial['no_target_or_journal_writes'] and initial['changed'] == 0
    assert [r['changed'] for r in fs['cases'][1:5]] == [1,0,1,1]
    assert all(r['cp_descriptor_unchanged'] and r['cp_outside_window_byte_exact'] for r in fs['cases'])
    assert [r['planned_changes'] for r in fs['cases'] if r.get('interrupted')] == [1,71]
    for n in (6,8):
        case = fs['cases'][n]
        assert case['all_prior_targets_restored'] and case['recovery_preceded_first_card_probe']
        assert case['journal_clean'] and case['mount_restored'] and case['status'] == -130

    codes = {r['name']:r['sha256'] for r in cp['code']}
    assert len(codes) == 16 and codes == consumer['components']['code_sha256']
    assert consumer['observations_verified'] and not consumer['hardware_latch_confirmed']
    p = consumer['scheduled_generation']['parameters']
    assert p['0']['tested_slots'] == p['21']['tested_slots'] == list(range(1,7))
    assert p['0']['published_epoch'] == 1 and p['0']['authored_payload']
    assert p['21']['first_error'] == 14 and not p['21']['first_eligible']
    assert p['21']['published_epoch'] == 2 and p['21']['replacement_stages'] == [6,6,0,6,6]
    video = consumer['video']
    assert video['active']['mirror_reads'] == video['active']['legacy_verifier_calls'] == 0
    assert video['active']['primary_cpu_transfers'] == 24 and video['active']['stale_reads_refused'] == 125
    assert video['managed_alternate_alias_controls'] == dict(pairs=5,restored_frame_direct_calls_refused=75,
                      recopied_frame_direct_calls_refused=75,extra_primary_uploads=0)
    assert not video['alternate_mode_mapping_known'] and not video['exhaustive_indirect_readers']
    suites = []
    for name, expected in (('local-tests.xml',81),('ap-tests.xml',304)):
        run = ET.parse(HERE/name)
        rows = list(run.iter('testcase'))
        ids = {(row.get('classname'),row.get('name')) for row in rows}
        assert expected == len(ids) == len(rows)
        assert not any(next(run.iter(tag),None) is not None for tag in ('skipped','failure','error'))
        suites.append(ids)
    assert len(suites[0] & suites[1]) == 62
    return dict(checked=True,kit_sha256=sha(archive.read_bytes()), component_code_sha256=codes,
                worker_sha256=ap['code_sha256'], installable=False, camera_io=False, dat_built=False)


def compare_ci(evidence, file):
    from scripts.verify_native_firmware import source_manifest

    ci = json.loads(file.read_bytes())
    common = ci['common']
    assert not ci['camera_io'] and not ci['dat_built']
    assert ci['matching_test_cases_and_code'] and common['dat_sha256'] == OLD_DAT
    assert common['commit'] == '1719a5ea49decbd4289b4f9ecde51606d0eba1a5'
    assert set(ci['hosts']) == {'Darwin','Windows','Windows-comparison'}
    manifest = source_manifest()
    raw = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
    assert common['source_count'] == len(manifest), "Unexpected component source count"
    assert common['source_manifest_sha256'] == sha(raw), "Component sources differ from CI"
    assert common['component_code_sha256'] == evidence['component_code_sha256']
    assert common['sd_worker_sha256'] == evidence['worker_sha256']
    assert common['diagnostics'] == read('ap-build.json')['diagnostics']
    assert common['sd_input'] == read('cp-layout.json')['sd_input']
    assert ci['hosts']['Windows-comparison']['same_results_and_guest_error']
    assert not ci['hosts']['Windows-comparison']['stderr_bytes']
    assert not ci['windows_events_individually_attributed']
    assert ci['hardware_acceptance'] == 'pending'
    return common['case_count']


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions are required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ci', type=Path, help='Check an additional three-host comparison JSON')
    args = parser.parse_args()
    result = check()
    if args.ci:
        result['ci_tests_per_host'] = compare_ci(result, args.ci)
    result['components'] = len(result.pop('component_code_sha256'))
    print(json.dumps(result, indent=2))

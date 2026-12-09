"""Publication requires exact 2.52 startup, retry, historical and native evidence."""
import copy
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import publish_firmware_252 as pub
from audit_sd_firmware_252 import validate_rw_extension, RW_OLD_MEMSZ, RW_NEW_MEMSZ, STATE_START

COMMIT = '1' * 40
CODE = '2' * 64
TARGET_AP = '3' * 64


def executable(schema, cases):
    report = {'schema': schema, 'ok': True, 'code_sha256': CODE,
            'source_appFw_sha256': pub.PREVIOUS_AP_SHA, 'record_bytes': 256,
            'camera_io': False, 'crc_acceleration': False, 'hardware_acceptance': 'pending',
            'cases': [{'name': n, 'ok': True} for n in sorted(cases)]}
    if schema == pub.RETRY_SCHEMA:
        report.update(target_binding={'appFw_sha256': TARGET_AP, 'worker_byte_match': True,
                                      'all_71_resources_match': True},
                      attempt_limit=31, wait_limit=30, wait_ms=1000)
    return report


def startup():
    report = executable(pub.STARTUP_SCHEMA, pub.STARTUP_CASES)
    report.update(target_appFw_sha256=TARGET_AP, actual_hook_bytes_match_target=True,
                  hook_count=2, slides=[0, 0x40000000], case_count=34)
    for case in report['cases']:
        handoff = case['name'].startswith('hook_') or case['name'] in {
            'create_retry_slide_0', 'concurrent_pthread_create_slide_0'}
        case.update(actual_hook_instructions=True, registers_preserved=True, created_threads=1,
                    state={'gate': 1, 'attempts': 1}, worker_handoff=handoff)
        if handoff: case.update(all_71_transformed=True, result={'status': 0, 'changed': 71})
    return report


def cp_staging():
    report = executable(pub.CP_SCHEMA, pub.CP_CASES)
    report.update(case_count=37, target_binding={'appFw_sha256': TARGET_AP,
                                               'worker_byte_match': True,
                                               'all_71_resources_match': True},
                  legacy_251_elf_sha256=pub.PREVIOUS_ELF_SHA,
                  legacy_251_code_sha256=pub.PREVIOUS_CODE_SHA,
                  legacy_recompiled=False, code_matches_published_AP=True)
    for case in report['cases']:
        name = case['name']
        case.update(cp_directory_calls=0, result={'status': 0}, diagnostic={})
        if name.startswith('legacy251_'):
            case.update(cp_directory_calls=1, result={'status': -147},
                        diagnostic={'failure_stage': 10, 'failure_target': 70,
                                    'rollback_status': 0, 'restore_mount_status': 0})
        elif name.startswith(('v6_', 'v7_')):
            changed = 71 if '_all71_' in name else 1 if '_cp_only_' in name else 70
            case.update(result={'status': 0, 'changed': changed}, cp_file_barriers_preserved=True)
        elif name.startswith('usr_stage_'):
            case.update(result={'status': -147}, diagnostic={'failure_stage': 10,
                        'failure_target': 70, 'rollback_status': 0})
        elif name.startswith('cp_file_'):
            retained = name == 'cp_file_fsync_always_retains_journal'
            case.update(result={'status': -125 if retained else -148}, journal_retained=retained,
                        diagnostic={'primary_status': -148, 'failure_stage': 11,
                                    'failure_target': 70, 'rollback_status': -125 if retained else 0})
        else:
            case.update(result={'status': -130}, diagnostic={'initial_recovery_status': 0},
                        power_cut=True, recovery_without_BIN=True,
                        committed_state_kept=name == 'power_cut_committed_then_recovery')
    return report


def compatibility(version):
    n = version.replace('.', '')
    identity = pub.HISTORICAL[version]
    return {'schema': f'a7cr-{n}-252-journal-compatibility-v1', 'ok': True,
            'worker_code_sha256': CODE, f'legacy_{n}_elf_sha256': identity['elf'],
            f'legacy_{n}_code_sha256': identity['code'], 'source_appFw_sha256': identity['ap'],
            'case_count': 5, 'camera_io': False, 'crc_acceleration': False,
            'hardware_acceptance': 'pending', 'legacy_code_matches_published_AP': True,
            'legacy_recompiled': False,
            'cases': [{'name': n, 'ok': True} for n in sorted(pub.PREVIOUS_COMPATIBILITY_CASES[version])]}


def ext2():
    return {'schema': 'a7cr-ext2-transactions-v1', 'ok': True, 'source_commit': COMMIT,
            'source_dirty': False, 'platform': 'Linux', 'block_size': 1024, 'camera_io': False,
            'script_sha256': pub.digest(pub.ROOT / 'scripts/verify_sd_ext2_transactions.py'),
            'isolation': {n: True for n in pub.EXT2_ISOLATION},
            'cases': [{'name': n, 'ok': True} for n in sorted(pub.EXT2_CASES)]}


def preflight():
    legacy = {'published_AP_byte_exact': True, 'recompiled': False,
              'elf_sha256': '02faef48aab8f43da2ada55626a9a26bc85acf9fe3c9af00b6dc260b89b2ce9a',
              'code_sha256': '3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0',
              'plaintext_sha256': 'a0c448f5da73e3986965a6e1669bf7155f4995d87c3f0f3cb80760af5b3e25ad',
              'appFw_sha256': 'e7e57c6980ded8749e7d96db3ede30437d54fa0d26c2b1f1b104ba24232d4768'}
    audit = {'ok': True, 'base_version': '2.51', 'base_appFw_sha256': pub.PREVIOUS_AP_SHA,
             'target_appFw_sha256': TARGET_AP, 'n8_byte_identical': True, 'changed_n15_files': 1,
             'default_71_resources_byte_identical': True, 'n15_outside_mapped_AP_patches_byte_identical': True,
             'reproduced_AP_byte_exact': True, 'old_250_worker_byte_identical': True,
             'compiled_worker': {'code_sha256': CODE}, 'legacy_249_worker': legacy,
             'dedicated_rw_state': {'header_offset': '0xa0', 'previous_memsz': '0x46ea7b8',
                                    'target_memsz': '0x46ea8e8', 'extension_bytes': 304,
                                    'state_address': '0x98a1f00', 'state_bytes': 256,
                                    'outside_original_declared_memory': True, 'zero_fill_only': True}}
    for version, identity in pub.HISTORICAL.items():
        audit['previous_' + version.replace('.', '') + '_worker'] = {
            'elf_sha256': identity['elf'], 'code_sha256': identity['code'],
            'appFw_sha256': identity['ap'], 'published_AP_byte_exact': True, 'recompiled': False}
    return {'ok': True, 'version': '2.52', 'source_commit': COMMIT, 'source_dirty': False,
            'camera_io': False, 'hardware_acceptance': 'pending',
            'reconstruction': {'2.52': {'ok': True, 'sha256': pub.TARGET_SHA, 'bytes': pub.TARGET_SIZE}},
            'extraction': {'2.52': {'dat_sha256': pub.TARGET_SHA}}, 'content_audit': audit,
            'ext2': ext2(), 'runtime_code_sha256': CODE, 'runtime_case_count': 33,
            'runtime_source_appFw_sha256': pub.PREVIOUS_AP_SHA, 'runtime_crc_acceleration': False,
            'legacy_249_binding': {'journal_compatibility_cases': 5, 'elf_sha256': legacy['elf_sha256'],
                                   'published_249_code_sha256': legacy['code_sha256']},
            'runtime_target_binding': {'worker_byte_match': True, 'all_71_default_files_match': True,
                                       'ap_sha256': TARGET_AP},
            'diagnostics_validation': executable(pub.DIAGNOSTIC_SCHEMA, pub.DIAGNOSTIC_CASES),
            'startup_validation': startup(),
            'retry_validation': executable(pub.RETRY_SCHEMA, pub.RETRY_CASES),
            'cp_staging_validation': cp_staging(),
            'previous_250_compatibility': compatibility('2.50'),
            'previous_251_compatibility': compatibility('2.51'),
            'regression': {'test_files': sorted(pub.REQUIRED_NATIVE_TESTS), 'test_count_source': pub.COUNT_SOURCE,
                           'tests': {'tests': 1, 'failures': 0, 'errors': 0, 'skipped': 0}}}


def test_final_preflight_requires_new_gates_and_preserves_all_old_gates():
    report = preflight()
    pub.validate_preflight(report, COMMIT, CODE)
    failures = [
        ('version', '2.51'), ('runtime_case_count', 32), ('runtime_crc_acceleration', True),
        ('source_dirty', True), ('runtime_source_appFw_sha256', '0' * 64)]
    for field, value in failures:
        changed = copy.deepcopy(report)
        changed[field] = value
        with pytest.raises(ValueError): pub.validate_preflight(changed, COMMIT, CODE)
    for gate in ('startup_validation', 'retry_validation', 'diagnostics_validation', 'cp_staging_validation',
                 'previous_250_compatibility', 'previous_251_compatibility'):
        changed = copy.deepcopy(report)
        changed[gate]['cases'].pop()
        with pytest.raises(ValueError): pub.validate_preflight(changed, COMMIT, CODE)
    for field, value in [('extension_bytes', 305), ('state_address', '0x8ec7acc'),
                         ('outside_original_declared_memory', False), ('zero_fill_only', False)]:
        changed = copy.deepcopy(report)
        changed['content_audit']['dedicated_rw_state'][field] = value
        with pytest.raises(ValueError): pub.validate_preflight(changed, COMMIT, CODE)
    for field in ('old_250_worker_byte_identical', 'n8_byte_identical',
                  'default_71_resources_byte_identical', 'n15_outside_mapped_AP_patches_byte_identical'):
        changed = copy.deepcopy(report)
        changed['content_audit'][field] = False
        with pytest.raises(ValueError): pub.validate_preflight(changed, COMMIT, CODE)


@pytest.mark.parametrize('kind', ['startup', 'retry'])
def test_new_executable_receipts_reject_wrong_scope_worker_and_cases(kind, monkeypatch):
    report = startup() if kind == 'startup' else executable(pub.RETRY_SCHEMA, pub.RETRY_CASES)
    check = (lambda row: pub.validate_startup(row, CODE, TARGET_AP)) if kind == 'startup' else (lambda row: pub.validate_retry(row, CODE, TARGET_AP))
    check(report)
    for field, value in [('ok', False), ('schema', 'old'), ('code_sha256', '0' * 64),
                         ('source_appFw_sha256', '0' * 64), ('camera_io', True),
                         ('hardware_acceptance', 'complete'), ('crc_acceleration', True)]:
        changed = copy.deepcopy(report)
        changed[field] = value
        with pytest.raises(ValueError): check(changed)
    for mode in ('missing', 'duplicate', 'failed'):
        changed = copy.deepcopy(report)
        if mode == 'missing': changed['cases'].pop()
        elif mode == 'duplicate': changed['cases'][1] = copy.deepcopy(changed['cases'][0])
        else: changed['cases'][0]['ok'] = False
        with pytest.raises(ValueError): check(changed)
    monkeypatch.setattr(pub, 'STARTUP_CASES' if kind == 'startup' else 'RETRY_CASES', frozenset())
    with pytest.raises(ValueError, match='not been finalized'): check(report)


@pytest.mark.parametrize('version', ['2.50', '2.51'])
def test_historical_compatibility_requires_actual_both_workers(version):
    report = compatibility(version)
    pub.validate_previous_compatibility(report, CODE, version)
    for field, value in [('legacy_recompiled', True), ('case_count', 4),
                         ('worker_code_sha256', '0' * 64), ('source_appFw_sha256', '0' * 64)]:
        changed = copy.deepcopy(report)
        changed[field] = value
        with pytest.raises(ValueError): pub.validate_previous_compatibility(changed, CODE, version)


def test_startup_receipt_must_bind_both_actual_target_hooks_and_relocations():
    for field, value in [('target_appFw_sha256', '0' * 64), ('actual_hook_bytes_match_target', False),
                         ('hook_count', 1), ('slides', [0])]:
        report = startup()
        report[field] = value
        with pytest.raises(ValueError): pub.validate_startup(report, CODE, TARGET_AP)


def test_retry_receipt_must_bind_target_and_exact_wait_limit():
    for field, value in [('attempt_limit', 32), ('wait_limit', 31), ('wait_ms', 10000)]:
        report = executable(pub.RETRY_SCHEMA, pub.RETRY_CASES)
        report[field] = value
        with pytest.raises(ValueError): pub.validate_retry(report, CODE, TARGET_AP)
    report = executable(pub.RETRY_SCHEMA, pub.RETRY_CASES)
    report['target_binding']['appFw_sha256'] = '0' * 64
    with pytest.raises(ValueError): pub.validate_retry(report, CODE, TARGET_AP)


def test_cp_staging_gate_requires_37_named_cases_and_exact_historical_worker():
    report = cp_staging()
    pub.validate_cp_staging(report, CODE, TARGET_AP)
    for field, value in [('schema', 'unknown'), ('code_sha256', '0' * 64),
                         ('source_appFw_sha256', '0' * 64), ('case_count', 36),
                         ('legacy_251_elf_sha256', '0' * 64), ('legacy_251_code_sha256', '0' * 64),
                         ('legacy_recompiled', True), ('code_matches_published_AP', False),
                         ('crc_acceleration', True), ('camera_io', True),
                         ('hardware_acceptance', 'complete')]:
        changed = copy.deepcopy(report)
        changed[field] = value
        with pytest.raises(ValueError): pub.validate_cp_staging(changed, CODE, TARGET_AP)
    for mode in ('missing', 'duplicate', 'failed', 'wrong_target'):
        changed = copy.deepcopy(report)
        if mode == 'missing': changed['cases'].pop()
        elif mode == 'duplicate': changed['cases'][1] = copy.deepcopy(changed['cases'][0])
        elif mode == 'failed': changed['cases'][0]['ok'] = False
        else: changed['target_binding']['appFw_sha256'] = '0' * 64
        with pytest.raises(ValueError): pub.validate_cp_staging(changed, CODE, TARGET_AP)


@pytest.mark.parametrize('name,field,value', [
    ('legacy251_v7_dir_open_einval', 'cp_directory_calls', 0),
    ('legacy251_v6_dir_fsync_einval', 'result', {'status': 0}),
    ('v7_cp_only_dir_open_eloop', 'cp_directory_calls', 1),
    ('v6_all71_dir_fsync_einval', 'cp_file_barriers_preserved', False),
    ('usr_stage_dir_fsync_eio', 'result', {'status': 0}),
    ('cp_file_fsync_always_retains_journal', 'journal_retained', False),
    ('power_cut_committed_then_recovery', 'committed_state_kept', False),
])
def test_cp_staging_gate_requires_real_failure_and_preserved_barriers(name, field, value):
    report = cp_staging()
    next(case for case in report['cases'] if case['name'] == name)[field] = value
    with pytest.raises(ValueError): pub.validate_cp_staging(report, CODE, TARGET_AP)


def test_native_gate_includes_startup_retry_and_new_parser_tests():
    result = {'ok': True, 'os': 'Windows', 'architecture': 'AMD64', 'firmware_version': '2.52',
              'source_commit': COMMIT, 'source_dirty': False, 'camera_io': False,
              'hardware_acceptance': 'pending', 'test_files': sorted(pub.REQUIRED_NATIVE_TESTS),
              'tests': {'tests': 1, 'failures': 0, 'errors': 0, 'skipped': 0},
              'test_count_source': pub.COUNT_SOURCE, 'runtime_build': {'code_sha256': CODE},
              'sd': {'sha256': pub.BIN_SHA, 'format_version': 7},
              'packaging_readiness': {'ok': True, 'tracked_inventory_checked': True,
                                      'worker_code_sha256': CODE, 'dat_sha256': pub.TARGET_SHA}}
    pub.validate_native(result, 'Windows', COMMIT, CODE)
    for test in ('tests/test_sd_startup.py', 'tests/test_sd_startup_252.py', 'tests/test_sd_diagnostics_252.py',
                 'tests/test_sd_factory_integration.py', 'tests/test_sd_startup_format.py',
                 'tests/test_sd_cp_staging.py'):
        changed = copy.deepcopy(result)
        changed['test_files'].remove(test)
        with pytest.raises(ValueError): pub.validate_native(changed, 'Windows', COMMIT, CODE)
    for field, value in [('os', 'Darwin'), ('architecture', 'ARM64'), ('firmware_version', '2.51'),
                         ('source_dirty', True), ('source_commit', '0' * 40)]:
        changed = copy.deepcopy(result)
        changed[field] = value
        with pytest.raises(ValueError): pub.validate_native(changed, 'Windows', COMMIT, CODE)
    changed = copy.deepcopy(result)
    changed.pop('packaging_readiness')
    with pytest.raises(ValueError): pub.validate_native(changed, 'Windows', COMMIT, CODE)


def test_independent_rw_audit_rejects_larger_bss_and_executable_state():
    before = bytearray(0xb0)
    struct.pack_into('<IIQQQQQQ', before, 0x78, 1, 6, 0x51a7718, 0x51b7718,
                     0x51b7718, 0xdac8a0, RW_OLD_MEMSZ, 0x10000)
    after = bytearray(before)
    struct.pack_into('<Q', after, 0xa0, RW_NEW_MEMSZ)
    assert validate_rw_extension(before, after)['state_address'] == hex(STATE_START)
    for offset, fmt, value in [(0xa0, '<Q', RW_NEW_MEMSZ + 8), (0x7c, '<I', 7),
                                (0x88, '<Q', 0x51b7718 + 8), (0x98, '<Q', RW_NEW_MEMSZ)]:
        changed = bytearray(after)
        struct.pack_into(fmt, changed, offset, value)
        with pytest.raises(ValueError): validate_rw_extension(before, changed)


def test_unpinned_dat_is_rejected_before_any_remote_call(tmp_path, monkeypatch):
    monkeypatch.setattr(pub, 'TARGET_SHA', '')
    def forbidden(*args, **kwargs): raise AssertionError('No remote call for unpinned artifact')
    monkeypatch.setattr(pub, 'api', forbidden)
    with pytest.raises(ValueError, match='not been pinned'):
        pub.main(tmp_path / 'out', tmp_path / 'preflight')


def test_draft_upload_and_verification_use_returned_release_id(tmp_path, monkeypatch):
    asset = tmp_path / 'BODYDATA.DAT'
    asset.write_bytes(b'validated test payload')
    expected = {asset.name: (asset.stat().st_size, 'sha256:' + pub.digest(asset), 'uploaded')}
    previous = {'unchanged': True}
    monkeypatch.setattr(pub, 'previous_release_identities', lambda: previous)
    monkeypatch.setattr(pub, 'find_release', lambda tag: None)
    release = {'id': 852, 'tag_name': pub.TAG, 'draft': True, 'prerelease': True,
               'name': 'reviewed', 'body': 'notes', 'target_commitish': COMMIT,
               'upload_url': f'https://uploads.github.com/repos/{pub.REPO}/releases/852/assets{{?name,label}}',
               'html_url': 'https://github.com/example/release', 'assets': []}
    calls = []
    def api(endpoint, *args):
        calls.append((endpoint, args))
        assert '/releases/tags/' not in endpoint, 'A draft must never be read through its tag'
        if '/git/ref/tags/' in endpoint:
            return {'object': {'sha': COMMIT, 'type': 'commit',
                               'url': f'https://api.github.com/repos/{pub.REPO}/git/commits/{COMMIT}'}}
        if endpoint.endswith('/git/refs'): return {}
        if endpoint == f'repos/{pub.REPO}/releases': return copy.deepcopy(release)
        if endpoint.startswith('https://uploads.github.com/'):
            item = {'name': asset.name, 'size': expected[asset.name][0],
                    'digest': expected[asset.name][1], 'state': 'uploaded'}
            release['assets'].append(item)
            return item
        assert endpoint == f'repos/{pub.REPO}/releases/852'
        if 'PATCH' in args: release['draft'] = False
        return copy.deepcopy(release)
    monkeypatch.setattr(pub, 'api', api)
    final = pub.upload_and_publish(tmp_path, [asset], COMMIT, 'notes', previous)
    assert final['draft'] is False and final['id'] == 852
    assert json.loads((tmp_path / 'draft-upload-request.json').read_text())['release_id'] == 852
    assert sum('PATCH' in args for _, args in calls) == 1


def test_upload_digest_failure_cannot_publish_draft(tmp_path, monkeypatch):
    expected = {'BODYDATA.DAT': (10, 'sha256:' + '0' * 64, 'uploaded')}
    release = {'id': 9, 'tag_name': pub.TAG, 'draft': True, 'prerelease': True,
               'assets': [{'name': 'BODYDATA.DAT', 'size': 10, 'digest': 'sha256:' + '1' * 64,
                           'state': 'uploaded'}]}
    with pytest.raises(ValueError, match='attachments differ'):
        pub.verify_uploaded_release(release, 9, expected, draft=True)


def test_shipped_companion_decodes_both_formats_from_unrelated_directory(tmp_path):
    from test_sd_diagnostics_252 import vector
    from test_sd_startup_format import record
    release = tmp_path / 'release'
    release.mkdir()
    (release / 'A7CR6.BIN').write_bytes((pub.ROOT / 'research/sd-lut/2.52/sd/A7CR6.BIN').read_bytes())
    (release / 'FIRMWARE-USAGE.zh-CN.md').write_text('usage', encoding='utf-8')
    pub.package_companion(tmp_path / 'companion', release)
    extracted = tmp_path / 'extracted'
    with zipfile.ZipFile(release / 'A7CR-2.52-SD-companion.zip') as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {'A7CR6.BIN', 'README.zh-CN.md', 'SHA256SUMS.txt', *pub.COMPANION_TOOLS}
        archive.extractall(extracted)
    for name, script, data, field in [
            ('startup.bin', 'inspect_sd_startup.py', record(), 'thread_created'),
            ('diagnostic.bin', 'inspect_sd_diagnostics.py', vector(), 'transaction_ok')]:
        path = tmp_path / name
        path.write_bytes(data)
        result = subprocess.run([sys.executable, '-I', str(extracted / 'scripts' / script), str(path)],
                                cwd=tmp_path, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr + result.stdout
        parsed = json.loads(result.stdout)
        assert parsed['firmware_version'] == '2.52' and parsed[field] is True
    for line in (extracted / 'SHA256SUMS.txt').read_text().splitlines():
        expected, name = line.split('  ', 1)
        assert pub.digest(extracted / name) == expected


@pytest.fixture
def packaging_tree(tmp_path):
    """Copy actual reviewed evidence, never generate positive placeholder rows."""
    tree = tmp_path / 'source'
    for name in sorted(pub.RESEARCH_REQUIRED_FILES):
        source = pub.ROOT / name
        assert source.is_file(), 'Real release evidence is missing: ' + name
        target = tree / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    # The live tree may build 2.53, while this historical publisher must still
    # reject it. Restore only the two truly archived 2.52 C inputs in this test
    # fixture; do not relax the production source-hash gate.
    previous = json.loads((tree / 'research/sd-lut/2.52/build-report.json').read_text())
    for name in ('sync_factory.c', 'sync_worker.c'):
        target = tree / 'tools/sd_lut/runtime' / name
        expected = previous['worker']['sources'][name]
        if pub.digest(target) != expected:
            archived = pub.ROOT / 'research/sd-lut/2.53/fixtures/source-252' / name
            assert archived.is_file() and pub.digest(archived) == expected
            shutil.copyfile(archived, target)
    return tree


def test_packaging_readiness_requires_real_complete_archived_and_reviewed_inputs(packaging_tree):
    report = pub.validate_packaging_readiness(packaging_tree, pub.RESEARCH_REQUIRED_FILES)
    assert report['ok'] and report['tracked_inventory_checked']
    assert set(report['reviews']) == {'sd_entry', 'sd_lifecycle', 'sd_delivery'}
    assert set(report['validation']) == set(pub.VALIDATION_RECORDS)
    assert report['dat_sha256'] == pub.TARGET_SHA


@pytest.mark.parametrize('missing', [
    'research/sd-lut/2.52/fixtures/legacy-251-worker.json',
    'research/sd-lut/2.52/cp-staging-validation.json',
    'research/sd-lut/2.52/validation/ap-space-sd-abi.json',
    'research/sd-lut/2.52/validation/sony-sd-wrapper-execution.json',
    'research/sd-lut/2.52/validation/verify_ap_space_sd_abi.py',
    'research/sd-lut/2.52/validation/lifecycle-target-binding.json',
    'research/sd-lut/2.52/validation/cp-field-evidence/MANIFEST.json',
    'research/sd-lut/2.52/reviews/delivery-review.json',
    'research/sd-lut/2.52/reviews/entry-review.json',
    'research/sd-lut/2.52/reviews/lifecycle-review.json',
    'docs/RELEASE-FIRMWARE-2.52.zh-CN.md',
])
def test_packaging_missing_required_evidence_fails_with_exact_path(packaging_tree, missing):
    (packaging_tree / missing).unlink()
    with pytest.raises(ValueError, match=missing):
        pub.validate_packaging_readiness(packaging_tree, pub.RESEARCH_REQUIRED_FILES)


def test_untracked_required_evidence_cannot_pass_packaging(packaging_tree):
    missing = 'research/sd-lut/2.52/fixtures/legacy-251-worker.json'
    with pytest.raises(ValueError, match='not tracked.*legacy-251-worker.json'):
        pub.validate_packaging_readiness(packaging_tree, pub.RESEARCH_REQUIRED_FILES - {missing})


@pytest.mark.parametrize('relative,field,value', [
    ('reviews/entry-review.json', 'worker_code_sha256', '0' * 64),
    ('reviews/delivery-review.json', 'reviewer', 'sd_entry'),
    ('reviews/lifecycle-review.json', 'ok', False),
    ('validation/ap-space-sd-abi.json', 'target_appFw_sha256', '0' * 64),
    ('validation/sony-sd-wrapper-execution.json', 'case_count', 27),
    ('fixtures/legacy-251-worker.json', 'stripped', True),
    ('fixtures/legacy-251-worker.json', 'recompiled', True),
])
def test_packaging_rejects_stale_failed_or_placeholder_evidence(packaging_tree, relative, field, value):
    path = packaging_tree / 'research/sd-lut/2.52' / relative
    record = json.loads(path.read_text())
    record[field] = value
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='Packaging readiness'):
        pub.validate_packaging_readiness(packaging_tree, pub.RESEARCH_REQUIRED_FILES)


def test_packaging_rejects_duplicate_wrapper_case(packaging_tree):
    path = packaging_tree / 'research/sd-lut/2.52/validation/sony-sd-wrapper-execution.json'
    record = json.loads(path.read_text())
    record['cases'][1] = copy.deepcopy(record['cases'][0])
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='28 actual Sony wrapper cases'):
        pub.validate_packaging_readiness(packaging_tree, pub.RESEARCH_REQUIRED_FILES)


def test_packaging_binds_actual_independent_verifier_source(packaging_tree):
    path = packaging_tree / 'research/sd-lut/2.52/validation/verify_ap_space_sd_abi.py'
    path.write_text(path.read_text() + '\n# changed after recorded validation\n')
    with pytest.raises(ValueError, match='AP audit does not bind'):
        pub.validate_packaging_readiness(packaging_tree, pub.RESEARCH_REQUIRED_FILES)


def test_packaging_rejects_worker_sources_newer_than_signed_candidate(packaging_tree):
    path = packaging_tree / 'tools/sd_lut/runtime/sync_worker.c'
    path.write_text(path.read_text() + '\n/* changed after signing */\n')
    with pytest.raises(ValueError, match='worker source files differ from the signed candidate'):
        pub.validate_packaging_readiness(packaging_tree, pub.RESEARCH_REQUIRED_FILES)


def test_preflight_stops_before_expensive_work_when_packaging_is_missing(tmp_path, monkeypatch):
    import verify_sd_publication_252 as pre
    def missing(): raise ValueError('Packaging readiness: missing required evidence')
    def forbidden(*args, **kwargs): raise AssertionError('No expensive or external work before readiness')
    monkeypatch.setattr(pre, 'validate_packaging_readiness', missing)
    monkeypatch.setattr(pre.subprocess, 'check_output', forbidden)
    monkeypatch.setattr(pre.subprocess, 'run', forbidden)
    monkeypatch.setattr(pre, 'reconstruct_249', forbidden)
    with pytest.raises(ValueError, match='missing required evidence'):
        pre.main(tmp_path / 'output', ext2_result=tmp_path / 'ext2.json')
    assert not (tmp_path / 'output').exists()


def test_validation_archive_contains_three_reviews_and_ignores_generated_files(packaging_tree, tmp_path):
    generated = packaging_tree / 'research/sd-lut/2.52/validation/__pycache__/unchecked.pyc'
    generated.parent.mkdir()
    generated.write_bytes(b'untracked generated cache')
    (generated.parent.parent / 'unreviewed.json').write_text('{}')
    evidence = tmp_path / 'evidence'
    pub.copy_independent_evidence(evidence, packaging_tree)
    archive_path = tmp_path / 'VALIDATION.zip'
    pub.zip_files(archive_path, [(p, p.relative_to(evidence).as_posix())
                                for p in evidence.rglob('*') if p.is_file()])
    expected = {'reviews/' + Path(name).name for name in pub.REVIEW_RECORDS}
    expected |= {'independent-review/' + Path(name).relative_to('research/sd-lut/2.52/validation').as_posix()
                 for name in pub.RESEARCH_REQUIRED_FILES
                 if name.startswith('research/sd-lut/2.52/validation/')}
    with zipfile.ZipFile(archive_path) as archive:
        assert set(archive.namelist()) == expected and len(expected) == 21
        assert all('__pycache__' not in name and not name.endswith('.pyc') for name in archive.namelist())
        for name in pub.REVIEW_RECORDS:
            assert archive.read('reviews/' + Path(name).name) == (packaging_tree / name).read_bytes()


def test_cp_field_evidence_keeps_reconstruction_origin_and_real_negative_controls(packaging_tree):
    result = pub.validate_cp_field_evidence(packaging_tree)
    assert result['ok'] and result['negative_control_count'] == 6
    assert result['original_device_log_received'] is False and result['proves_camera_provenance'] is False


@pytest.mark.parametrize('mode', ['tampered_payload', 'camera_origin', 'duplicate_controls'])
def test_cp_field_evidence_rejects_changed_payload_or_overstated_source(packaging_tree, mode):
    folder = packaging_tree / pub.CP_FIELD_PREFIX
    if mode == 'tampered_payload':
        with (folder / 'cp-open-251-diagnostic.bin').open('ab') as stream:
            stream.write(b'changed')
    else:
        name = 'reported-log-reconstruction.json' if mode == 'camera_origin' else 'legacy251-negative-controls.json'
        path = folder / name
        record = json.loads(path.read_text())
        if mode == 'camera_origin':
            record['independent_original_log_received'] = True
        else:
            record['cases'][1] = copy.deepcopy(record['cases'][0])
        path.write_text(json.dumps(record))
        manifest = json.loads((folder / 'MANIFEST.json').read_text())
        manifest['files'][name] = {'bytes': path.stat().st_size, 'sha256': pub.digest(path)}
        (folder / 'MANIFEST.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='CP field evidence|reconstructed report log'):
        pub.validate_cp_field_evidence(packaging_tree)


def test_lifecycle_binding_preserves_original_execution_receipts(packaging_tree):
    metadata = json.loads((packaging_tree / 'research/sd-lut/2.52/build-report.json').read_text())
    result = pub.validate_lifecycle_binding(packaging_tree, metadata['worker']['code_sha256'], metadata['appFw_sha256'])
    assert result['ok'] and result['execution_count'] == 104


def test_lifecycle_binding_rejects_case_changes_after_execution(packaging_tree):
    metadata = json.loads((packaging_tree / 'research/sd-lut/2.52/build-report.json').read_text())
    path = packaging_tree / 'research/sd-lut/2.52/startup-retry-validation.json'
    report = json.loads(path.read_text())
    report['cases'][0]['added_after_execution'] = True
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match='execution receipt changed'):
        pub.validate_lifecycle_binding(packaging_tree, metadata['worker']['code_sha256'], metadata['appFw_sha256'])

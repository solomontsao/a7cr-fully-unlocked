"""Publication requires exact 2.52 startup, retry, historical and native evidence."""
import copy
import json
from pathlib import Path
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
    for gate in ('startup_validation', 'retry_validation', 'diagnostics_validation',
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


def test_native_gate_includes_startup_retry_and_new_parser_tests():
    result = {'ok': True, 'os': 'Windows', 'architecture': 'AMD64', 'firmware_version': '2.52',
              'source_commit': COMMIT, 'source_dirty': False, 'camera_io': False,
              'hardware_acceptance': 'pending', 'test_files': sorted(pub.REQUIRED_NATIVE_TESTS),
              'tests': {'tests': 1, 'failures': 0, 'errors': 0, 'skipped': 0},
              'test_count_source': pub.COUNT_SOURCE, 'runtime_build': {'code_sha256': CODE},
              'sd': {'sha256': pub.BIN_SHA, 'format_version': 7}}
    pub.validate_native(result, 'Windows', COMMIT, CODE)
    for test in ('tests/test_sd_startup.py', 'tests/test_sd_startup_252.py', 'tests/test_sd_diagnostics_252.py',
                 'tests/test_sd_factory_integration.py', 'tests/test_sd_startup_format.py'):
        changed = copy.deepcopy(result)
        changed['test_files'].remove(test)
        with pytest.raises(ValueError): pub.validate_native(changed, 'Windows', COMMIT, CODE)
    for field, value in [('os', 'Darwin'), ('architecture', 'ARM64'), ('firmware_version', '2.51'),
                         ('source_dirty', True), ('source_commit', '0' * 40)]:
        changed = copy.deepcopy(result)
        changed[field] = value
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

"""Check the public replay against the first offline run, without device access."""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_route1 as route


def digest(name):
    return sha256((HERE / name).read_bytes()).hexdigest()


def terminal(report, expected_hashes):
    """Require both observations of each retained buffer, including its exact hash."""
    assert report['passed'] and report['source_sha256'] == report['source_sha256_after']
    assert len(report['components']) == 24 and not report['hardware_completion']
    first = report['independent_terminal_observation']['diagnostic_ring']
    last = report['diagnostic_ring_after_custom_success']
    assert first['buffers'] == last['buffers']
    assert [len(r['linked_nodes']) for r in (first, last)] == [15, 27]
    assert len(expected_hashes) == 2
    for ring in (first, last):
        assert len(ring['buffers']) == ring['queued'] == 2
        assert not ring['consumer_executed'] and not ring['all_freed']
        for row, expected in zip(ring['buffers'], expected_hashes, strict=True):
            assert row['bytes'] == 62 and row['state'] == 'queued'
            assert row['verified_in_native_ring'] and row['actual_linked_node'] in ring['linked_nodes']
            assert not row['consumer_executed'] and not row['freed']
            assert row['sha256'] == expected
            # Per-run hashes were verified above. Compare every other field below.
            del row['sha256']
    return report


def check():
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    meta = route.read('route1-replay.json')
    assert meta['schema'] == 'sd260-r2-route1-release-replay/1'
    assert meta['source_commit'] == '58439dc1d7cc7c22b76f707588384dc2bc92418f'
    assert not any(meta[k] for k in ('camera_io', 'hardware_acceptance', 'independent_isp_ack',
                                    'platform_ipc', 'installable', 'dat_built', 'ap_90_rerun'))
    inputs = []
    for key, name, count in (('main', 'tests-route1.xml.gz', 20),
                             ('link', 'tests-route1-link.xml.gz', 2)):
        row = meta['junit'][key]
        assert row['compared_with'] == name and row['public_junit'] == 'replay-' + name
        assert digest('replay-' + name) == row['public_archive_sha256']
        path = HERE / ('replay-' + name)
        suite = route.xml(path).find('testsuite')
        assert int(suite.get('tests')) == row['tests'] == count
        assert float(suite.get('time')) == row['elapsed_seconds']
        assert len(suite.findall('.//property')) == row['properties']
        assert row['errors'] == row['failures'] == row['skipped'] == 0
        inputs.append(path)
    # Verify the source manifest, original JUnit and all replay case properties.
    result = route.check(inputs)
    assert result['current_route_cases'] == meta['distinct_cases'] == 22
    assert result['independent_cpu_reports'] == meta['independent_dynamic_reports'] == 5
    matches = meta['archive_reports_reproduced_byte_for_byte']
    assert set(matches) == {'review-route1-' + n + '.json' for n in
                            ('mmu', 'wait-source', 'pending', 'active', 'terminal', 'recovery-readers')}
    assert all(digest(name) == expected for name, expected in matches.items())
    proof = meta['terminal_ownership']
    original = 'review-route1-terminal-ownership.json'
    replayed = 'replay-route1-terminal-ownership.json'
    assert digest(original) == proof['original_report_sha256']
    assert digest(replayed) == proof['replayed_report_sha256']
    a, b = proof['original_diagnostic_sha256'], proof['second_diagnostic_sha256']
    assert all(x != y for x, y in zip(a, b, strict=True))
    assert terminal(route.read(original), a) == terminal(route.read(replayed), b)
    counter = route.read('review-route1-diagnostic-clock.json')
    assert digest('review-route1-diagnostic-clock.json') == meta['additional_diagnostic_observations']['report_sha256']
    assert digest('review_route1_diagnostic_clock.py') == counter['script_sha256']
    assert counter['sources_sha256'] == route.read(original)['source_sha256']
    assert counter['complete_terminal_replays'] == 2 and counter['paired_stores_verified'] == 4
    assert counter['counter_field_offset'] == 16 and counter['counter_field_length'] == 8
    assert counter['counter_read_then_shift_matches_paired_store_and_queued_value']
    assert counter['retained_unchanged_within_each_run'] and counter['frame_payloads_and_recovery_states_equal']
    assert not any(counter[k] for k in ('consumer_executed', 'camera_io', 'hardware_completion',
                                       'original_raw_diagnostic_payloads_available', 'installable'))
    assert len(counter['buffers']) == 2
    for index, row in enumerate(counter['buffers']):
        assert row['buffer'] == index and row['length'] == 62
        assert row['first_sha256'] != row['second_sha256']
        assert row['different_offsets'] and set(row['different_offsets']) <= set(range(16, 24))
    elf = route.read('review-route1-elf-paths.json')
    assert digest('review-route1-layout.json') == elf['reference_report_sha256']
    assert elf['changed_allocated_sections'] == [] and elf['component_records_matched'] == 24
    assert elf['mapped_new_to_archived_matches'] and elf['mapped_archived_to_new_matches']
    assert digest('review-route1-mmu.json') == elf['same_mmu_report_sha256']
    encoding = route.read('review-route1-windows-encoding.json')
    assert encoding['new_script_sha256'] == digest('review_route1_archive_controls.py')
    assert encoding['passed'] and encoding['report_utf8'] and encoding['report_lf_only']
    assert encoding['old_cp1252_failure_reproduced'] and encoding['chinese_subprocess_utf8_roundtrip']
    return dict(passed=True, distinct_cases=22, second_run_evidence_matches=True,
                identical_independent_reports=6, diagnostic_hashes_different_across_runs=True,
                diagnostic_payloads_stable_within_each_run=True,
                terminal_non_digest_fields_match=True, counter_stores_checked=4, hardware_acceptance=False,
                camera_io=False, cpu_executed_by_this_check=False, installable=False)


if __name__ == '__main__':
    print(json.dumps(check(), sort_keys=True))

"""Original A7CR routing instructions; requires exact CP253 and CP270 fixtures.

The fixture variables are A7CR_DISPLAY_CP253 and A7CR_DISPLAY_CP270.  All
channel values are synthetic inputs, never camera readbacks. No upload to a
hardware table, firmware edit, or camera access occurs in these tests.
"""
import itertools
import os
from pathlib import Path

import pytest

from tools.display_calibration.routing import RoutingReplay, routing_evidence


@pytest.fixture(scope='module')
def original_images():
    names = ('A7CR_DISPLAY_CP253', 'A7CR_DISPLAY_CP270')
    if not all(os.environ.get(name) for name in names):
        raise RuntimeError('Routing research tests require both exact CP fixture variables')
    return {version: Path(os.environ[name]).read_bytes()
            for version, name in zip(('2.53', '2.70'), names)}


def test_unknown_image_rejected_before_native_execution():
    with pytest.raises(ValueError):
        RoutingReplay(b'not firmware')


def test_fixed_native_route_and_type_identity_regions_preserved(original_images):
    reports = [routing_evidence(original_images[version]) for version in ('2.53', '2.70')]
    assert reports[0]['existing_regions'] == reports[1]['existing_regions']
    for report in reports:
        assert report['panel']['logical_slot'] == 0
        assert report['evf']['logical_slots'] == [2, 4]
        assert report['logical_panel_routing_established'] is True
        assert report['slot_1_lcd_identity_established'] is False
        assert report['bk4_values_observed'] is False
        assert report['physical_output_isolation_verified'] is False
        assert report['complete_scheduler_replayed'] is False
        assert report['camera_io'] is False


@pytest.mark.parametrize('version', ['2.53', '2.70'])
def test_original_alias_initializer_all_1024_configurations_and_reverse_transitions(original_images, version):
    replay = RoutingReplay(original_images[version])
    maps = list(itertools.product(range(4), repeat=5))
    # Every map is reached from the previous one; reverse traversal tests
    # clearing aliases/disabled entries rather than accumulating stale flags.
    for values in maps + list(reversed(maps)):
        result = replay.initialize_channels(values)
        expected_aliases = [int(v != 3 and values.count(v) > 1) for v in values]
        assert result['channels'] == list(values)
        assert result['aliases'] == expected_aliases
        assert result['configuration_source'] == 'synthetic'
        assert result['actual_bk4_observed'] is False
    assert replay.code_unchanged()


@pytest.mark.parametrize('version', ['2.53', '2.70'])
def test_original_subsystem_packet_receiver_and_handler_use_configured_slot_channel(original_images, version):
    replay = RoutingReplay(original_images[version])
    routes = [('panel', False, 1, 17, [1, 2], 0),
              ('evf', False, 2, 3, [1, 1, 4], 2),
              ('evf', True, 32, 3, [1, 1, 6], 4)]
    maps = [(0, 1, 2, 3, 0), (1, 3, 0, 3, 1), (3, 3, 3, 3, 3), (2, 1, 1, 0, 2)]
    for values in maps:
        replay.initialize_channels(values)
        for surface, external_evf, external, command, payload, slot in routes:
            result = replay.route(surface, external_evf=external_evf)
            assert result['external_enum'] == external
            assert result['command'] == command
            assert result['payload_words'] == payload
            assert result['logical_slot'] == slot
            assert result['configured_channel'] == values[slot]
            assert result['native_packet_preserved'] is True
            assert result['native_pending_record_preserved'] is True
            assert result['hardware_upload_executed'] is False
            assert result['rt_os_services_simulated'] is True
            assert result['complete_scheduler_replayed'] is False
            assert result['physical_output_isolation_verified'] is False
            assert result['camera_io'] is False
    assert replay.code_unchanged()


def test_invalid_configuration_and_surface_preserve_last_native_table(original_images):
    replay = RoutingReplay(original_images['2.70'])
    with pytest.raises(ValueError):
        replay.route('panel')
    valid = (1, 3, 0, 3, 1)
    replay.initialize_channels(valid)
    for values in (None, [1, 2], [1, 0, 0, 0, 4], [True, 0, 0, 0, 0], [0., 0, 0, 0, 0]):
        with pytest.raises(ValueError):
            replay.initialize_channels(values)
        assert replay.configured_channels == valid
    for surface, external in (('slot1', False), ('panel', True), ('evf', 1), (True, False)):
        with pytest.raises(ValueError):
            replay.route(surface, external_evf=external)
    assert replay.route('panel')['configured_channel'] == 1
    assert replay.code_unchanged()

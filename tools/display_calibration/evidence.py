"""Read-only identity and correspondence checks for the examined A7CR images.

Addresses identify existing ordinary display functions, not modification sites.
Nothing in this module edits images or confers permission to install a feature.
"""
from __future__ import annotations

import hashlib

CP_BASE = 0x108000
BASELINES = {
    '2.53': {
        'cp_bytes': 18085024,
        'cp_sha256': '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c',
        'ap_bytes': 99960744,
        'ap_sha256': 'd2d721f76d49a7104482ede1b8af6067d95feecc8c77b7433c051a1f2ccff06f',
    },
    '2.70': {
        'cp_bytes': 18085024,
        'cp_sha256': '1fad544013cfbe70b5ed579de568c87a38132c724f6f07ed8480fa2cff474943',
        'ap_bytes': 99960744,
        'ap_sha256': '005f129913e7aa4aa31bc93faf9ef9c8ad41c1a933fc74b3c2d5f5f5651786a8',
    },
}

# Half-open regions, independently followed through the native callback table.
FUNCTION_REGIONS = {
    'display_parameter_dispatch': (0x558D34, 0x559618),
    'native_rgb_getter': (0xBCEA70, 0xBCEB30),
    'native_matrix2_getter': (0xBCFFD0, 0xBD00AC),
    'native_gamma_getter': (0xBD0A06, 0xBD0A82),
    'configured_channel_getter': (0xBD608A, 0xBD60A2),
    'configured_channel_initializer': (0xBE0CB2, 0xBE0D1C),
    'native_display_configuration_loader': (0xBCB33E, 0xBCBD70),
    'native_configuration_read_accessor': (0xBE9044, 0xBE9084),
    'display_refresh': (0xBE26C0, 0xBE2706),
    'native_matrix2_consumer': (0xBE6CB0, 0xBE6D2A),
    'native_rgb_consumer': (0xBE7412, 0xBE744E),
    'native_gamma_consumer': (0xBE7564, 0xBE75C0),
    'native_channel_callbacks': (0xBBEF94, 0xBBF3C2),
    'native_callback_table': (0x11D53F0, 0x11D5D50),
    'panel_color_command': (0x6D3DA2, 0x6D3E28),
    'evf_color_temperature_command': (0x6D98EC, 0x6D9966),
}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def require_cp(cp):
    if type(cp) is not bytes:
        raise ValueError('An immutable CP image is required')
    digest = sha256(cp)
    for version, expected in BASELINES.items():
        if len(cp) == expected['cp_bytes'] and digest == expected['cp_sha256']:
            return version
    raise ValueError('Only the exact examined A7CR 2.53 or 2.70 CP image is supported')


def inspect_firmware(cp, ap):
    version = require_cp(cp)
    expected = BASELINES[version]
    if type(ap) is not bytes or len(ap) != expected['ap_bytes'] or sha256(ap) != expected['ap_sha256']:
        raise ValueError('The AP image must match the same exact examined firmware baseline')
    regions = {name: dict(va_start=f'0x{start:x}', bytes=end - start,
                          sha256=sha256(cp[start - CP_BASE:end - CP_BASE]))
               for name, (start, end) in FUNCTION_REGIONS.items()}
    return dict(schema='a7cr-display-correspondence/1', firmware=version,
                cp_sha256=expected['cp_sha256'], ap_sha256=expected['ap_sha256'],
                existing_function_regions=regions,
                native_parameter_format=dict(rgb_gain_bytes=3, matrix2_halfwords=12,
                                             matrix_coefficients=9, coefficient_bits=10,
                                             coefficient_fraction_bits=8, offset_words=3,
                                             offset_consumed_bits=8, gamma_channels=3,
                                             gamma_points_per_channel=49, gamma_consumed_bits=11),
                routing=dict(source='per-slot native BK4 runtime configuration',
                             configuration_loaded_by='native BK4 accessor using five per-slot descriptor IDs',
                             software_logical_panel_slot_confirmed=True, logical_panel_slot=0,
                             logical_evf_slots=[2, 4], slot_1_lcd_identity_established=False,
                             actual_bk4_observed=False, physical_channel_isolation=False,
                             evf_isolation_confirmed=False,
                             channel_0='native no-op callbacks', channel_1='native display register callbacks'),
                camera_io=False, firmware_modified=False, updater_modified=False,
                deployment_ready=False, hardware_acceptance='pending',
                unresolved=['actual body BK4 channel values and physical output binding; the five configuration values are not captured in these CP/AP images',
                            'global photo/movie/playback/menu/power-transition coverage',
                            'on-camera baseline capture, lifetime and frame-boundary publication',
                            'native transfer domain versus desktop sRGB preview',
                            'physical LCD latch, EVF/HDMI separation and measured colour response'])


def compare_firmware(cp253, ap253, cp270, ap270):
    before, after = inspect_firmware(cp253, ap253), inspect_firmware(cp270, ap270)
    if (before['firmware'], after['firmware']) != ('2.53', '2.70'):
        raise ValueError('The comparison requires 2.53 followed by 2.70')
    preserved = {name: before['existing_function_regions'][name] == after['existing_function_regions'][name]
                 for name in FUNCTION_REGIONS}
    if not all(preserved.values()):
        raise ValueError('An examined native display region differs between the two baselines')
    return dict(schema='a7cr-display-baseline-comparison/1', before=before, after=after,
                examined_regions_preserved=preserved, direct_existing_region_conflict=False,
                storage_allocation_approved=False, deployment_ready=False, camera_io=False)

"""Assemble and exactly reverse an offline ordinary-display CP research image.

Only fixed A7CR CP/AP pairs are accepted.  This module has no device, DAT,
updater, signature or memory-permission interface.  It changes the six normal
display calls and fixed unused code/data bytes, preserving all else.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
from pathlib import Path
import struct

from .config import ABI_SHA256, CONFIG_BYTES, make_config
from .evidence import BASELINES, inspect_firmware, sha256
from .layout import CALLERS, CONFIG_FILE, CP_BASE, LAYOUTS, STATE_BYTES, STATE_FILE
from .routing import routing_evidence


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _branch(address, target):
    """Encode the ordinary Thumb-2 BL used by the six inspected display calls."""
    delta = target - address - 4
    if delta & 1 or not -(1 << 24) <= delta < (1 << 24):
        raise ValueError('Display call displacement is outside Thumb BL range')
    value = delta & 0x1FFFFFF
    sign, i1, i2 = (value >> 24) & 1, (value >> 23) & 1, (value >> 22) & 1
    j1, j2 = ((~i1) ^ sign) & 1, ((~i2) ^ sign) & 1
    return struct.pack('<2H', 0xF000 | (sign << 10) | ((value >> 12) & 1023),
                       0xD000 | (j1 << 13) | (j2 << 11) | ((value >> 1) & 2047))


def load_resource():
    folder = Path(__file__).resolve().parent
    binary = (folder / 'resources/consumer-thumb-v1.bin').read_bytes()
    manifest = json.loads((folder / 'resources/consumer-thumb-v1.json').read_text(encoding='utf-8'))
    if (manifest.get('schema') != 'a7cr-display-consumer-resource/1'
            or manifest.get('abi_sha256') != ABI_SHA256
            or manifest.get('resource_bytes') != len(binary)
            or manifest.get('resource_sha256') != sha256(binary)
            or manifest.get('memory_permissions_modified') is not False
            or set(manifest.get('variants', {})) != set(LAYOUTS)
            or manifest.get('storage') != dict(config_file=CONFIG_FILE, state_file=STATE_FILE, state_bytes=STATE_BYTES)
            or set(manifest.get('source_sha256', {})) != {'consumer.c', 'consumer_entries.S'}):
        raise ValueError('Bundled display consumer identity differs')
    for name, digest in manifest['source_sha256'].items():
        if sha256((folder / name).read_bytes()) != digest:
            raise ValueError('Bundled display consumer source differs: ' + name)
    covered = []
    for version, variant in manifest['variants'].items():
        layout = LAYOUTS[version]
        if {item.get('name') for item in variant['segments']} != set(layout) or len(variant['segments']) != len(layout):
            raise ValueError('Bundled code allocation set differs')
        ranges = []
        for item in variant['segments']:
            address, capacity, _ = layout[item['name']]
            offset, count = item['resource_offset'], item['bytes']
            if (type(offset) is not int or type(count) is not int or not 0 < count <= capacity
                    or not 0 <= offset < offset + count <= len(binary)
                    or item['address'] != address or item['capacity'] != capacity
                    or sha256(binary[offset:offset + count]) != item['sha256']):
                raise ValueError('Bundled display code range differs')
            covered.append((offset, offset + count))
            ranges.append((address, address + count))
        expected_entries = {'dc_matrix_entry', 'dc_gamma_entry', 'dc_rgb_entry', 'dc_matrix', 'dc_gamma', 'dc_rgb', 'dc_restore'}
        if set(variant['entries']) != expected_entries or any(type(value) is not int or value & 1 or
                not any(low <= value < high for low, high in ranges) for value in variant['entries'].values()):
            raise ValueError('Bundled display entry point differs')
    cursor = 0
    for low, high in sorted(covered):
        if low != cursor:
            raise ValueError('Bundled consumer has overlapping or unexplained bytes')
        cursor = high
    if cursor != len(binary):
        raise ValueError('Bundled consumer has trailing bytes')
    return binary, manifest


def _preserve_existing_270(source, image):
    path = Path(__file__).resolve().parent / 'resources/existing-270-owners.json'
    raw = path.read_bytes()
    owners = json.loads(raw)
    if (owners.get('schema') != 'a7cr-display-existing-270-owners/1'
            or owners.get('source_cp_sha256') != sha256(source)
            or len(owners.get('code', [])) != 16
            or not owners.get('fragments')):
        raise ValueError('Existing 2.70 component ownership identity differs')
    for item in owners['code']:
        start, size, digest = int(item['va'], 16) - CP_BASE, item['bytes'], item['sha256']
        if (not 0 <= start < start + size <= len(source)
                or sha256(source[start:start + size]) != digest
                or image[start:start + size] != source[start:start + size]):
            raise ValueError('An existing 2.70 component changed')
    for item in owners['fragments']:
        start, size, digest = int(item['file'], 16), item['bytes'], item['after_sha256']
        if (not 0 <= start < start + size <= len(source)
                or sha256(source[start:start + size]) != digest
                or image[start:start + size] != source[start:start + size]):
            raise ValueError('An existing 2.70 caller, mapping or state fragment changed')
    return dict(manifest_sha256=sha256(raw), code_components=len(owners['code']),
                fragments=len(owners['fragments']), all_bytes_preserved=True,
                allocation='fixed unused tails; older broad capacity reservations are not disjoint')


def build_candidate(cp_bytes, ap_bytes, parameters=None, *, enabled=True):
    identity = inspect_firmware(cp_bytes, ap_bytes)
    version = identity['firmware']
    routing = routing_evidence(cp_bytes)
    config, configuration = make_config(parameters, enabled=enabled)
    resource, manifest = load_resource()
    variant = manifest['variants'][version]
    fragments = []
    for item in variant['segments']:
        low = item['address'] - CP_BASE
        if any(cp_bytes[low:low + item['capacity']]):
            raise ValueError('Reserved ordinary-code range is occupied')
        start, count = item['resource_offset'], item['bytes']
        fragments.append(('consumer_' + item['name'], low, resource[start:start + count]))
    for low, count, name in ((CONFIG_FILE, CONFIG_BYTES, 'immutable_config'), (STATE_FILE, STATE_BYTES, 'initial_state')):
        if any(cp_bytes[low:low + count]):
            raise ValueError('Reserved display data range is occupied: ' + name)
    fragments.append(('immutable_config', CONFIG_FILE, config))
    # State is already zero in the exact source.  It is an owned runtime range,
    # not a fabricated file modification or an executable data page.
    for name, (address, original_target, entry) in CALLERS.items():
        low = address - CP_BASE
        if cp_bytes[low:low + 4] != _branch(address, original_target):
            raise ValueError('An original ordinary display call differs: ' + name)
        fragments.append(('call_' + name, low, _branch(address, variant['entries'][entry])))
    fragments.sort(key=lambda row: row[1])
    image = bytearray(cp_bytes)
    modifications, patches = [], []
    end = 0
    for component, offset, raw in fragments:
        if offset < end or not 0 <= offset < offset + len(raw) <= len(cp_bytes):
            raise ValueError('Display candidate fragments overlap or exceed the original image')
        end = offset + len(raw)
        before = cp_bytes[offset:end]
        image[offset:end] = raw
        modifications.append(dict(component=component, file_offset=offset, bytes=len(raw),
                                  before_sha256=sha256(before), after_sha256=sha256(raw)))
        patches.append(dict(component=component, file_offset=offset, bytes=len(raw),
                            before_base64=base64.b64encode(before).decode('ascii'), after_sha256=sha256(raw)))
    image = bytes(image)
    # Bind both complete-image identity and the previously published component
    # bytes, including mapping/caller/state fragments.  Reused tails lie within
    # some older broad capacity reservations, but never within their code.
    existing = _preserve_existing_270(cp_bytes, image) if version == '2.70' else None
    shared = dict(source_firmware=version, source_cp_sha256=identity['cp_sha256'],
                  source_ap_sha256=identity['ap_sha256'], candidate_cp_sha256=sha256(image), cp_bytes=len(image))
    restoration = dict(schema='a7cr-display-cp-restoration/1', **shared,
                       consumer_resource_sha256=manifest['resource_sha256'],
                       config_sha256=configuration['sha256'], patches=patches)
    restoration['record_sha256'] = sha256(_canonical(restoration))
    if restore_candidate(image, restoration) != cp_bytes:
        raise ValueError('The candidate did not restore to its exact source')
    report = dict(schema='a7cr-display-cp-candidate/1', **shared,
                  parameters=configuration['parameters'], parameters_sha256=configuration['parameters_sha256'],
                  requested_enabled=configuration['requested_enabled'], effectful=configuration['effectful'],
                  config_sha256=configuration['sha256'], restoration_sha256=restoration['record_sha256'],
                  consumer=dict(abi_sha256=ABI_SHA256, resource_sha256=manifest['resource_sha256'],
                                source_sha256=manifest['source_sha256'], variant=version, entries=variant['entries']),
                  modifications=modifications, original_dynamic_channel_mapping_preserved=True,
                  existing_270_runtime_preservation=existing,
                  logical_panel_slot=0, logical_routing=routing,
                  state=dict(file_offset=STATE_FILE, bytes=STATE_BYTES, initial='zero',
                             meaning='recoverable native baseline; not proof of simultaneous physical latch'),
                  memory_permissions_modified=False, exact_source_restore_verified=True,
                  preview_equivalence_verified=False, physical_output_isolation_verified=False,
                  camera_io=False, dat_created=False, firmware_installed=False, hardware_acceptance='pending')
    return dict(image=image, restoration=restoration, report=report)


def restore_candidate(candidate_bytes, restoration):
    if type(candidate_bytes) is not bytes or type(restoration) is not dict:
        raise ValueError('Immutable candidate bytes and a JSON restoration object are required')
    record = copy.deepcopy(restoration)
    required = {'schema', 'source_firmware', 'source_cp_sha256', 'source_ap_sha256', 'candidate_cp_sha256',
                'cp_bytes', 'consumer_resource_sha256', 'config_sha256', 'patches', 'record_sha256'}
    if set(record) != required or record['schema'] != 'a7cr-display-cp-restoration/1':
        raise ValueError('Unknown restoration record schema')
    digest = record.pop('record_sha256')
    if type(digest) is not str or digest != sha256(_canonical(record)):
        raise ValueError('Restoration record digest differs')
    version = record['source_firmware']
    if type(version) is not str or version not in BASELINES:
        raise ValueError('Unknown restoration source firmware')
    baseline = BASELINES[version]
    if (record['cp_bytes'] != len(candidate_bytes) or len(candidate_bytes) != baseline['cp_bytes']
            or record['source_cp_sha256'] != baseline['cp_sha256'] or record['source_ap_sha256'] != baseline['ap_sha256']
            or record['candidate_cp_sha256'] != sha256(candidate_bytes)):
        raise ValueError('Candidate or restoration source identity differs')
    patches = record['patches']
    if type(patches) is not list or not 7 <= len(patches) <= 16:
        raise ValueError('Restoration patch count is outside the fixed display feature bound')
    restored, end, components = bytearray(candidate_bytes), 0, set()
    for patch in patches:
        if type(patch) is not dict or set(patch) != {'component', 'file_offset', 'bytes', 'before_base64', 'after_sha256'}:
            raise ValueError('Malformed restoration fragment')
        offset, count, component = patch['file_offset'], patch['bytes'], patch['component']
        if (type(offset) is not int or type(count) is not int or not 0 < count <= 8192
                or not end <= offset < offset + count <= len(candidate_bytes)
                or type(component) is not str or not component or component in components
                or type(patch['before_base64']) is not str or len(patch['before_base64']) > 12000):
            raise ValueError('Restoration fragment overlaps or exceeds its bound')
        try:
            before = base64.b64decode(patch['before_base64'], validate=True)
        except (ValueError, TypeError) as error:
            raise ValueError('Restoration bytes are not canonical base64') from error
        if len(before) != count or base64.b64encode(before).decode('ascii') != patch['before_base64']:
            raise ValueError('Restoration byte length differs')
        end = offset + count
        if sha256(candidate_bytes[offset:end]) != patch['after_sha256']:
            raise ValueError('Candidate display fragment differs')
        restored[offset:end] = before
        components.add(component)
    restored = bytes(restored)
    if sha256(restored) != baseline['cp_sha256']:
        raise ValueError('Restored image does not match the exact original A7CR source')
    return restored

"""Exact 2.52 -> 2.53 AP/version and CP/video audit; no device access.

The AP may change only its marker and the exact diagnostic-version instruction/constant-pool edits.
The CP patch uses an independently finalized byte allowlist, never the whole
partition. FAT allocation, padding, directory metadata and all other files stay
identical. The final ranges and artifact pins must be set before this can pass.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import stat
import struct

from audit_sd_firmware_251 import (
    ROOT, BIN_SHA, LEGACY_ELF, LEGACY_ELF_SHA, LEGACY_CODE_SHA, bind_legacy,
    compare_partition_outside_ap, fixture, files, members, readExt2, readFat,
    require, sha,
)
from audit_sd_firmware_252 import bind_worker
from extract_sd_firmware import PINNED
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.oracle import check_resources

BASE_PLAIN = '1bbdfbe5687e8cccd0c0db991f06f18aa644d0420e4081ef38a1b041feb6bf73'
BASE_AP = '6594310363c5f5c9131075b713e1a5bf5e25943cfe0a7bbaefad3666c94ed93a'
BASE_CP = '09c23cdd04585fe35d108bb05932b7b968a944cda70c33d95e61f271aab893e0'
CP_BYTES = 18085024
CP_WINDOW = (0x8000, 0x9c9a)
PREVIOUS_ELF = ROOT / 'research/sd-lut/2.53/fixtures/legacy-252-worker.elf'
PREVIOUS_ELF_SHA = '7703cdb97dedf6f672018e97cbd38c1ea4f2c7830d1af10dd16aa80e71009cef'
PREVIOUS_CODE_SHA = 'd51e166e26644167ba27bce1877a1f0f45a1d2a72ad6fe2889c72db489742485'
# Independently reviewed final 12 code windows; 440 bytes total, no LUT or extent edits.
CP_ALLOWED_RANGES = (
    (0x1354dc, 0x1354e8), (0x13552c, 0x13552e), (0x13555a, 0x13555e),
    (0x13556c, 0x13556e), (0x324f52, 0x324fbe), (0x324ffc, 0x325036),
    (0x32507a, 0x32510a), (0x682ce0, 0x682ce4), (0xb274f4, 0xb274fe),
    (0xb2750e, 0xb27520), (0xb27520, 0xb27558), (0xb27578, 0xb2758e),
)
AP_VERSION_PATCHES = (
    (0x3e96080, bytes.fromhex('017941fd'), bytes.fromhex('017d41fd')),
    (0x3e989e0, bytes.fromhex('037d41fd'), bytes.fromhex('037941fd')),
    (0x3e9b1ac, bytes.fromhex('4d4a8052'), bytes.fromhex('6d4a8052')),
    (0x3e9b2f0, bytes.fromhex('0400000060ffffff5202000000000000'),
     bytes.fromhex('53020000000000000400000060ffffff')),
)
AP_MARKER = (0x3e902f8, 0x3e90308)
EXPECTED_MEMBERS = {'0700_part_image/dev/nflasha8', '0700_part_image/dev/nflasha15',
                    '0701_part_image_sum/part_image.sum'}


def reviewed_ranges(ranges, size, label):
    require(bool(ranges), label + ' allowlist has not been finalized')
    cursor = 0
    for start, end in ranges:
        require(type(start) is int and type(end) is int and cursor <= start < end <= size,
                label + ' ranges overlap or exceed the object')
        cursor = end
    return tuple(ranges)


def unchanged_outside(before, after, ranges, label):
    require(len(before) == len(after), label + ' length changed')
    reviewed_ranges(ranges, len(before), label)
    cursor = 0
    for start, end in ranges:
        require(before[cursor:start] == after[cursor:start], label + ' changed outside reviewed ranges')
        cursor = end
    require(before[cursor:] == after[cursor:], label + ' changed after reviewed ranges')


def adrp_target(data, at, register):
    word = struct.unpack_from('<I', data, at)[0]
    require(word & 0x9f00001f == 0x90000000 | register, 'Expected fixed ADRP register')
    immediate = ((word >> 29) & 3) | (((word >> 5) & 0x7ffff) << 2)
    if immediate & (1 << 20):immediate -= 1 << 21
    return (at & ~4095) + (immediate << 12)


def validate_version_only_ap(before, after):
    ranges = tuple(sorted((AP_MARKER,) + tuple((p, p + len(old)) for p, old, _ in AP_VERSION_PATCHES)))
    unchanged_outside(before, after, ranges, 'AP')
    require(before[AP_MARKER[0]:AP_MARKER[1]] == b'A7C2H001A7CRIC06'
            and after[AP_MARKER[0]:AP_MARKER[1]] == b'A7C2H001A7CRIC07', 'AP marker differs')
    for at, old, new in AP_VERSION_PATCHES:
        require(before[at:at+len(old)] == old and after[at:at+len(new)] == new,
                'AP version-only instruction/pool contract differs')
    loads = []
    for at, page_at, register, old_value, new_value in (
        (0x3e96080, 0x3e96074, 1, bytes.fromhex('0400000060ffffff'), bytes.fromhex('0400000060ffffff')),
        (0x3e989e0, 0x3e989d8, 3, bytes.fromhex('5202000000000000'), bytes.fromhex('5302000000000000')),
    ):
        addresses = []
        for data, expected in ((before, old_value), (after, new_value)):
            page = adrp_target(data, page_at, 8)
            word = struct.unpack_from('<I', data, at)[0]
            require(word & 0xffc003ff == 0xfd400100 | register,
                    'Expected LDR Dn,[X8,#scaled_offset]')
            address = page + 8 * ((word >> 10) & 4095)
            require(page == 0x3e9b000 and data[address:address+8] == expected,
                    'Relocated constant load changes non-version data')
            addresses.append(address)
        loads.append({'instruction': hex(at), 'before_address': hex(addresses[0]),
                      'after_address': hex(addresses[1]), 'before_value': old_value.hex(),
                      'after_value': new_value.hex()})
    require(before[:0xb0] == after[:0xb0], 'AP headers or BSS declaration changed')
    return {'ok': True, 'version_only': True, 'instruction_count': 3,
            'constant_pool_reordered': True, 'constant_loads_verified': loads,
            'ranges': [[hex(a), hex(b)] for a, b in ranges], 'RW_layout_unchanged': True,
            'factory_branches_unchanged': True, 'transaction_code_unchanged': True}


def fat_cp_intervals(path, ranges):
    """Independent FAT12/16 mapping of the single fixed CP file, not a rebuild."""
    data = Path(path).read_bytes()
    require(len(data) >= 512 and data[510:512] == b'\x55\xaa', 'Invalid FAT boot sector')
    sector = struct.unpack_from('<H', data, 11)[0]
    per = data[13];reserved = struct.unpack_from('<H', data, 14)[0]
    copies = data[16];entries = struct.unpack_from('<H', data, 17)[0]
    sectors_per_fat = struct.unpack_from('<H', data, 22)[0]
    width = {b'FAT12   ': 12, b'FAT16   ': 16}.get(data[54:62])
    require(width and sector == 512 and per and per & (per - 1) == 0
            and reserved and copies and entries and sectors_per_fat, 'Unexpected FAT geometry')
    fat_at = reserved * sector;fat_size = sectors_per_fat * sector
    root_at = fat_at + copies * fat_size
    data_at = root_at + ((entries * 32 + sector - 1) // sector) * sector
    cluster_size = per * sector
    require(data_at <= len(data), 'FAT structures exceed partition')
    fat = data[fat_at:fat_at + fat_size]
    for i in range(1, copies):
        require(data[fat_at + i * fat_size:fat_at + (i + 1) * fat_size] == fat, 'FAT copies differ')
    matches = []
    for at in range(root_at, root_at + entries * 32, 32):
        row = data[at:at + 32]
        if not row or row[0] == 0:break
        if row[:11] == b'CPAPP-B BIN' and row[11] != 0x0f:
            require(not row[11] & 0x10, 'CP root entry is a directory')
            matches.append(row)
    require(len(matches) == 1, 'CP FAT entry missing or ambiguous')
    row = matches[0];size = struct.unpack_from('<I', row, 28)[0]
    require(size == CP_BYTES, 'CP FAT entry length differs')
    cluster = struct.unpack_from('<H', row, 26)[0];chain = [];seen = set()
    needed = (size + cluster_size - 1) // cluster_size
    while len(chain) < needed:
        require(cluster >= 2 and cluster not in seen, 'CP FAT chain is cyclic or invalid')
        seen.add(cluster);physical = data_at + (cluster - 2) * cluster_size
        require(physical >= data_at and physical + cluster_size <= len(data), 'CP FAT cluster exceeds image')
        chain.append(physical)
        if width == 16:
            at = cluster * 2;require(at + 2 <= len(fat), 'CP FAT entry exceeds table')
            cluster = struct.unpack_from('<H', fat, at)[0]
        else:
            at = cluster * 3 // 2;require(at + 2 <= len(fat), 'CP FAT entry exceeds table')
            value = struct.unpack_from('<H', fat, at)[0]
            cluster = (value >> 4) & 0xfff if cluster & 1 else value & 0xfff
    require(cluster >= (0xff8 if width == 12 else 0xfff8), 'CP FAT chain has an unexpected tail')
    intervals = []
    for start, end in reviewed_ranges(ranges, size, 'CP'):
        while start < end:
            index, inside = divmod(start, cluster_size);count = min(end - start, cluster_size - inside)
            physical = chain[index] + inside;intervals.append((physical, physical + count));start += count
    intervals.sort();reviewed_ranges(intervals, len(data), 'FAT mapped CP')
    return intervals, {'FAT_bits': width, 'sector_bytes': sector, 'cluster_bytes': cluster_size,
                       'CP_clusters': len(chain), 'CP_bytes': size, 'CP_entry_hex': row.hex()}


def compare_partition_outside_cp(base, target, ranges):
    before, geometry = fat_cp_intervals(base, ranges)
    after, new_geometry = fat_cp_intervals(target, ranges)
    require(before == after and geometry == new_geometry, 'CP FAT allocation or directory metadata changed')
    unchanged_outside(Path(base).read_bytes(), Path(target).read_bytes(), before, 'n8')
    return geometry


def validate_cp_scope(before, after, ranges=None):
    ranges = CP_ALLOWED_RANGES if ranges is None else tuple(ranges)
    require(len(before) == len(after) == CP_BYTES
            and hashlib.sha256(before).hexdigest() == BASE_CP, 'CP base identity differs')
    unchanged_outside(before, after, ranges, 'CP')
    require(all(b <= CP_WINDOW[0] or a >= CP_WINDOW[1] for a, b in ranges),
            'Video CP ranges overlap the complete A7L6 window')
    require(before[CP_WINDOW[0]:CP_WINDOW[1]] == after[CP_WINDOW[0]:CP_WINDOW[1]],
            'Video fix changed the complete six-slot A7L6 data')
    return {'ok': True, 'base_sha256': BASE_CP, 'target_sha256': hashlib.sha256(after).hexdigest(),
            'bytes': len(after), 'ranges': [[hex(a), hex(b)] for a, b in ranges],
            'A7L6_complete_window_unchanged': True, 'outside_ranges_unchanged': True}


def audit(base, target, out, legacy_plain, previous_plain, previous_251_plain):
    require(CP_ALLOWED_RANGES and AP_VERSION_PATCHES, '2.53 independent patch allowlists are not final; audit disabled')
    expected = json.loads((ROOT / 'research/sd-lut/2.53/build-report.json').read_text(encoding='utf-8'))
    require(expected.get('ok') is True and expected.get('version') == '2.53'
            and expected.get('camera_io') is False and expected.get('hardware_acceptance') == 'pending', 'Invalid 2.53 metadata')
    require('2.53' in PINNED and (expected['dat_sha256'], expected['plaintext_sha256']) == PINNED['2.53'],
            '2.53 artifact identities are not pinned')
    require(expected['base_dat_sha256'] == PINNED['2.52'][0]
            and expected['base_appFw_sha256'] == BASE_AP and PINNED['2.52'][1] == BASE_PLAIN, '2.53 base is not exact 2.52')
    base, target, out = Path(base), Path(target), Path(out)
    require(sha(base) == BASE_PLAIN and sha(target) == expected['plaintext_sha256'], 'Plaintext identity differs')
    out.mkdir(parents=True, exist_ok=False);snapshots = []
    legacy_binding = bind_legacy(legacy_plain, out / 'legacy-2.49')
    for name, plain in [('base', base), ('target', target)]:
        folder = out / name;folder.mkdir();tree, crcs = members(plain, folder)
        n15, resources, ap = files(folder / 'nflasha15', readExt2)
        n8, cp, _ = files(folder / 'nflasha8', readFat);resources.update(cp)
        snapshots.append((tree, n15, n8, resources, ap, crcs))
    a, b = snapshots
    require(len(a[0]) == len(b[0]) == 142 and a[0].keys() == b[0].keys(), 'Tar membership differs')
    changed_members = {p for p in a[0] if a[0][p] != b[0][p]}
    require(changed_members == EXPECTED_MEMBERS, 'Only n8, n15 and partition sums may change')
    for p in changed_members:
        require({k: v for k, v in a[0][p].items() if k != 'sha256'} ==
                {k: v for k, v in b[0][p].items() if k != 'sha256'}, 'Tar metadata changed: ' + p)
    changes = []
    for index, allowed in [(1, {'/lib/appFw.so'}), (2, {'/cpapp-b.bin'})]:
        require(a[index].keys() == b[index].keys(), 'Filesystem membership changed')
        changed = {p for p in a[index] if a[index][p] != b[index][p]}
        require(changed == allowed, 'Unexpected filesystem file changes')
        for p in changed:
            require({k: v for k, v in a[index][p].items() if k != 'sha256'} ==
                    {k: v for k, v in b[index][p].items() if k != 'sha256'}, 'Filesystem metadata changed: ' + p)
        changes.append(sorted(changed))
    require(sum(stat.S_ISREG(v['mode']) for v in b[1].values()) == 1031, 'n15 regular-file count changed')
    require(hashlib.sha256(a[4]).hexdigest() == BASE_AP and hashlib.sha256(b[4]).hexdigest() == expected['appFw_sha256']
            and len(a[4]) == len(b[4]) == 99960744, 'AP identity/length differs')
    ap_scope = validate_version_only_ap(a[4], b[4])
    ap_ranges = tuple((int(x, 0), int(y, 0)) for x, y in ap_scope['ranges'])
    require(tuple((int(x, 0), int(y, 0)) for x, y in expected['patched_ap_ranges']) == ap_ranges,
            'Authoring AP ranges differ from independent word allowlist')
    capacity = compare_partition_outside_ap(out / 'base/nflasha15', out / 'target/nflasha15', ap_ranges)
    cp_path = '/cp/cpapp-b.bin'
    cp_scope = validate_cp_scope(a[3][cp_path], b[3][cp_path])
    fat_geometry = compare_partition_outside_cp(out / 'base/nflasha8', out / 'target/nflasha8', CP_ALLOWED_RANGES)
    require(len(a[3]) == len(b[3]) == 71 and a[3].keys() == b[3].keys()
            and all(a[3][p] == b[3][p] for p in a[3] if p != cp_path), 'Default 70 UI resources changed')
    raw_bin = (ROOT / 'research/sd-lut/2.53/sd/A7CR6.BIN').read_bytes()
    require(hashlib.sha256(raw_bin).hexdigest() == BIN_SHA, 'Companion BIN changed')
    counts = check_resources(b[3], b[3], raw_bin)
    require(counts == {'language_files': 68, 'names': 408, 'exact_icons': 24, 'derived_icons': 0, 'cp_tables': 6}, 'Default resource/BIN contract differs')
    fixture(out / 'runtime-fixtures', b[3], b[4]);fixture(out / 'target-fixtures', b[3], b[4])
    fixture(out / 'legacy-252-fixtures', a[3], a[4])
    previous_binding = bind_worker(PREVIOUS_ELF, PREVIOUS_ELF_SHA, PREVIOUS_CODE_SHA, a[4], 0x3e96000, '2.52')
    historical = {}
    for version, plain, archive_version in [('2.50', previous_plain, '2.51'), ('2.51', previous_251_plain, '2.52')]:
        require(sha(plain) == PINNED[version][1], 'Historical plaintext differs: ' + version)
        folder = out / ('legacy-' + version);folder.mkdir();members(Path(plain), folder)
        _, resources, old_ap = files(folder / 'nflasha15', readExt2)
        _, cp, _ = files(folder / 'nflasha8', readFat);resources.update(cp)
        identity = json.loads((ROOT / f'research/sd-lut/{archive_version}/fixtures/legacy-{version.replace(".", "")}-worker.json').read_text())
        elf = ROOT / f'research/sd-lut/{archive_version}/fixtures' / identity['artifact']
        historical[version] = bind_worker(elf, identity['sha256'], identity['code_sha256'], old_ap, int(identity['entry'], 0), version)
        require(resources == a[3], 'Historical 71 resources differ from exact 2.52 base')
        fixture(out / ('legacy-' + version.replace('.', '') + '-fixtures'), resources, old_ap)
    _, _, compiled = build(out / 'compiled')
    require(compiled['code_sha256'] == expected['worker']['code_sha256'] and compiled['sources'] == expected['worker']['sources'], 'Compiled worker differs')
    code = (out / 'compiled/sync-worker.bin').read_bytes();entry = int(compiled['entry'], 0)
    require(entry == 0x3e96000 and int(compiled['cave_end'], 0) == 0x3e9e000
            and b[4][entry:entry + len(code)] == code and compiled['symbols'] == expected['worker']['symbols'], 'Final AP/compiled worker binding differs')
    from tools.sd_lut.runtime.patch_ap_253 import patch
    reproduced_ap, _ = patch(a[4], code, compiled)
    require(reproduced_ap == b[4], 'Final AP cannot be reproduced from exact 2.52')
    from tools.video_lut.patch_cp import apply
    reproduced_cp, cp_build = apply(a[3][cp_path])
    require(reproduced_cp == b[3][cp_path], 'Final CP cannot be reproduced from exact 2.52')
    verified = []
    for line in (out / 'target/part_image.sum').read_text().splitlines():
        fields = line.split(',')
        if fields[0] == '0':
            name = '0700_part_image/' + fields[10]
            require(int(fields[1], 16) == b[5][name] and int(fields[2], 16) == b[0][name]['size'], 'Partition checksum differs')
            verified.append(name)
    require(len(verified) == 5, 'Expected five partition checksums')
    for published, extracted in [('n8.img', 'nflasha8'), ('n15.img', 'nflasha15'), ('part_image.sum', 'part_image.sum')]:
        require(sha(out / 'target' / extracted) == expected['partitions'][published], 'Partition digest differs')
    report = {'ok': True, 'version': '2.53', 'base_version': '2.52', 'base_plaintext_sha256': BASE_PLAIN,
              'target_plaintext_sha256': sha(target), 'base_appFw_sha256': BASE_AP, 'target_appFw_sha256': expected['appFw_sha256'],
              'tar_members': 142, 'changed_members': sorted(changed_members), 'n15_files': 1031,
              'changed_n15_files': 1, 'changed_n15_paths': changes[0], 'changed_n8_paths': changes[1],
              'AP_version_only': ap_scope, 'CP_video_patch': cp_scope, 'CP_patch_build': cp_build,
              'n15_outside_mapped_AP_patches_byte_identical': True, 'n8_outside_mapped_CP_patches_byte_identical': True,
              'default_70_UI_resources_byte_identical': True, 'default_A7L6_complete_window_byte_identical': True,
              'checks': counts, 'compiled_worker': compiled, 'partition_checksums_verified': verified,
              'legacy_249_worker': legacy_binding, 'previous_250_worker': historical['2.50'],
              'previous_251_worker': historical['2.51'], 'previous_252_worker': previous_binding,
              'n15_capacity': capacity, 'n8_geometry': fat_geometry, 'reproduced_AP_byte_exact': True,
              'reproduced_CP_byte_exact': True, 'runtime_fixture_uses_final_AP_and_CP': True,
              'camera_io': False, 'hardware_acceptance': 'pending'}
    (out / 'content-audit.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('base-plain', 'target-plain', 'output', 'legacy-249-plain', 'previous-250-plain', 'previous-251-plain'):
        p.add_argument('--' + name, type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(audit(a.base_plain, a.target_plain, a.output, a.legacy_249_plain, a.previous_250_plain, a.previous_251_plain), indent=2))

"""Independently audit exact published 2.51 -> 2.52 plaintexts; no device I/O.

The only new ELF-header change is the reviewed 304-byte RW zero-fill extension.
The state lies beyond the original p_memsz declaration, in the same rounded
last mapping page; this does not add another mapped page.
Filesystem allocation, all 71 default resources, and n8 remain byte-identical.
Historical workers are bound to published AP bytes, never recompiled.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import stat
import struct

from audit_sd_firmware_251 import (
    ROOT, BIN_SHA, EXPECTED_FILES, EXPECTED_MEMBERS, LEGACY_ELF, LEGACY_ELF_SHA,
    LEGACY_CODE_SHA, bind_legacy, compare_partition_outside_ap, fixture, files,
    members, readExt2, readFat, require, sha,
    PREVIOUS_ELF as OLDER_ELF, PREVIOUS_ELF_SHA as OLDER_ELF_SHA,
    PREVIOUS_CODE_SHA as OLDER_CODE_SHA, BASE_AP as OLDER_AP,
)
from extract_sd_firmware import PINNED
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import elf_code
from tools.sd_lut.runtime.oracle import check_resources

BASE_PLAIN = 'f0f1efb7c7ac1b22da343ec4ef8442a89c81adbda38450c8218e022924672385'
BASE_AP = '69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b'
BASE_LANGUAGES = 0x3e9b134
PREVIOUS_ELF = ROOT / 'research/sd-lut/2.52/fixtures/legacy-251-worker.elf'
PREVIOUS_ELF_SHA = '9aa637a5224c5278d2b76da6d46e53c93bde6bda056249044ec5d3656bc759bb'
PREVIOUS_CODE_SHA = '05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902'
EXPECTED_RANGES = ((0xa0, 0xa8), (0x3e902f8, 0x3e90308),
                   (0x3e958b8, 0x3e958bc), (0x3e959cc, 0x3e959d0),
                   (0x3e96000, 0x3e9e000))
RW_OLD_MEMSZ = 0x46ea7b8
RW_NEW_MEMSZ = 0x46ea8e8
STATE_START = 0x98a1f00
STATE_BYTES = 256


def validate_rw_extension(before, after):
    """Independent exact-header contract; no patcher constants are imported."""
    require(len(before) == len(after) and len(before) >= 0xa8, 'AP header size differs')
    require(struct.unpack_from('<Q', before, 0xa0)[0] == RW_OLD_MEMSZ,
            'Published RW p_memsz differs')
    require(struct.unpack_from('<Q', after, 0xa0)[0] == RW_NEW_MEMSZ
            and RW_NEW_MEMSZ - RW_OLD_MEMSZ == 304,
            'RW p_memsz must extend by exactly the reviewed 304 bytes')
    # Second program header begins at 0x78: type, flags, offset, vaddr,
    # paddr, filesz, memsz, align. The segment remains RW, never executable.
    header = struct.unpack_from('<IIQQQQQQ', after, 0x78)
    require(header[0] == 1 and header[1] == 6, 'State segment must remain PT_LOAD RW')
    require(header[3] + RW_NEW_MEMSZ == STATE_START + STATE_BYTES,
            'Dedicated state does not end at the reviewed RW boundary')
    require(header[3] + header[5] <= STATE_START
            and header[3] + RW_OLD_MEMSZ <= STATE_START,
            'Dedicated state overlaps original file data or original BSS')
    require(before[0x78:0xa0] == after[0x78:0xa0] and before[0xa8:0xb0] == after[0xa8:0xb0],
            'RW segment fields other than p_memsz changed')
    return {'header_offset': '0xa0', 'previous_memsz': hex(RW_OLD_MEMSZ),
            'target_memsz': hex(RW_NEW_MEMSZ), 'extension_bytes': 304,
            'state_address': hex(STATE_START), 'state_bytes': STATE_BYTES,
            'outside_original_declared_memory': True, 'zero_fill_only': True}


def bind_worker(path, expected_elf, expected_code, ap, address, version):
    require(sha(path) == expected_elf, f'Archived {version} ELF identity differs')
    entry, actual, code, _ = elf_code(path)
    require(entry == actual == address and hashlib.sha256(code).hexdigest() == expected_code
            and ap[address:address + len(code)] == code,
            f'Archived {version} worker differs from its published AP')
    return {'elf_sha256': expected_elf, 'code_sha256': expected_code,
            'appFw_sha256': hashlib.sha256(ap).hexdigest(),
            'published_AP_byte_exact': True, 'recompiled': False}


def audit(base, target, out, legacy_plain, previous_plain):
    base, target, out = Path(base), Path(target), Path(out)
    expected = json.loads((ROOT / 'research/sd-lut/2.52/build-report.json').read_text(encoding='utf-8'))
    require(expected['ok'] is True and expected['version'] == '2.52'
            and expected['camera_io'] is False and expected['hardware_acceptance'] == 'pending',
            'Invalid 2.52 build metadata')
    require(len(PINNED['2.52'][0]) == len(PINNED['2.52'][1]) == 64
            and (expected['dat_sha256'], expected['plaintext_sha256']) == PINNED['2.52'],
            '2.52 artifact identities are not independently pinned')
    require(expected['base_dat_sha256'] == PINNED['2.51'][0]
            and expected['base_appFw_sha256'] == BASE_AP and PINNED['2.51'][1] == BASE_PLAIN,
            'Build metadata does not name the exact published 2.51 base')
    require(sha(base) == BASE_PLAIN and sha(target) == expected['plaintext_sha256'],
            'Plaintext identity differs')
    out.mkdir(parents=True, exist_ok=False)
    legacy_binding = bind_legacy(legacy_plain, out / 'legacy-2.49')
    snapshots = []
    for name, plain in [('base', base), ('target', target)]:
        folder = out / name
        folder.mkdir()
        tree, crcs = members(plain, folder)
        n15, resources, ap = files(folder / 'nflasha15', readExt2)
        n8, cp, _ = files(folder / 'nflasha8', readFat)
        resources.update(cp)
        snapshots.append((tree, n15, n8, resources, ap, crcs))
    a, b = snapshots
    require(len(a[0]) == len(b[0]) == 142 and a[0].keys() == b[0].keys(), 'Tar membership differs')
    changed_members = {p for p in a[0] if a[0][p] != b[0][p]}
    require(changed_members == EXPECTED_MEMBERS, 'Only n15 and partition sums may change')
    for p in changed_members:
        require({k: v for k, v in a[0][p].items() if k != 'sha256'} ==
                {k: v for k, v in b[0][p].items() if k != 'sha256'}, 'Tar metadata changed: ' + p)
    require(a[1].keys() == b[1].keys() and sum(stat.S_ISREG(v['mode']) for v in b[1].values()) == 1031,
            'n15 inventory differs')
    changed_n15 = {p for p in a[1] if a[1][p] != b[1][p]}
    require(changed_n15 == EXPECTED_FILES == set(expected['changed_n15_paths']), 'Unexpected n15 file changes')
    for p in changed_n15:
        require({k: v for k, v in a[1][p].items() if k != 'sha256'} ==
                {k: v for k, v in b[1][p].items() if k != 'sha256'}, 'Filesystem metadata changed: ' + p)
    require(a[2] == b[2] and sha(out / 'base/nflasha8') == sha(out / 'target/nflasha8'),
            'n8 must remain byte-identical to 2.51')
    require(hashlib.sha256(a[4]).hexdigest() == BASE_AP and
            hashlib.sha256(b[4]).hexdigest() == expected['appFw_sha256'], 'AP identity differs')
    require(len(a[4]) == len(b[4]) == 99960744, 'AP length changed')
    previous_binding = bind_worker(PREVIOUS_ELF, PREVIOUS_ELF_SHA, PREVIOUS_CODE_SHA,
                                   a[4], 0x3e96000, '2.51')
    require(a[4][0x3e90310:0x3e95834] == b[4][0x3e90310:0x3e95834], 'Older 2.50 worker changed')
    ranges = tuple((int(x, 0), int(y, 0)) for x, y in expected['patched_ap_ranges'])
    require(ranges == EXPECTED_RANGES, 'AP patches differ from independently reviewed regions')
    cursor = 0
    for start, end in ranges:
        require(start >= cursor and a[4][cursor:start] == b[4][cursor:start],
                'AP changed outside reviewed regions')
        cursor = end
    require(a[4][cursor:] == b[4][cursor:], 'AP changed after reviewed regions')
    state = validate_rw_extension(a[4], b[4])
    capacity = compare_partition_outside_ap(out / 'base/nflasha15', out / 'target/nflasha15', ranges)
    raw_bin = (ROOT / 'research/sd-lut/2.52/sd/A7CR6.BIN').read_bytes()
    require(hashlib.sha256(raw_bin).hexdigest() == BIN_SHA, 'Companion BIN identity differs')
    require(len(a[3]) == len(b[3]) == 71 and a[3] == b[3], 'All 71 default resources must remain byte-identical')
    counts = check_resources(a[3], b[3], raw_bin)
    require(counts == {'language_files': 68, 'names': 408, 'exact_icons': 24, 'derived_icons': 0, 'cp_tables': 6},
            'Default resources do not match every v7 view')
    fixture(out / 'runtime-fixtures', a[3], a[4])
    fixture(out / 'target-fixtures', b[3], b[4])
    # Keep the published 2.50 compatibility gate independently bound as well.
    require(sha(previous_plain) == PINNED['2.50'][1], 'Historical 2.50 plaintext differs')
    older_dir = out / 'legacy-2.50'
    older_dir.mkdir()
    members(Path(previous_plain), older_dir)
    _, older_resources, older_ap = files(older_dir / 'nflasha15', readExt2)
    _, older_cp, _ = files(older_dir / 'nflasha8', readFat)
    older_resources.update(older_cp)
    require(hashlib.sha256(older_ap).hexdigest() == OLDER_AP and older_resources == a[3],
            'Historical 2.50 AP/resources differ')
    older_binding = bind_worker(OLDER_ELF, OLDER_ELF_SHA, OLDER_CODE_SHA, older_ap, 0x3e90310, '2.50')
    fixture(out / 'legacy-250-fixtures', older_resources, older_ap)
    elf, _, compiled = build(out / 'compiled')
    require(compiled['code_sha256'] == expected['worker']['code_sha256']
            and compiled['sources'] == expected['worker']['sources'], 'Compiled worker differs from release')
    code = (out / 'compiled/sync-worker.bin').read_bytes()
    entry, end = int(compiled['entry'], 0), int(compiled['cave_end'], 0)
    require(entry == 0x3e96000 and end == 0x3e9e000, 'Compiled layout differs')
    require(b[4][entry:entry + len(code)] == code and compiled['symbols'] == expected['worker']['symbols'],
            'DAT worker/symbols differ from compiled sources')
    require(b[4][0x3e902f8:0x3e90308] == b'A7C2H001A7CRIC06', '2.52 AP marker differs')
    padded = code + bytes(-len(code) % 4)
    padded += bytes.fromhex('1f2003d5') * ((end - entry - len(padded)) // 4)
    require(len(padded) == end - entry and b[4][entry:end] == padded, 'Worker padding differs')
    symbols = compiled['symbols']
    factory, language = int(symbols['a7cr_sync_start'], 0), int(symbols['a7cr_languages'], 0)
    require(int(symbols['a7cr_once'], 0) == int(symbols['a7cr_startup_state'], 0) == STATE_START
            and entry <= factory < end and entry <= language
            and language + 68 * 42 <= entry + len(code), 'Factory/language/state addresses differ')
    require(b[4][language:language + 68 * 42] == a[4][BASE_LANGUAGES:BASE_LANGUAGES + 68 * 42],
            'Language table changed')
    for at in (0x3e958b8, 0x3e959cc):
        word = struct.unpack_from('<I', b[4], at)[0]
        imm = word & 0x3ffffff
        if imm & (1 << 25): imm -= 1 << 26
        require(word & 0xfc000000 == 0x94000000 and at + 4 * imm == factory,
                'AP hook does not target rebuilt factory')
    for published, extracted in [('n8.img', 'nflasha8'), ('n15.img', 'nflasha15'), ('part_image.sum', 'part_image.sum')]:
        require(sha(out / 'target' / extracted) == expected['partitions'][published], 'Partition digest differs')
    from tools.sd_lut.runtime.patch_ap_252 import patch
    rebuilt_ap, _ = patch(a[4], code, compiled)
    require(rebuilt_ap == b[4], 'Reproduced complete AP differs from extracted target')
    verified = []
    for line in (out / 'target/part_image.sum').read_text().splitlines():
        fields = line.split(',')
        if fields[0] == '0':
            member = '0700_part_image/' + fields[10]
            require(int(fields[1], 16) == b[5][member] and int(fields[2], 16) == b[0][member]['size'],
                    'Partition checksum differs: ' + member)
            verified.append(member)
    require(len(verified) == 5, 'Expected five installation partition checksums')
    report = {'ok': True, 'version': '2.52', 'base_version': '2.51', 'base_plaintext_sha256': BASE_PLAIN,
              'target_plaintext_sha256': sha(target), 'base_appFw_sha256': BASE_AP,
              'target_appFw_sha256': expected['appFw_sha256'], 'tar_members': 142,
              'changed_members': sorted(changed_members), 'n15_files': 1031,
              'changed_n15_files': 1, 'unchanged_n15_files': 1030,
              'changed_n15_paths': sorted(changed_n15), 'changed_n8_paths': [],
              'n8_byte_identical': True, 'checks': counts, 'compiled_worker': compiled,
              'partition_checksums_verified': verified, 'default_71_resources_byte_identical': True,
              'reproduced_AP_byte_exact': True, 'old_250_worker_byte_identical': True,
              'legacy_249_worker': legacy_binding, 'previous_250_worker': older_binding,
              'previous_251_worker': previous_binding, 'dedicated_rw_state': state,
              'n15_outside_mapped_AP_patches_byte_identical': True, 'n15_capacity': capacity,
              'camera_io': False, 'hardware_acceptance': 'pending'}
    (out / 'content-audit.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('base-plain', 'target-plain', 'output', 'legacy-249-plain', 'previous-250-plain'):
        p.add_argument('--' + name, type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(audit(a.base_plain, a.target_plain, a.output, a.legacy_249_plain, a.previous_250_plain), indent=2))

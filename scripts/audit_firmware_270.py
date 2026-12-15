"""Independent read-only review of the unsigned 2.70 candidate container.

Rebuilds the CP/AP into temporary memory/files, independently maps target
Ext2/FAT bytes, and compares all other bytes plus complete filesystem/tar
inventories. Supplied source/candidate images remain unchanged; extraction
and build files use temporary directories. No signing or device I/O.
"""
from __future__ import annotations

from datetime import datetime, timezone
import argparse
import hashlib
import io
import json
from pathlib import Path
import stat
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]


def need(value, message):
    if not value:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def merged(ranges):
    result = []
    for start, end in sorted(ranges):
        need(type(start) is int and type(end) is int and 0 <= start < end, 'bad range')
        if result and start <= result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return result


def _tracked_json(relative):
    path = ROOT / relative
    need(path.is_file() and not path.is_symlink(), 'missing fixed repository manifest: '+relative)
    committed = subprocess.check_output(['git', 'show', 'HEAD:'+relative], cwd=ROOT)
    need(path.read_bytes() == committed, 'fixed manifest differs from reviewed Git source: '+relative)
    return json.loads(committed), sha(committed)


def _extract_partitions(plain, directory):
    """Extract only three fixed regular members; never apply archive paths."""
    names = {'0700_part_image/dev/nflasha8':'n8.img',
             '0700_part_image/dev/nflasha15':'n15.img',
             '0701_part_image_sum/part_image.sum':'part_image.sum'}
    directory.mkdir()
    found = set()
    with plain.open('rb') as stream:
        header = stream.read(512)
        need(len(header) == 512 and header[:8] == b'UDTRFIRM', 'invalid source/target FDAT header')
        need(struct.unpack_from('<I',header,8)[0] == zlib.crc32(header[12:]), 'invalid FDAT header CRC')
        start,size = struct.unpack_from('<II',header,48)
        need(start >= 512 and size and start + size <= plain.stat().st_size, 'FDAT tar extent exceeds file')
        with tarfile.open(fileobj=Slice(stream,start,size),mode='r:') as archive:
            for item in archive:
                if item.name in names:
                    need(item.isfile() and item.name not in found, 'duplicate or nonregular partition member')
                    with archive.extractfile(item) as source, (directory/names[item.name]).open('xb') as target:
                        shutil.copyfileobj(source,target,64 << 10)
                    need((directory/names[item.name]).stat().st_size == item.size, 'short extracted partition')
                    found.add(item.name)
    need(found == set(names), 'missing fixed partition members')


def _extract_components(directory):
    from fwtool.archive.ext2 import readExt2
    from fwtool.archive.fat import readFat
    for partition,reader,expected,destination in (
        ('n8.img',readFat,'/cpapp-b.bin','cpapp-b.bin'),
        ('n15.img',readExt2,'/lib/appFw.so','appFw.so'),
    ):
        found = 0
        with (directory/partition).open('rb') as stream:
            for item in reader(stream):
                if item.path == expected:
                    need(stat.S_ISREG(item.mode) and not found, 'duplicate/nonregular CP or AP')
                    with (directory/destination).open('xb') as target:
                        shutil.copyfileobj(item.contents,target,64 << 10)
                    need((directory/destination).stat().st_size == item.size, 'short extracted CP or AP')
                    found += 1
        need(found == 1, 'missing source/target CP or AP')


def audit(base_plain: Path, target_plain: Path, output: Path) -> dict:
    """Review fixed repository-pinned 2.70 plaintext; write JSON evidence only.

    The target identity comes only from the tracked 2.70 prepare_report.json,
    and the source identity only from the tracked 2.53 build-report.json. No
    command-line hash override can turn another file into the released target.
    The preparation commit and audit commit are reported separately: this
    audit rebuilds actual code bytes from its clean current source and requires
    complete target equality, including after evidence-only repository commits.
    """
    if not __debug__:
        raise ValueError('Run the firmware audit without Python optimization')
    base_plain,target_plain,output = Path(base_plain).resolve(),Path(target_plain).resolve(),Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    report = dict(schema='a7cr-fixed-firmware-270-audit/1',ok=False,passed=False,status='failed',
                  device_io=False,physical_sd_io=False,signing_performed=False,candidate_written=False,
                  hardware_acceptance=False,started_utc=datetime.now(timezone.utc).isoformat())
    try:
        need(base_plain.is_file() and target_plain.is_file(), 'source and target plaintext must be regular files')
        prep,manifest_sha = _tracked_json('research/sd-lut/2.70/prepare_report.json')
        source,source_manifest_sha = _tracked_json('research/sd-lut/2.53/build-report.json')
        report.update(target_manifest_sha256=manifest_sha,source_manifest_sha256=source_manifest_sha)
        need(digest(base_plain) == source['plaintext_sha256'], 'base plaintext differs from fixed 2.53 source')
        target = prep['artifacts']['release.fdat']
        need(target_plain.stat().st_size == target['bytes'] and digest(target_plain) == target['sha256'],
             'target plaintext differs from the fixed reviewed 2.70 candidate')
        sys.path[:0] = [str(ROOT),str(ROOT/'engine/vendor'),str(ROOT/'scripts')]
        with tempfile.TemporaryDirectory(prefix='a7cr-270-read-only-audit-',dir=output) as directory:
            temporary = Path(directory)
            old,new = temporary/'source',temporary/'target'
            _extract_partitions(base_plain,old)
            _extract_partitions(target_plain,new)
            _extract_components(old)
            _extract_components(new)
            (new/'A7CR6.BIN').write_bytes((ROOT/'docs/examples/sd270/A7CR6.BIN').read_bytes())
            result = _audit_prepared(ROOT,old,new,base_plain,target_plain,prep)
        report.update(result)
        report['schema'] = 'a7cr-fixed-firmware-270-audit/1'
        need(report['passed'], report.get('error','complete fixed-artifact audit did not pass'))
    except Exception as error:
        report.update(ok=False,passed=False,status='failed',error=type(error).__name__+': '+str(error))
        raise
    finally:
        report['finished_utc'] = datetime.now(timezone.utc).isoformat()
        (output/'audit.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',type=Path,required=True,help='exact published 2.53 FDAT plaintext')
    parser.add_argument('--target',type=Path,required=True,help='fixed reviewed 2.70 FDAT plaintext')
    parser.add_argument('--output',type=Path,required=True,help='new evidence directory')
    args = parser.parse_args()
    result = audit(args.base,args.target,args.output)
    print(json.dumps({key:result[key] for key in ('ok','source_cp_sha256','target_cp_sha256',
                                                'target_ap_sha256','worker_sha256','ui_sha256')},indent=2))


def exact_outside(before, after, ranges):
    """Read every excluded byte; allowed ranges come from independent mapping."""
    import numpy as np
    size = before.stat().st_size
    need(after.stat().st_size == size, 'image size differs')
    spans = merged(ranges)
    need(not spans or spans[-1][1] <= size, 'range exceeds image')
    changed = 0
    with before.open('rb') as a, after.open('rb') as b:
        cursor = 0
        for start, end in spans + [[size, size]]:
            while cursor < start:
                n = min(4 << 20, start - cursor)
                left, right = a.read(n), b.read(n)
                need(len(left) == len(right) == n and left == right,
                     f'unreviewed bytes differ near {cursor:#x}')
                cursor += n
            while cursor < end:
                n = min(4 << 20, end - cursor)
                left, right = a.read(n), b.read(n)
                need(len(left) == len(right) == n, 'short image interval')
                changed += int(np.count_nonzero(np.frombuffer(left, dtype='u1') != np.frombuffer(right, dtype='u1')))
                cursor += n
    return dict(bytes=size, actual_changed_bytes=changed,
                independently_allowed_ranges=spans, all_other_bytes_identical=True)


class Ext2Map:
    """Independent minimal reader for pinned dense Ext2 inode block trees."""
    def __init__(self, path):
        self.stream = path.open('rb')
        self.size = path.stat().st_size
        sb = self.read(1024, 1024)
        need(sb[56:58] == b'\x53\xef', 'invalid Ext2 superblock')
        self.block = 1024 << struct.unpack_from('<I', sb, 24)[0]
        self.ipg = struct.unpack_from('<I', sb, 40)[0]
        self.inode_size = struct.unpack_from('<H', sb, 88)[0]
        need(self.block == 1024 and self.ipg and self.inode_size >= 128, 'unexpected Ext2 geometry')

    def close(self):
        self.stream.close()

    def read(self, offset, count):
        need(0 <= offset <= self.size - count, 'Ext2 extent outside image')
        self.stream.seek(offset)
        raw = self.stream.read(count)
        need(len(raw) == count, 'short Ext2 read')
        return raw

    def inode(self, number):
        need(number >= 1, 'invalid inode')
        group = (number - 1) // self.ipg
        desc = self.read(max(self.block, 2048) + group * 32, 32)
        table = struct.unpack_from('<I', desc, 8)[0]
        offset = table * self.block + ((number - 1) % self.ipg) * self.inode_size
        return offset, self.read(offset, self.inode_size)

    def block_at(self, inode, index):
        pointers = struct.unpack_from('<15I', inode, 40)
        if index < 12:
            pointer = pointers[index]
        else:
            index -= 12
            per = self.block // 4
            pointer = 0
            for depth in (1, 2, 3):
                if index < per ** depth:
                    pointer = pointers[11 + depth]
                    for level in range(depth - 1, -1, -1):
                        need(pointer != 0, 'sparse target mapping')
                        slot, index = divmod(index, per ** level)
                        pointer = struct.unpack('<I', self.read(pointer * self.block + slot * 4, 4))[0]
                    break
                index -= per ** depth
        need(pointer != 0 and pointer * self.block + self.block <= self.size, 'invalid target block')
        return pointer

    def find(self, path):
        number = 2
        for component in path.strip('/').split('/'):
            _, raw = self.inode(number)
            need(stat.S_ISDIR(struct.unpack_from('<H', raw)[0]), 'path component not directory')
            size = struct.unpack_from('<I', raw, 4)[0]
            data = b''.join(self.read(self.block_at(raw, i) * self.block, self.block)
                            for i in range((size + self.block - 1) // self.block))[:size]
            at, found = 0, []
            while at < size:
                ino, length, n, kind = struct.unpack_from('<IHBB', data, at)
                need(length >= 8 and length % 4 == 0 and n <= length - 8 and at + length <= size,
                     'invalid Ext2 directory record')
                if ino and data[at + 8:at + 8 + n] == component.encode('ascii'):
                    found.append(ino)
                at += length
            need(len(found) == 1, 'missing or duplicate Ext2 path')
            number = found[0]
        offset, raw = self.inode(number)
        need(stat.S_ISREG(struct.unpack_from('<H', raw)[0]), 'target is not regular')
        return number, offset, raw

    def intervals(self, path, intervals):
        number, offset, inode = self.find(path)
        size = struct.unpack_from('<I', inode, 4)[0]
        ranges, blocks = [], set()
        for start, end in intervals:
            need(0 <= start < end <= size, 'logical range outside inode')
            while start < end:
                index, inside = divmod(start, self.block)
                count = min(end - start, self.block - inside)
                block = self.block_at(inode, index)
                blocks.add((index, block))
                ranges.append((block * self.block + inside, block * self.block + inside + count))
                start += count
        return ranges, dict(inode=number, inode_offset=offset, inode_sha256=sha(inode),
                            size=size, mapped_blocks=sorted(blocks))


def inventory(path, reader, wanted):
    rows, data = {}, {}
    with path.open('rb') as stream:
        for item in reader(stream):
            need(item.path not in rows, 'duplicate filesystem path')
            row = dict(size=item.size, mode=item.mode, uid=item.uid, gid=item.gid, mtime=item.mtime)
            capture = wanted(item.path) if callable(wanted) else item.path in wanted
            if stat.S_ISREG(item.mode) or stat.S_ISLNK(item.mode):
                h, size, chunks = hashlib.sha256(), 0, []
                while raw := item.contents.read(1 << 20):
                    h.update(raw)
                    size += len(raw)
                    if capture:
                        chunks.append(raw)
                need(size == item.size, 'file length/read differs')
                row['sha256'] = h.hexdigest()
                if capture:
                    data[item.path] = b''.join(chunks)
            rows[item.path] = row
    return rows, data


def compare_inventory(before, after, expected):
    need(before.keys() == after.keys(), 'filesystem membership changed')
    changed = []
    for path, row in before.items():
        need({k:v for k,v in row.items() if k != 'sha256'} ==
             {k:v for k,v in after[path].items() if k != 'sha256'}, 'file metadata changed: ' + path)
        if row != after[path]:
            changed.append(path)
    need(set(changed) == set(expected), 'unexpected changed filesystem files')
    return dict(entries=len(before), changed_files=sorted(changed), metadata_identical=True,
                remaining_file_content_identical=True)


class Slice(io.RawIOBase):
    def __init__(self, stream, start, size):
        self.stream, self.start, self.size, self.position = stream, start, size, 0
    def read(self, n=-1):
        n = self.size - self.position if n < 0 else min(n, self.size - self.position)
        self.stream.seek(self.start + self.position)
        raw = self.stream.read(n)
        self.position += len(raw)
        return raw
    def seek(self, offset, whence=0):
        target = offset + (self.position if whence == 1 else self.size if whence == 2 else 0)
        need(0 <= target <= self.size, 'FDAT tar seek out of range')
        self.position = target
        return target
    def tell(self):
        return self.position


def tar_inventory(path, start, size):
    rows = []
    with path.open('rb') as stream, tarfile.open(fileobj=Slice(stream, start, size), mode='r:') as archive:
        for item in archive:
            row = dict(name=item.name, offset=item.offset, data_offset=item.offset_data,
                       size=item.size, type=item.type.hex(), mode=item.mode, uid=item.uid, gid=item.gid,
                       uname=item.uname, gname=item.gname, mtime=item.mtime, linkname=item.linkname,
                       devmajor=item.devmajor, devminor=item.devminor, pax_headers=item.pax_headers)
            if item.isfile():
                h = hashlib.sha256()
                with archive.extractfile(item) as source:
                    while chunk := source.read(4 << 20):
                        h.update(chunk)
                row['sha256'] = h.hexdigest()
            rows.append(row)
    return rows


def crc(path):
    value = 0
    with path.open('rb') as stream:
        while chunk := stream.read(4 << 20):
            value = zlib.crc32(chunk, value)
    return value


def _audit_prepared(source_root, source_directory, target_directory, base_plain, target_plain, prep):
    V, SOURCE, OUT = Path(source_root), Path(source_directory), Path(target_directory)
    base_plain, target_plain = Path(base_plain), Path(target_plain)
    def git(*args):
        return subprocess.check_output(['git', '-C', str(V), *args], text=True).strip()
    result = dict(status='failed', passed=False, review_code_sha256=digest(Path(__file__)),
                  started_utc=datetime.now(timezone.utc).isoformat(), device_io=False,
                  physical_sd_io=False, signing_performed=False, candidate_written=False)
    try:
        need(prep['passed'] and not prep['dat_created'] and not prep['signature_performed'], 'candidate not complete/unsigned')
        identity = git('rev-parse', 'HEAD'), git('rev-parse', 'HEAD^{tree}')
        need(not git('status', '--porcelain'), 'review source is not a clean frozen checkout')
        need(prep['firmware_version'] == '2.70' and prep['strict_native_contract'] == 4
             and prep['accepted_bin_versions'] == [9], 'unexpected fixed candidate contract')
        result.update(source_commit=identity[0], source_tree=identity[1],
                      candidate_build_commit=prep['source_commit'], candidate_build_tree=prep['source_tree'])
        sys.path[:0] = [str(V), str(V/'engine/vendor'), str(V/'scripts')]
        from fwtool.archive.ext2 import readExt2
        from fwtool.archive.fat import readFat
        from tools.native_recipe.cp_bundle import build_bundle
        from tools.native_recipe.cp_image_270 import build_image
        from tools.sd_lut.runtime.build import build as build_ap
        from tools.sd_lut.runtime.patch_ap_native import patch
        from tools.sd_lut.runtime.materialize_ui_270 import materialize_ui_270
        from tools.sd_lut.runtime.oracle import check_resources
        from tools.sd_lut.a7cr6 import build as legacy_assets
        from tools.sd_lut.native_bin_v9 import NativeBIN9
        from audit_sd_firmware_253 import fat_cp_intervals
        pins = json.loads((V/'research/sd-lut/2.53/build-report.json').read_bytes())
        expected_sources = {'cpapp-b.bin':pins['cp_sha256'], 'appFw.so':pins['appFw_sha256'],
                            'release.fdat':pins['plaintext_sha256'], **pins['partitions']}
        for name, expected in expected_sources.items():
            need(digest(base_plain if name == 'release.fdat' else SOURCE/name) == expected, 'wrong pinned source '+name)
        for name, row in prep['artifacts'].items():
            artifact = target_plain if name == 'release.fdat' else OUT/name
            need(artifact.stat().st_size == row['bytes'] and digest(artifact) == row['sha256'],
                 'candidate artifact changed '+name)
        package = (OUT/'A7CR6.BIN').read_bytes()
        need(package == (V/'docs/examples/sd270/A7CR6.BIN').read_bytes(), 'default package/source differ')
        doc = NativeBIN9.parse(package)
        need(doc.active_mask == 63 and all(g == bytes(1215) for g in doc.residuals), 'default is not complete native/zero residual')
        cp = (SOURCE/'cpapp-b.bin').read_bytes()
        ap = (SOURCE/'appFw.so').read_bytes()
        candidate = build_image(cp, package, bundle=build_bundle(cp, frames=True, sd270=True))
        need(candidate.raw == (OUT/'cpapp-b.bin').read_bytes(), 'complete rebuilt CP differs')
        with tempfile.TemporaryDirectory(prefix='review-270-ap-') as temporary:
            elf, unused, worker = build_ap(temporary, sd270=True)
            expected_ap, ap_report = patch(ap, elf.with_suffix('.bin').read_bytes(), worker, worker_elf=elf.read_bytes())
        need(expected_ap == (OUT/'appFw.so').read_bytes(), 'complete rebuilt AP differs')
        result['rebuild'] = dict(cp_sha256=sha(candidate.raw), ap_sha256=sha(expected_ap),
                                worker_sha256=worker['code_sha256'], worker_bytes=worker['code_bytes'],
                                package_sha256=sha(package), components=len(candidate.report['component_code']))
        print('Rebuilt complete CP/AP and package identities match.', flush=True)
        def ui_or_ap(path):
            return (path == '/lib/appFw.so' or path in ('/share/app/image_00_32_IPSX.uxc', '/share/app/image_01_32_IPSX.uxc')
                    or path.startswith('/share/app/string_') and path.endswith(('_horizontal.uxc', '_vertical.uxc')))
        old15, old_data = inventory(SOURCE/'n15.img', readExt2, ui_or_ap)
        new15, new_data = inventory(OUT/'n15.img', readExt2, ui_or_ap)
        ui_paths = set(old_data) - {'/lib/appFw.so'}
        need(len(ui_paths) == 70, 'unexpected UI membership count')
        ui = {'/usr'+p:old_data[p] for p in ui_paths}
        rendered = materialize_ui_270(ui, package)
        need(new_data == {'/lib/appFw.so':expected_ap, **{p.removeprefix('/usr'):raw for p,raw in rendered.files.items()}},
             '71-file real Ext2 readback differs')
        resource_check = check_resources(ui, {'/usr'+p:raw for p,raw in new_data.items() if p != '/lib/appFw.so'},
                                         legacy_assets(doc.to_slots(), format_version=7))
        need(resource_check['exact_icons'] == 24 and resource_check['language_files'] == 68, 'UI independent oracle failed')
        logical = {'/lib/appFw.so':[(int(a,16),int(b,16)) for a,b in ap_report['patched_ap_ranges']]}
        logical.update({p.removeprefix('/usr'):ranges for p,ranges in rendered.ranges.items()})
        first, second = Ext2Map(SOURCE/'n15.img'), Ext2Map(OUT/'n15.img')
        physical15, inode_rows = [], {}
        try:
            for path, ranges in logical.items():
                mapped, metadata = first.intervals(path, ranges)
                target_mapped, target_metadata = second.intervals(path, ranges)
                need(mapped == target_mapped and metadata == target_metadata, 'inode/block map differs '+path)
                physical15 += mapped
                inode_rows[path] = metadata
        finally:
            first.close()
            second.close()
        result['n15'] = exact_outside(SOURCE/'n15.img', OUT/'n15.img', physical15)
        result['n15'].update(inventory=compare_inventory(old15,new15,logical),
                             inode_metadata_and_maps=inode_rows, ui_oracle=resource_check,
                             default_ui_sha256=rendered.report['ui_sha256'])
        old8, old_cp = inventory(SOURCE/'n8.img', readFat, {'/cpapp-b.bin'})
        new8, new_cp = inventory(OUT/'n8.img', readFat, {'/cpapp-b.bin'})
        need(old_cp['/cpapp-b.bin'] == cp and new_cp['/cpapp-b.bin'] == candidate.raw, 'FAT complete CP readback differs')
        cp_ranges = [(r['file'],r['file']+r['bytes']) for r in candidate.report['changed_spans']]
        physical8, geometry = fat_cp_intervals(SOURCE/'n8.img',cp_ranges)
        new_physical8, new_geometry = fat_cp_intervals(OUT/'n8.img',cp_ranges)
        need(physical8 == new_physical8 and geometry == new_geometry, 'FAT cluster chain or metadata differs')
        result['n8'] = exact_outside(SOURCE/'n8.img',OUT/'n8.img',physical8)
        result['n8'].update(inventory=compare_inventory(old8,new8,{'/cpapp-b.bin'}), FAT=geometry)
        print('All filesystem files, metadata, allocation maps and excluded partition bytes verified.', flush=True)
        oldsum, newsum = (SOURCE/'part_image.sum').read_bytes(), (OUT/'part_image.sum').read_bytes()
        expected, sum_ranges, position = bytearray(oldsum), [], 0
        for line in oldsum.splitlines(keepends=True):
            fields = line.rstrip(b'\r\n').split(b',')
            if len(fields) > 10 and fields[10] in (b'dev/nflasha8',b'dev/nflasha15'):
                name = 'n8.img' if fields[10] == b'dev/nflasha8' else 'n15.img'
                start = position + len(fields[0]) + 1
                need(len(fields[1]) == 8 and int(fields[2],16) == (OUT/name).stat().st_size, 'checksum entry geometry differs')
                expected[start:start+8] = f'{crc(OUT/name):08x}'.encode('ascii')
                sum_ranges.append((start,start+8))
            position += len(line)
        need(len(sum_ranges) == 2 and bytes(expected) == newsum, 'sum changed beyond exact two CRC32 fields')
        with base_plain.open('rb') as stream: before_header = stream.read(512)
        with target_plain.open('rb') as stream: after_header = stream.read(512)
        expected_header = bytearray(before_header)
        expected_header[32:34] = b'\x70\x02'
        struct.pack_into('<I',expected_header,8,zlib.crc32(expected_header[12:]))
        need(after_header == expected_header and after_header[:8] == b'UDTRFIRM', 'FDAT header differs')
        start,size = struct.unpack_from('<II',before_header,48)
        oldtar,newtar = tar_inventory(base_plain,start,size),tar_inventory(target_plain,start,size)
        need([{k:v for k,v in r.items() if k!='sha256'} for r in oldtar] ==
             [{k:v for k,v in r.items() if k!='sha256'} for r in newtar], 'tar metadata/order changed')
        files = {'0700_part_image/dev/nflasha8':('n8.img',physical8),
                 '0700_part_image/dev/nflasha15':('n15.img',physical15),
                 '0701_part_image_sum/part_image.sum':('part_image.sum',sum_ranges)}
        changes, allowed_plain = [], [(8,12),(32,34)]
        for left,right in zip(oldtar,newtar,strict=True):
            if left != right:
                name = left['name']
                need(name in files,'unexpected tar content changed')
                changes.append(name)
                filename,ranges = files[name]
                need(right['sha256'] == digest(OUT/filename),'tar payload differs from checked partition')
                offset = start + left['data_offset']
                allowed_plain += [(offset+a,offset+b) for a,b in ranges]
        need(set(changes) == set(files),'tar change membership differs')
        result['fdat'] = exact_outside(base_plain,target_plain,allowed_plain)
        result['fdat'].update(member_count=len(oldtar),changed_members=changes,
                              all_tar_metadata_unchanged=True, header_version='2.70',
                              only_header_changes=['crc32','version_bcd'],only_checksum_fields=2,
                              sha256=digest(target_plain))
        need(identity == (git('rev-parse','HEAD'),git('rev-parse','HEAD^{tree}')) and not git('status','--porcelain'),
             'review source changed during independent rebuild')
        result.update(status='passed', passed=True, ok=True, independently_checked_files=72,
                      source_cp_sha256=sha(cp), target_cp_sha256=sha(candidate.raw),
                      source_ap_sha256=sha(ap), target_ap_sha256=sha(expected_ap),
                      worker_sha256=worker['code_sha256'], ui_sha256=rendered.report['ui_sha256'],
                      package_sha256=sha(package), source_plain_sha256=digest(base_plain),
                      target_plain_sha256=digest(target_plain), source_stable=True,
                      physical_hardware_acceptance=False,dat_signed=False,
                      metadata_and_file_slack_unchanged=True)
    except Exception as error:
        result['error'] = type(error).__name__+': '+str(error)
        result['ok'] = False
    finally:
        result['finished_utc'] = datetime.now(timezone.utc).isoformat()
    return result


if __name__ == '__main__':
    main()

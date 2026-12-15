"""Offline 2.60 AArch64 replay on a pinned, independently extracted 2.53 fixture.

From the repository root, run with Python -B and provide --fixtures (the
directory containing files.json and appFw.so) or --source-dat (the exact
original firmware-v2.53 DAT), --worker-directory (the
strict --sd260 build), --bin (the reviewed Studio example) and --output
(a new JSON file). The only output is the aggregate review. All transaction
files, controls and the test-only read response stay in the emulator.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import zlib

sys.dont_write_bytecode = True

WORKER = '528b6b454843e529da69721af6a7a7f167e0758a1bf7d5c0b710e0a0c8563b6f'
DIAGNOSTIC = dict(firmware_version='2.60', firmware_bcd='0x00000260', schema_version=3)
EXAMPLE = 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3'
UI = '3c4910667b78b7e33609067e13860aab6c87f9a954ae41964cc351ae5020575d'
RESET = '30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def ui_digest(ui):
    rows = sorted((key, len(data), sha(data)) for key, data in ui.items())
    return sha(json.dumps(rows, separators=(',', ':')).encode())


def expected_ui(original, legacy):
    """Replace only the 408 fixed strings and 24 already allocated icons."""
    output = {}
    for key, source in original.items():
        data = bytearray(source)
        if '/string_' in key:
            assert data[-16:-8] == b'A7CNAME2'
            start, count = struct.unpack_from('<II', data, len(data)-8)
            assert count == 6 and start+count*36+16 == len(data)
            for slot, name in enumerate(legacy.long_names):
                at = start+36*slot
                assert struct.unpack_from('<I', data, at)[0] == 0x1e00ab2c+slot
                data[at+4:at+36] = name.encode('ascii').ljust(32, b'\0')
        else:
            assert data[-16:-8] == b'A7CBANK2'
            start, bank = struct.unpack_from('<II', data, len(data)-8)
            assert bank in (0, 1)
            chunks = [entry['payload'] for i, entry in enumerate(legacy.icons)
                      if (i % 4 == 3) == bool(bank)]
            body = b''.join(chunks)
            assert start + len(body) + 16 == len(source)
            data[start:-16] = body
        output[key] = bytes(data)
    return output


def verify(args):
    if not __debug__:
        raise RuntimeError('Do not run the verifier with Python optimization')
    root = args.root.resolve()
    sys.path[:0] = [str(root), str(root/'tests')]
    from unicorn.arm64_const import UC_ARM64_REG_X8
    from bin_studio.project import Project
    from scripts.verify_sd_runtime_fixtures import read_fixture
    from test_sd_native_contract import descriptor
    from test_sd_native_transaction import (CAPABILITY, CP, CP_BACK, JOURNAL,
                                            WINDOW, WINDOW_BYTES, transaction_events)
    from test_sd_runtime import changed_bin
    from tools.native_recipe import cp_pack
    from tools.sd_lut import diagnostics
    from tools.sd_lut.a7cr6 import fnv1a32
    from tools.sd_lut.native_bin import NativeBIN, build as native_bin
    from tools.sd_lut.runtime import patch_ap_native
    from tools.sd_lut.runtime.emulate import Machine, PowerCut, elf_languages
    from tools.sd_lut.runtime.oracle import check_resources

    if args.source_dat is None:
        source, _, ap, ap_sha = read_fixture(args.fixtures)
    else:
        # Reuse the original resource reader and verify every source digest
        # below. The caller receives no extracted component or modified image.
        sys.path.insert(0, str(root/'scripts'))
        from audit_sd_firmware_253 import files, members, readExt2, readFat
        from extract_sd_firmware import PINNED, extract
        from tools.sd_lut.runtime.emulate import File
        with args.source_dat.open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != PINNED['2.53'][0]:
                raise ValueError('Expected original firmware-v2.53 BODYDATA.DAT')
        with tempfile.TemporaryDirectory() as scratch:
            temp = Path(scratch)
            plain = temp/'plain.fdat'
            if extract(args.source_dat, plain)['version'] != '2.53':
                raise ValueError('Expected original firmware-v2.53 resources')
            members(plain, temp)
            _, cp_data, _ = files(temp/'nflasha8', readFat)
            _, resources, ap = files(temp/'nflasha15', readExt2)
        assert set(cp_data) == {CP} and len(resources) == 70
        ap_sha = sha(ap)
        source = {name: File(raw, i+1) for i,(name,raw) in enumerate((resources | cp_data).items())}
    assert ap_sha == patch_ap_native.BASE_SHA
    cp = source[CP].data
    ui = {k: f.data for k, f in source.items() if k != CP}
    assert len(ui) == 70 and ui_digest(ui) == UI and sha(cp) == cp_pack.CP_SHA256
    end = WINDOW+WINDOW_BYTES
    pack_at = cp_pack.PROPOSED_FILE_OFFSET
    assert end == pack_at+cp_pack.PACK_BYTES and end <= CAPABILITY
    assert not any(cp[CAPABILITY:CAPABILITY+64]) and not any(cp[pack_at:end])
    worker = args.worker_directory
    info = json.loads((worker/'build.json').read_bytes())
    code = (worker/'sync-worker.bin').read_bytes()
    elf = worker/'sync-worker.elf'
    assert info['sd260'] and info['code_sha256'] == sha(code) == WORKER
    assert info['diagnostics'] == dict(firmware_version='2.60', firmware_bcd='0x00000260',
                                       startup_schema=1, sd_schema=3)
    assert info['native_transaction']['accepted_v8_revisions_by_capability'] == {
        '1': [], '2': [2], '3': []}
    linked, receipt = patch_ap_native.patch(ap, code, info, worker_elf=elf.read_bytes())
    assert linked[patch_ap_native.ENTRY:patch_ap_native.ENTRY+len(code)] == code
    assert not receipt['installable'] and not receipt['cp_capability_emitted']
    del linked, ap
    languages = elf_languages(elf)
    example = args.bin.read_bytes()
    authored = NativeBIN.parse(example)
    assert sha(example) == EXAMPLE and authored.active_mask == 63 and authored.native_contract == 2
    assert expected_ui(ui, authored.legacy) == ui
    project = Project.from_bin(args.bin)
    assert project.to_bin() == example
    for slot in range(6):
        project.set_strength(slot, 0)
    reset = project.to_bin()
    blank = NativeBIN.parse(reset)
    assert sha(reset) == RESET and blank.native_contract == 2 and blank.active_mask == 0
    assert all(r is None for r in blank.native_recipes)
    assert all(g[0] == bytes(1215) for g in blank.legacy.tables)
    for slot in range(6):
        project.set_strength(slot, 1)
    assert project.to_bin() == example

    def reconstructed(doc):
        grids = [slot[0] for slot in doc.legacy.tables]
        pack, report = cp_pack.compile_pack(cp, doc.native_recipes, grids, contract=2)
        assert report['mask'] == doc.active_mask
        assert not report['consumers_installed'] and not report['flashable_firmware']
        expected = bytearray(cp)
        struct.pack_into('<6I', expected, WINDOW+8, *(fnv1a32(g) for g in grids))
        expected[WINDOW+32:WINDOW+7322] = b''.join(grids)
        expected[pack_at:end] = pack
        return bytes(expected)

    active_cp = reconstructed(authored)
    reset_cp = reconstructed(blank)
    assert active_cp[:pack_at] == cp[:pack_at]
    first_record = pack_at+cp_pack.RECORDS_OFFSET
    first_grid = pack_at+cp_pack.GRIDS_OFFSET
    assert not any(reset_cp[first_record:first_record+6*cp_pack.RECORD_BYTES])
    assert not any(reset_cp[first_grid:first_grid+6*1215])
    assert not any(reset_cp[WINDOW+32:WINDOW+7322])

    class SyntheticRead(Machine):
        """Virtual read fixture only. The CP file always retains its zero field."""
        replies = 0

        def syscall(self, uc, intno, user):
            is_read = (uc.reg_read(UC_ARM64_REG_X8) == 67
                       and self.reg(3) == CAPABILITY and self.reg(2) == 64
                       and self.fds[self.reg(0)][0] == CP)
            if is_read:
                buffer = self.reg(1)
            super().syscall(uc, intno, user)
            if is_read:
                assert self.reg(0) == 64 and not any(uc.mem_read(buffer, 64))
                uc.mem_write(buffer, descriptor(2))
                self.replies += 1

    cases = []

    def check_diagnostics(machine, data, status, changes):
        # The exit snapshot is always present in /tmp in these test cases.
        # With no emulated card there cannot be an SD copy.
        tmp = machine.files['/tmp/a7cr.sd-diagnostic'].data
        assert tmp == machine.files['/tmp/jiritsu/a7cr.sd-diagnostic'].data
        records = {'tmp': tmp}
        if data is None:
            assert not machine.sd_files
        else:
            records['sd'] = machine.sd_files['A:/A7CRSYN.LOG']
        for sink, raw in records.items():
            assert struct.unpack_from('<8sIII', raw) == (b'A7CSDG01', 3, 256, 0x260)
            log = diagnostics.parse(raw)
            assert all(log[k] == value for k, value in DIAGNOSTIC.items())
            assert log['record_valid'] and log['sink'] == sink and log['flags']['worker_finished']
            assert log['final_status'] == status and log['changed_targets'] == changes
            assert log['transaction_ok'] == (status == 0)
            assert log['bin']['validated'] == (data is not None)
            if data is not None:
                assert log['bin']['format_version'] == 8 and log['bin']['size'] == len(data)
                assert log['bin']['whole_crc32'] == f'{zlib.crc32(data):08x}'
        return dict(**DIAGNOSTIC, tmp_sha256=sha(tmp),
                    sd_sha256=sha(records['sd']) if 'sd' in records else None)

    def replay(name, files, data, expected, expected_resources, legacy,
               *, synthetic=True, status=0, changes=1, fault=None, slide=0):
        cls = SyntheticRead if synthetic else Machine
        m = cls(elf, languages, files, data, fault=fault, accelerate_crc=False,
                slide=slide, sd_present=data is not None)
        result = m.run()
        actual = m.files[CP].data
        current_ui = {key: m.files[key].data for key in ui}
        assert not result['camera_io'] and not m.crc_calls and not m.accelerate_crc
        assert bool(getattr(m, 'replies', 0)) == synthetic
        assert len(actual) == len(cp)
        assert actual[:WINDOW] == cp[:WINDOW] and actual[end:] == cp[end:]
        assert not any(actual[CAPABILITY:CAPABILITY+64])
        assert actual == expected and current_ui == expected_resources
        counts = check_resources(ui, current_ui, legacy.raw)
        assert (counts['language_files'], counts['names'], counts['exact_icons'],
                counts['derived_icons']) == (68, 408, 24, 0)
        cp_writes = [e for e in m.events if e['op'] == 'after_pwrite']
        assert all(e['path'] == CP and WINDOW+8 <= e['offset']
                   and e['offset']+e['bytes'] <= end for e in cp_writes)
        row = dict(case=name, synthetic_capability_read=synthetic, ui_files_exact=70,
                   names_exact=408, icons_exact=24, ui_digest=ui_digest(current_ui),
                   cp_window_sha256=sha(actual[WINDOW:end]), cp_outside_window_byte_exact=True,
                   cp_writes=len(cp_writes), cp_descriptor_unchanged=True)
        if fault is None:
            assert result['status'] == status and result['changed'] == changes
            assert m.usr_flags == m.initial_usr_flags and m.usr_ro
            assert {p for p in m.files if p.startswith(('/usr/', '/cp/'))} == set(source)
            row.update(status=status, changed=changes, mount_restored=True, journal_clean=True)
            row['diagnostic'] = check_diagnostics(m, data, status, changes)
            if status == -130:
                assert len(cp_writes) == 1 and not any(e['op'] == 'sd_read' for e in m.events)
                retired = next(i for i, e in enumerate(m.events)
                               if e['op'] == 'after_unlink' and e['path'] == JOURNAL)
                first_scan = next(i for i, e in enumerate(m.events) if e['op'] == 'sd_open')
                assert retired < first_scan
                row.update(all_prior_targets_restored=True, recovery_preceded_first_card_probe=True)
            elif changes == 0:
                assert not transaction_events(m) and not any(e['op'] == 'mount' for e in m.events)
                row['no_target_or_journal_writes'] = True
            else:
                assert len(cp_writes) == 1 and cp_writes[0]['bytes'] == WINDOW_BYTES-8
                assert changes == sum(files[key].data != m.files[key].data for key in source)
        else:
            assert result['power_cut'] and len(cp_writes) == 1
            assert not m.sd_files
            journal = m.files[JOURNAL].data
            assert struct.unpack_from('<II', journal, 8) == (3, 71)
            assert struct.unpack_from('<II', journal, 20) == (changes, 0)
            assert m.files[CP_BACK].data == files[CP].data[WINDOW:end]
            row.update(interrupted=True, planned_changes=changes, partial_bytes=cp_writes[0]['bytes'])
        cases.append(row)
        return m.files

    replay('unmodified_253_cp_rejected', source, example, cp, ui, authored.legacy,
           synthetic=False, status=-88, changes=0)
    active = replay('first_apply', source, example, active_cp, ui, authored.legacy)
    repeated = replay('same_input_next_boot', active, example, active_cp, ui, authored.legacy,
                      changes=0, slide=0x200000)
    cleared = replay('six_strengths_zero', repeated, reset, reset_cp, ui, blank.legacy)
    replay('six_strengths_restored', cleared, example, active_cp, ui, authored.legacy)

    part = 40000

    def cut(machine, event):
        if event['op'] == 'pwrite' and event['path'] == CP:
            return part
        if event['op'] == 'after_pwrite' and event['path'] == CP:
            raise PowerCut()

    def torn(old, new):
        at = WINDOW+8
        target = old[:at]+new[at:at+part]+old[at+part:]
        assert target not in (old, new)
        return target

    dirty = replay('interrupted_six_slot_reset', active, reset, torn(active_cp, reset_cp),
                   ui, blank.legacy, fault=cut)
    replay('reset_rollback_without_card', dirty, None, active_cp, ui, authored.legacy,
           status=-130, changes=0)

    # The reviewed example already has the stock fixture's 70 UI files.
    # Exercise real UI writes separately with a clearly synthetic control.
    control = native_bin(changed_bin(7), authored.native_recipes, native_contract=2)
    changed = NativeBIN.parse(control)
    changed_ui = expected_ui(ui, changed.legacy)
    assert all(ui[key] != changed_ui[key] for key in ui)
    changed_cp = reconstructed(changed)
    dirty = replay('synthetic_changed_ui_and_partial_cp', source, control, torn(cp, changed_cp),
                   changed_ui, changed.legacy, changes=71, fault=cut)
    replay('all_71_rollback_without_card', dirty, None, cp, ui, authored.legacy,
           status=-130, changes=0)

    return dict(
        schema='a7cr-sd260-ap-resource-review/1', ok=True,
        target='2.60', source_firmware='2.53', sd_diagnostic=DIAGNOSTIC,
        source_ap_sha256=ap_sha, source_cp_sha256=sha(cp), worker_sha256=sha(code),
        source_ui_digest=UI, source_ui_files=len(ui), source_ui_bytes=sum(map(len, ui.values())),
        cp_window_bytes=WINDOW_BYTES, cp_outside_bytes=len(cp)-WINDOW_BYTES,
        cp_outside_sha256=sha(cp[:WINDOW]+cp[end:]), example_sha256=sha(example),
        zero_strength_sha256=sha(reset), worker_code_bytes=len(code),
        contract=2, first_active_mask=63, reset_active_mask=0, six_residuals_cleared=True,
        project_restore_byte_exact=True, cpu='AArch64 emulation', crc_acceleration=False,
        camera_io=False, hardware_acceptance='pending', runtime_activation_verified=False,
        cp_capability_emitted=False, installable=False, cases=cases,
        limits=[
            'The strict AP worker rejects the example when paired with the unchanged 2.53 CP. Positive cases model the capability read only.',
            'All CP bytes outside the transaction window match the original, including the zero capability field.',
            'The six-slot example already matches the extracted UI. A separate synthetic control changes all 70 files.',
            'Completed runs check the 2.60 schema-3 diagnostic in temporary storage and on the simulated card when present. Interrupted runs have no final SD record.',
            'Power loss preserves completed emulated writes. Physical media, device startup and rendering remain untested.',
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--fixtures', type=Path)
    inputs.add_argument('--source-dat', type=Path)
    parser.add_argument('--worker-directory', required=True, type=Path)
    parser.add_argument('--bin', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.output.suffix != '.json' or args.output.exists() or args.output.is_symlink():
        parser.error('Choose a new JSON output')
    report = verify(args)
    with args.output.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'ok': True, 'cases': len(report['cases']),
                      'report_sha256': sha(args.output.read_bytes())}))


if __name__ == '__main__':
    main()

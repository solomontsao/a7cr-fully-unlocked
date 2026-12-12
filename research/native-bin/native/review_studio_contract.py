"""Review actual frozen artifact payloads against the native CP data contract.

This reads two downloaded CI archives and a pinned, explicitly supplied CP.
It does not execute desktop applications, install hooks or issue capability.
"""
from pathlib import Path
import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import io
import json
import sys
import zipfile

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from bin_studio.project import Project, ProjectError
from tools.native_recipe.schema import ABI_SHA256, RECORD_SIZE, encode_recipe, neutral_recipe
from tools.native_recipe.cp_pack import (CP_SHA256, PROPOSED_VA, PACK_BYTES, RECORDS_OFFSET,
    GRIDS_OFFSET, compile_pack, source_records)
from tools.native_recipe.cp_runtime import build_runtime
from tools.native_recipe.cp_runtime_probe import RuntimeMachine
from tools.sd_lut.a7cr6 import A7CR6, FormatError, table_decode
from tools.sd_lut.native_bin import NativeBIN, NATIVE_OFFSET, _digest, parse_package

COMMIT = 'c9b0e8baebdc907a60d23b97a59d4b7501f0ce97'
TREE = '79b5665b82d609b7c2fb8c02ee85c405c144eb34'
RUN = 48932767329
EXPECTED = {
    'macos': (16599500096, 'b00a1521e0b3138654cdcee5a99c9d8b651805324ad1873b50290b65693e056b'),
    'windows': (16599385795, '7402ef6f308b3ed9308334a8ac8c770925a6926fb0673b754e6e05c0cd4f4dd0'),
}
CONTRACT_FILES = ('bin_studio/project.py', 'bin_studio/native.py',
    'tools/native_recipe/schema.py', 'tools/native_recipe/assets/parameter0.json',
    'tools/native_recipe/cp_pack.py', 'tools/native_recipe/cp_runtime.c',
    'tools/native_recipe/cp_runtime.py', 'tools/native_recipe/cp_runtime_probe.py',
    'tools/sd_lut/native_bin.py', 'tools/sd_lut/a7cr6.py')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def reject(call):
    try:
        call()
    except (FormatError, ProjectError):
        return
    raise AssertionError('Expected the incompatible input to be rejected')


def check_interpolation(actual, target, strength):
    base = neutral_recipe(target['basis'])
    ratio = Fraction(str(strength))
    blend = lambda a, b: round(a+(b-a)*ratio)
    assert actual['basis'] == target['basis']
    assert actual['abi_sha256'] == ABI_SHA256
    for a, b, c in zip(base['gamma'], target['gamma'], actual['gamma']):
        assert c['y'] == [blend(x, y) for x, y in zip(a['y'], b['y'])]
    for a, b, c in zip(base['matrix'], target['matrix'], actual['matrix']):
        for x, y, z in zip(a, b, c):
            assert z == [blend(j, k) for j, k in zip(x, y)]
    for a, b, c in zip(base['cc1'], target['cc1'], actual['cc1']):
        assert c == [blend(x, y) for x, y in zip(a, b)]


def review(paths, metadata, cp):
    assert sha(cp) == CP_SHA256
    runtime = build_runtime()
    templates, table, routes = source_records(cp)
    records, artifacts, archive_checks = [], {}, {}
    source_files = {name: sha((REPO/name).read_bytes()) for name in CONTRACT_FILES}
    for platform, path in paths.items():
        artifact_id, expected_digest = EXPECTED[platform]
        raw = path.read_bytes()
        assert sha(raw) == expected_digest
        entry = next(x for x in metadata if x['id'] == artifact_id)
        assert entry['digest'] == 'sha256:'+expected_digest
        assert entry['workflow_run']['id'] == RUN
        assert entry['workflow_run']['head_sha'] == COMMIT
        assert entry['size_in_bytes'] == len(raw)
        artifacts[platform] = {key: entry[key] for key in ('id', 'name', 'digest')}
        outer = zipfile.ZipFile(io.BytesIO(raw))
        validation_name, = [n for n in outer.namelist() if n.endswith('-validation.zip')]
        validation_raw = outer.read(validation_name)
        validation = zipfile.ZipFile(io.BytesIO(validation_raw))
        provenance = json.loads(validation.read('provenance.json'))
        assert provenance['source_commit'] == COMMIT and provenance['source_dirty'] is False
        source_name, = [n for n in outer.namelist() if n.endswith('-source.zip')]
        source_raw = outer.read(source_name)
        source = zipfile.ZipFile(io.BytesIO(source_raw))
        for name in CONTRACT_FILES:
            data = source.read('A7CR-BIN-Studio-source/'+name)
            assert sha(data) == source_files[name] == provenance['source_tree'][name]['sha256']
            git_blob = hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
            assert git_blob == provenance['source_tree'][name]['git_blob']
        archive_checks[platform] = dict(bytes=len(raw), digest_verified=True,
            validation_member=validation_name, validation_sha256=sha(validation_raw),
            source_zip_sha256=sha(source_raw), contract_files_match_source_archive=True)
        members = sorted(n for n in validation.namelist() if n.endswith('/native-A7CR6.BIN'))
        assert len(members) == (1 if platform == 'macos' else 2)
        for member in members:
            prefix = member.rsplit('/', 1)[0]+'/'
            binary = validation.read(member)
            project_raw = validation.read(prefix+'native-project.a7crproject')
            imported = json.loads(validation.read(prefix+'native-input.json'))
            parsed = NativeBIN.parse(binary)
            assert isinstance(parse_package(binary), NativeBIN)
            assert parsed.active_mask == 1 and len(binary) == 191452
            reject(lambda: A7CR6.parse(binary))
            project = Project._from_project_bytes(project_raw)
            assert project.to_bin(8) == binary
            assert project.slots[0]['base_native_recipe'] == imported
            assert project.slots[0]['strength'] == 0.5
            check_interpolation(parsed.native_recipes[0], imported, 0.5)
            full_base_table = project.slots[0]['base_table']
            assert table_decode(project.slots[0]['table']) == [
                [round(Fraction(v, 2)) for v in plane] for plane in table_decode(full_base_table)]
            assert encode_recipe(parsed.native_recipes[0]) == binary[NATIVE_OFFSET:NATIVE_OFFSET+RECORD_SIZE]
            assert not any(binary[NATIVE_OFFSET+RECORD_SIZE:])
            for version in (6, 7):
                reject(lambda version=version: project.to_bin(version))

            grids = [slot['table'] for slot in parsed.legacy.to_slots()]
            pack, pack_report = compile_pack(cp, parsed.native_recipes, grids)
            machine = RuntimeMachine(runtime, templates, table+routes)
            machine.configure_basis(parsed.native_recipes[0])
            machine.u.mem_write(PROPOSED_VA, pack)
            assert machine.call('nr_validate_pack') == 1
            for slot in range(6):
                for domain in (0, 1):
                    machine.set_request(slot=slot, domain=domain)
                    assert machine.prepare() == (1 if slot == 0 else 0)
                    components = machine.components()
                    if slot == 0:
                        assert components[:2] == [PROPOSED_VA+RECORDS_OFFSET]*2
                        assert components[2:] == [PROPOSED_VA+0x8A8, PROPOSED_VA+GRIDS_OFFSET]
                        assert bytes(machine.u.mem_read(components[3], 1215)) == grids[0]
                    else:
                        assert components == [0]*4
            machine.set_request()
            assert machine.prepare() == 1
            machine.u.mem_write(0x1794E60+0x1E0, b'\xff')
            assert machine.components() == [0]*4

            # Strength zero is an explicit native reset and zero residual.
            project.set_strength(0, 0)
            zero = NativeBIN.parse(project.to_bin(8))
            assert zero.active_mask == 0 and not any(zero.raw[NATIVE_OFFSET:])
            assert zero.legacy.to_slots()[0]['table'] == bytes(1215)
            zero_pack, _ = compile_pack(cp, zero.native_recipes,
                                       [x['table'] for x in zero.legacy.to_slots()])
            machine.u.mem_write(PROPOSED_VA, zero_pack)
            assert machine.call('nr_validate_pack') == 1 and machine.prepare() == 0
            assert machine.components() == [0]*4
            for version in (6, 7):
                reject(lambda version=version: project.to_bin(version))

            project.set_strength(0, 1)
            full = NativeBIN.parse(project.to_bin(8))
            assert full.raw[NATIVE_OFFSET:NATIVE_OFFSET+RECORD_SIZE] == encode_recipe(imported)
            assert full.legacy.to_slots()[0]['table'] == full_base_table
            project.set_strength(0, 0.5)
            assert project.to_bin(8) == binary

            # Explicit native clear permits legacy export, retaining residual.
            project.clear_native_recipe(0)
            legacy_rows = []
            for version in (6, 7):
                old_raw = project.to_bin(version)
                old = parse_package(old_raw)
                assert isinstance(old, A7CR6) and old.format_version == version
                restored = Project._from_bytes(old_raw, 'legacy.BIN')
                assert all(x['native_recipe'] is None for x in restored.slots)
                assert restored.slots[0]['table'] == grids[0]
                legacy_rows.append(dict(version=version, bytes=len(old_raw), native_recipes_absent=True))
            # AP legacy clearing is represented by a completely empty native
            # window here; this test does not execute the AP filesystem worker.
            machine.u.mem_write(PROPOSED_VA, bytes(PACK_BYTES))
            assert machine.call('nr_validate_pack') == 0 and machine.prepare() == 0
            assert machine.components() == [0]*4

            rejected = []
            for label, offset, repair in (
                ('whole_package_digest', NATIVE_OFFSET+832, False),
                ('native_ABI_with_repaired_package_digest', NATIVE_OFFSET+32, True),
                ('native_padding_with_repaired_package_digest', NATIVE_OFFSET+8680, True),
                ('disabled_record_with_repaired_package_digest', NATIVE_OFFSET+RECORD_SIZE, True)):
                damaged = bytearray(binary)
                damaged[offset] ^= 1
                if repair:
                    damaged[64:96] = _digest(damaged)
                reject(lambda: NativeBIN.parse(damaged))
                rejected.append(label)
            records.append(dict(platform=platform, member=member,
                bin_bytes=len(binary), bin_sha256=sha(binary), project_sha256=sha(project_raw),
                active_mask=1, ABI_sha256=ABI_SHA256, native_record_bytes=RECORD_SIZE,
                inactive_records_all_zero=True, project_recreates_bin_exactly=True,
                half_strength_independent_integer_check=True,
                zero_strength_native_reset_and_zero_residual=True,
                full_strength_imported_record_and_residual_exact=True,
                restored_half_strength_original_bin_exact=True,
                legacy_export_rejects_native_even_at_zero_strength=True,
                explicit_clear_legacy_exports=legacy_rows,
                cp_pack_bytes=len(pack), cp_pack_sha256=sha(pack),
                cp_pack_mask=pack_report['mask'], compiled_controller_validated=True,
                controller_slot_domain_cases=12, active_components_share_one_slot=True,
                residual_points_to_exact_exported_grid=True, basis_change_revokes_all_components=True,
                valid_reset_disables_all_components=True, empty_legacy_window_disables_all_components=True,
                malformed_inputs_rejected=rejected))
    assert len({row['bin_sha256'] for row in records}) == 1
    assert len({row['cp_pack_sha256'] for row in records}) == 1
    return dict(schema='a7cr-bin-studio-native-artifact-review-v1',
        reviewer='native-recipe-contract-review', ok=True, source_commit=COMMIT,
        source_git_tree=TREE, build_run_id=RUN, artifacts=artifacts,
        camera_io=False, hardware_acceptance='pending',
        reviewed_utc=datetime.now(timezone.utc).isoformat(),
        review_scope='Actual Mac and Windows frozen BIN/project payloads, portable ABI, strength/reset/legacy boundaries and compiled CP data eligibility',
        archive_checks=archive_checks, contract_source_sha256=source_files,
        source_CP_sha256=CP_SHA256, controller_source_sha256=runtime.source_sha256,
        controller_code_sha256=sha(runtime.code), controller_bytes=len(runtime.code),
        frozen_outputs=records, all_three_frozen_BINs_identical=True,
        all_three_CP_packs_identical=True, desktop_binaries_executed_by_this_review=False,
        production_hook_installed=False, capability_descriptor_release_allowed=False,
        installed_firmware_generated=False, publication_called=False,
        scope_limits=[
            'The compiled controller runs with explicit synthetic context and literal basis, not a live camera producer.',
            'The real async producer, paired collector, residual hook and native-default recovery are not installed.',
            'CP pack compilation is a data contract; it does not authorize a capability descriptor or v8 DAT.',
            'This review does not validate native pixel rendering, joint fitting, image quality or hardware scheduling.',
            'Desktop execution acceptance is supplied separately by the native Mac and Windows reviewers.'],
        unresolved_desktop_contract_blockers=[])


def main():
    if not __debug__:
        raise SystemExit('Run without -O so contract assertions remain enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--macos', type=Path, required=True)
    parser.add_argument('--windows', type=Path, required=True)
    parser.add_argument('--artifacts', type=Path, required=True)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = review(dict(macos=args.macos, windows=args.windows),
                    json.loads(args.artifacts.read_text()), args.cp.read_bytes())
    with args.output.open('x') as handle:
        handle.write(json.dumps(result, indent=2)+'\n')
    print(json.dumps(dict(ok=result['ok'], frozen_outputs=len(result['frozen_outputs']),
        reviewer=result['reviewer'], capability_descriptor_release_allowed=False)))


if __name__ == '__main__':
    main()

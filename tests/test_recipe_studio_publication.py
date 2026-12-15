"""Publication boundaries with reproducible local projects and deliberately synthetic reports.

These tests do not represent a native build or camera acceptance and never call GitHub.
The real frozen artifacts are independently checked by the publication workflow.
"""
from __future__ import annotations
import copy
import io
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import zipfile
import pytest

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE/'scripts'))
import publish_recipe_studio as pub
from recipe_studio.storage import canonical, sha

PREFIX = 'package/frozen/中文 self-test output/'


def make_fixture():
    from recipe_studio.project import Project
    from recipe_studio.examples import synthetic_response_document
    from tools.native_recipe.schema import neutral_recipe
    from tools.native_recipe.cp_pack import compile_pack_records
    from tools.sd_lut.a7cr6 import build as build_old
    with tempfile.TemporaryDirectory(prefix='recipe-publisher-test-') as temporary:
        folder = Path(temporary)
        project = Project.new()
        recipe = neutral_recipe(contract=4)
        recipe['gamma'][0]['y'][64] += 1
        recipe['matrix'][0][0][0] += 1
        recipe['cc1'][0][0] += 1
        residual = bytearray(1215); residual[7] = 2
        project.import_recipe(0, recipe, residual=bytes(residual))
        project.save(folder/'project.a7crrecipe')
        full = project.to_bin(); (folder/'A7CR6.BIN').write_bytes(full)
        project.set_strength(0, 0)
        project.save(folder/'reset-project.a7crrecipe')
        (folder/'reset-A7CR6.BIN').write_bytes(project.to_bin())
        reopened = Project.load(folder/'reset-project.a7crrecipe')
        reopened.set_strength(0, 1)
        (folder/'restored-A7CR6.BIN').write_bytes(reopened.to_bin())
        model = synthetic_response_document(); model_raw = canonical(model)+b'\n'
        (folder/'synthetic-model.json').write_bytes(model_raw)
        slots = reopened.slots
        slots[0]['fit_report'] = {
            'export_class': 'experimental-recipe', 'native_fit_export_eligible': False,
            'actual_camera_accuracy_verified': False,
            'model_intake': {'model_validated': False, 'model_sha256': sha(model_raw),
                             'provenance': model['provenance']},
            'metrics_by_split': {'train': {}, 'selection': {}, 'holdout': {}},
            'fit': {'holdout_used_for_selection': False, 'global_optimum_proven': False},
        }
        experimental = Project(slots)
        experimental.save(folder/'experimental-project.a7crrecipe')
        (folder/'experimental-A7CR6.BIN').write_bytes(experimental.to_bin())
        fixture = json.loads((SOURCE/'tests/fixtures/native-source.json').read_text(encoding='utf-8'))
        recipes, residuals = zip(*(reopened.effective(index) for index in range(6)))
        pack, pack_report = compile_pack_records(
            [bytes.fromhex(row['raw_hex']) for row in fixture['templates']],
            bytes.fromhex(fixture['table_routes']['raw_hex']), recipes, residuals, contract=4)
        (folder/'verified-native-pack.bin').write_bytes(pack)
        (folder/'verified-native-pack.json').write_bytes(canonical(pack_report))
        legacy_slots = []
        for slot in reopened.slots:
            legacy_slots.append(dict(name=slot['name'], code=slot['code'], table=bytes(1215),
                **{key: slot[key] for key in ('icon_unsel', 'icon_sel', 'icon_compact', 'icon_portrait')}))
        (folder/'old-v7.BIN').write_bytes(build_old(legacy_slots, format_version=7))
        files = {PREFIX+path.name: path.read_bytes() for path in folder.iterdir()}
    frozen = {
        'export_sha256': sha(files[PREFIX+'A7CR6.BIN']),
        'reset_sha256': sha(files[PREFIX+'reset-A7CR6.BIN']),
        'restored_sha256': sha(files[PREFIX+'restored-A7CR6.BIN']),
        'experimental_bin_sha256': sha(files[PREFIX+'experimental-A7CR6.BIN']),
        'compiled_pack_sha256': sha(files[PREFIX+'verified-native-pack.bin']),
    }
    return files, frozen


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as z:
        for name, raw in files.items():
            # ZipInfo(name) normalizes the host path separator on Windows.
            # Write the exact intended archive bytes so negative path fixtures
            # remain malformed on every host, then let the reader normalize.
            entry = zipfile.ZipInfo()
            entry.filename = entry.orig_filename = name
            z.writestr(entry, raw)
    stream.seek(0)
    return zipfile.ZipFile(stream)


def change_project(files, name, mutate):
    value = json.loads(files[PREFIX+name])
    mutate(value['payload'])
    value['sha256'] = sha(canonical(value['payload']))
    files[PREFIX+name] = canonical(value)+b'\n'


@pytest.fixture(scope='module')
def publication_fixture():
    return make_fixture()


class TestPublicationPayload:
    @pytest.fixture(autouse=True)
    def setup_payload(self, publication_fixture):
        self.files, self.frozen = publication_fixture

    def test_reproducible_project_payload_and_standard_library_only(self):
        with archive(self.files) as z:
            result = pub.inspect_payload(z, self.frozen)
        assert result['independently_reparsed'] is True
        assert result['native_contract'] == 4
        assert result['sha256']['A7CR6.BIN'] == result['sha256']['restored-A7CR6.BIN']
        script = "import sys;sys.path.insert(0,sys.argv[1]);import publish_recipe_studio;from recipe_studio.project import Project;Project.new().to_bin();assert 'numpy' not in sys.modules;assert 'PySide6' not in sys.modules"
        subprocess.run([sys.executable, '-I', '-S', '-c', script, str(SOURCE/'scripts')], check=True)

    def assert_rejected(self, files, frozen=None):
        frozen = self.frozen if frozen is None else frozen
        with archive(files) as z:
            with pytest.raises((ValueError, RuntimeError)):
                pub.inspect_payload(z, frozen)

    def test_legacy_bin_not_relabelled(self):
        files = dict(self.files)
        files[PREFIX+'A7CR6.BIN'] = self.files[PREFIX+'old-v7.BIN']
        self.assert_rejected(files)

    def test_corrupted_native_payload(self):
        files = dict(self.files)
        raw = bytearray(files[PREFIX+'A7CR6.BIN']); raw[-1] ^= 1
        files[PREFIX+'A7CR6.BIN'] = bytes(raw)
        self.assert_rejected(files)

    def test_reset_does_not_reuse_full_bin(self):
        files = dict(self.files); files[PREFIX+'reset-A7CR6.BIN'] = files[PREFIX+'A7CR6.BIN']
        self.assert_rejected(files)

    def test_reset_project_retains_original_baseline(self):
        files = dict(self.files)
        def mutate(payload):
            payload['slots'][0]['base_recipe']['cc1'][0][0] += 1
        change_project(files, 'reset-project.a7crrecipe', mutate)
        self.assert_rejected(files)

    def test_restore_must_match_initial_integers(self):
        files = dict(self.files); files[PREFIX+'restored-A7CR6.BIN'] = files[PREFIX+'reset-A7CR6.BIN']
        self.assert_rejected(files)

    @pytest.mark.parametrize('field', ['actual_camera_accuracy_verified', 'native_fit_export_eligible'])
    def test_experimental_cannot_claim_validated(self, field):
        files = dict(self.files)
        change_project(files, 'experimental-project.a7crrecipe',
            lambda payload: payload['slots'][0]['fit_report'].update({field: True}))
        self.assert_rejected(files)

    def test_experimental_intake_cannot_claim_validated(self):
        files = dict(self.files)
        change_project(files, 'experimental-project.a7crrecipe',
            lambda payload: payload['slots'][0]['fit_report']['model_intake'].update(model_validated=True))
        self.assert_rejected(files)

    def test_holdout_cannot_be_used_for_selection(self):
        files = dict(self.files)
        change_project(files, 'experimental-project.a7crrecipe',
            lambda payload: payload['slots'][0]['fit_report']['fit'].update(holdout_used_for_selection=True))
        self.assert_rejected(files)

    def test_all_three_evaluation_splits_present(self):
        files = dict(self.files)
        change_project(files, 'experimental-project.a7crrecipe',
            lambda payload: payload['slots'][0]['fit_report']['metrics_by_split'].pop('holdout'))
        self.assert_rejected(files)

    def test_model_identity_bound_to_archive_bytes(self):
        files = dict(self.files); files[PREFIX+'synthetic-model.json'] += b'\n'
        self.assert_rejected(files)

    def test_cp_pack_compiled_independently(self):
        files = dict(self.files)
        raw = bytearray(files[PREFIX+'verified-native-pack.bin']); raw[-1] ^= 1
        files[PREFIX+'verified-native-pack.bin'] = bytes(raw)
        frozen = dict(self.frozen, compiled_pack_sha256=sha(bytes(raw)))
        self.assert_rejected(files, frozen)

    def test_report_digest_must_match_archived_output(self):
        self.assert_rejected(self.files, dict(self.frozen, export_sha256='0'*64))

    @pytest.mark.parametrize('path', ['../outside', '/absolute', 'folder\\file', 'folder/../outside', './normalized'])
    def test_archive_path_boundaries(self, path):
        with archive({path: b'x'}) as z:
            assert z.infolist()[0].orig_filename == path
            with pytest.raises((ValueError, RuntimeError)):
                pub.safe_members(z)

    def test_archive_symlink_rejected(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as z:
            info = zipfile.ZipInfo('link'); info.create_system = 3
            info.external_attr = (0o120777 << 16)
            z.writestr(info, '../outside')
        stream.seek(0)
        with zipfile.ZipFile(stream) as z:
            with pytest.raises((ValueError, RuntimeError)):
                pub.safe_members(z)

    def frozen_record(self):
        return dict(ok=True, frozen=True, source_commit='a'*40, camera_io=False,
            hardware_acceptance='pending', camera_accuracy_verified=False, qt_platform='cocoa',
            bin_version=9, native_contract=4, target_firmware='2.70', export_bytes=190684,
            native_active_mask=63, gui_checks={key: True for key in pub.REQUIRED_GUI_CHECKS},
            project_roundtrip_byte_exact=True, whole_recipe_reset_restore=True,
            experimental_project_roundtrip_byte_exact=True, existing_output_preserved=True,
            empty_cwd_and_clean_environment=True, existing_output_exit_code=2,
            build_info=dict(source_commit='a'*40, source_dirty=False, app_version=pub.VERSION,
                            platform='macOS-arm64', camera_io=False, target_firmware='2.70',
                            bin_version=9, native_contract=4))

    def test_native_frozen_scope_checks(self):
        record = self.frozen_record()
        pub.verify_frozen(record, 'macOS-arm64', 'a'*40)
        changed = copy.deepcopy(record); changed['gui_checks'].pop('experimental_joint_fit_completed')
        with pytest.raises((ValueError, RuntimeError)):
            pub.verify_frozen(changed, 'macOS-arm64', 'a'*40)

    @pytest.mark.parametrize(('field', 'value'), [
        ('frozen', False), ('camera_accuracy_verified', True), ('native_contract', 3),
        ('qt_platform', 'offscreen'), ('existing_output_exit_code', 0),
    ])
    def test_native_frozen_rejects_incorrect_scope(self, field, value):
        changed = self.frozen_record(); changed[field] = value
        with pytest.raises((ValueError, RuntimeError)):
            pub.verify_frozen(changed, 'macOS-arm64', 'a'*40)

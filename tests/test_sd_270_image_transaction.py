"""Actual linked CP image + pinned UI files through the real AArch64 worker.

The firmware files are byte-accurate; OS/SD services remain explicit in-memory
models. These checks neither write a device nor certify hardware ISP behavior.
"""
import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

from recipe_studio.project import Project
from tools.native_recipe.cp_image_270 import build_image, verify_image
from tools.native_recipe.cp_memory import STATE_FILE, STATE_BYTES
from tools.sd_lut.a7cr6 import build as build_assets
from tools.sd_lut.native_bin_v9 import NativeBIN9
from tools.sd_lut.runtime.emulate import File, Machine, PowerCut, elf_languages
from tools.sd_lut.runtime.materialize_ui_270 import (
    SOURCE_UI_SHA256, materialize_ui_270, ui_digest,
)
from tools.sd_lut.runtime.oracle import check_resources
from test_sd_270 import assert_log, package, strict270
from test_sd_native_transaction import (
    BIN7, CP, CAPABILITY, JOURNAL, WINDOW, WINDOW_BYTES,
    assert_clean, durable, transaction_events,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def source270(linked270):
    n15_path = os.environ.get('A7CR_NATIVE_N15_SOURCE')
    if not n15_path:
        pytest.skip('Pinned 2.53 CP and n15 resource inputs are required')
    n15_path = Path(n15_path)
    pins = json.loads((ROOT / 'research/sd-lut/2.53/build-report.json').read_text())
    with n15_path.open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == pins['partitions']['n15.img']
    sys.path.insert(0, str(ROOT / 'engine/vendor'))
    from fwtool.archive.ext2 import readExt2
    ui = {}
    with n15_path.open('rb') as stream:
        for item in readExt2(stream):
            if ((item.path.startswith('/share/app/string_') and
                 item.path.endswith(('_horizontal.uxc', '_vertical.uxc')))
                    or item.path in ('/share/app/image_00_32_IPSX.uxc', '/share/app/image_01_32_IPSX.uxc')):
                ui['/usr' + item.path] = item.contents.read()
                assert len(ui['/usr' + item.path]) == item.size
    assert len(ui) == 70 and ui_digest(ui) == SOURCE_UI_SHA256
    return *linked270, ui


def custom_package(mask=63):
    project = Project.new()
    recipes = NativeBIN9.parse(package()).native_recipes
    residuals = NativeBIN9.parse(package()).residuals
    for slot in range(6):
        project.rename(slot, f'Custom {slot+1}', f'C{slot+1}')
        project.import_recipe(slot, recipes[slot], residual=residuals[slot])
        if not mask & (1 << slot):
            project.set_strength(slot, 0)
    return project.to_bin()


def files_for(ui, candidate):
    return {path: File(raw, index + 1)
            for index, (path, raw) in enumerate((ui | {CP: candidate.raw}).items())}


def assert_exact_result(source, before_cp, package_bytes, machine):
    cp, bundle, ui = source
    expected = build_image(cp, package_bytes, bundle=bundle)
    verify_image(cp, bundle, package_bytes, expected)
    actual = machine.files[CP].data
    assert actual == expected.raw
    # Data installation never rewrites linked consumers, descriptor or cold
    # transaction state. A successful receipt is not injected for CP startup.
    end = WINDOW + WINDOW_BYTES
    assert actual[:WINDOW] == before_cp[:WINDOW]
    assert actual[end:] == before_cp[end:]
    assert actual[CAPABILITY:CAPABILITY + 64] == expected.raw[CAPABILITY:CAPABILITY + 64]
    assert actual[STATE_FILE:STATE_FILE + STATE_BYTES] == expected.raw[STATE_FILE:STATE_FILE + STATE_BYTES]
    wanted_ui = materialize_ui_270(ui, package_bytes)
    assert {path: machine.files[path].data for path in ui} == wanted_ui.files
    doc = NativeBIN9.parse(package_bytes)
    pixels = check_resources(ui, durable(machine.files), build_assets(doc.to_slots(), format_version=7))
    assert pixels['exact_icons'] == 24 and pixels['language_files'] == 68
    assert not machine.accelerate_crc and machine.crc_calls == 0
    assert_clean(machine)


def test_default_project_materializes_all_seventy_real_files_and_matches_worker(source270, strict270):
    cp, bundle, ui = source270
    package_bytes = Project.new().to_bin()
    expected = materialize_ui_270(ui, package_bytes)
    report = expected.report
    assert report['files'] == 70 and report['language_files'] == 68 and report['icons'] == 24
    assert report['source_bytes'] == report['target_bytes']
    assert report['changed_files'] == 70 and not report['filesystem_written']
    assert [row['code'] for row in report['slots']] == [f'N{i+1}' for i in range(6)]
    assert all(len(expected.files[path]) == len(raw) for path, raw in ui.items())
    for path, ranges in expected.ranges.items():
        cursor = 0
        for start, end in ranges:
            assert ui[path][cursor:start] == expected.files[path][cursor:start]
            cursor = end
        assert ui[path][cursor:] == expected.files[path][cursor:]
    initial = build_image(cp, custom_package(), bundle=bundle)
    machine = Machine(strict270[0], elf_languages(strict270[0]), files_for(ui, initial),
                      package_bytes, accelerate_crc=False)
    result = machine.run()
    assert result['status'] == 0 and result['changed'] == 71
    assert_exact_result(source270, initial.raw, package_bytes, machine)
    assert_log(machine, result)


def test_actual_image_complete_switch_reset_restore_and_repeated_cold_start(source270, strict270):
    cp, bundle, ui = source270
    original = Project.new().to_bin()
    initial = build_image(cp, original, bundle=bundle)
    files = files_for(materialize_ui_270(ui, original).files, initial)
    languages = elf_languages(strict270[0])
    for package_bytes in (custom_package(), custom_package(21), custom_package(0), original):
        before_cp = files[CP].data
        machine = Machine(strict270[0], languages, files, package_bytes, accelerate_crc=False)
        result = machine.run()
        assert result['status'] == 0 and result['changed'] > 0
        assert_exact_result(source270, before_cp, package_bytes, machine)
        assert_log(machine, result)
        repeated = Machine(strict270[0], languages, machine.files, package_bytes,
                           accelerate_crc=False, slide=0x200000)
        status = repeated.run()
        assert status['status'] == status['changed'] == 0
        assert durable(repeated.files) == durable(machine.files)
        assert not transaction_events(repeated)
        assert_clean(repeated)
        assert_log(repeated, status)
        files = repeated.files


@pytest.mark.parametrize('cut', ['first_rename', 'partial_cp', 'commit_record'])
def test_actual_image_interruption_recovers_all_ui_and_complete_cp_before_sd_scan(source270, strict270, cut):
    cp, bundle, ui = source270
    original = Project.new().to_bin()
    initial = build_image(cp, original, bundle=bundle)
    files = files_for(materialize_ui_270(ui, original).files, initial)
    before = durable(files)
    language_path = next(path for path in files if '/string_' in path)
    package_bytes = custom_package()
    def fault(machine, event):
        if cut == 'partial_cp' and event['op'] == 'pwrite':
            return 40000
        if ((cut == 'first_rename' and event['op'] == 'after_rename' and event.get('target') == language_path)
                or (cut == 'partial_cp' and event['op'] == 'after_pwrite')
                or (cut == 'commit_record' and event['op'] == 'after_rename' and event['path'] == JOURNAL + '.commit')):
            raise PowerCut()
    language = elf_languages(strict270[0])
    failed = Machine(strict270[0], language, files, package_bytes, accelerate_crc=False, fault=fault)
    assert failed.run()['power_cut']
    resumed = Machine(strict270[0], language, failed.files, None, sd_present=False, accelerate_crc=False)
    result = resumed.run()
    assert result['status'] == -130
    if cut == 'commit_record':
        assert_exact_result(source270, initial.raw, package_bytes, resumed)
    else:
        assert durable(resumed.files) == before
    retired = next(i for i, event in enumerate(resumed.events)
                   if event['op'] == 'after_unlink' and event['path'] == JOURNAL)
    first_card = next(i for i, event in enumerate(resumed.events) if event['op'] == 'sd_open')
    assert retired < first_card
    assert_clean(resumed)
    assert_log(resumed, result)


def test_actual_image_refuses_old_bin_without_changing_native_or_labels(source270, strict270):
    cp, bundle, ui = source270
    original = Project.new().to_bin()
    initial = build_image(cp, original, bundle=bundle)
    files = files_for(materialize_ui_270(ui, original).files, initial)
    machine = Machine(strict270[0], elf_languages(strict270[0]), files, BIN7, accelerate_crc=False)
    result = machine.run()
    assert result['status'] == -90 and durable(machine.files) == durable(files)
    assert not transaction_events(machine)
    assert_clean(machine)
    assert_log(machine, result)


@pytest.mark.parametrize('problem', ['missing', 'altered', 'old_bin'])
def test_ui_materialization_rejects_unpinned_source_or_old_bin(source270, problem):
    ui = dict(source270[2])
    package_bytes = Project.new().to_bin()
    if problem == 'missing':
        del ui[next(iter(ui))]
    elif problem == 'altered':
        path = next(iter(ui))
        ui[path] = bytes([ui[path][0] ^ 1]) + ui[path][1:]
    else:
        package_bytes = BIN7
    with pytest.raises(ValueError):
        materialize_ui_270(ui, package_bytes)

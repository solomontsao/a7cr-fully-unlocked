"""Run the compiled R2 AP transaction and consume the very same CP image in RAM.

No mock of the descriptor read, no repair between AP and CP, no camera. The
descriptor itself is a test fixture. Power loss is modeled at a write boundary.
"""
import gc
import json
import os
from pathlib import Path
import sys

import pytest

from bin_studio.project import Project
from sd260_session import R2Session, sha, window, START, END
from test_sd_native_transaction import CP, CP_BACK, JOURNAL, BIN, BIN7
from test_sd_native_contract import package
from tools.native_recipe import capability, cp_memory, cp_pack
from tools.native_recipe.cp_sd260_activation_probe import EXAMPLE, EXAMPLE_SHA, scheduled_slot
from tools.sd_lut.native_bin import NativeBIN
from tools.sd_lut.runtime.build import build
from tools.sd_lut.runtime.emulate import Machine, File, PowerCut, elf_languages
from tools.sd_lut.runtime.oracle import check_resources
from tools.sd_lut.runtime.patch_ap_native import BASE_SHA

UI_SHA = '3c4910667b78b7e33609067e13860aab6c87f9a954ae41964cc351ae5020575d'
WORKER_SHA = '528b6b454843e529da69721af6a7a7f167e0758a1bf7d5c0b710e0a0c8563b6f'
RESET_SHA = '30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e'


@pytest.fixture(scope='module')
def session():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Pinned offline CP fixture required')
    return R2Session(Path(path).read_bytes())


@pytest.fixture(scope='module')
def inputs():
    raw = EXAMPLE.read_bytes()
    assert sha(raw) == EXAMPLE_SHA and NativeBIN.parse(raw).active_mask == 63
    project = Project.from_bin(EXAMPLE)
    for slot in range(6):
        project.set_strength(slot, 0)
    zero = project.to_bin()
    assert sha(zero) == RESET_SHA and NativeBIN.parse(zero).active_mask == 0
    return raw, zero


@pytest.fixture(scope='module')
def worker(tmp_path_factory, session):
    cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE'])
    n15 = Path(os.getenv('A7CR_NATIVE_N15_SOURCE', cp.with_name('n15.img')))
    if not n15.is_file():
        pytest.skip('Pinned UI fixture required')
    original_path = sys.path.copy()
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
        from audit_sd_firmware_253 import files, readExt2
        _, resources, ap = files(n15, readExt2)
    finally:
        sys.path[:] = original_path
    rows = sorted((key, len(data), sha(data)) for key, data in resources.items())
    assert len(rows) == 70 and sha(json.dumps(rows, separators=(',', ':')).encode()) == UI_SHA
    assert sha(ap) == BASE_SHA
    del ap
    elf, _, info = build(tmp_path_factory.mktemp('integrated-r2'), sd260=True)
    assert info['sd260'] and info['code_sha256'] == WORKER_SHA
    assert info['native_transaction']['accepted_v8_revisions_by_capability'] == {
        '1': [], '2': [2], '3': []}
    languages = elf_languages(elf)

    def replay(source, raw, *, status=0, changes=1, fault=None):
        if isinstance(source, bytes):
            source = {p: File(d, i+1) for i, (p, d) in enumerate((resources | {CP: source}).items())}
        m = Machine(elf, languages, source, raw, sd_present=raw is not None,
                    accelerate_crc=False, fault=fault)
        r = m.run()
        assert not m.crc_calls and not m.accelerate_crc and not r['camera_io']
        writes = [e for e in m.events if e['op'] == 'after_pwrite']
        assert all(e['path'] == CP and START+8 <= e['offset'] and
                   e['offset']+e['bytes'] <= END for e in writes)
        if fault:
            assert r['power_cut'] and m.files[CP_BACK].data == window(source[CP].data)
            assert len(writes) == 1 and JOURNAL in m.files
            return m.files
        assert r['status'] == status and r['changed'] == changes
        assert m.usr_ro and m.usr_flags == m.initial_usr_flags
        assert {p for p in m.files if p.startswith(('/usr/', '/cp/'))} == set(resources) | {CP}
        assert JOURNAL not in m.files and CP_BACK not in m.files
        if status == -130:
            assert len(writes) == 1 and not any(e['op'] == 'sd_read' for e in m.events)
            retired = next(i for i, e in enumerate(m.events)
                           if e['op'] == 'after_unlink' and e['path'] == JOURNAL)
            first = next(i for i, e in enumerate(m.events) if e['op'] == 'sd_open')
            assert retired < first
        elif changes == 0:
            assert not writes and not any(e['op'] == 'mount' for e in m.events)
            assert source[CP].data == m.files[CP].data
        else:
            assert len(writes) == 1 and writes[0]['bytes'] == END-START-8
            ui = {p: m.files[p].data for p in resources}
            counts = check_resources(resources, ui, NativeBIN.parse(raw).legacy.raw)
            assert (counts['language_files'], counts['names'], counts['exact_icons']) == (68, 408, 24)
        return m.files
    return replay


@pytest.fixture(scope='module')
def cycle(session, inputs, worker):
    raw, zero = inputs
    blank = session.expected(zero)
    active = worker(blank, raw)
    session.verify(active[CP].data, raw)
    same = worker(active, raw, changes=0)
    reset = worker(same, zero)
    assert reset[CP].data == blank
    again = worker(reset, raw)
    assert again[CP].data == active[CP].data
    return active, reset


def test_identical_repeat_and_complete_zero_then_reapply(cycle, inputs, session, record_property):
    record_property('components', len(session.bundle.images))
    record_property('fragments', len(session.bundle.fragments))
    for name, fs, raw in zip(('active', 'zero'), cycle, inputs, strict=True):
        actual = fs[CP].data
        session.verify(actual, raw)
        record_property(name+'_full_ram_sha256', sha(actual))
        record_property(name+'_window_sha256', sha(window(actual)))


def test_unlinked_cp_and_other_revisions_never_admitted(session, inputs, worker):
    raw, zero = inputs
    worker(session.cp, raw, status=-88, changes=0)
    for other in (BIN, BIN7, package(1), package(3)):
        worker(session.expected(zero), other, status=-90, changes=0)
        with pytest.raises(ValueError):
            session.expected(other)


def test_corrupt_component_or_cold_state_rejected_before_execution(session, inputs):
    raw, _ = inputs
    data = session.expected(raw)
    for off in (0, START+32, cp_pack.PROPOSED_FILE_OFFSET, cp_memory.STATE_FILE+4,
                capability.FILE_OFFSET, len(data)-1, *[img.base-cp_pack.CP_BASE
                for img in session.bundle.images.values()]):
        corrupt = bytearray(data)
        corrupt[off] ^= 1
        with pytest.raises(ValueError, match='Full AP output'):
            session.start(bytes(corrupt), raw)
    with pytest.raises(ValueError, match='pinned'):
        R2Session(data)


def resources(fs):
    return {p: v.data for p, v in fs.items() if p.startswith('/usr/') or p == CP}


def partial_cp(machine, event):
    if event.get('path') == CP:
        if event['op'] == 'pwrite':
            return 40000
        if event['op'] == 'after_pwrite':
            raise PowerCut()


def test_full_ui_transaction_restores_each_target(session, inputs, cycle, worker):
    from test_sd_runtime import changed_bin
    from tools.sd_lut.native_bin import build as build_bin
    raw, _ = inputs
    active, _ = cycle
    changed = build_bin(changed_bin(7), NativeBIN.parse(raw).native_recipes, native_contract=2)
    complete = worker(active, changed, changes=71)
    session.verify(complete[CP].data, changed)
    baseline = resources(active)
    assert len(baseline) == 71
    assert all(complete[p].data != v for p, v in baseline.items())
    dirty = worker(active, changed, fault=partial_cp)
    assert all(dirty[p].data != v for p, v in baseline.items())
    with pytest.raises(ValueError, match='Full AP output'):
        session.start(dirty[CP].data, changed)
    recovered = worker(dirty, None, status=-130, changes=0)
    assert resources(recovered) == baseline
    session.verify(recovered[CP].data, raw)


def test_torn_reset_never_runs_and_recovers_without_sd(session, inputs, cycle, worker):
    active, reset = cycle
    raw, zero = inputs
    dirty = worker(active, zero, fault=partial_cp)
    at = START+8
    left, right = active[CP].data, reset[CP].data
    assert dirty[CP].data == left[:at]+right[at:at+40000]+left[at+40000:]
    for candidate in inputs:
        with pytest.raises(ValueError, match='Full AP output'):
            session.start(dirty[CP].data, candidate)
    restored = worker(dirty, None, status=-130, changes=0)
    assert restored[CP].data == left
    session.verify(restored[CP].data, raw)
    assert resources(restored) == resources(active)


@pytest.mark.parametrize('slot,parameter,clear', [(i, 21, False) for i in range(6)]
                         + [(4, 0, False), (4, 21, True), (4, 0, True)])
def test_consume_ap_result_in_place(slot, parameter, clear, session, inputs, cycle, record_property):
    fs, raw = cycle[int(clear)], inputs[int(clear)]
    actual = fs[CP].data
    j = session.start(actual, raw)
    row = scheduled_slot(session.cp, session.bundle, slot, sd_bin=raw, ap_window=window(actual),
                         parameter=parameter, colour_first=bool(slot % 2), joint=j)
    assert row['active'] != clear and row['full_reset'] == clear
    assert row['input_revision'] == 2 and row['first_error'] == 0
    assert row['apply_mask'] == 3 and row['published_epoch'] == 1
    record_property('consumer', json.dumps(row, sort_keys=True))
    del j
    gc.collect()

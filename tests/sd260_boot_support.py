"""In-memory AP startup replay from the same component supplied to both hooks.

New machines drop tmp, proc, open handles and thread state. Only the modeled
durable files, their hard links and capacity accounting survive a power cut.
"""
import json
import os
from pathlib import Path
import sys

import pytest
from unicorn.arm64_const import UC_ARM64_REG_X8

from sd260_session import START, END, sha
from test_sd260_integrated import UI_SHA
from test_sd_native_transaction import CP
from tools.sd_lut import diagnostics
from tools.sd_lut.runtime import build, patch_ap_native
from tools.sd_lut.runtime.emulate import File, FileSystem
from tools.sd_lut.runtime.factory_emulate import FactoryMachine, TRACE

TMP = '/tmp/a7cr.sd-diagnostic'
SD_LOG = 'A:/A7CRSYN.LOG'


class BootMachine(FactoryMachine):
    def syscall(self, uc, intno, user):
        # The default model treats munmap as a no-op. Revoke the pages here
        # to catch any subsequent use by the worker's diagnostic code.
        if uc.reg_read(UC_ARM64_REG_X8) == 215:
            assert self.reg(0) == self.heap
            size = self.reg(1)
            self.event('munmap', 'anonymous', length=size)
            uc.mem_unmap(self.heap, (size + 4095) & ~4095)
        super().syscall(uc, intno, user)

    def launch(self, *, retry=False):
        assert self.state() == {'gate': 0, 'attempts': 0}
        if retry:
            assert self.invoke_hook(0, 'create') == {'gate': 0, 'attempts': 1}
            assert self.start_snapshot()['retryable'] and not self.created
        # The other entry may arrive while the winner is still creating the
        # thread. A failed launch above is the only case that permits retry.
        winner = int(retry)
        state = self.begin_paused_hook(winner, 'pthread_create')
        assert state == {'gate': 1, 'attempts': winner+1}
        before = len(self.actions), len(self.events)
        assert self.invoke_hook(1-winner) == state
        assert before == (len(self.actions), len(self.events)) and not self.created
        assert self.resume_hook() == state and self.created == [self.entry]
        snapshot = self.start_snapshot()
        assert snapshot['thread_created'] and snapshot['firmware_version'] == '2.60'
        assert all(e['path'] == TRACE for e in self.events) and not self.fds

    def boot(self, status, *, retry=False):
        self.launch(retry=retry)
        result = self.run_created_worker()
        assert not result['camera_io'] and not self.accelerate_crc and not self.crc_calls
        assert all(e['path'] == CP and START+8 <= e['offset'] and
                   e['offset']+e['bytes'] <= END for e in self.events if e['op'] == 'after_pwrite')
        if status is None:
            assert result['power_cut']
            assert not diagnostics.parse(self.files[TMP].data)['transaction_ok']
            return
        assert result['status'] == status and result['hardware_acceptance'] == 'pending'
        assert not self.fds and not self.sd_handles
        assert self.usr_flags == self.initial_usr_flags
        assert all(e['usr_flags'] == self.initial_usr_flags for e in self.events if e['op'] == 'sleep')
        allocated = [e['length'] for e in self.events if e['op'] == 'mmap']
        released = [e['length'] for e in self.events if e['op'] == 'munmap']
        assert len(allocated) == 1 and released == ([] if status == -160 else allocated)
        raw = self.files[TMP].data
        assert self.files['/tmp/jiritsu/a7cr.sd-diagnostic'].data == raw
        log = diagnostics.parse(raw)
        assert (log['firmware_version'], log['schema_version']) == ('2.60', 3)
        assert log['lifecycle']['state'] == 'finished' and log['final_status'] == status
        assert log['changed_targets'] == result['changed']
        assert log['transaction_ok'] == (status == 0)
        assert not log['native_candidate']['runtime_activation_verified']
        events = len(self.events)
        assert self.invoke_hook(int(not retry)) == {'gate': 1, 'attempts': int(retry)+1}
        assert len(self.events) == events and self.worker_runs == len(self.created) == 1
        return log


@pytest.fixture(scope='module')
def ap_factory(tmp_path_factory, record_testsuite_property):
    source = os.getenv('A7CR_NATIVE_AP_SOURCE')
    if not source:
        pytest.skip('Pinned 2.53 AP fixture required')
    elf, _, report = build.build(tmp_path_factory.mktemp('boot-r2'), sd260=True)
    code = elf.with_suffix('.bin').read_bytes()
    assert report['sd260'] and 0 < len(code) == report['code_bytes'] <= build.END - build.ENTRY
    assert report['native_transaction']['native_contracts'] == [2]
    ap, receipt = patch_ap_native.patch(Path(source).read_bytes(), code, report,
                                       worker_elf=elf.read_bytes())
    assert not receipt['installable'] and not receipt['camera_io']
    record_testsuite_property('worker_sha256', report['code_sha256'])
    record_testsuite_property('worker_bytes', len(code))
    record_testsuite_property('ap_source_sha256', receipt['base_appFw_sha256'])
    record_testsuite_property('ap_component_sha256', receipt['appFw_sha256'])
    record_testsuite_property('hardware_acceptance', 'pending')

    def create(files, raw, **options):
        persisted = FileSystem({p: f for p, f in files.items() if p.startswith(('/usr/', '/cp/'))})
        if hasattr(files, 'capacity_origin'):
            persisted.capacity_origin = files.capacity_origin
        return BootMachine(elf, None, persisted, raw, ap=ap, accelerate_crc=False, **options)
    return create


@pytest.fixture(scope='module')
def baseline(session, inputs, record_testsuite_property):
    """Verify both local partitions. Use original UI resources and R2 test CP."""
    cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE'])
    n8 = Path(os.getenv('A7CR_NATIVE_N8_SOURCE', cp.with_name('n8.img')))
    n15 = Path(os.getenv('A7CR_NATIVE_N15_SOURCE', cp.with_name('n15.img')))
    if not (n8.is_file() and n15.is_file()):
        pytest.skip('Pinned 2.53 N8 and N15 fixtures required')
    original = sys.path.copy()
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
        from audit_sd_firmware_253 import files, readExt2, readFat
        _, cp_files, _ = files(n8, readFat)
        assert cp_files == {CP: session.cp}
        meta, ui, ap = files(n15, readExt2)
    finally:
        sys.path[:] = original
    rows = sorted((p, len(data), sha(data)) for p, data in ui.items())
    assert len(rows) == 70 and sha(json.dumps(rows, separators=(',', ':')).encode()) == UI_SHA
    assert sha(ap) == patch_ap_native.BASE_SHA
    record_testsuite_property('ui_inventory_sha256', UI_SHA)
    record_testsuite_property('cp_source_sha256', sha(session.cp))
    record_testsuite_property('synthetic_cp_descriptor', True)
    result = {}
    for i, (path, data) in enumerate(ui.items(), 1):
        row = meta[path.removeprefix('/usr')]
        result[path] = File(data, i, mode=row['mode'], uid=row['uid'], gid=row['gid'])
    result[CP] = File(session.expected(inputs[0]), 71)
    return result

"""Original native branch -> hook -> pthread callback -> real ARM worker."""
import pytest

from test_sd_runtime import synthetic, changed_bin, raw
from tools.sd_lut.diagnostics import parse
from tools.sd_lut.runtime.emulate import elf_languages
from tools.sd_lut.runtime.factory_emulate import FactoryMachine
from tools.sd_lut.runtime.oracle import check_resources


@pytest.mark.parametrize('slide', [0, 0x40000000])
@pytest.mark.parametrize('version', [6, 7])
def test_original_hook_hands_real_callback_to_resource_transaction(compiled, slide, version):
    elf, core, _ = compiled
    languages, files = synthetic(elf_languages(elf))
    data = changed_bin(version)
    before = raw(files, files)
    machine = FactoryMachine(elf, languages, files, data, slide=slide)
    machine.invoke_hook(0, old_once=0xffffffff)
    machine.invoke_hook(1)
    result = machine.run_created_worker()
    assert result['status'] == 0 and result['changed'] == 71
    assert result['usr_flags'] == 0xc11 and machine.created == [machine.entry]
    after = raw(machine.files, files)
    assert after == {p: core.transform(p, b, data) for p, b in before.items()}
    check_resources(before, after, data)
    assert parse(machine.files['/tmp/a7cr.sd-diagnostic'].data)['transaction_ok']
    machine.invoke_hook(1)
    assert len(machine.created) == 1


@pytest.mark.parametrize('late_scans', [1, 30])
def test_failed_first_launch_then_media_hook_and_late_card_complete(compiled, late_scans):
    elf, _, _ = compiled
    languages, files = synthetic(elf_languages(elf))
    before = raw(files, files)
    data = changed_bin(7)
    machine = FactoryMachine(elf, languages, files, data, sd_ready_after_scans=late_scans,
                             directories={'/', '/usr', '/usr/share', '/usr/share/app',
                                          '/cp', '/tmp', '/proc', '/proc/self'})
    machine.invoke_hook(0, 'create')
    assert machine.start_snapshot()['retryable'] and machine.created == []
    machine.invoke_hook(1)
    assert machine.start_snapshot()['thread_created'] and machine.start_snapshot()['attempt'] == 2
    result = machine.run_created_worker()
    assert result['status'] == 0 and result['changed'] == 71
    assert result['virtual_wait_ms'] == late_scans * 1000
    check_resources(before, raw(machine.files, files), data)
    lifecycle = parse(machine.files['/tmp/a7cr.sd-diagnostic'].data)['lifecycle']
    assert lifecycle['attempt_count'] == late_scans + 1
    assert all(e['usr_flags'] == 0xc11 for e in machine.events if e['op'] == 'sleep')
    assert '/tmp/jiritsu/a7cr.sync2.result' not in machine.files
    assert '/tmp/a7cr.sync2.result' in machine.files


def test_created_thread_can_finish_without_card_without_false_success(compiled):
    elf, _, _ = compiled
    languages, files = synthetic(elf_languages(elf))
    machine = FactoryMachine(elf, languages, files, None, sd_present=False)
    machine.invoke_hook(1)
    result = machine.run_created_worker()
    assert machine.start_snapshot()['thread_created']
    assert result['status'] == -130 and raw(machine.files, files) == raw(files, files)
    assert not parse(machine.files['/tmp/a7cr.sd-diagnostic'].data)['transaction_ok']
    machine.invoke_hook(0)
    assert len(machine.created) == 1

"""Run real ARM hook stubs and factory, including failure and interleaving."""
import struct

import pytest

from tools.sd_lut.runtime.factory_emulate import FactoryMachine, FUNCTIONS, OLD_ONCE, TRACE


@pytest.mark.parametrize('slide', [0, 0x40000000])
def test_actual_hooks_preserve_all_registers_and_create_only_once(compiled, slide):
    machine = FactoryMachine(compiled[0], None, {}, None, slide=slide)
    assert machine.invoke_hook(0) == {'gate': 1, 'attempts': 1}
    snapshot = machine.files[TRACE].data
    events = len(machine.events)
    assert machine.invoke_hook(1) == {'gate': 1, 'attempts': 1}
    assert len(machine.events) == events and machine.files[TRACE].data == snapshot
    assert machine.created == [machine.entry]
    assert len([a for a in machine.actions if a[0] == 'resolve']) == 5
    assert machine.start_snapshot()['thread_created']
    assert not [e for e in machine.events if e['op'].startswith('sd_') or e['op'] in ('sleep', 'mount', 'fsync')]
    assert all(e['path'] == TRACE for e in machine.events)
    assert all(e['flags'] & 0x20800 == 0x20800 for e in machine.events if e['op'] == 'open')
    assert not machine.fds


@pytest.mark.parametrize('slide', [0, 0x40000000])
@pytest.mark.parametrize('failure,stage', [('missing_symbol', 2), ('attr_init', 3),
                                         ('detach', 4), ('stack', 5), ('create', 6)])
def test_failed_launch_releases_gate_and_later_hook_retries(compiled, slide, failure, stage):
    machine = FactoryMachine(compiled[0], None, {}, None, slide=slide)
    assert machine.invoke_hook(0, failure) == {'gate': 0, 'attempts': 1}
    trace = machine.start_snapshot()
    assert trace['stage_id'] == stage and trace['retryable'] and trace['post_attempt_gate'] == 0
    assert trace['failure_stage'] == trace['stage']
    assert trace['result'] == (-1 if stage == 2 else 11)
    assert machine.created == []
    assert machine.invoke_hook(1) == {'gate': 1, 'attempts': 2}
    assert machine.created == [machine.entry]
    assert machine.start_snapshot()['attempt'] == 2 and machine.start_snapshot()['thread_created']
    assert len([a for a in machine.actions if a[0] == 'resolve']) == 10
    assert not machine.fds


@pytest.mark.parametrize('name', FUNCTIONS)
def test_any_missing_required_symbol_is_retryable(compiled, name):
    machine = FactoryMachine(compiled[0], None, {}, None)
    machine.invoke_hook(0, 'missing_symbol:' + name)
    assert machine.start_snapshot()['missing_symbols'] == [name]
    assert machine.state() == {'gate': 0, 'attempts': 1}
    machine.invoke_hook(1)
    assert machine.created == [machine.entry]


def test_destroy_failure_after_creation_never_starts_second_worker(compiled):
    machine = FactoryMachine(compiled[0], None, {}, None)
    machine.invoke_hook(0, 'destroy')
    trace = machine.start_snapshot()
    assert trace['thread_created'] and trace['result'] == 0 and trace['destroy_result'] == 11
    assert trace['failure_stage'] is None
    event_count = len(machine.events)
    machine.invoke_hook(1)
    assert len(machine.events) == event_count and machine.created == [machine.entry]


def test_destroy_failure_does_not_hide_primary_launch_error(compiled):
    machine = FactoryMachine(compiled[0], None, {}, None)
    machine.invoke_hook(0, ('stack', 'destroy'))
    trace = machine.start_snapshot()
    assert trace['failure_stage'] == 'stack' and trace['destroy_result'] == trace['result'] == 11
    assert machine.state()['gate'] == 0


@pytest.mark.parametrize('pause_at', ['trace_write', 'pthread_create'])
@pytest.mark.parametrize('slide', [0, 0x40000000])
def test_concurrent_hook_cannot_overwrite_winners_snapshot_or_create_twice(compiled, pause_at, slide):
    machine = FactoryMachine(compiled[0], None, {}, None, slide=slide)
    assert machine.begin_paused_hook(0, pause_at) == {'gate': 1, 'attempts': 1}
    snapshot = machine.files[TRACE].data
    events, actions = len(machine.events), list(machine.actions)
    assert machine.invoke_hook(1) == {'gate': 1, 'attempts': 1}
    assert len(machine.events) == events and machine.actions == actions
    assert machine.files[TRACE].data == snapshot
    assert machine.resume_hook() == {'gate': 1, 'attempts': 1}
    assert machine.created == [machine.entry] and machine.start_snapshot()['thread_created']
    assert not machine.fds


@pytest.mark.parametrize('old_once', [1, 0x12345678, 0xffffffff])
def test_old_sony_bss_word_cannot_block_private_startup_state(compiled, old_once):
    machine = FactoryMachine(compiled[0], None, {}, None)
    assert machine.invoke_hook(0, old_once=old_once) == {'gate': 1, 'attempts': 1}
    assert machine.created == [machine.entry]
    assert struct.unpack('<I', machine.uc.mem_read(OLD_ONCE, 4))[0] == old_once
    assert machine.once == 0x98a1f00 and bytes(machine.uc.mem_read(machine.once + 8, 248)) == bytes(248)


@pytest.mark.parametrize('operation', ['open', 'write', 'close'])
def test_startup_diagnostic_failure_never_changes_launch_result(compiled, operation):
    def fault(machine, event):
        if event['op'] == operation and event['path'] == TRACE:
            return -5
    machine = FactoryMachine(compiled[0], None, {}, None, fault=fault)
    assert machine.invoke_hook() == {'gate': 1, 'attempts': 1}
    assert machine.created == [machine.entry] and not machine.fds


@pytest.mark.parametrize('error', [-4, 1])
def test_snapshot_eintr_and_short_writes_have_finite_work(compiled, error):
    def fault(machine, event):
        if event['op'] == 'write' and event['path'] == TRACE:
            return error
    machine = FactoryMachine(compiled[0], None, {}, None, fault=fault)
    machine.invoke_hook()
    assert machine.created == [machine.entry] and not machine.fds
    assert len([e for e in machine.events if e['op'] == 'write']) == 8 * 4


def test_failed_launch_can_retry_after_two_consecutive_failures(compiled):
    machine = FactoryMachine(compiled[0], None, {}, None)
    assert machine.invoke_hook(0, 'create') == {'gate': 0, 'attempts': 1}
    assert machine.invoke_hook(1, 'create') == {'gate': 0, 'attempts': 2}
    assert machine.invoke_hook(0) == {'gate': 1, 'attempts': 3}
    assert machine.created == [machine.entry]

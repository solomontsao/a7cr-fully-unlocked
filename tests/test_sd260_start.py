"""2.60 startup contention on the actual task-entry code, with no device I/O."""
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_lifecycle import STATE_VA, build_lifecycle
from tools.native_recipe.cp_lifecycle_probe import LifecycleMachine
from tools.native_recipe.cp_hot_start import STATE_VA as START
from tools.native_recipe.cp_pack import PROPOSED_VA, compile_pack
from tools.sd_lut.native_bin import NativeBIN
from test_native_cp_hot_init import CALLS, cold_prefix, REGISTER

FIXTURES = Path(__file__).resolve().parents[1]/'docs/examples/sd260'
LOCK = STATE_VA + 64


@pytest.fixture(scope='module')
def components():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Pinned 2.53 CP fixture required')
    cp = Path(path).read_bytes()
    bundle = build_bundle(cp, frames=True, sd260=True)
    assert bundle.images['lifecycle'].bounded_start
    return cp, bundle


def test_start_requires_source_ownership():
    with pytest.raises(ValueError):
        build_lifecycle(bounded_start=True)


def prepared(components, name='A7CR6.BIN'):
    cp, bundle = components
    m = LifecycleMachine(cp, bundle.images['lifecycle'], patches=bundle.fragments)
    doc = NativeBIN.parse((FIXTURES/name).read_bytes())
    runtime, _ = compile_pack(cp, doc.native_recipes, [r[0] for r in doc.legacy.tables], contract=2)
    m.u.mem_write(PROPOSED_VA, runtime)
    return m


def invoke_under_contention(m, word, *, step=1, caller=0, task=True, release=None):
    from unicorn import UC_HOOK_MEM_READ
    a, u = m.a, m.u
    m.write32(LOCK, word)
    reads = []
    def trace(cpu, access, address, size, value, data):
        reads.append(cpu.reg_read(a.UC_ARM_REG_PC))
        if release and len(reads) == release:
            m.write32(LOCK, 0)
    hook = u.hook_add(UC_HOOK_MEM_READ, trace, begin=LOCK, end=LOCK+3)
    try:
        pc = 0x4B6E10 if task else m.image.entries['nl_start_claim']
        u.reg_write(a.UC_ARM_REG_SP, 0x300CE000)
        u.reg_write(a.UC_ARM_REG_LR, 0x300CF001)
        u.reg_write(a.UC_ARM_REG_R0, step)
        u.reg_write(a.UC_ARM_REG_R1, caller)
        saved = u.reg_read(a.UC_ARM_REG_CPSR) & 0xDF
        u.emu_start(pc | 1, 0x300CF000, count=4096)
        assert u.reg_read(a.UC_ARM_REG_PC) == 0x300CF000
        assert u.reg_read(a.UC_ARM_REG_SP) == 0x300CE000
        assert u.reg_read(a.UC_ARM_REG_CPSR) & 0xDF == saved
        return u.reg_read(a.UC_ARM_REG_R0), len(reads)
    finally:
        u.hook_del(hook)


@pytest.mark.parametrize('word', [1, 2, 0xffffffff])
@pytest.mark.parametrize('name', ['A7CR6.BIN','six-reset-r2.BIN'])
def test_contention_fails_without_stealing_lock_or_consuming_start(components, word, name):
    m = prepared(components,name)
    rc, n = invoke_under_contention(m, word)
    assert rc == 0 and 0 < n <= 32
    assert m.read32(LOCK) == word and not m.read32(START)
    m.write32(LOCK,0)
    cold_prefix(m, 0x4B6E10, 0x4B6E14)
    assert m.read32(START) == 1
    # A caller with the same low bits is not the expected task.
    assert not m.call('nl_start_claim', 2, 0x14B72AB)
    assert m.read32(START) == 1
    assert m.call('nl_start_claim', 2, 0x4B72AB) == 1
    assert m.read32(START) == 2


@pytest.mark.parametrize('verbose', [False, True])
def test_contention_release_and_two_native_call_sequences(components, verbose):
    m = prepared(components)
    value, n = invoke_under_contention(m,1,task=False,release=4)
    assert value == 1 and 4 <= n <= 32
    assert m.read32(START)==1 and not m.read32(LOCK)
    for step,(p,stop) in enumerate(zip(CALLS[verbose],(0xB2DFA2,0x8C6FFA,0x74C50C,0xADB136,REGISTER),strict=True),2):
        cold_prefix(m, p, stop)
        assert m.read32(START) == step
    assert not m.read32(LOCK)
    before = bytes(m.u.mem_read(STATE_VA, 768))
    assert not m.call(0x4B6E10)
    assert bytes(m.u.mem_read(STATE_VA,768)) == before


def run_bounded(m, entry, lock, *, release_at=0):
    """Run an admission under lock contention without calling a mock return."""
    from unicorn import UC_HOOK_MEM_READ
    a, u = m.a, m.u
    stack, stop = 0x300CE000, 0x300CF000
    reads = []
    def observe(cpu, kind, address, size, value, context):
        reads.append(address)
        if release_at and len(reads) == release_at:
            m.write32(lock, 0)
    hook = u.hook_add(UC_HOOK_MEM_READ, observe, begin=lock, end=lock+3)
    try:
        u.reg_write(a.UC_ARM_REG_SP, stack)
        u.reg_write(a.UC_ARM_REG_LR, stop+1)
        u.reg_write(a.UC_ARM_REG_R0, 29)
        saved = u.reg_read(a.UC_ARM_REG_CPSR) & 0xDF
        u.emu_start(entry | 1, stop, count=250000)
        assert u.reg_read(a.UC_ARM_REG_PC) == stop
        assert u.reg_read(a.UC_ARM_REG_SP) == stack
        assert u.reg_read(a.UC_ARM_REG_CPSR) & 0xDF == saved
        return u.reg_read(a.UC_ARM_REG_R0), len(reads)
    finally:
        u.hook_del(hook)


@pytest.mark.parametrize('name', ['np_read_try','np_source_try'])
@pytest.mark.parametrize('release', [0, 4])
def test_admission_restores_irq_and_does_not_steal_publication_lock(components, name, release):
    from tools.native_recipe.cp_publication import STATE_VA as state, STATE_BYTES
    m = prepared(components)
    pub = components[1].images['publication'].entries
    m.write32(state+4, 1)
    before = bytes(m.u.mem_read(state, STATE_BYTES))
    result, attempts = run_bounded(m, pub[name], state+4, release_at=release)
    assert 0 < attempts <= 32
    if not release:
        assert result == 0 and m.u.mem_read(state, STATE_BYTES) == before
        m.write32(state+4, 0)
        result = m.call(pub[name], 29)
    assert result == 1 and not m.read32(state+4)
    if name == 'np_source_try':
        assert not m.read32(state+8) and m.read32(state+56) == 29
        assert m.call(pub['np_source_end'], 29)
    else:
        assert m.read32(state+8) == 1 and not m.read32(state+56)
        assert m.call(pub['np_read_end'])
    assert not m.read32(state+8) and not m.read32(state+56)


@pytest.mark.parametrize('input_name', ['A7CR6.BIN', 'six-reset-r2.BIN'])
def test_idle_cold_tick_has_no_retirement_to_wait_for(components, input_name):
    from tools.native_recipe.cp_publication import STATE_VA as publication
    m = prepared(components, input_name)
    # Managed, immutable, first tick. A lease has never been assigned.
    m.write32(LOCK, 1)
    _, reads = run_bounded(m, 0x4D6CB4, LOCK)
    assert reads == 1 and m.read32(LOCK) == 1
    assert not m.state()['source_lease'] and not m.state()['epoch'] and not m.records
    m.write32(LOCK, 0)
    # After obtaining a source, a busy publication admission must return
    # that source rather than entering the original dispatcher.
    m.write32(publication+4, 1)
    _, reads = run_bounded(m, 0x4D6CB4, publication+4)
    assert 0 < reads <= 32 and m.read32(publication+4) == 1
    assert not m.state()['source_lease'] and not m.state()['epoch'] and not m.records
    assert not m.read32(LOCK) and not m.read32(START)
    # Negative ordering control. If a source tick were supplied *before*
    # real comparator registration, returning a denied lease would not undo
    # source_serial. This synthetic order cannot then claim first START.
    assert m.state()['source_serial'] == 1
    m.write32(publication+4, 0)
    assert not m.call('nl_start_claim', 1, 0) and not m.read32(START)


def test_post_registration_contention_returns_lease_and_allows_next_source(components):
    from tools.native_recipe.cp_publication import STATE_VA as publication
    m = prepared(components)
    sites = (0x4B6E10, *CALLS[0])
    stops = (0x4B6E14, 0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136, REGISTER)
    for step, (site, stop) in enumerate(zip(sites, stops, strict=True), 1):
        cold_prefix(m, site, stop)
        assert m.read32(START) == step
    m.write32(publication+4, 1)
    _, reads = run_bounded(m, 0x4D6CB4, publication+4)
    assert 0 < reads <= 32 and m.read32(publication+4) == 1
    assert m.read32(START) == 6 and not m.records and not m.state()['source_lease']
    assert m.state()['source_pending'] == 1 and m.state()['source_serial'] == 1
    m.write32(publication+4, 0)
    # Explicitly inject the next admission. No hardware retry is assumed.
    lease = m.call('nl_source_try', 30)
    assert lease == 2 and m.state()['source_lease'] == lease
    assert m.call('nl_source_rejected_end',lease)
    assert not m.state()['source_lease'] and not m.read32(LOCK)

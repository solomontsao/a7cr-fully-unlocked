"""Native cache decisions and actual repeated queued Gamma generation."""
import os
from pathlib import Path
import struct

import pytest

from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_workers_probe import (fixture, authored_recipe,
    INNER_BANK, INNER_BYTES)
from tools.native_recipe.cp_pack import compile_pack, PROPOSED_VA
from tools.native_recipe.cp_workers_probe import SNAPSHOT


@pytest.fixture(scope='module')
def source():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    cp = Path(path).read_bytes()
    bundle = build_bundle(cp, schedule=True)
    pack, _ = compile_pack(cp, [authored_recipe(i) for i in range(6)],
                           [bytes([i+1])*1215 for i in range(6)], contract=2)
    return cp, bundle, pack


def managed(source, *, token=0, available=1, slot=0):
    cp, bundle, pack = source
    m, service = fixture(cp, bundle.images['lifecycle'], fragments=bundle.fragments, slot=slot)
    m.set_inner_producer_input(token, available)
    m.u.mem_write(PROPOSED_VA, pack)
    epoch = m.admit()
    assert epoch and m.call(bundle.images['commit'].entries['nc_begin'],
        0x173DD98, epoch, slot, SNAPSHOT, count=12000000) == 4
    return m, bundle, epoch


@pytest.mark.parametrize('token,available,expected', [(0,1,1), (1,1,1), (0,0,0), (1,0,0)])
def test_cache_refresh_keeps_native_availability_checks(source, token, available, expected):
    m, bundle, epoch = managed(source, token=token, available=available)
    gamma = m.run_gamma()
    assert gamma['counts']['0x351780'] == 1
    assert gamma['counts'].get('0x42be40', 0) == expected
    assert m.read32(0x111D80+104) == expected
    assert m.read32(0x111D80+20) == 0
    # A completed Gamma callback alone cannot release a whole generation.
    assert m.call(bundle.images['commit'].entries['nc_collector_mask'], 0) == 12
    assert m.gamma_selector() == 0


@pytest.mark.parametrize('slot', (0,5))
def test_real_native_only_regeneration_recomputes_unchanged_inner_gamma_input(source, slot):
    cp, bundle, _ = source
    m, _, epoch = managed(source, slot=slot)
    assert m.run_gamma()['counts']['0x42be40'] == 1
    m.run_colour()
    m.call('nl_dispatch_end', epoch)
    custom = bytes(m.u.mem_read(INNER_BANK, INNER_BYTES))
    assert struct.unpack('<5I', m.u.mem_read(0x111D80+92,20)) == (1,1,0,1,1)
    # Explicit component API boundaries, not an automatic recovery scheduler.
    assert m.call(bundle.images['commit'].entries['nc_discard'], epoch) == 1
    assert m.call('nl_retire', epoch) == 1
    restored_epoch = m.admit()
    assert restored_epoch == epoch+1 and m.state()['native_only'] == 1
    assert m.call(bundle.images['commit'].entries['nc_begin'], 0x173DD98,
                  restored_epoch, slot, SNAPSHOT, count=12000000) == 4
    gamma = m.run_gamma()
    m.run_colour()
    m.call('nl_dispatch_end', restored_epoch)
    assert gamma['counts']['0x42be40'] == 1
    assert struct.unpack('<5I', m.u.mem_read(0x111D80+92,20)) == (6,6,0,6,6)
    assert m.state()['gamma'] == m.state()['colour'] == 4
    assert m.gamma_selector() == m.selector() == 0
    restored = bytes(m.u.mem_read(INNER_BANK, INNER_BYTES))
    oracle, _ = fixture(cp, bundle.images['lifecycle'], slot=slot)
    # Match the original algorithm's transition history: it first generated
    # a valid legacy residual, then receives an absent A7L6 input. The real
    # lifecycle holds its selectors just as in the candidate, but none of the
    # custom Gamma/CC1/matrix/residual consumers are installed in this oracle.
    # A cold-native oracle differs in real residual enable/cache metadata and
    # must not be made equivalent by masking those output fields.
    oracle_epoch = oracle.admit()
    assert oracle.run_gamma()['counts']['0x42be40'] == 1
    native_gamma = bytes(oracle.u.mem_read(INNER_BANK, INNER_BYTES))
    oracle.run_colour()
    oracle.call('nl_dispatch_end', oracle_epoch)
    assert oracle.call('nl_retire', oracle_epoch) == 1
    oracle.u.mem_write(0x110000, bytes(7322))
    assert oracle.admit() == oracle_epoch+1
    oracle.run_gamma()
    oracle.run_colour()
    assert restored != custom
    assert restored == native_gamma
    differences = [(hex(i), actual, expected) for i,(actual,expected)
                   in enumerate(zip(m.bank(1), oracle.bank(1))) if actual != expected]
    assert not differences, differences


def test_never_admitted_native_route_preserves_unchanged_token_cache(source):
    cp, bundle, _ = source
    m, _ = fixture(cp, bundle.images['lifecycle'], fragments=bundle.fragments)
    m.set_inner_producer_input(0, 1)
    gamma = m.run_gamma()
    assert gamma['counts']['0x351780'] == 1
    assert gamma['counts'].get('0x42be40', 0) == 0
    assert m.state()['epoch'] == m.state()['serial'] == 0
    assert m.gamma_selector() == 1


def test_dirty_predicate_requires_actual_running_uncancelled_worker(source):
    m, bundle, epoch = managed(source)
    predicate = bundle.images['gamma_dirty'].entry
    inner = bundle.images['gamma_dirty'].inner_entry
    assert m.call(predicate, 0x2012838) == m.call(inner, 0x206E344) == 0
    m.enqueue(0)
    assert m.state()['gamma'] == 2
    assert m.call(predicate, 0x2012838) == 0
    assert m.receive(m.records[-1], pause_at=0x351788)
    assert m.state()['gamma'] == 3
    assert m.call(predicate, 0x2012838) == m.call(inner, 0x206E344) == 1
    assert m.call(predicate, 0x201283C) == m.call(inner, 0x206E348) == 0
    assert m.call('nl_cancel', epoch) == 1
    assert m.call(predicate, 0x2012838) == m.call(inner, 0x206E344) == 0
    m.resume()
    assert m.gamma_counts.get('0x42be40', 0) == 0
    assert m.read32(0x111D80+104) == 0
    assert m.call(bundle.images['commit'].entries['nc_collector_mask'], 0) == 12


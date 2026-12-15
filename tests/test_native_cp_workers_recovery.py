"""Queued replacement after the original parent on isolated child transports."""
import os
from pathlib import Path
import pytest
from tools.native_recipe.cp_workers_recovery_probe import probe


@pytest.mark.parametrize('slot,available',[(0,1),(5,1),(0,0)])
def test_actual_replacement_workers_and_native_collection(slot,available):
    source=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not source:pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    report=probe(Path(source).read_bytes(),slot=slot,available=available)
    assert report['passed'] and report['requested_slot_preserved']
    assert report['replacement_stages']==[6,6,0,6 if available else 0,6]
    assert report['explicit_boundary_inputs']['full_parent_executed']
    assert not report['explicit_boundary_inputs']['parent_phase_authored']
    assert report['parent']['complete_parent_returned']
    assert report['parent']['final_marker']==249+slot
    assert report['parent']['marker_copies'][0]['slot_input']=='0x165a084'
    if not available:
        assert report['fresh_parent']['complete_parent_returned']
        assert report['fresh_stages']==[6,6,0,6,6]
        assert report['lifecycle']['source_serial']==2
    assert not report['complete_source_recovery_accepted']
    assert not report['shared_expanded_lut_isolation_proven']

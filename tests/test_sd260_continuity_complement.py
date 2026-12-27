"""Complement the first two-route matrix. Test *both* inputs on every slot."""
import gc
import json

import pytest

from sd260_continuity_start import baseline, inputs
from test_sd260_continuity_joint import (build_once, session, start, finish, check_outputs,
                                         recover_native, compact_expansion_oracle, ACKS, CONDITIONS)


@pytest.mark.parametrize('route', (1, 3))
@pytest.mark.parametrize('slot', (4, 0, 1, 2, 3, 5, None))
def test_other_parameter(build_once, baseline, inputs, slot, route, record_property):
    revoke = slot is None
    if revoke:
        slot = 4
    parameter = 0 if slot in (0,2,4) else 21
    ack = 'late' if revoke else ACKS[(slot+1)%3]
    j, report = start(build_once, baseline, inputs, route, slot, parameter, ack, cancel=revoke)
    try:
        if revoke:
            recover_native(j, report)
            assert report['retry_stages'] == [6,6,0,6,6] and report['stale_callbacks'] == 2
            assert report['native_retry_epoch'] == 2
        else:
            assert report['initial_stages'] == [1,1,0,1,1]
            result = check_outputs(j, report, inputs[0])
            assert result['matrix_and_cc1_in_full_colour_bank']
            assert [result[k+'_bytes'] for k in ('gamma','colour','expanded','sealed')] == [
                2708,6652,1620,1620]
        received = finish(build_once[0], j, report, 'stable' if revoke else CONDITIONS[slot],
                          2 if revoke else 1, bool(slot%2))
        assert received['application_sends'] == 16 + (route==1) + 5*revoke
        assert received['native_only'] is revoke
        expected = j.native if revoke else j.grids[slot]
        assert j.frames[-1][2] == compact_expansion_oracle(j.cp, expected)
        if not revoke:
            assert received['frame_sha256'] == result['expanded_sha256']
        else:
            assert j.frames[-1][2] != compact_expansion_oracle(j.cp, j.grids[slot])
        record_property('continuity_job', json.dumps(received, sort_keys=True))
    finally:
        del j
        gc.collect()

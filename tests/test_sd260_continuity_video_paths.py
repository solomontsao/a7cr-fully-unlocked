"""Compare task-99 control paths only. No CP image or code bytes are exported."""
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

import sd260_continuity_start as start
from test_sd260_continuity_video_timer import timer_inputs
from tools.native_recipe.continuity_video_queue34 import SAMPLES


@pytest.mark.skipif(not all(os.environ.get(k) for k in (
    'A7CR_NATIVE_CP_SOURCE', 'A7CR_NATIVE_N15_SOURCE', 'A7CR_ROUTE1_PARAMETER_ARCHIVE',
    'A7CR_CONTROL_270_CP')), reason='offline CP control files and ordinary parameter fixtures required')
def test_drive_segments_by_build(timer_inputs, record_property):
    session, built, pair, fs = timer_inputs
    app, header = start.make_case(session, fs, pair, built, 'activate', sdk=True)
    images = {
        'control-253': session.cp,
        'control-270': Path(os.environ['A7CR_CONTROL_270_CP']).read_bytes(),
        'joint-260': bytes(app.files[start.CP].data),
    }
    sources = {k: sha256(v).hexdigest() for k, v in images.items()}
    assert sources == {k: SAMPLES[k][1] for k in images}
    assert sources['joint-260'] == header['cp_sha256']
    slices = {}
    for label, begin, end in (
        ('producer', 0x3BC46E, 0x3BC53C), ('reader', 0x3BC65C, 0x3BC6D0),
        ('submit', 0x51013C, 0x51016C), ('receive', 0x510272, 0x5102B8),
        ('task147', 0xEB25D0, 0xEB25F8), ('task99', 0xEB1E50, 0xEB1E78),
    ):
        parts = [v[begin-0x108000:end-0x108000] for v in images.values()]
        assert len(parts[0]) == end-begin and parts[0] == parts[1] == parts[2]
        slices[label] = [begin, end, sha256(parts[0]).hexdigest()]
    record_property('continuity_paths', json.dumps(dict(
        sources=sources, slices=slices, equal=True, cp_execution=False, camera_io=False,
        natural_overlap_proven=False, installable=False, synthetic_capability=True,
    ), sort_keys=True))

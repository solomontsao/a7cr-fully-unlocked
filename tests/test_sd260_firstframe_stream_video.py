"""Observe software delivery in the local R2 colour fixture only."""
from copy import deepcopy
import json
from unittest.mock import patch
import pytest

from sd260_guard_support import KEY
from sd260_handoff import SUCCESS
from sd260_boot_support import baseline
from sd260_firstframe_stream import build, sample, SingleDrive
from test_sd260_integrated import inputs, session
from test_sd_native_transaction import durable, CP
from sd260_session import sha
from tools.native_recipe import firstframe_stream_video as video
import test_sd260_continuity_video as previous


@pytest.fixture(scope='module')
def activated(tmp_path_factory,baseline,inputs,session):
    source=deepcopy(baseline)
    source[CP].data=session.expected(inputs[1])
    expected=durable(baseline)
    m=SingleDrive(build(tmp_path_factory.mktemp('source')),source,inputs[0],expected,
                  media=sample(KEY))
    assert m.boot(0)['changed_targets']==1
    assert m.publish_result()[0]==SUCCESS and m.frozen.files==expected
    return m.code['sha256'],m.files[CP].data


@pytest.mark.parametrize("response",video.SCENARIOS)
def test_queued_software(session,activated,inputs,record_property,response):
    ap,cp=activated
    evidence=[]
    def capture(s, *,ready_input):
        external = s.u.context_save()
        initial=video.run_sender(s,ready_input=ready_input)
        evidence.append(video.inspect(s,response,external))
        return initial
    with patch.object(previous,'run_sender',capture):
        previous.test_native_notifications(session,inputs,cp,True,lambda *a:None)
    row,=evidence
    row.update(ap_sha256=ap,cp_sha256=sha(cp))
    record_property('firstframe_stream_video',json.dumps(row,sort_keys=True))

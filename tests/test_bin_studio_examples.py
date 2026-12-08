"""Distributed examples are original reproducible fixtures with known answers."""
from pathlib import Path
import numpy as np
import pytest
from bin_studio.conversion import load_profile,convert_file
from bin_studio.examples.generate import example_files
from bin_studio.project import Project
from tools.sd_lut.a7cr6 import A7CR6

EXAMPLES=Path(__file__).resolve().parents[1]/'bin_studio/examples'


def test_distributed_original_fixtures_match_generator():
    expected=example_files()
    assert set(expected)=={'identity.cube','mild-warm.cube','appearance-look-tone.dcp'}
    for filename,raw in expected.items():
        assert (EXAMPLES/filename).read_bytes()==raw


def test_example_cube_values_are_documented_and_identity_is_neutral():
    identity=load_profile(EXAMPLES/'identity.cube')
    points=np.array([[0,0,0],[.2,.4,.6],[1,1,1]])
    np.testing.assert_allclose(identity.renderer.sample(points),points,atol=1e-15)
    assert convert_file(identity).table==bytes(1215)
    mild=load_profile(EXAMPLES/'mild-warm.cube')
    np.testing.assert_allclose(mild.renderer.sample(points),
        [[.012,.004,.008],[.208,.400,.590],[.992,.994,.978]],atol=1e-12)


def test_example_dcp_contains_appearance_not_a_donor_sensor_profile():
    profile=load_profile(EXAMPLES/'appearance-look-tone.dcp')
    assert profile.metadata['applied_stages']==['ProfileLookTable','ProfileToneCurve']
    assert profile.metadata['look_dimensions']==[6,3,1]
    assert profile.metadata['tone_points']==3
    assert profile.metadata['ignored_calibration_tags']==[]
    assert profile.metadata['camera_model']=='' and profile.metadata['full_adobe_renderer'] is False
    # Pure gray stays neutral; the original fixture's tone midpoint is 0.53.
    np.testing.assert_allclose(profile.renderer.render_prophoto([[.5,.5,.5]]),[[.53]*3],atol=3e-8)
    np.testing.assert_allclose(profile.renderer.lookup([[0,1,.5]]),[[-2,1.04,1]],atol=5e-8)


@pytest.mark.parametrize('filename',['mild-warm.cube','appearance-look-tone.dcp'])
def test_nonzero_examples_fit_and_roundtrip_actual_export(filename,tmp_path):
    result=convert_file(EXAMPLES/filename)
    assert len(result.table)==1215 and any(result.table)
    assert result.report['metrics']['rgb_mae']<.01
    assert result.report['metrics']['rgb_mae']<result.report['no_effect_baseline']['rgb_mae']
    project=Project.new_neutral();project.apply_conversion(4,result,strength=.6)
    out=tmp_path/'A7CR6.BIN';project.export_bin(out)
    parsed=A7CR6.load(out)
    assert parsed.tables[4][0]==project.slots[4]['table']
    assert all(parsed.tables[i][0]==bytes(1215) for i in range(6) if i!=4)

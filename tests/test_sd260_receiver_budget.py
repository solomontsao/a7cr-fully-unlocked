"""Stdlib cost oracle compared to the formulas and extracted CLI."""
from pathlib import Path
import json
import subprocess
import sys
import pytest
from tools.native_recipe.receiver_budget import estimate

@pytest.mark.parametrize('policy,full,read,queries',[
    ('off',102,0,0),('observe',102,102,102),('reserve',24,24,102),('adaptive',30,6,78)])
def test_stable(policy,full,read,queries):
    r=estimate(policy)
    assert r['uploads']==full and r['readback_count']==r['completion_count']==read
    assert r['query_count']==queries and r['holds']==102-full
    assert r['total_bytes']==full*1620+read*1652+queries*60
    assert not r['camera_io'] and not r['skip_authorized']

@pytest.mark.parametrize('scenario',['every-loss','cpu-stale'])
def test_persistent_miss_stops_monitoring(scenario):
    r=estimate('adaptive',scenario)
    assert r['uploads']==102 and r['query_count']==r['readback_count']==12
    assert r['total_bytes']==185784 and r['saved_bytes']==-20544

@pytest.mark.parametrize('sessions,repeats',[(0,1),(True,1),(1,-1),(1001,1),(1,10001)])
def test_invalid_scope(sessions,repeats):
    with pytest.raises(ValueError):estimate(sessions=sessions,repeats=repeats)

def test_no_repeat_has_no_probe_cost():
    r=estimate(repeats=0)
    assert r['total_bytes']==r['baseline_bytes']==38880 and r['query_count']==0

def test_cli_and_default_does_not_enable_device(tmp_path):
    from tools.native_recipe import receiver_budget
    target=tmp_path/'预算 空间'
    target.mkdir()
    script=target/'receiver_budget.py'
    script.write_bytes(Path(receiver_budget.__file__).read_bytes())
    p=subprocess.run([sys.executable,'-I','-B','-S',str(script)],capture_output=True,cwd=target)
    assert p.returncode==0 and not p.stderr
    assert json.loads(p.stdout)==estimate()
    p=subprocess.run([sys.executable,'-I','-B','-S',str(script),'--sessions','0'],capture_output=True,cwd=target)
    assert p.returncode==2 and not json.loads(p.stdout)['skip_authorized']


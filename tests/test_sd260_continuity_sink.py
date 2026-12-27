"""Desktop C receiver tests. No camera, external service or device bindings."""
from pathlib import Path
import subprocess
import json
import pytest

from tools.native_recipe.continuity_sink_audit import SOURCES, check_output


@pytest.mark.parametrize('opt', ('O0','O2','Os'))
def test_receiver_events(opt, tmp_path, record_property):
    root=Path(__file__).resolve().parents[1]
    out=tmp_path/'sink-events'
    subprocess.run(['cc','-std=c11','-'+opt,'-Wall','-Wextra','-Werror','-pthread',
                    '-DCSINK_THREADS',*[str(root/k) for k in SOURCES if k.endswith('.c')],
                    '-o',str(out)],check=True)
    result=json.loads(subprocess.check_output([str(out)],timeout=45))
    assert check_output(result)['cancelled']==4
    record_property('continuity_sink',json.dumps({opt:result},sort_keys=True))

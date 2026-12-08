"""One worker/core build per pytest session, including Windows loaded DLLs."""
import os
from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


@pytest.fixture(scope='session')
def compiled(tmp_path_factory):
    from tools.sd_lut.runtime.build import build
    from tools.sd_lut.runtime.oracle import Core
    # A module importing another module's fixture creates another FixtureDef.
    # On Windows that could rebuild a DLL still held by ctypes in this process.
    # The single conftest definition shares both the build and its library.
    configured=os.environ.get('A7CR_RUNTIME_BUILD')
    out=Path(configured) if configured else tmp_path_factory.mktemp('runtime-build')
    elf,library,report=build(out)
    return elf,Core(library),report

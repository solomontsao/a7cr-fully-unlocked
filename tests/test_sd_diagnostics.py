"""Actual worker stage records and injected diagnostic failures, without I/O."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from verify_sd_diagnostics import exercise,CASE_NAMES
from test_sd_runtime import compiled,synthetic
from tools.sd_lut.runtime.emulate import elf_languages

def test_executable_diagnostic_cases(compiled):
    elf,core,_=compiled;_,files=synthetic(elf_languages(elf))
    cases=exercise(elf,files,core,accelerate_crc=False)
    assert len(cases)==len(CASE_NAMES) and all(c['ok'] for c in cases)

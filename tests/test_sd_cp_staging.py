"""CP stage/back live under /usr; ordinary CP file durability stays required."""
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from verify_sd_cp_staging import exercise
from tools.sd_lut.runtime.emulate import elf_languages
from test_sd_runtime import synthetic


def test_cp_staging_and_directory_capabilities(compiled):
    elf,core,_=compiled;_,files=synthetic(elf_languages(elf))
    cases=exercise(elf,files,core)
    assert len(cases)==37 and all(case['ok'] for case in cases)
    legacy=[case for case in cases if case['name'].startswith('legacy251_')]
    assert len(legacy)==6
    assert all(case['result']['status']==-147 and case['diagnostic']['failure_target']==70 for case in legacy)
    fixed=[case for case in cases if case['name'].startswith(('v6_','v7_'))]
    assert len(fixed)==18 and all(case['cp_directory_calls']==0 for case in fixed)

"""Bidirectional recovery uses original published ELF, never a rebuilt substitute."""
from pathlib import Path
import pytest
from scripts.verify_sd_historical_253 import HISTORICAL,case_specs,execute_case,legacy_binding
from tools.sd_lut.runtime.emulate import elf_languages
from test_sd_runtime import synthetic

SPECS=[(v,s) for v in HISTORICAL for s in case_specs(v)]

@pytest.mark.parametrize('version,spec',SPECS,ids=[s[0] for _,s in SPECS])
def test_published_workers_recover_interrupted_transactions(compiled,version,spec):
    worker,_,_=compiled
    _,files=synthetic(elf_languages(worker))
    result=execute_case(spec,files,worker,version=version)
    assert result['cut_fired_once'] and result['all_71_targets_byte_exact']
    assert result['recovery_without_SD_or_BIN'] and result['no_transaction_sidecars_remain']
    assert result['result']['status']==-130

@pytest.mark.parametrize('version',HISTORICAL)
def test_current_compilation_cannot_substitute_archived_worker(compiled,version):
    with pytest.raises(ValueError,match='exact archived historical ELF'):
        legacy_binding(version,Path(compiled[0]))

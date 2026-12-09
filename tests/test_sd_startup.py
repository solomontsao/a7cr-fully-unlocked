"""Retry, missing-parent and pre-stage diagnostics run actual compiled ARM64."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from verify_sd_startup import exercise
from tools.sd_lut.runtime.emulate import Machine,elf_languages
from test_sd_runtime import synthetic,changed_bin,raw


def test_bounded_worker_startup_and_early_diagnostics(compiled):
    elf,core,_=compiled
    _,files=synthetic(elf_languages(elf))
    cases=exercise(elf,files,core)
    # Independent acceptance count, in addition to the verifier's named set.
    assert len(cases)==32 and all(case['ok'] for case in cases)


def test_short_diagnostic_writes_have_a_total_attempt_bound(compiled):
    elf,core,_=compiled;names,files=synthetic(elf_languages(elf));data=changed_bin(7)
    path='/tmp/a7cr.sd-diagnostic'
    def short_write(m,e):
        if e['op']=='write' and e['path']==path:return 1
    machine=Machine(elf,names,files,data,fault=short_write)
    assert machine.run()['status']==0
    opens=[e for e in machine.events if e['op']=='open' and e['path']==path]
    writes=[e for e in machine.events if e['op']=='write' and e['path']==path]
    assert len(writes)==4*len(opens) and len(machine.files[path].data)==4
    assert all(e['flags']&0x800 for e in opens)
    assert not [e for e in machine.events if e['op']=='fsync' and e['path'].startswith('/tmp/')]
    assert raw(machine.files,files)=={p:core.transform(p,f.data,data) for p,f in files.items()}

"""The release startup verifier exercises real code, rather than only receipts."""
from scripts.verify_sd_startup_252 import CASE_NAMES, exercise
from test_sd_runtime import synthetic
from tools.sd_lut.runtime.emulate import elf_languages


def test_release_factory_verifier_executes_all_34_named_cases(compiled):
    elf = compiled[0]
    _, files = synthetic(elf_languages(elf))
    rows = exercise(elf, files, accelerate_crc=False)
    assert len(rows) == 34 and {r['name'] for r in rows} == CASE_NAMES
    assert all(row['ok'] and row['registers_preserved'] for row in rows)
    assert sum(row['worker_handoff'] for row in rows) == 6

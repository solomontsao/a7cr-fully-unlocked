"""Actual historical/current workers, including bidirectional power-cut recovery."""
from pathlib import Path
import pytest
from scripts.verify_sd_250_251_compatibility import CASES, execute_case, legacy_binding
from tools.sd_lut.runtime.emulate import elf_languages
from test_sd_runtime import compiled, synthetic


@pytest.mark.parametrize("spec", CASES, ids=[s[0] for s in CASES])
def test_published_250_current_251_journal_recovery(compiled, spec):
    worker, _, _ = compiled
    _, files = synthetic(elf_languages(worker))
    result = execute_case(spec, files, worker)
    assert result["cut_fired_once"] and result["all_71_targets_byte_exact"]
    assert result["recovery_without_SD_or_BIN"] and result["result"]["status"] == -130


def test_current_compilation_cannot_replace_archived_250(compiled):
    worker, _, _ = compiled
    with pytest.raises(ValueError, match="archived 2.50"):
        legacy_binding(Path(worker))

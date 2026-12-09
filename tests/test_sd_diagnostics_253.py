"""2.53 reuses the strict existing wire schemas, with a distinct identity."""
import pytest

from test_sd_diagnostics_format import patched, record as legacy
from test_sd_diagnostics_252 import vector, waiting
from test_sd_startup_format import record as startup
from tools.sd_lut import diagnostics as d, startup_diagnostics as s


@pytest.mark.parametrize('factory', [vector, waiting])
def test_worker253_changes_identity_only(factory):
    old = d.parse(factory())
    new = d.parse(patched(factory(), (16, 'I', 0x253)))
    assert new['firmware_version'] == '2.53' and new['firmware_bcd'] == '0x00000253'
    for key in old.keys() - {'record_sha256', 'firmware_version', 'firmware_bcd'}:
        assert new[key] == old[key], key


def test_startup253_changes_identity_only():
    old, new = s.parse(startup()), s.parse(startup((16, 'I', 0x253)))
    assert new['firmware_version'] == '2.53' and new['firmware_bcd'] == '0x00000253'
    for key in old.keys() - {'record_sha256', 'firmware_version', 'firmware_bcd'}:
        assert new[key] == old[key], key


@pytest.mark.parametrize('version', [0, 0x250, 0x254, 0x25a, 0x1253, 0xffffffff])
def test_unknown_versions_fail_even_with_correct_crc(version):
    with pytest.raises(d.DiagnosticError):
        d.parse(patched(vector(), (16, 'I', version)))
    with pytest.raises(d.DiagnosticError):
        s.parse(startup((16, 'I', version)))


def test_253_cannot_claim_legacy_schema():
    with pytest.raises(d.DiagnosticError):
        d.parse(patched(legacy(), (16, 'I', 0x253)))

"""Direct C11 desktop bridge checks. Every probe owns a fresh process."""
import ctypes
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zlib

from tests import sd260_firstframe_relay as relay
from tools.native_recipe import firstframe_planes as planes
from tools.sd_lut import native_bin


ROOT = Path(__file__).resolve().parents[1]


def _synthetic_envelope(template, raw):
    """Bind a local variant, never a new observation of a loaded manifest."""
    identity = relay._words(zlib.crc32(raw), len(raw)) + sha256(raw).digest()
    witness = template[:16] + raw[:64] + identity + template[120:]
    head = relay._words(0x324F4843, 2688) + witness
    return head + relay._words(zlib.crc32(head)), witness


def _mask(raw, bits):
    # Recompute both outer checksums so a bad mask cannot be rejected merely
    # because its original checksum was stale.
    data = bytearray(raw)
    data[52:56] = relay._words(bits)
    data[64:96] = bytes(32)
    data[64:96] = sha256(data[:24] + bytes(4) + data[28:]).digest()
    return bytes(data)


def _probe(library, case, slot, fault):
    """Return the first operation refused by C, or zero after both reads."""
    port = relay.Bridge(library)
    raw = relay.inputs(case)
    key, offer, witness, selection = relay.envelopes(raw, case, slot)
    mode = 1 if case == "activate" else 2
    if fault in ("mixed", "residual-only"):
        active = native_bin.NativeBIN.parse(relay.inputs("activate"))
        empty = native_bin.NativeBIN.parse(relay.inputs("neutralize"))
        if fault == "mixed":
            # Only slot six is authored and even that slot has a zero grid.
            records = [None] * 5 + [active.native_recipes[5]]
            raw = native_bin.build(empty.legacy.raw, records, native_contract=2)
            mode = 1 if slot == 6 else 2
        else:
            raw = native_bin.build(active.legacy.raw, [None] * 6, native_contract=2)
            mode = 2
        offer, witness = _synthetic_envelope(witness, raw)
    elif fault in ("missing-bit", "extra-bit", "high-bit"):
        # Even a matching declared mode must not excuse a missing record,
        # a nonempty record in a clear slot or a seventh mask bit.
        if fault == "missing-bit":
            # Zero all residuals. Only the nonempty native record can
            # distinguish this clear claim from an actual clear.
            empty = native_bin.NativeBIN.parse(relay.inputs("neutralize"))
            records = native_bin.NativeBIN.parse(raw).native_recipes
            raw = native_bin.build(empty.legacy.raw, records, native_contract=2)
        bit = 1 << (slot - 1)
        bits = {"missing-bit": 63 ^ bit, "extra-bit": bit, "high-bit": 127}[fault]
        raw = _mask(raw, bits)
        mode = 1 if bits & bit else 2
        offer, witness = _synthetic_envelope(witness, raw)
    elif fault == "mode":
        mode = 3 - mode
    elif fault.startswith("marker-"):
        key = key[:-4] + relay._words(int(fault.split("-")[1]))
    elif fault == "header":
        witness = relay._flip(witness, 16 + 52)
    elif fault == "crc":
        raw = relay._flip(raw, len(raw) - 1)
    elif fault == "short":
        raw = raw[:-1]
    elif fault == "long":
        raw += b"\0"
    elif fault == "selector":
        selection = selection[:8] + relay._words(248 + slot % 6 + 1)
    elif fault == "serial":
        selection = relay._flip(selection, 4)

    def send(op, body=b"", expected=b""):
        # Use the actual C result, including malformed extents. In particular,
        # Python's normal Bridge length check must not satisfy a negative test.
        out = ctypes.create_string_buffer(relay.LIMIT)
        count = port.call(op, body, len(body), out, len(out))
        if count == -1:
            if port.call(13, b"", 0, out, len(out)) != -1:
                raise AssertionError("software receipt after a refused operation")
            return False
        if count != len(expected) or out.raw[:count] != expected:
            raise AssertionError(f"unexpected native output from operation {op}")
        return True

    ready = key + relay._words(0x32594452, len(offer), 0, 0)
    if not send(3, key + witness + relay._words(mode) + raw, ready):
        return 3
    if not send(4, offer):
        return 4
    if not send(5, selection):
        return 5

    source = slot % 6 + 1 if fault == "other-slot" else slot
    _, staged = planes.project(raw, source)
    _, reference = planes.independent(raw, source)
    if fault.startswith("byte-"):
        # Both submitted copies agree with each other but not the selected BIN.
        offset = int(fault.split("-")[1])
        staged = relay._flip(staged, offset)
        reference = relay._flip(reference, offset)
    if staged != reference:
        raise AssertionError("inconsistent test fixture")
    start = 0
    for op, size in enumerate(relay.SHAPES, 6):
        if not send(op, staged[start:start + size]):
            return op
        start += size
    if not send(10, reference):
        return 10
    expected = reference + reference[-1620:] if mode == 1 else bytes(planes.SIZE)
    for op in (11, 12):
        if not send(op, expected=expected):
            return op
    done = key + relay._words(0x32474D49, 0) + offer[-4:] + relay._words(1)
    return 0 if send(13, expected=done) else 13


class DesktopBinding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="sd260 binding ")
        cls.addClassCleanup(tmp.cleanup)
        cls.library = relay.build(Path(tmp.name))

    def probe(self, case, slot, fault, expected):
        # Only the subprocess loads the DLL, so Windows can delete it when
        # the suite ends. Never reuse a terminal or half-completed C session.
        with self.subTest(case=case, slot=slot, fault=fault):
            run = subprocess.run(
                [sys.executable, "-B", "-S", "-X", "utf8", "-m",
                 "tests.test_sd260_firstframe_binding", "--probe",
                 self.library, case, str(slot), fault],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=45,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout.strip(), str(expected))

    def test_full_reset_and_sparse_mask_controls(self):
        for case in ("activate", "neutralize"):
            for slot in (1, 5, 6):
                self.probe(case, slot, "valid", 0)
        for slot in (1, 6):
            self.probe("neutralize", slot, "mixed", 0)

    def test_declaration_and_mask_must_match_record_and_residual(self):
        for case in ("activate", "neutralize"):
            self.probe(case, 5, "mode", 3)
        for fault in ("missing-bit", "high-bit"):
            self.probe("activate", 5, fault, 3)
        for fault in ("extra-bit", "residual-only"):
            self.probe("neutralize", 5, fault, 3)

    def test_extent_crc_header_and_marker_checked_before_ready(self):
        for fault in ("short", "long", "crc", "header", "marker-0", "marker-248",
                      "marker-255", "marker-4294967295"):
            self.probe("activate", 5, fault, 3)

    def test_mismatched_selection_and_serial(self):
        for fault in ("selector", "serial"):
            self.probe("activate", 5, fault, 5)

    def test_consistent_wrong_slot_or_changed_bytes_fail_publication(self):
        self.probe("activate", 5, "other-slot", 10)
        for index in (0, 55, 56, 7279, 7280, 7855, 7856, 7903, 7904, 9523):
            self.probe("activate", 5, f"byte-{index}", 10)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--probe"]:
        print(_probe(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]))
    else:
        unittest.main()

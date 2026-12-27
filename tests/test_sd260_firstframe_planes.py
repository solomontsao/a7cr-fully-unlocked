"""Standard-library tests of the host-side R2 authored input comparison."""
import copy
import hashlib
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from tools.native_recipe import firstframe_colour, firstframe_planes as planes, schema
from tools.sd_lut import a7cr6, native_bin


SAMPLES = Path(__file__).resolve().parents[1] / "docs/examples/sd260"
PROJECTIONS = (
    "05a9b5ec68f4d845bb4b2b54b8e7e82231759dc8b558a185499aa06642f7c878",
    "a69e09e5e9d6f8023fa9b8849d58bc1cffbe0dea69a58fd299197bcae204a5f6",
    "5b12618262ab37c7224ca89852cea556b980e873eadd9abed698d040c7d930af",
    "d2674d3b0d39a4c4ea9abc43f56216e3d2c329801f3f32dbb080fd7e654757b4",
    "c7e95ac929d50480c790dd0ba6d7a3ea25e8666452f4825c0140765b40b003b4",
    "84f7cb0c38600d45b54bc9fc4e891b9e5975dc361a8b18238439ecadb1447fcb",
)


def with_digest(raw, start, replacement):
    """Exercise structural validation even when a new digest matches."""
    saved = bytearray(raw)
    saved[start:start + len(replacement)] = replacement
    saved[64:96] = bytes(32)
    saved[64:96] = hashlib.sha256(saved[:24] + bytes(4) + saved[28:]).digest()
    return bytes(saved)


class Planes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (SAMPLES / "A7CR6.BIN").read_bytes()
        cls.reset = (SAMPLES / "six-reset-r2.BIN").read_bytes()
        cls.package = native_bin.NativeBIN.parse(cls.raw)

    def compare(self, raw, slot):
        result = planes.project(raw, slot)
        self.assertEqual(result, planes.independent(raw, slot))
        self.assertIs(type(result[1]), bytes)
        return result

    def reject(self, raw, slot=1, message="."):
        for reader in (planes.project, planes.independent):
            with self.subTest(reader=reader.__name__), self.assertRaisesRegex(ValueError, message):
                reader(raw, slot)

    def test_real_samples_all_slots(self):
        for slot, digest in enumerate(PROJECTIONS, 1):
            with self.subTest(slot=slot):
                tag, data = self.compare(self.raw, slot)
                self.assertEqual((tag, len(data)), (1, 9524))
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
                self.assertEqual(struct.unpack_from("<14I", data), (0,) * 6 + (1,) * 7 + (2,))
                self.assertEqual(self.compare(self.reset, slot), (2, b""))

    def test_independent_avoids_primary_parser_and_expander(self):
        with patch.object(native_bin.NativeBIN, "parse", side_effect=AssertionError), \
                patch.object(firstframe_colour, "expand", side_effect=AssertionError), \
                patch.object(firstframe_colour, "permutation", side_effect=AssertionError):
            mode, data = planes.independent(self.raw, 5)
            self.assertEqual(mode, 1)
            self.assertEqual(hashlib.sha256(data).hexdigest(), PROJECTIONS[4])

    def test_move_unique_authored_values_and_grid_together(self):
        # The shipped slots share one native recipe. Mark all 14 endpoints
        # and the ends of both signed arrays to expose off-by-one selection.
        recipes = copy.deepcopy(self.package.native_recipes)
        for n, recipe in enumerate(recipes, 1):
            for curve in recipe["gamma"]:
                curve["y"][-1] += n
            recipe["matrix"][0][0][0] = -300 - n
            recipe["matrix"][-1][-1][-1] = 300 + n
            recipe["cc1"][0][0] = -700 - n
            recipe["cc1"][-1][-1] = 1023 - n
        slots = self.package.legacy.to_slots()
        order = (4, 5, 0, 2, 1, 3)
        moved = native_bin.build(
            a7cr6.build([slots[i] for i in order], format_version=7),
            [recipes[i] for i in order], native_contract=2,
        )
        for slot, source in enumerate(order, 1):
            tag, data = self.compare(moved, slot)
            self.assertEqual(tag, 1)
            for k, curve in enumerate(recipes[source]["gamma"]):
                self.assertEqual(struct.unpack_from("<129I", data, 56 + k * 516), tuple(curve["y"]))
            n = source + 1
            for offset, value in ((7280, -300 - n), (7854, 300 + n),
                                  (7856, -700 - n), (7902, 1023 - n)):
                self.assertEqual(struct.unpack_from("<h", data, offset), (value,))
            self.assertEqual(data[7904:], planes.project(self.raw, n)[1][7904:])

    def test_parity_boundaries_signed_limits_and_unused_bits(self):
        # Source node and expected packed index at the start of each parity
        # block, with an additional last node in the first and last blocks.
        points = ((0, 0), (404, 74), (1, 75), (9, 135), (10, 195),
                  (81, 243), (82, 293), (90, 333), (91, 373), (313, 404))
        rgb = [[0] * 405 for _ in range(3)]
        expected = [0] * 405
        for k, (src, dest) in enumerate(points):
            rgb[0][src], rgb[1][src], rgb[2][src] = -64 + k, 63 - k, -1 - k
            expected[dest] = ((64 + k) << 22) | ((63 - k) << 12) | ((127 - k) << 2)
        slots = self.package.legacy.to_slots()
        slots[5]["table"] = a7cr6.table_encode(rgb)
        raw = native_bin.build(a7cr6.build(slots, format_version=7),
                               self.package.native_recipes, native_contract=2)
        tag, data = self.compare(raw, 6)
        self.assertEqual(tag, 1)
        self.assertEqual(data[7904:], struct.pack("<405I", *expected))

    def test_reset_and_residual_only_are_distinct_per_slot(self):
        recipes = list(self.package.native_recipes)
        recipes[1] = recipes[4] = None
        slots = self.package.legacy.to_slots()
        slots[0]["table"] = slots[4]["table"] = bytes(1215)
        # Preserve just the very last coefficient in the residual-only slot.
        slots[1]["table"] = bytes(1214) + b"\xff"
        raw = native_bin.build(a7cr6.build(slots, format_version=7), recipes, native_contract=2)
        self.assertEqual(native_bin.NativeBIN.parse(raw).active_mask, 0b101101)
        tag, data = self.compare(raw, 1)
        self.assertEqual((tag, len(data), data[7904:]), (1, 9524, bytes(1620)))
        self.reject(raw, 2, "residual-only")
        self.assertEqual(self.compare(raw, 5), (2, b""))
        self.assertEqual(self.compare(raw, 6), planes.project(self.raw, 6))

    def test_invalid_slot_type_extent_and_digest(self):
        for slot in (True, False, None, 0, -1, 7, 1.0, "1"):
            with self.subTest(slot=slot):
                self.reject(self.raw, slot)
        for value in (None, bytearray(self.raw), memoryview(self.raw), b"",
                      self.raw[:-1], self.raw + b"\0", self.raw[:-1] + b"\x01"):
            self.reject(value)
        self.reject(self.raw[:64] + bytes(32) + self.raw[96:])

    def test_wrong_formats_including_reset_only(self):
        inner = self.package.legacy
        self.reject(a7cr6.build(inner.to_slots(), format_version=6))
        self.reject(inner.raw)
        empty = native_bin.NativeBIN.parse(self.reset)
        for rev in (1, 3):
            with self.subTest(revision=rev):
                self.reject(native_bin.build(inner.raw, [schema.neutral_recipe(contract=rev)] * 6,
                                             native_contract=rev))
                self.reject(native_bin.build(empty.legacy.raw, [None] * 6, native_contract=rev))

    def test_damaged_unselected_slots_and_recomputed_digest(self):
        last = 136156 + 5 * 9216
        for start, replacement in (
            (24, bytes(4)), (52, bytes([31])), (52, bytes([127])),
            (56, b"\x01"), (96, b"\x01"), (136154, b"\x01"),
            (128 + 64 + 5 * 1215, b"\x40"), (last, bytes(9216)),
            (last, schema.encode_recipe(schema.neutral_recipe(contract=1))),
            (last + 768, b"\x01"), (last + 832, b"\x01"), (last + 9215, b"\x01"),
        ):
            with self.subTest(offset=start, count=len(replacement)):
                self.reject(with_digest(self.raw, start, replacement), 1)
        self.reject(with_digest(self.reset, 52, bytes([1])), 6)


if __name__ == "__main__":
    unittest.main()

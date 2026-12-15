# Portable native recipe revision 1 and v8 transport

This is the preserved revision-1 contract. Absolute revision 2 uses
different recipe, pack and capability identities; it is never inferred from
old bytes. See [the migration contract](../../docs/NATIVE-CONTRACT-MIGRATION.zh-CN.md)
for all three revisions, explicit conversion, reset-only envelopes and admission.

Revision 3 adds the explicit parameter-21 profile. Authored values retain
parameter 0 as their basis. When the native selector chooses 21, the consumer
checks Gamma domain 1 and the matrix and CC1 bank 1 reference. Rejection
invalidates the whole generation. The revision-3 consumer accepts revision 2
with its original eligibility rules. Revision 1 still needs explicit migration.
These are offline contracts. No released camera firmware loads v8.

The portable recipe describes authored values, not a CP memory image. The
camera consumer must verify the selected native matrix and chroma records
against the literal basis before enabling the recipe and its residual LUT.
The bundled basis is a snapshot dated 2026-11-21 20:44:59 +0800, not a live
camera reading. A mismatch requires the complete supported pipeline to fall
back; ignoring only one stage is not allowed.

`tools.native_recipe.schema` is the strict Python contract. Its JSON object
has exactly `schema`, `abi_sha256`, `parameter`, `domains`, `basis`, `gamma`,
`matrix`, and `cc1`. Unknown keys, booleans in integer fields, foreign ABI
hashes, invalid dimensions, and unrepresentable deltas are rejected.

- `parameter` is 0 and `domains` is `[0, 1]`. These are native selectors, not
  a claim of physical acceptance for every photo or video recording mode.
- `basis` has canonical lowercase `matrix_hex` (576 bytes), `cc1_hex`
  (64 bytes), and their concatenated SHA-256. It is explicit for every slot.
- `gamma` contains 14 records with `template_id` and all 129 native `y`
  ordinates. The local template pattern is six 0s, seven 1s, then 2. Values
  start at zero, are monotone, and lie in 0..0x3ffff. Point 128 is the explicit
  endpoint; compiling must also update native endpoint metadata. Axes and
  pointer-bearing metadata come from the verified A7CR ABI, never the package.
- `matrix` has 3 planes, 16 selectors, and 6 signed16 absolute coefficients.
  The difference from the basis must expand to nine signed16, zero-row-sum
  values. Native dynamic row sums remain the consumer's responsibility.
- `cc1` has three planes of eight absolute values. Angles are signed16;
  the last four gains are 0..1023. Differences from expanded basis values must
  be signed16. The two difference planes and user adjustments are distinct.

The codec uses a fixed 9,216-byte record, little endian:

| Offset | Bytes | Content |
| ---: | ---: | --- |
| 0 | 8 | `A7NRCP01` |
| 8 | 24 | version=1, size=9216, parameter=0, domain mask=3, Gamma count=14, zero |
| 32 | 32 | Exact ABI SHA-256 |
| 64 | 32 | Basis SHA-256 |
| 96 | 32 | Zero reserved |
| 128 | 576 | Literal matrix basis |
| 704 | 64 | Literal chroma basis |
| 768 | 56 | Fourteen uint32 template IDs |
| 824 | 8 | Zero alignment |
| 832 | 7,224 | Fourteen arrays of 129 uint32 Gamma ordinates |
| 8,056 | 576 | Absolute matrix coefficients, plane/selector/coefficient order |
| 8,632 | 48 | Absolute CC1 values, plane/channel order |
| 8,680 | 536 | Zero reserved |

An entirely zero record means **reset to native processing**, including when
switching back from a native package. It never means retain the preceding
package. No other disabled-record encoding is accepted.

`neutral_recipe(basis=None)` uses the declared basis and local Gamma values.
`blend_recipe(base, target, strength)` interpolates integers with nearest-even
rounding and validates the result; it is not a perceptual blend. Bases and
contexts must match. `scale_recipe(target, 0)` returns `None` for a complete
native reset, while strength 1 preserves the target exactly. Residual LUT
strength is a separate input that the editor must update in the same edit.

The v8 envelope (`tools.sd_lut.native_bin`) is exactly 191,452 bytes:

| Offset | Bytes | Content |
| ---: | ---: | --- |
| 0 | 24 | Existing `A7CR6` magic; version=8, slots=6, LUT bytes=1215, total size |
| 24 | 4 | CRC32 of bytes 0..23 |
| 28 | 28 | header size=128, inner offset=128, inner size=136026, native offset=136156, native bytes=55296, schema=1, active mask |
| 56 | 8 | Zero reserved |
| 64 | 32 | Whole-package SHA-256 |
| 96 | 32 | Zero reserved |
| 128 | 136,026 | Complete, independently valid v7 package |
| 136,154 | 2 | Zero alignment |
| 136,156 | 55,296 | Six portable records |

For whole-package SHA-256, zero the header CRC field and SHA field before
hashing the complete file. All remaining header, content, and padding bytes
are covered. This detects corruption; it is not an author signature.
The active mask must exactly match nonzero records. The C implementation in
`sync_native.c` enforces the same structural and numerical rules.

`NativeBIN.parse()` retains both `.legacy` and `.native_recipes`.
`build(legacy_v7, native_recipes)` requires all six explicit entries. The old
`A7CR6.parse()` remains v6/v7-only; it rejects v8 rather than discarding its
native half. A v6/v7 export of an active native project must be an explicit
reset operation or an error, never an implicit conversion.

Transport validation does not establish CP storage ownership, persistence,
runtime activation, memory availability, or color accuracy. Those are separate
backend and camera acceptance requirements.

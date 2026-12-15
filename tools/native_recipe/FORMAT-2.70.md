# A7CR 2.70 SD BIN v9

This is a new external format. It does not embed or accept a v6, v7 or v8 file.
The card filename remains `A7CR6.BIN`; the filename alone does not identify the
format. The 2.70 AP reader admits only the exact v9 identity and native contract
4 below. Historical tools must reject this file instead of importing only its
residual or icon portions.

The codec is [`native_bin_v9.py`](../sd_lut/native_bin_v9.py). The authoring application is
[`recipe_studio`](../../recipe_studio), not the archived BIN Studio format.
All integers are unsigned little endian unless stated otherwise. All offsets
in this document are file offsets, not camera addresses.

## Identity and layout

The complete file is exactly **190,684 bytes**. The native numerical record
layout is reused from the revision-3 schema, with a distinct revision-4 schema,
magic and ABI identity. A version-byte edit does not migrate an old package.

| Section | Offset | Bytes | Meaning |
| --- | ---: | ---: | --- |
| Header | 0 | 128 | Target, complete-file hash and fixed section directory |
| Slot directory | 128 | 384 | Six 64-byte records, ordered slot 1 through 6 |
| Native records | 512 | 55,296 | Six 9,216-byte complete records, or all-zero RESET records |
| Residual LUTs | 55,808 | 7,290 | Six canonical 1,215-byte residuals |
| Alignment | 63,098 | 2 | Zero |
| Icons | 63,100 | 127,584 | Six groups of four explicit views |

Header fields:

| Offset | Bytes | Required value |
| --- | ---: | --- |
| 0 | 8 | ASCII `A7CR270` followed by zero |
| 8 | 4 | Transport version `9` |
| 12 | 4 | Header length `128` |
| 16 | 4 | Complete file length `190684` |
| 20 | 4 | Slot count `6` |
| 24 | 4 | Firmware BCD `0x270` |
| 28 | 4 | Native contract `4` |
| 32 | 32 | Native ABI SHA-256 below |
| 64 | 32 | SHA-256 of the whole file with only these 32 bytes zeroed |
| 96 | 32 | Eight u32 values: `128, 64, 512, 9216, 55808, 1215, 63100, 127584` |

Native contract 4 uses:

- Schema: `a7cr-native-recipe/4`.
- Record magic: `A7NRCP04`.
- Compiled CP pack magic: `A7NRRUN4`.
- ABI SHA-256: `9086aa8ef4100edbf76036561ad1729ae9d09c45ff028d1ac170d6852a0ad291`.

The whole-file hash checks byte integrity; it is not an authorship signature.
The source/template constraints in [`schema.py`](schema.py)
and the exact source CP checks in [`cp_pack.py`](cp_pack.py)
remain required.

## Slots, names and images

Each directory record begins at `128 + 64 * (slot - 1)`:

| Relative offset | Bytes | Meaning |
| --- | ---: | --- |
| 0 | 4 | Slot index `1..6`, in physical order |
| 4 | 4 | Mode: `0` RESET, `1` NATIVE |
| 8 | 32 | Display name: 1–31 printable ASCII characters plus zero padding |
| 40 | 8 | Short code: 2–4 characters from `A..Z` and `0..9`, zero padded |
| 48 | 4 | Exact computed native-record offset |
| 52 | 4 | Exact computed residual offset |
| 56 | 4 | Exact computed icon-group offset |
| 60 | 4 | Zero |

Each icon group contains normal, selected, compact and portrait views in that
order. Their encoded lengths are `6308, 6308, 4324, 4324`, at relative offsets
`0, 6308, 12616, 16940`. The corresponding decoded rasters are
`5600, 5600, 3840, 3840` bytes. All 24 views are explicit and validated; the
reader does not synthesize missing compact views from old icons.

Recipe Studio generates all four views from each slot's short code. On-device
resource materialization copies the corresponding v9 payloads and six names
from the same accepted package. A hand-authored raster can still draw arbitrary
pixels; the binary parser does not perform optical character recognition.

## Complete recipe and reset semantics

A NATIVE slot must contain a complete revision-4 record and one canonical
residual LUT. A zero residual is valid and keeps the complete native recipe
active. Each record carries all 14 Gamma curves, matrix banks and CC1 values
defined by the native schema. Source references and immutable template fields
must satisfy that schema; they cannot be replaced with arbitrary camera data.

A RESET slot must have both its 9,216-byte record and its 1,215-byte residual
entirely zero. There is no residual-only mode. Signed seven-bit residual samples
use byte values `0..63` or `192..255`; noncanonical encodings are rejected.

The native consumers explicitly cover the existing validated parameter-0 and
parameter-21 paths. This does not imply that every camera mode has the same
native reference or that a zero residual gives factory rendering in every mode.
The supplied six-slot reference project is an authoring baseline, not six
independently fitted looks or a measurement of the camera's colour response.

## AP transaction and CP representation

The compiled CP representation remains a 70,272-byte pack with 9,728-byte
compiled records. Contract 4 requires `A7NRRUN4` and its exact ABI. The CP also
retains its internal A7L6 residual mirror for the original LUT transfer path.
That internal representation does not enable admission of an old external BIN.

The AP writes the 70 existing UI files and the complete CP input window as one
recoverable transaction. The CP window includes the mirror, padding and complete
native pack. Before reading a new SD package, the AP resolves a pre-existing
version-2 or version-3 transaction journal. Removing old BIN admission must not
strand a recovery journal from an earlier build.

New admission requires the paired revision-4 capability from the complete
linked CP candidate. The data-only pack compiler and AP worker build do not
prove that the CP consumers have been installed. The image assembly and
instruction verification reports must bind the actual complete candidate.

The 64-byte descriptor uses magic `A7NRAP04`, followed by six u32 values
`4, 0x8000, 0x13280, 0xA000, 0x11280, 1`, then the same 32-byte contract-4
ABI digest. The fields declare revision, CP snapshot offset and length, pack
offset and length, and supported flags. The descriptor itself is at CP file
offset `0x1B300`, outside the transaction window. Its presence alone cannot
establish that the producer, common commit, recovery and readers are connected.

[`cp_image_270.py`](cp_image_270.py) assembles the descriptor together with the
16 linked components, every caller/state fragment, the complete pack and the
internal residual mirror. It checks actual fragment membership and hashes
against the linked build report. Its report binds the exact source CP, package,
code and resulting image hashes. The on-disk transaction state starts cold:
successful validation, publication and startup receipts are not pre-populated.

`materialize_ui_270()` in
[`runtime/materialize_ui_270.py`](../sd_lut/runtime/materialize_ui_270.py) accepts the
complete pinned 2.53 UI source set and a strict v9 package. It returns 70 files
with unchanged lengths, permitted in-file write ranges and an identity report.
Only the 408 existing name fields and 24 allocated image payloads change. It
does not write an Ext2 image or allocate filesystem blocks.

## Python API and verification scope

```python
from tools.sd_lut.native_bin_v9 import NativeBIN9, build

doc = NativeBIN9.parse(package_bytes)
assert doc.format_version == 9 and doc.native_contract == 4
assert build(doc.to_slots(), doc.native_recipes) == doc.raw
# doc.residuals: six raw 1215-byte values
# doc.native_recipes: six complete dicts or None for RESET
# doc.icons: 24 explicit decoded/encoded view records
# doc.long_names, doc.short_codes, doc.modes: six values each
```

The format, C decoder/compiler and actual AArch64 filesystem transaction tests
are `tests/test_sd_270.py`. `tests/test_sd_270_image_transaction.py` additionally
uses the pinned real UI files and complete linked CP image, checks whole-file
identity after installation, and exercises RESET and interrupted transactions.
Those tests run in memory with modeled OS and SD services. They do not replace
physical startup, video, ISP output or power-loss acceptance on the camera.

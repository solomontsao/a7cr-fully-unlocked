# Absolute matrix and CC1 consumers

This component removes live matrix/chroma basis data from authored-output
reconstruction. It executes each original consumer once, preserves its actual
return and native output, then reconstructs every authored coefficient from
the admitted immutable record. It does not install a capability or attest a
complete worker, joint publication, ISP/DMA operation or camera result.

The [recorded instruction probe](instruction-probe.json) passes **596 distinct
cases**, including 54 live-bank event injections and all 12 original callsite
rewrites. No native consumer, `7515DA` adjustment helper or its callees is
stubbed. The acquire adapter compares an explicit per-call context, parameter,
stage and domain lease. It is a constructed component admission fixture, not
a callback that declares a complete update successful.

The only accepted original CP is 2.53, SHA-256:

```text
1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c
```

## Callable ABI and ownership

`build_absolute(cp, activation_callback, base=0x125000)` returns code bytes,
named entry addresses and clone/wrapper assembly. Native calls retain their
four register arguments:

| Entry | r0 | r1 | r2 | r3 | Output extent |
| --- | --- | --- | --- | --- | --- |
| matrix | output | selector | context | parameter | 54 bytes |
| primary_cc1 | output | parameter | context | originally unused | 48 bytes |
| secondary_cc1 | output | parameter | domain | context | 32 bytes |

Acquire is called as `(context, parameter, stage, domain)`, where stage is
1/2/3 in the order above. Matrix and primary pass domain `FFFFFFFF`; secondary
passes the original domain. It returns zero or a pointer to the following
16-byte, 32-bit ARM binding:

| Offset | Word | Owner's obligation |
| --- | --- | --- |
| 0 | compiled record pointer | A validated, immutable 9728-byte record using the existing CP-pack layout. Zero explicitly requests NATIVE_ONLY. |
| 4 | secondary tail pointer | An immutable 32-byte snapshot of native `1792960+F00`, containing two 16-byte domain rows. Required for authored secondary CC1. |
| 8 | result word pointer | An aligned owned word, initialized to zero by the generation owner. It may aggregate repeated calls of the same stage using the sticky rules below. |
| 12 | native backup pointer | Optional owned destination of exactly 54/48/32 bytes. Use separate destinations if multiple invocation backups must survive. Zero omits the backup. |

The binding, record and tail must remain valid and immutable for the entire
invocation. Output, backup, result, stack and admitted inputs must not alias.
The probe makes record, binding and tail pages read-only in Unicorn. Actual
CP lifetime and memory protection must be provided by the producer/installer.
The record's literal basis is used to decode its authored values; this does
not silently redefine the portable format's admission policy or replace full
package validation.

Acquire zero leaves native behaviour and does not report completion. Its
owner must record denied admission. A binding with a null/misaligned result
word also leaves native output untouched and cannot attest stage completion.

| Result | Meaning |
| --- | --- |
| 0 | Pending; owner has not observed a completed accepted invocation |
| 1 | Authored absolute output completed |
| 2 | Parameter outside the authored contract, or a native-only CC1 parameter that skips output |
| 3 | Unsupported secondary domain |
| 4 | The real primary native override branch ran; output remains native |
| 5 | Invalid authored binding/record/tail |
| 6 | Explicit native-only invocation returned after an original output-producing path |
| 7 | Candidate/native-only mode conflict on one result word |

Results 2–5 and 7 are sticky. A later 1 or 6 cannot erase them. Mixing 1 and 6
on one word produces 7. Updates use ARM atomic compare/exchange with acquire
and release ordering; there is no static result variable or BSS. The owner
must clear a word only when starting a new, nonoverlapping generation.

Native-only primary/secondary parameter 53 or greater than 56 does not count
as 6 because those original functions skip the output. Secondary domain >=2
also does not count as 6. Matrix always produces its 54 bytes, including its
native parameter/selector clamps. Primary and secondary need not both execute
in a colour generation; the producer must use actual observed paths rather
than require an invented fixed sequence of all three calls.

## How native behaviour is retained

Matrix calls original `7512AA`. Its coefficients cancel when summing each
native output row modulo 16 bits, leaving the three dynamic row sums that
the original body captured from `context[1]+1A0/1A2/1A4`. Rebuilding all 27
entries with these sums and the immutable authored coefficients removes any
dependence on the live bank values used during that native call. Selector
0..15 and the native out-of-range clamp are preserved.

Primary and secondary execute relocated copies of complete original bodies
`7514FC..7515DA` and `751854..75192E`. The original calls to `7515DA` execute
once. Immediately after those calls, two added load/store instructions copy
the real 16-byte adjustment array into the wrapper's owned stack. This covers
global adjustments, `context[2]` adjustments through real `771EC2`, and the
native disabled-adjustment flag. No second helper read or unowned memory
below a returned stack pointer is used.

The primary clone also records the actual override branch before `7515A2`.
If it ran, no authored reconstruction occurs. All original parameter branches,
domain errors, `755236` error writes and return values remain intact. Authored
primary rebuilds all three absolute planes with the captured adjustments;
secondary rebuilds its first eight values and copies the admitted private
tail row for the original domain.

The native output backup is copied **before** authored writes. It is the exact
output produced by that native invocation, including the native effects of a
bank event. The wrapper saves/restores the native r0 return even when it is a
native bank pointer or an error code. Caller r4–r11 and SP are preserved.

The wrapper reserves 88 bytes. The maximum observed combined wrapper,
consumer, adjustment and reconstruction stack depth is 152 bytes with the
probe's 8-byte acquire frame. A production acquire can require additional
stack and must be included in task-stack acceptance.

Native backups are component evidence and potential inputs to a wider staged
pipeline. They are **not** a collector rollback journal: known callers copy
and derive further fields from these stack outputs. Restoring these 54/48/32
bytes alone cannot undo those later derived fields.

## Source-pinned callsite integration

`caller_patches(cp, image)` returns only four-byte BL replacements at the
following original addresses; the report records exact before/after bytes:

| Component | Actual direct callers |
| --- | --- |
| matrix | `251C88`, `251DCE`, `750584` |
| primary CC1 | `23E5D2`, `23E9D4`, `23EFD0`, `251392`, `2514A6`, `74E748`, `75FD02` |
| secondary CC1 | `23E760`, `23F0CE` |

The original three native entries are unchanged, so a wrapper cannot recurse
through a redirected original entry. The complete CP was scanned for direct
Thumb branches to these targets: the twelve BLs above were the only matches,
and each was checked in surrounding native code. No even/Thumb entry address
occurs as a literal 32-bit word. This does not prove absence of every possible
computed indirect call. Other native contexts at these sites must be denied
by the producer's acquire function.

Clone relocation replaces internal branch targets with local labels and
retains the external native helper destinations. The bodies are completely
decoded; unexpected r10 use or PC-relative data/table branches are rejected.
r10 carries the owned capture pointer, is saved by the wrapper, and is unused
by both pinned CC1 bodies and their adjustment/error helpers. Capture inserts
preserve flags and use only scratch registers replaced before native use.

The current combined image is **1942 bytes**, `125000..125796`, with **0 BSS
bytes**, fitting the proposed `125000..126000` allocation. The installer must
place `image.code` and the twelve returned fragments together only after its
other integration gates pass. No capability descriptor or CP file is written
by this module.

## Actual lifecycle and commit binding

The separate [commit callsite probe](commit-callsite-probe.json) links the real
compiled lifecycle, package classifier, commit controller and absolute
consumers. It calls `nl_admit(request_id)`, then
`nc_begin(0x173DD98, epoch, slot, snapshot)`, including the real full-pack
validator. Absolute wrappers call the actual `nc_absolute_acquire` address
obtained from `build_commit`, never a successful-return substitute.

Its **44 distinct scenarios** are separate from the 596 component cases:
12 authored cases enter through every patched original BL; 24 exact native
fallback cases cover all twelve sites with a zero pack, plus each component
with invalid/reset/residual-only packages and lifecycle-native recovery;
seven admission rejections cover snapshot, marker, context, parameter,
cancellation, worker state and secondary domain; and one incomplete collector
case remains held. There are 50 actual acquire calls because four rejection
cases retry after repairing the inputs and the incomplete collector case
executes three components. Retries cannot resurrect a poisoned generation.

The binding result words are the actual commit-state status words at offsets
92/96/100. Native-only paths write 6 only after the original output-producing
path returns. Candidate paths write 1 from the real absolute reconstruction.
Even all three colour-component statuses equal to 1 leave Gamma/residual at
0 and `nc_collector_mask(0)` returns 12, retaining the original busy bits.
The maximum observed consumer stack remains 152 bytes with this actual
acquire implementation; this is not a full task stack measurement.

The fixture explicitly constructs the source graph and colour RUNNING state.
It does **not** run an asynchronous worker, final colour derivation, recovery
resubmission, collector publication or a hardware reader. No native worker
body is stubbed. These are admission-to-component integration cases, not a
claim that queue, source lifetime or shared publication has been closed.

## Evidence and reproduction

| Cases | Count |
| --- | ---: |
| Matrix: six records, selectors/clamps, dynamic sums including 16-bit wrap, compact/expanded native banks | 324 |
| Primary CC1: adjustment sources/extremes, bank clamps and inactive override combinations | 58 |
| Secondary CC1: adjustment sources/extremes, both domains and bank clamps | 72 |
| Exact native fallback, explicit native-only, invalid parameters/domains/bindings, override and zeroed pack | 69 |
| Complete global matrix/chroma bank overwrites at first read, mid-read or after native return | 54 |
| Sticky failure and candidate/native-only conflict | 7 |
| Actual rewritten BL callsites | 12 |
| **Distinct total** | **596** |

The 19 native-only cases are a subset of the fallback count. Six fallback
cases clear the entire native pack first. For race cases, authored results
match a frozen native-instruction oracle; backups match the original native
call under the same injected event. First/mid-read events demonstrably alter
the native output. Any live bank read after entry to absolute reconstruction
fails the probe. This proves the component's basis independence under the
enumerated mutations, not real-device scheduling or a frozen source graph.

From the repository root, use Python 3.12, pinned Zig 0.13.0, Unicorn 2.1.4,
Capstone 5.0.6 and pyelftools 0.32 (the runtime requirements):

```sh
export A7CR_NATIVE_CP_SOURCE=/path/to/pinned/cpapp-b.bin
python -m tools.native_recipe.cp_absolute_probe \
  --cp "$A7CR_NATIVE_CP_SOURCE" --json /tmp/absolute-probe.json
python -m tools.native_recipe.cp_absolute_commit_probe \
  --cp "$A7CR_NATIVE_CP_SOURCE" --json /tmp/absolute-commit-probe.json
python -m pytest -q tests/test_native_cp_absolute.py
```

No CP is included here. Do not use Python `-O`, which disables assertions.
The tests skip without the explicit CP path. No camera or physical SD access,
signed firmware, capability issuance or release publication occurs.

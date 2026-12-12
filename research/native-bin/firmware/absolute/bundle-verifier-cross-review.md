# Independent component bundle and verification-runner review

Reviewer: `native-runtime-independent-review`, 2026-12-12. Final source and
artifact hashes are recorded in
[bundle-verifier-cross-review.json](bundle-verifier-cross-review.json).

The final frozen sources pass **207 pytest cases, with zero failures, errors
or skips**, on Darwin arm64. The actual run observed all ten required test
modules, used the pinned Zig assembler, and verified that the source manifest
was unchanged through testing and final code generation. This supports the
documented offline component scope. It does not accept a capability descriptor,
installable CP/DAT, complete native worker or joint publication.

## Linkage, allocation and callback instructions

The [independent bundle probe](bundle-cross-probe-final.json) verifies all
seven emitted images are present byte-for-byte in the returned fragments.
The final bundle has **46 fragments and 10658 bytes of component code** within
the existing four-page `124000..128000` reservation. Lifecycle is 2792 bytes,
commit is 3154 bytes, and the 168-byte residual adapter starts at `127D00`.
There are no code or fragment overlaps, and no fragment modifies the old grid,
native pack or capability descriptor. The experimental parent-entry guard is
absent. The builder and its CLI return fragments/JSON, without writing a CP
image or DAT.

The probe decodes the actual emitted machine code to check policy → validator,
the three absolute acquire calls, Gamma acquire, and both residual callbacks.
It also checks the five compact direct BLs in the commit assembly wrappers
against the current linked entries. Those BLs preserve Thumb calling semantics
and do not change APSR; the collector mask hook retains its explicit APSR
save/restore. The final full test run executes the real Gamma wrappers and
collector-store flags tests, rather than treating assembly text as execution.

Eight deliberately malformed layouts are rejected: an incorrect whole-CP
hash, absent linked Gamma code, overlap, writes into capability/native/legacy
payloads, an out-of-file fragment and an out-of-window image. The malformed
fragment producers are explicit negative-test substitutions; they do not
replace or claim a native worker result.

The refreshed [actual-callsite report](commit-callsite-probe.json) retains
**44 scenarios and 50 actual acquire calls** against this final lifecycle and
commit code. Its `nc_absolute_acquire` address is `1271E8`; the callback is
resolved dynamically. Maximum observed consumer stack depth remains 152 bytes.
The source graph and colour RUNNING boundary remain explicitly constructed.

## A reproduced verifier defect was fixed

The first runner inherited `PYTEST_ADDOPTS`. Setting it to select only the
bundle layout test resulted in one executed case but still produced a success
receipt listing all ten requested modules. This was reproduced with the real
runner and is retained in
[verifier-selection-regression.json](verifier-selection-regression.json).

The corrected runner removes `PYTEST_ADDOPTS`, `PYTEST_PLUGINS` and
`PYTHONOPTIMIZE` from the child environment, disables external plugin autoload,
requires the exact set of ten JUnit module names and rejects any skip/error or
failure. It compares a source manifest before and after execution. That
manifest includes schema/assets, fixture data, the Thumb assembler, test files
and the workflow, in addition to the component sources. Its final layout
receipt also binds all seven emitted code hashes.

The final real run deliberately retained both a single-test selector and a
nonexistent plugin name in the parent environment. It still executed all
**207 cases in 117.76 seconds**, with all ten modules present. The recorded
verification, layout, JUnit and process output are copied unchanged under
[verifier-final](verifier-final/). The working tree was recorded as dirty;
the explicit file hashes identify the tested sources. This is a local arm64
verification, not a claim that remote Windows CI has already completed.

Seven separate [bookkeeping rejection controls](verifier-rejection-probe-v2.json)
test one module, a missing module, a skip, a nonzero child exit, missing XML,
zero tests and changed source manifests. Those controls deliberately substitute
malformed JUnit inputs and, for the manifest case, a non-runtime dummy layout.
They emit no success receipt and are not firmware instruction or stage tests.

An intermediate full run is also retained as a rejection, not a pass: while
the source was being edited, it reported 187 passes and 14 setup errors because
a 3136-byte commit image exceeded its then-current 3072-byte allocation. The
runner rejected it before the source-stability branch. The final allocation
was expanded within the same code page rather than dropping required memory
ordering checks. See
[verifier-intermediate-rejection.json](verifier-intermediate-rejection.json).

## Input, CI and documentation scope

The CP is checked by its complete SHA-256 before testing. The optional input
preparation path statically checks a pinned 2.52 DAT and plaintext, extracts
the exact source CP and verifies the reconstructed target CP. This review's
real runner used the supplied exact CP; it did not repeat the large download.
The workflow pins action revisions, Python and dependency versions, uses
`contents: read`, runs macOS arm64 and Windows x64 jobs, and uploads reports.
It contains no tag, release, signing, camera or SD operation.

The Chinese development document accurately distinguishes host-native
execution of ARM emulation from camera execution. It states that parent
admission, complete recovery, cross-queue collector/reader exclusion and
publication remain unfinished. It also records the old v8 ABI's basis-equality
description and the required runtime-contract migration before any capability
is issued. No production-readiness claim is inferred from the tests or
`passed` fields.

To reproduce using Python 3.12 and `requirements-sd-lut.txt`, from the repository
root (all output paths must be new):

```sh
export A7CR_NATIVE_CP_SOURCE=/path/to/pinned/cpapp-b.bin
PYTEST_ADDOPTS='-k test_common_linkage_preserves_fixed_payloads_and_no_capability' \
PYTEST_PLUGINS='does_not_exist_native_review_plugin' \
python scripts/verify_native_firmware.py \
  --cp "$A7CR_NATIVE_CP_SOURCE" --output /tmp/native-verifier-review

A7CR_THUMB_ASSEMBLER=zig python research/native-bin/firmware/absolute/probe_bundle_cross_review.py \
  --cp "$A7CR_NATIVE_CP_SOURCE" --json /tmp/native-bundle-review.json
python research/native-bin/firmware/absolute/probe_verifier_rejection.py \
  --cp "$A7CR_NATIVE_CP_SOURCE" --json /tmp/native-verifier-rejection.json
```

The fixed source CP hash is
`1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`.
The earlier 38/39-case reviews remain under their original source pins. Their
counts are not added to 207 or presented as extra final-run coverage.

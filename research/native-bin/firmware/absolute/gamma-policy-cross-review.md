# Independent Gamma and package-policy review

Reviewer: `native-runtime-independent-review`, 2026-12-12. The reviewed
implementation hashes and exact test command are recorded in
[gamma-policy-cross-review.json](gamma-policy-cross-review.json). The sole CP
input is pinned 2.53 SHA-256
`1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`.

No blocking defect was found in the scoped Gamma fallback or package
classification contracts. This conclusion does not authorize a capability
descriptor, a flashable DAT or a complete runtime claim.

The independently executed batch passed 39 pytest cases with zero skips in
21.27 seconds. The review scope includes 2 Gamma tests, 32 policy tests and
3 protection tests; the remaining 2 were the then-existing absolute consumer
tests. A later third absolute integration test belongs to its own report.
Counts of scenario groups below are internal instruction cases, not additional
pytest cases or camera observations.

## Gamma fallback and oracle

The new table at file `1B400..1BB00`, VA `123400..123B00`, is outside both
the AP native-pack window ending at `1B280` and the capability descriptor at
`1B300..1B340`. Independent fragment checks confirmed 13 patches: the 66-byte
wrapper, the 1792-byte shadow table, one selector-call BL and ten MOVW/MOVT
instructions for the five native table references. The first 52 rows match
the original CP byte-for-byte. All 84 pointer words in the added 12 rows point
to the exact slot/curve offsets in the compiled pack. The three original
52-row bound instructions are unchanged.

Keeping the native bounds matters: an unaccepted selector result still uses
the original 52-row routing. Only a callback-authorized route can overwrite
the returned indices with 52..63. Clearing the entire pack therefore cannot
erase native table rows. The wrapper retains the native selector's r0 return,
five-argument ABI and saved registers; the builder executes original callees.

The positive oracle uses the original selector and builder, replacing only
the data pointers in native ST rows 0/10. The authored route therefore differs
in four embedded index words: output offsets `10/14` and auxiliary offsets
`18/20` in hexadecimal. The probe first asserts the native row and custom row
values at every such word, relocates those four known identifiers, and then
compares all 8192 bytes across the two output buffers. It does not mask
unchecked bytes or compare only a marker.

The executed scenarios cover 12 authored slot/domain pairs, 29 context
fallback pairs, 36 zero/bad/inactive-pack fallback pairs, and 12 three-step
transitions in the same simulated memory. Transitions retain prior output and
auxiliary buffers while changing native pack → all-zero pack → native pack.
Native fallback and custom re-entry compare exactly, and the shadow table
remains unchanged. Those host-side stress mutations do not claim that AP file
writes modify live read-only CP memory; production still uses the cold-load
and ownership contract.

## Strict package classification

`nr_classify` clears its 24-byte output before checking the slot. It chooses
legacy only after examining all 70272 pack bytes and finding every byte zero.
It then requires the exact A7L6 magic/version, all six grid FNV checksums and
the canonical signed-byte range for every grid byte. A nonzero malformed
native pack returns INVALID even if the old grid remains valid.

A valid v8 pack has distinct RESET, RESIDUAL_ONLY and NATIVE modes. Only
NATIVE exposes the record and route pointers; RESET has no residual pointer.
The tests also repair a pack CRC after invalidating a semantic field and
confirm rejection. The classifier calls the real compiled validator and does
not infer eligibility from a marker or a valid header alone.

This is byte admission. It intentionally does not reintroduce the old dynamic
basis check into absolute consumers or claim to validate an owner, worker
generation, frozen source graph or joint publication. The pack must remain
immutable while admitted. The protection tests execute original mapper code
and compare all native page tables: only the 18 data pages and 4 code pages
change access permissions; only the four code pages become executable. State
pages remain writable and execute-never. Physical MMU/cache behavior and
post-initialization lifetime remain outside this offline proof.

Reproduce the reviewed subset with the runtime's pinned Python dependencies:

```sh
export A7CR_NATIVE_CP_SOURCE=/path/to/pinned/cpapp-b.bin
python -m pytest -q tests/test_native_cp_gamma.py \
  tests/test_native_cp_policy.py tests/test_native_cp_protection.py
```

The Gamma probe still uses its documented synthetic input/request/token
adapter. The new lifecycle/commit callback integration is separately tested
in [commit-callsite-probe.json](commit-callsite-probe.json). Neither report
closes queued-worker source ownership, actual native recovery resubmission,
reader exclusion or shared publication. Historical Gamma evidence is retained
under its original hashes and is not overwritten by this review.

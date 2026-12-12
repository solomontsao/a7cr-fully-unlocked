# Native BIN AP transaction acceptance

The AP candidate now persists the complete native pack, residual LUTs, names,
and all four icon views through the existing 71-target transaction. These are
offline worker and filesystem results. No camera/SD device was accessed, no
real CP capability descriptor was installed, and no firmware was signed or
published.

## Implemented contract

| Item | Value |
| --- | --- |
| Portable package | v8, 191452 bytes; complete v7 plus six 9216-byte records |
| Native runtime pack | file `0xA000..0x1B280`, 70272 bytes |
| Native CP transaction target | file `0x8000..0x1B280`, 78464 bytes |
| Immutable capability | file `0x1B300..0x1B340`, 64 bytes, outside snapshot |
| Journal | magic `A7CSYNC2`, version 3, 71 targets, 1168 bytes |
| Legacy journal | version 2 retains its original 7322-byte CP snapshot |
| Worker | 31648 bytes in the existing 32768-byte area; 1120 bytes remain |
| Worker SHA256 | `af27a91c0e2697dab711bdfb7b55bb04dd0b4703922cc7bc1f4acfbf67aed476` |

The capability is `<8s6I32s>`: `A7NRAP01`, version 1, snapshot offset
`0x8000`, snapshot length `0x13280`, pack offset `0xA000`, pack length
`0x11280`, flags 1, then the native ABI SHA256 bytes. Flags 1 must only be
published by a separately accepted complete CP consumer installer. Pack
compilation and AP transactions never write this descriptor.

The worker requires an exact descriptor before accepting v8 or choosing the
expanded snapshot. An absent descriptor only permits the legacy path if every
available byte of the proposed pack window is zero. A partial descriptor,
unknown descriptor, or residual native content is rejected before target
writes. The unmodified pinned 2.53 CP has a zero pack window and descriptor;
v8 therefore fails with status -88 and no resource writes.

The compiler reads only three 576-byte Gamma templates and 1624 bytes of
native table/routes, checks their SHA256 values, and compiles the whole pack.
This is source-fragment checking, not a full executable identity check by the
AP. Complete CP installation and code identity remain an independent gate.

All changed targets are staged before any commit. Ordinary resource backups
remain hard links; CP gets a separate copy of its entire selected snapshot.
The existing ext2 allocation budget counts the full CP stage and backup,
indirect blocks, inodes, directory growth allowance, and reserve. CP commits
last. File fsync/readback and the original `/usr` mount restoration remain.
The CP snapshot retains the 870-byte gap between legacy LUT and native pack.

On a capable CP, importing v6/v7 compiles mask zero and zero native records in
the same target as its residual grids. A v8 `None` record clears that slot.
Native-only changes still update CP when every residual byte is unchanged.

## Recovery compatibility

| Persistent state | New candidate behavior | Published 2.52 worker |
| --- | --- | --- |
| Journal v2 | Recover only the original 7322-byte extent, before BIN reads | Existing recovery |
| Journal v3, matching capability | Recover/verify the complete 78464-byte extent without a card | Reject with -120; retain journal and sidecars |
| Journal v3, wrong extent/capability or invalid required backup | Return failure, retain evidence, do not perform target writes | Reject |
| Interrupted uninstalled prepare | Validate recognized v2/v3 prefix and ownership, remove only when no transaction sidecars exist | v3 prefix is not accepted |

An old worker is not a recovery path for a v3 journal. Resume with the matching
native-capable AP/CP candidate; do not delete the evidence to force an old
worker to proceed. Recovery and success update the file only. A CP cold start
is needed to load the resulting pack; no live CP notification or activation
is asserted.

## Executed evidence

`transaction-tests.xml` records **590 passed**, zero failures/errors/skips,
covering the native Python/C contract and compiler, executable transaction
faults, v8/v7/v6 switches, native-only edits, two cold starts, precise capacity
boundary, symlink/orphan/readonly failures, diagnostic schema 1/2/3, startup,
factory, and historical worker recovery. The final combined run completed in
64.05 seconds.

`transaction-real-fixtures.json` records six additional cases with actual
hash-checked extracted resources and the pinned 2.53 CP. Native acceptance is
an explicitly fabricated **in-memory** descriptor precondition in these tests:

1. Untouched real CP rejects v8 without any resource writes.
2. With the synthetic capability, all 71 real resources install byte-exactly.
3. Second cold start is idempotent with zero changes/writes.
4. Third cold start is idempotent with zero changes/writes.
5. v8 to v7 clears the native pack while updating the complete resource set.
6. A 40000-byte partial CP pwrite is recovered without a card to the exact old
   set of 71 resources.

All six use the actual AArch64 worker and unaccelerated CRC instructions in
Unicorn. Linux/Sony storage interfaces are modeled; physical power-loss and
flash persistence are not established. `transaction-real-fixtures.py` records
the replay procedure. `transaction-evidence.json` binds the source/build and
artifact hashes.

Diagnostic schema 3 preserves the 256-byte record and identifies a native
candidate based on the original firmware BCD. It accepts v8 and exposes
`native_candidate.persistence_reported_ok`; `runtime_activation_verified`
is always false and consumer/device acceptance remains pending. Historical
schema 1/2 remain strict and continue to reject v8. A changed-target count is
still preflight observation, not a count of successfully activated looks.

## Cross-review and remaining acceptance

The CP implementer checked snapshot end, pack end, descriptor position, and
the immutable-per-boot assumption against the consumer draft and found no
layout discrepancy. CP controller/map components and producer context hooks
must still pass their own complete acceptance before a real descriptor can be
written. In particular, the BOOT data region was observed XN; any execution
mapping and common Gamma/color context must be explicitly proven by the CP
work. These AP results do not establish native Gamma, matrix, CC1 or residual
consumption, rendered color accuracy, video selection, or hardware acceptance.

# Native generation accounting and residual binding

These are offline firmware components for the exact A7CR 2.53 CP image. They
implement real consumer callbacks, admission accounting, and gates at existing
collector instructions. They do **not** authorize installation, produce a new
DAT, prove asynchronous worker completion, or establish camera acceptance.

The input CP SHA-256 is
`1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`.
CP virtual addresses are file offsets plus `0x108000`.

The implementation is in
[`cp_commit.c`](../../../../tools/native_recipe/cp_commit.c),
[`cp_commit.py`](../../../../tools/native_recipe/cp_commit.py), and
[`cp_residual.py`](../../../../tools/native_recipe/cp_residual.py).
[`cp_commit_probe.py`](../../../../tools/native_recipe/cp_commit_probe.py) supplies
explicit RAM fixtures. No original worker or Gamma callee is replaced with a
successful return stub.

## Implemented boundary

`nc_begin(owner, epoch, slot, snapshot)` claims `INITIALIZING` before checking
the current lifecycle identity. A rejected call restores its prior phase and
does not erase another generation. Initialization leaves the claim visible,
clears only the working part of the state, and preserves the preceding
published metadata. Consumers acquire the released phase before reading their
bindings. Discard also claims the state before checking the epoch.

The absolute matrix/CC1 acquire callback binds the real colour context through
`context[0] -> root+4 -> sourcevector[0]` to the admitted snapshot. Candidate
parameter and marker checks remain separate from the source identity check.
Matrix, primary CC1, and secondary CC1 receive independent sticky result words.
The CC1 requirement accepts either actually executed path; a failed executed
path poisons the result. It does not manufacture a second CC1 call.

The full original `0x42BE40` Gamma function executes through a relocated
prologue. Its entry `r0` is a builder mode, **not** the selector domain.
`nc_gamma_enter` calls the original `0xAD6662` to derive the domain from the
actual `0x206E374` input. The selector callback must match that input and domain.
The return callback verifies the expected inactive inner-bank output and
auxiliary addresses. Both routed domains are tested against full original
Gamma execution.

The residual adapter retains the existing `0xC2F490` priority and fallback
branches. At the original verifier call it uses the same generation decision:

| Admission | Residual route |
| --- | --- |
| Invalid pack, explicit reset, native recovery | Original native descriptor |
| Valid legacy package | Original `0xC2FF10` A7L6 verifier |
| Residual-only or native recipe | Exact admitted 1215-byte grid, canonical byte range, and FNV |

The completion callback runs only after the three original descriptor stores
at `0xC2F4E6..0xC2F4EE`. It checks the pointer and tag actually stored. The adapter
preserves the original registers, stack, and APSR flags. It does not replace
`0x42CF40`, the native LUT upload helper `0x78AC38`, or their pending/ack logic.

At the real aggregate-busy store `0x4DD01C`, an incomplete generation retains
bits 2 and 3. This keeps the ordinary Gamma and colour getters closed. A second
gate before the debug override at `0x89DA06` also prevents the prepared merge
from bypassing a pending pair. Negative debug values are tested explicitly.

The collector captures the epoch before checking actual stage results. After
its `BUILDING -> CLAIM_COLLECTING` CAS, it checks that epoch and eligibility
again before asking the lifecycle component to publish the two outer bank
selectors. A suspended old collector cannot reuse old checks after discard and
new admission return the phase to `BUILDING`. This is an API identity guarantee,
not a lock over the complete native collector and all its readers.

`nc_finish` records metadata only after its caller supplies the original apply
boundary and the expected inner Gamma selector has changed. It is **not wired
as an accepted production collector completion hook**. `nc_discard` is
bookkeeping, not rollback of already selected or merged data.

## Allocation and ABI

The final build uses 3154 bytes at `0x127000` for the commit code and 168 bytes at
`0x127D00` for the residual adapter. Both remain in the reserved `0x127000..128000`
page. The exact linked code and source hashes are in `source-report.json`.
Callback addresses are taken from the actual linked image; they are not fixed
by an earlier build's symbol offsets.

The commit state is 256 bytes at `0x111D80`, after the lifecycle component's
128-byte state at `0x111D00`. It has no hidden BSS allocation.

| Byte offset | Contents |
| --- | --- |
| 0..31 | Magic, epoch, owner, snapshot, phase, sticky failure, native-only decision, slot |
| 32..55 | Policy mode, slot, pack CRC, record pointer, grid pointer, Gamma route |
| 56..91 | Colour/Gamma identities, inner bank, residual descriptor identity, grid/FNV |
| 92..111 | Matrix, primary CC1, secondary CC1, Gamma, residual result words |
| 112..159 | Three 16-byte absolute-consumer bindings |
| 160..191 | Private secondary CC1 tail snapshot |
| 192..223 | Previous published generation metadata, preserved during initialization |
| 224..255 | Reserved |

Result 1 means an authored component completed; result 6 means the original
native output path completed. Neither means a whole worker or a hardware
upload completed. Failures remain sticky, and mixing candidate/native results
cannot turn a failed stage into success.

## Verification and reproduction

Use the repository's pinned Python dependencies and Zig 0.13.0. Supply a local
copy of the exact CP; the tests do not read a camera or a physical SD card.

```sh
export A7CR_NATIVE_CP_SOURCE=/absolute/path/to/cpapp-b.bin
python -m pytest tests/test_native_cp_commit.py tests/test_native_cp_residual.py \
  -q --junitxml=/new/output/component-tests.xml
```

The 82 cases comprise 39 commit tests and 43 residual tests:

| Cases | Executed check |
| ---: | --- |
| 12 | Six slots and two domains through full original Gamma plus actual generation callback |
| 8 | Non-native policy modes preserve the complete original Gamma result |
| 5 | Original prepared-merge instructions cannot use negative debug modes to bypass a pending pair |
| 7 | Original collector-store hook retains unrelated busy bits, APSR flags, and stack |
| 1 | Commit allocation and source-pinned patch fragments |
| 4 | Initialization paused at real instructions; competing begin/discard and replaced lifecycle epoch cannot erase state |
| 1 | Rejected discard restores the prior phase and published baseline |
| 1 | Real component outputs followed by a constructed scheduler boundary; an old collector cannot publish a replacement epoch |
| 30 | Five policy modes and six slots through actual classifier, verifier, and descriptor stores |
| 6 | Changed FNV/range after admission forces original native residual fallback and sticky failure |
| 5 | Epoch, source, marker, running-state, and recovery decisions remain bound to the descriptor |
| 1 | Residual fragments leave original verifier/upload functions intact |
| 1 | Repeated same-epoch initialization cannot erase a real residual failure |

The tests construct `RUNNING`/`RETURNED` and selected collector-entry conditions
where stated. In the collector ABA test, the matrix, primary CC1, Gamma, and
residual statuses come from actual consumers; the asynchronous worker-return
and prepared-availability boundaries are explicitly constructed. These are
not full `0x351780`/`0x23CF10` worker executions. No test fills expected stage
statuses to claim a complete production generation.

`component-tests.xml` records the development run. The independent peer run
and final source binding are recorded separately in `peer-component-tests.xml`
and `source-report.json`. Published XML hostnames are normalized to
`offline-review-host`. The main verification runner additionally checks that
its source manifest is unchanged across the complete combined run.

## Remaining installation blockers

1. **Cross-queue collector exclusion.** Parent production uses queue
   `0x1A69478`; the timer queues collector `0x4DCE08` on `0x1A694F8`. The lifecycle
   field lock and commit phase CAS do not exclude the complete collector from
   a new parent request. If cancellation follows `nl_publish_banks`, a later
   prepared gate can reject the merge, but the two selector stores have already
   happened. There is no implemented rollback or proven whole-publication
   exclusion for this interval.
2. **Every downstream reader entry.** The native upload path must retain its
   existing conditions. The bounded static trace in `READER-BOUNDARY.md` reaches
   `0xB308C2 -> 0xADB316`, but the event wait has a bypassing branch and has not
   been shown to cover all callers. Two selector writes are not a hardware
   latch or a proof that every reader observes one complete generation.
3. **Real recovery scheduling and recomputation.** Discard can leave a
   lifecycle recovery-pending decision. A subsequent admitted generation uses
   native-only components, but this does not itself requeue the two real
   workers, force their recomputation, or complete their native callbacks.
   The exact existing rescheduling path still needs a verified connection.

The source snapshot graph is shallow-copied and not fully frozen by these
components. A legacy grid remains in writable RAM: FNV checks establish its
contents at validation/descriptor time, not immutability for later readers.
Unchanged-stage reuse and residual pending/no-op reuse also lack a proved
same-pack, same-slot, same-generation copy from an accepted bank. The current
gate deliberately provides no success shortcut for either case.

These gaps keep production admission disabled. No successful offline result in
this directory changes the released 2.53 DAT or establishes A7CR colour
calibration, camera execution, or hardware acceptance.

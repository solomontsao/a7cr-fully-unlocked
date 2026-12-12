# Minimum joint-update design and installation gates

This is a design constrained by original A7CR 2.53 instructions, not an
implemented producer or an accepted camera transaction. The exact CP identity,
component probes and their synthetic boundaries are listed in
[README.md](README.md). The independent review already demonstrates that a
late CC1 rejection cannot undo an earlier custom matrix buffer. A transaction
must govern output publication as well as component eligibility.

## Boundaries now identified

| Boundary | Native addresses and state | Consequence |
| --- | --- | --- |
| Dispatch | `4D76A0` checks the request ID at `173DD98[4][0]`; `4D77F6..4D7802` increments `1A695A4` | Request ID and progress counter exist, but no proved epoch is carried by both jobs. |
| Shared input | `4D9B7E` selects snapshot `1733C88`; `4D9C90..4D9C9A` constructs vector `1A6960C` through `B2E73E` | Both jobs can be tied to one source vector. Its pointer graph is not frozen by copying the vector. |
| Enqueue | `4D9CDE -> 8C6F1A` copies 0xC8 bytes to `186DA0C`; `4D9DA0 -> 74C42E` copies the same bytes to `128A338` | Gamma and colour enqueue copies are byte-identical. Their referents remain shared and mutable. |
| Actual Gamma execution | `8C6F9E` callback calls `351780` at `8C6FCA`; after return, `8C6FCE..8C6FE2` flips `1AD32CD` | Candidate real-worker start/finish boundaries exist before the original output selector changes. |
| Actual colour execution | `74C4B2` callback calls `23CF10` at `74C4DE`; `74C4E2..74C4F0` flips `1ACC337` | A second real-worker boundary exists. Returning from a queue function is not this boundary. |
| Completion | `4DE3AC` performs a DMB and clears a busy flag | Queue rejection invokes this same completion without executing a worker or flipping its output selector. |
| Pointer collection | `4DD076..4DD11E` independently accepts Gamma bit 2 and colour bit 3 | The current collector can accept new Gamma with old colour, or the reverse. |
| Gamma prepared merge | `4DD23E -> 8C9A6A -> 89D9CC`; `89DA7E..89DA8C -> 8A6FA2` | When normal busy gating permits, it copies 0xF4C bytes from working `2012838` to persistent `2018BD8`, preserving field A1F. This includes flag 5D. |
| Gamma apply flag | `4DD2CC/4DD2EE` relay through `8C9A6E/8C9A72`; `8B4A38` consumes persistent prepared 5D into master `172EC00+391A` | Busy suppresses the relay, but flag 5D is not an epoch. With no new worker, old working 5D can be recopied and trigger another apply. |
| Adjacent apply calls | `4DD3AC -> 74C830` colour, immediately followed by `4DD3B2 -> ADB18C` Gamma | There is a shared place to decide whether both apply calls run. Earlier collection and prepared merges have already occurred. |
| Gamma bank publication | `ADB18C` passes owner `[90]+4D2` to `AD4FF2`; `AD5014` flips global `206E198+3F88` when that flag is nonzero | Actual Gamma publication depends on prepared-state relay, not only the outer 0x920-byte getter buffer. |

The event operation at `4DD37A` precedes the adjacent apply calls. Its full
ISP-latch semantics are not established. The Studio peer's subsequent ARM
trace identifies `5EA744` as an event-bit wait and `5E9A4C` as a bit-set/wakeup.
Their internal lock at `1B845DC` is released before returning to the collector;
it does not remain held across the two apply calls. On a nonzero wait return,
the collector logs, sets bit 100 and continues to both apply calls. Thus the
event wait itself is not a failed-generation publication gate. Two adjacent
calls alone do not prove that hardware sees both changes together.
`74C830` also copies colour parameters through helpers into commit structures;
it is not merely an output-pointer exchange. Debug overrides at `1AD2E99`
can alter the normal prepared-merge gating and must be accounted for.

The [shared-owner probe](shared-owner-instruction-probe.json) proves both
vector copies and their mutability. The [Studio report](../studio/REPORT.md)
contains the mixed-pointer, queue-rejection and repeated-old-flag negative
controls. These constructed schedules establish what the tested code permits;
they do not claim that the same interleaving was observed on a camera.

## Limited source-lifetime review

The [selected original instruction slices](source-lifetime-boundaries.json)
close a narrower question: the visible dispatch guards alone do not prove
that a worker owns an immutable source.

`4D9B8E` copies 0xE18 bytes into `1733C88`, which includes mode field 964.
This occurs before the Gamma guard at `4D9CA4` and the colour guard at
`4D9D68`. Those guards inspect the collected busy mask at master+19AC and
skip the corresponding enqueue when its bit is set. They do not protect the
earlier copy. Actual in-flight flags are separately set at `1A695CC+8/+C`.
The source-copy negative control proves only that the jobs' pointer vectors
observe a later source write; it does not prove the scheduler permits this
overwrite while a real job is still reading.

`4D71DC` and `4D71FA` submit dispatch `4D76A1` and the following task `4DA0D9`
to parent queue `1A69478`. Gamma enqueue uses queue `186DAE8`; colour uses
`179C69C`. Both enqueue functions first overwrite one static source-vector
and completion-descriptor area, then ask `51013C` to enqueue the job. Serial
processing of the parent queue therefore does not, by itself, establish that
the two child queues have finished or no longer reference the source.

The minimum remaining lifetime fact is an outer ordering guarantee: every
next copy into `1733C88` and every reuse of either static child descriptor must
happen after the previous corresponding worker has made its final source
read and completion use. It must hold on rejection, cancellation and delayed
callbacks as well as success. That guarantee was not found in the selected
boundaries, so exclusivity is not accepted. The next targeted static step is
the parent task's wait/rearm path between child submission and the next
dispatch, including `4DA0D8` and event 3A; no wider queue reverse engineering
is needed until that step answers the ordering question. Any additional trace
would require separate authorization and must record these concrete events.

## Required owned transaction

The smallest useful transaction ticket needs request ID, a nonreused epoch,
slot, package identity, source identity, both worker states, the actual output
bank identities, component results and a final decision. It must live in owned
storage across both asynchronous jobs. The existing 24-byte request and
48-byte component token are useful validation objects; they do not supply this
storage, scheduling or lifetime contract.

| State | Required transition |
| --- | --- |
| Admitted | Publish an initialized ticket before either enqueue can run. Preserve or freeze every source/basis field the two jobs will read. Classify legacy, valid reset, valid native and invalid native input explicitly. |
| Running | Mark actual worker entry with the ticket epoch and output bank. Queue acceptance alone does not enter this state. |
| Worker finished | Record only after its real body returns and all required stage outputs have been generated for the registered context. Verify actual native overrides and parameters. A callback after queue rejection records failure. |
| Pair ready | Require both real workers from the same ticket, the expected output banks, all four component results and unchanged admission inputs. No older bank/flag can satisfy readiness. |
| Committed | Under a proven publication exclusion, update both collected pointers, merge the matching prepared Gamma state, generate the apply flag and perform both native apply calls once. Mark the epoch consumed. |
| Failed | Reject the complete custom generation and publish a complete native-default generation. Retaining a previous custom buffer is not native recovery. Keep ticket storage alive until any accepted queued job has completed or been safely cancelled. |

The candidate hooks around `8C6FCA` and `74C4DE` can attest execution of real
workers. They cannot independently attest successful creation of all required
outputs: some native inner paths skip work or preserve previous state. The
wrappers would have to record the matrix, CC1, Gamma and residual stages that
actually ran, with their context and destination. Stale callbacks must not
clear or complete a newer ticket. Wraparound of the epoch must not create an
alias while either job can still refer to an old ticket.

The collector must gate **all** publication paths listed above. Hooking only
`4DD3AC` after a failed generation leaves earlier pointer changes and prepared
merges behind. Gating only the getter pointers leaves the internal Gamma bank
and persistent prepared state uncontrolled. Treating busy=0 or prepared 5D as
success admits the independently reproduced queue-failure/old-state cases.

## Freeze the basis or remove its use from authored output

`23CC48` registers callbacks from descriptor `D530DC`. Event `02A40001` copies
0x2000 bytes to chroma bank `1792960`; event `02A4000D` copies 0x7000 bytes to
matrix bank `1794E60`. The callback `749C88 -> 52242C -> 61E824` performs the
full copy. Both copies have actual-instruction evidence. The callback itself
receives no owner-specific exclusion; an outer event lock has not been proved.

The current delta consumers require the literal basis validated by the
controller to remain the basis used by the native call. Rechecking before
each component revokes stale tokens, but does not prevent an event from
changing a bank during a native call or undo a preceding custom output.
Copying only a basis into the ticket does not fix this while the native call
continues reading the global bank.

There are two viable design branches, neither currently accepted:

1. Prove the native exclusion that covers snapshot construction, bank updates,
   both workers, collection and application; capture/refer to stable inputs
   while holding that exclusion according to the native scheduler's rules.
   Do not add a spin lock across asynchronous jobs without proving progress.
2. Use private, context-bound input and output storage. Implement authored
   absolute matrix/CC1 computation that preserves dynamic row sums, user
   adjustments, plane/domain rules, native priorities and return values. The
   six authored matrix coefficients and native dynamic row sums make a local
   implementation plausible. CC1 must separately preserve `7515DA` user
   adjustments and the secondary native tail. This removes the authored-basis
   dependency but still requires stable dynamic inputs and paired publication.

The actual parameter checks belong to each generated context. Matrix uses
`context[1]+25`, with some parameters routed to a different native function.
CC1 reads its parameter/domain from colour output `[8]+1/+3`. Gamma uses its
own priority fields. The marker transport can be overridden in the colour
constructor (`24DA6A` and following branches) even while Gamma retains F9..FE.
A global marker or a caller request claiming parameter zero is insufficient.

## Native-default recovery and residual binding

A failed generation requires either an intact, fully generated native pair
or a complete native regeneration before publication. A custom output followed
by a late rejection cannot serve as that fallback. A proposed second native
pass is not accepted until all worker side effects and hidden bank state are
understood; replaying a worker may itself advance state or invoke hardware.

The 70272-byte CP pack includes the residual grid in its validated record
contract. The existing A7L6 hook is not yet bound to this ticket. It must select
the exact admitted grid and respect the same final decision as the other
three components. Valid native-reset and invalid-native data both currently
produce a zero component pointer, so the producer must retain a separate
decision when choosing native defaults versus permitted legacy residual
behaviour. Old v6/v7 BIN clearing the native pack must not preserve a previous
native recipe. A successful legacy residual consumer is not native capability.

## Evidence that would unlock an installable prototype

| Required result | Specific next evidence | Implementation unlocked |
| --- | --- | --- |
| Source lifetime and serialization | Follow native task queue ownership, request cancellation and snapshot reuse from dispatch through both real workers; enumerate the source pointer graph. If static analysis cannot establish exclusion, obtain a separately authorized read-only trace of dispatch, worker entry/exit, queue rejection and reuse. | Allocate/attach a ticket and freeze its inputs without relying on reused global pointers. |
| Complete component generation | Replay real worker paths through the four stage hooks; identify skip/override paths and record their real destinations. Do not replace the workers with success-returning stubs. | Set per-epoch stage-completion bits and reject incomplete generations. |
| Stable dynamic/basis input | Prove event-update exclusion, or finish and compare absolute consumers against original instructions across user adjustments, row sums, banks, parameters and domains. | Remove the check/use race in current delta consumers. |
| Rollback or private staging | Map every write made by full Gamma/colour workers, including persistent prepared state and internal Gamma banks. Establish ownership/size/lifetime of native and authored fallback buffers. | Recover a complete native-default pair after any late failure. |
| One hardware publication | Trace `74C830`, `ADB18C`, the preceding event call and their ISP/DMA helpers through the actual latch/queue boundary; prove the exclusion and order under interruption/failure. | Implement one collector wrapper that commits the pair once without partial publication. |
| Full lifecycle | Replay stale callbacks, both queue failures, interleaved epochs, busy combinations, prior custom state, reset/legacy packages, bank events and package corruption with the real wrappers. Prove BOOT metadata/pack ownership after initialization and cache behaviour. | Issue an immutable capability only after all consumers, residual routing and recovery are installed and pass. |

The new Gamma consumer is independently replayable now. A new end-to-end
producer/collector wrapper is not yet an honest executable prototype: its
correctness would presently depend on unproved source lifetime, allocation,
worker side effects and the final hardware exclusion. A toy state machine or
workers stubbed to report success would not close those conditions, so none
is supplied or counted as joint activation evidence.

The adjacent apply calls and real worker boundaries substantially narrow the
remaining work. They identify where admission, execution accounting and
publication can be implemented after the table above is satisfied. Until
then file `1B300` remains without a released `A7NRAP01` capability and no
signed or installable native v8 DAT is produced.

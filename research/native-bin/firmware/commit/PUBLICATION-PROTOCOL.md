# Publication ownership implementation and remaining reader boundaries

This record describes the [0656499 source](https://github.com/solomontsao/a7cr-fully-unlocked/commit/06564998d4c76b534a9bdb5ead603d1a0b6f345c). Later frame-aware builds move the publication code to `0x10D500` and add ownership checks and late-cancellation isolation. Use the [current runtime guide](../../../../docs/NATIVE-RUNTIME.zh-CN.md) and generated `layout.json` for the current build.

This is an offline implementation record for the pinned A7CR 2.53 CP
`1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`.
It does not issue an installation capability, emit a DAT, or establish camera
or hardware-frame acceptance. The original uploader, event calls and native
frame masks remain in the executed paths.

## Implemented protocol

`tools/native_recipe/cp_publication.c` provides an 80-byte state object at
`0x111E80`. Component builds start at `0x125A00` and frame-aware builds at
`0x125900`. Both end by `0x126000`. Resolve entry points from the selected
build. The frame-aware variant also links the task mutex below.

| Offset | u32 field |
| --- | --- |
| 0 | Magic `0x3150554E` |
| 4 | Short state lock |
| 8 | Active reader count |
| 12, 16 | Writer epoch and non-reusable ticket |
| 20, 24 | Ticket serial and pending writer epoch |
| 28, 32 | Denied reader/writer counters |
| 36, 40 | Reader/writer returns |
| 44, 48 | Cancelled pending intents and protocol errors |
| 52 | Accepted software-publication epoch |
| 56, 60 | Serial of the active source and active collector count |
| 64, 68 | Active frame copies and returned copies |
| 72, 76 | Denied copy counter and reserved word |

The lock masks IRQ only while changing this state. No worker, native upload,
event wait, allocator, or native apply runs while that IRQ mask is held. FIQ
and unprivileged user contexts are refused before masking. The original
control bits are restored. Cross-CPU coordination uses acquire/release atomics.
The separate memory-layout audit checks the original state page's shared normal
memory descriptor. Neither fact is a hardware cache-coherence measurement.

`np_read_try()` admits a reader only when no writer or writer intent exists.
`np_write_try(epoch)` records intent while existing readers drain, then returns
a new ticket. It does not spin waiting for readers. Pending intent can be
cancelled with `np_cancel` until the writer claims a ticket. Releasing a
writer with `accepted=0` is only valid before any publication write. It is not
a rollback operation.

## Native reader paths currently connected

The three original calls `4C30EC`, `B2B3C0`, and `B2B892` enter `B2BFA4`.
The patched call at `B2BFBE` runs the complete original `B2724E` readiness
function first. A publication refusal uses the original branch that sets
`frame+14F7`. No successful upload is assumed. The original tail
at `B2BFD0` runs `4E2628`, and ownership is returned after that function returns.

The preparation wrappers `B2BF1C` and `B2BF54` also read the published parameter
table through `4E2718 -> B3074E/B307AE -> ADB420/ADB448 -> ADB76A`. Their original
readiness calls at `B2BF30/B2BF68` now acquire readers. The original `4E27E0`
tails at `B2BF48/B2BF98` return them. `B2BF54` can succeed without selecting its
final helper. Its separate `B2BF90` branch returns exactly that reader. Early
frame/readiness refusals never decrement a count they did not acquire.

The following table gives the original `4E258C` masks.

| Kind | Mask |
| --- | --- |
| 0 | `0x10101` |
| 1, 2 | `0x101` |
| 3 | `0x10000` |
| 4 | `0x10101` |
| 5 | `0x1` |
| 6 | `0x10100` |

No patch forces a missing hardware-update group. These leases prevent a
software writer interleaving inside a covered reader call. Separate native
calls on a frame are not thereby proven to share a hardware latch, and a
missing group still requires native reuse/dirty-state evidence.

## Collector connection

`build_bundle(cp, frames=True)` links the source, timer, recovery, commit,
publication and storage modules. Its commit interval ends by `0x128000`,
and the residual adapter is at `0x124800`. Older standalone component
builds have a different placement and omit frame ownership.

At the original main busy-mask store `4DD01C`, an admitted generation must have
real component results, both native worker-return boundaries, and the original
prepared/bank checks before claiming a writer. It rechecks those conditions
after claiming ownership, before publishing either outer selector. The native
`A96C02 == 1` route skips the Gamma getter and is not accepted as a full pair.

The second, Gamma-only collector's original store at `4DDC3A` now holds both
its stored bit and the register consumed by its following `TST`. It cannot
independently collect a tracked joint generation. Its original event and other
processing paths are retained. The prepared gate at `89DA06` additionally
requires the main collector's active ownership, before the native debug
override can bypass the busy condition.

The primary collector also checks free frame storage and seals auxiliary
work on other queues before the original selector stores. Storage pressure
returns its unused writer ticket for a retry. Snapshot staging validates
the actual worker capture, source descriptor, epoch and inactive bank.
An invalid descriptor rejects the generation before both selector stores.

The original apply callsites `4DD3AC -> 74C830` and `4DD3B2 -> ADB18C` enter
their actual native callees only when allowed. Their actual returns are
recorded separately. `4DD4BC` still calls the original event-2B/40 setter. The
finish check runs immediately before it, after the collector's later native
processing. A successful finish requires both actual apply returns and the
expected inner Gamma bank transition, then retires the lifecycle and returns
the writer. A failed finish retains ownership.
Recovery after a partially applied publication remains unproved.

The existing 256-byte commit state uses reserved words `+224` and `+228` for
the writer ticket and the two actual-apply return bits. The prior published
metadata remains separate from initialization scratch.

## Compatibility and initialization interleavings

The unmanaged path requires an empty IDLE commit header, valid lifecycle magic,
and lifecycle serial zero. The monotonic serial is checked after the header.
It prevents
an observer which read an older IDLE phase from mistaking the temporary zero
header inside a later `INITIALIZING` reset for a never-admitted legacy runtime.
Actual instruction interleavings test both observer orders, using separate
task stacks. A registered collector also excludes a new source until its
full return. A cold source with missing resources may retain the native
route only while no epoch has ever been admitted.

A never-admitted runtime keeps the original native collection/apply path. Its
residual verifier runs the original A7L6 code only when the actual classifier
returns LEGACY. Nonzero invalid native packs do not silently become legacy,
and v8 residuals do not activate without admission. Discarded and published
admitted epochs remain managed and cannot reopen a legacy bypass.

The original residual descriptor stores can execute without first entering
the custom verifier. `nc_residual_completed` now accounts for that real native
path. A native-only generation records the native result. A candidate which
required its residual records rejection. It never changes `root[1]`, `root[2]`,
the environment priority, or the native shared-buffer predicate to make a
candidate appear successful.

## Frame construction and ownership

The original `B0C242` constructor calls `749C94`. A wrapper registers each
copy at the entry of `749C94`, before the first owner lookup. On the managed
path it captures the accepted colour bank once. The `749CDA` source for the
`0x5A8` and `0x110` byte copies and the three `771930` consumers use that
bank. The token travels with the call stack and registers. A collector
can publish the other bank, while a new source cannot recycle the held one.

Before returning the copy count, the wrapper invokes `nf_frame_copy` with
`frame + 0x2E7C`. A cold frame can acquire storage without an accepted epoch.
A managed copy binds a reference to a specific generation in the main pool
tail. A failed recopy revokes its previous stamp. An epoch is usable only
while the native frame is live, the retained slot is referenced and its
payload agrees with the frame descriptor.

The original stride `0x67B8` and capacity of 490 frames are unchanged.
The configured `0xC80000` byte segment has 96,720 bytes beyond that array.
The generation index and 56 shared slots use 93,360 bytes. Frames from
one generation can share their slot. A live reference prevents recycling.
Two worker snapshots at `0x10F000` and `0x10F654` survive reuse of the
`0x1950` byte native 39D workspace. Runtime checks still require valid
service descriptors, capacities and separate address ranges.

All three common readers and both preparation entries call the original
`B2724E` first. Frame-aware admission acquires the read count and compares
the retained epoch to the accepted publication. With no accepted epoch, the
native route is allowed only before admission and outside an active source.
An accepted reader prevents a selector change until release. A stale or
uncredited frame uses the native refusal path.

## Shared colour work and alternate paths

The alternate builders compute their own native result from each frame.
They can change domain, priority and whether the descriptor points to a LUT.
An old frame snapshot therefore cannot substitute for their calculation.
The following pairs hold one task mutex through both original calls, including
the optional trace in the last pair.

| Callsite | Native builder | Native uploader |
| --- | --- | --- |
| `486880` | `74A6D6` | `ADADC6` |
| `B1CC62` | `74A6D6` | `ADB006` |
| `B1CC92` | `74A6D6` | `ADADC6` |
| `B1CAE4` | `74A9D4` | `ADAF68` |
| `4AB75A` | `74B364` | `ADB00E` |

The worker at `74C4DE` holds the same mutex across `23CF10` and
`nf_worker_capture`. This seals the inactive snapshot before another user
can overwrite the native scratch bytes. A per-frame residual callback is
excluded from the managed worker's status receipts. Replacing the frame's
payload pointer also invalidates credit for its previous stamp.

`cp_publication_mutex.py` places the adapter inside `C2F680..C2FF00` and
reserves 96 bytes at `111F90`. A private queue uses the original priority
inheritance policy. Public mutex IDs stay unchanged. The adapter checks
kernel initialization, running task, interrupt state and dispatch before
entering the original wait and transfer code. Unsupported contexts and
kernel errors latch a fault at `111FA8`. An affected worker cannot report
a successful completion. Automatic recovery from this fault is unproved.

Both `ADADCE` calls to `42CF40` at `ADAE8A` and `ADAF42` use the shared
ACK check at `42CF8A`. The bank selector, descriptor pointer and channel
ACK are checked under a short publication read. A refused read follows
the original forced-upload route. The CPU copy test covers eight segments
totalling `0x654` bytes. It cannot establish actual ISP transfer or timing.
The task mutex serializes shared scratch. The short publication read
protects the ACK lookup only.

## Status, initialization and scheduling

* `ACC59C` acquires a read for selectors `40h` and `41h` through their
  `ACD34C/ACD37E` query and `B4242E` status write. A conflicting writer
  leaves the previous eight-byte status intact. Other selectors keep
  their original dispatch.
* The `B2E46A/B2E47E` getter pair and `B2E4C6` binding now share a read.
  If a writer is pending or active, both Gamma and colour pointer families
  are retained. Unrelated bindings continue through the native code.
* The comparator IRQ takes source ownership before entering the original
  body. The main and alternate collector wrappers count the entire callback,
  including work after the event setter. Pending intent, a live writer or
  an active collector prevents source return. Timer callbacks and queued
  child work have their own lifecycle checks. See
  [worker scheduling](../lifecycle/WORKERS-SOURCE.md).

## Reproducing and interpreting the evidence

Use an unmodified offline CP with the digest at the top. Choose fresh output
paths.

```sh
python -m tools.native_recipe.cp_publication_trace \
  --cp /path/to/pinned/cpapp-b.bin \
  --output /new/path/publication-readers-v2.json
python -m tools.native_recipe.cp_publication_frame_probe \
  --cp /path/to/pinned/cpapp-b.bin --owned-frame \
  --output /new/path/owned-frame-readers.json
A7CR_NATIVE_CP_SOURCE=/path/to/pinned/cpapp-b.bin \
  A7CR_NATIVE_N8_SOURCE=/path/to/pinned/n8.img \
  A7CR_THUMB_ASSEMBLER=zig python -m pytest -q \
  tests/test_native_cp_publication.py tests/test_native_cp_frame_pool.py \
  tests/test_native_cp_joint_frames.py tests/test_native_cp_workers_parent.py \
  tests/test_native_cp_workers_timer.py tests/test_native_cp_workers_schedule.py \
  tests/test_native_cp_source_adapters.py tests/test_native_cp_workers_recovery.py
```

[The instruction inventory](publication-readers-v2.json) records direct
references, split pointers, aligned pointer candidates and selected original
spans. [The owned-frame probe](owned-frame-readers.json) exercises four
retained generations, 30 stale-frame refusals and the five paired native
operations under emulation. Its admission and publication inputs are
explicit. The linked worker and parent tests exercise separate fixtures.

## Limits of this evidence

* The inventory cannot rule out other indirect readers or prove every
  caller of the master snapshots at `4D9C9A`, `4DAB04` and `4DB0A8`.
  The complete `B2DF9E` reinitialization and `B0C242` outer constructor
  have no full execution proof here.
* The alternate-route fixtures use inactive hardware channels. They
  preserve the native calculations for the tested inputs. They do not
  establish equivalent custom colour for every domain, user adjustment,
  priority or output.
* Emulator tests exercise selected queue interleavings and a mutex
  handoff. Some scheduler, device-service and interrupt boundaries are
  supplied by the test harness. Exhaustive progress, lock ordering and
  recovery after partially applied writes remain unverified.
* Real cache behaviour, ISP latching, display and recorded video require
  separate device acceptance. This evidence grants no release capability.

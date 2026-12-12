# Bounded native publication and reader trace

This note records the software boundary reached in the pinned 2.53 CP, with
SHA-256
`1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`.
Addresses below are virtual addresses. These findings are static instruction
relationships unless an executed probe is named explicitly.

The purpose is to retain the existing native hardware-upload and frame
conditions while selecting a complete software generation. No MMIO routine
has been replaced and no event has been forced to report success.

## Native storage and early derived data

The colour leaf buffers cannot serve as a complete rollback journal. At
`0x23E5D2`, the primary CC1 output is on the stack at `sp+0x64`; the immediately
following instructions copy and further process it. Matrix output from
`0x750584` is at `sp+0x28C`, followed by interpolation and another matrix blend.
Restoring the original 54/48/32-byte leaf values after those operations would
leave derived values from the candidate generation.

The outer worker buffers are different from the inner Gamma prepared state:

| Native object | Relevant region |
| --- | --- |
| Gamma outer result | 0x920 bytes per worker output |
| Colour outer result | 0x19FC bytes per output frame |
| Gamma prepared work/persistent state | Work `0x2012838`, persistent `0x2018BD8`; 0x1350-byte envelope |
| Inner Gamma inactive bank | `0x206E198 + 0x1FCC + (selector ^ 1) * 0xA94` |

Copying all four envelopes would require at least `0x4100` bytes, without
proving that this covers every side effect. No such rollback buffer is
implemented. The chosen recovery direction is a new native-only generation
through the real scheduler; that rescheduling connection remains incomplete.

`0xAD4F00` prepares an inactive inner Gamma bank. Through `0xAD7444`, it calls
the full `0x42BE40` builder with mode zero, input `0x206E374`, output `bank+0x1B0`,
and auxiliary pointer `bank`. The component tests execute that full original
builder and its original callees. They do not extrapolate its observed write
footprint to the entire asynchronous Gamma worker.

## Collection and apply boundary

The original collector aggregates busy state and stores it at `0x4DD01C`.
Gamma getter `0x8C9A5A` is gated by bit 2, and colour getter `0x74C408` by bit 3.
The colour result ultimately supplies `owner+0xA4`; the Gamma result supplies
the corresponding owner pointers used by the prepared merge and apply path.

The prepared merge at `0x89D9CC` ordinarily respects the busy mask, but its
signed debug-byte path can bypass that normal condition. The implemented
`0x89DA06` gate runs before that override. Actual-instruction negative controls
cover debug values `00`, `80`, `81`, `82`, and `83`, retaining the persistent
prepared bytes while a generation is incomplete.

Late in collector `0x4DCE08`, the existing sequence is:

| Address | Existing action |
| --- | --- |
| `0x4DD37A` | `0x5EA744` event 0x3A, mask 0x100; failure has a log/recovery path |
| `0x4DD396` | Existing `0x5E9A4C(0x3A, 0x100)` operation on the wait-failure path |
| `0x4DD3AC` | `0x74C830(owner)` colour apply |
| `0x4DD3B2` | `0xADB18C(owner)` Gamma apply |
| `0x4DD3C2` | Existing `0x5E9A4C(0x3A, 0x800)` operation |

The adjacent apply calls are evidence of a shared collector path. Their
adjacency is not proof of exclusion from another queue, all downstream
readers, or a shared hardware latch. Gamma apply checks its prepared flag and
can flip the inner bank through `0xAD4FF2`/`0xAD5014`; a callback return or clear
busy flag alone does not prove that this flag represents a new complete pair.

## Downstream owner and upload path

The bounded static chain reaches the existing native software uploader:

```text
B2BFA4 -> [conditional tail] 4E2628
  4E2628 -> B2DC12          shared owner 173DD98
          -> B2DC62        master +3964
          -> B2DC72        master +3CB0
          -> B3086E        under the existing mask bit 10000
             -> B308C2 -> ADB316 -> AD512E / AD56B8 / AD54DA / ...
```

`0xB3086E` reads the existing caller object, including its `+0x930`, `+0x934`,
`+0xB84`, `+0xB88`, `+0x564`, `+0x55C`, and `+0x549` fields, and parameters from
`owner[0x0C] + 0xBBC`. The components leave that object layout and upload
mechanism unchanged.

`0xB2BFA4` checks a native `+0x14F7` condition and calls `0xB2724E` on the
`+0x14AF` selection data before tail-calling `0x4E2628`. `0xB2724E` examines 72
records at `0x1A52758`, with 0x40-byte stride and per-record counter/flag checks.
Direct callsites to the wrapper include `0x4C30EC`, `0xB2B3C0`, and `0xB2B892`.
These native conditions have not been replaced with a new eligibility flag.

Collector `0x4DCE88 -> 0xB0A466(0x40)` clears event 0x2B bit 0x40;
`0x4DD4BC -> 0xB0A46E(0x40)` sets it. The wait wrapper `0xB0A476` calls
`0x5EA1B4` for event 0x2B, mask 0x7FF, mode 2. Its direct call at `0x4BCCCA`
is conditional: another path through `0x4BCC1E -> 0x4BCDDC -> 0x4BCD6C` bypasses
that wait. This prevents treating event 0x2B as an established lock over every
upload caller.

## Minimal missing evidence

The remaining exclusion proof needs the actual parent request epoch, collector
queue entry/exit, bank selections, prepared merge, and all reachable upload
reader entries to be connected to one ownership interval. A read-only trace
would need to distinguish accepted, rejected, superseded, and unchanged
generations; it must record both real worker returns and whether each required
consumer actually produced output. Clear busy bytes or descriptor acceptance
cannot substitute for those observations.

The source must also identify the real scheduler path that requeues both native
workers after a discarded candidate and the native change/pending conditions
that force recomputation or permit proven reuse. Merely setting
`recovery_pending` does not establish that path.

No further device-dependent MMIO inference is made here. The current boundary
is sufficient for reproducible component implementation and rejection tests;
it is insufficient for issuing an installation capability or a new DAT.

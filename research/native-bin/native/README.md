# CP consumers and the remaining joint-update boundary

The native pack compiler, caller-owned eligibility controller, matrix/CC1
consumers, Gamma route consumer and narrow executable-page proposal have
offline instruction evidence. A production producer/collector transaction is
not installed. No native capability descriptor or flashable v8 DAT is emitted.
The [minimum joint-update design](joint-update-design.md) identifies the exact
missing runtime guarantees and the evidence required to implement them.

All source-specific results use A7CR 2.53 CP, 18085024 bytes, SHA-256:

```text
1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c
```

The CP is supplied by the person running the probes. It is not distributed
here. The probes do not discover devices, access a camera/SD card, sign
firmware, or write an installed CP image.

| Evidence | Executed scope | Constructed inputs and substitutions |
| --- | --- | --- |
| [Gamma consumer report](gamma-consumer-probe.json) | Complete original `42BE40` builder; 12 custom slot/domain cases and 29 exact-native fallback cases | Synthetic RAM, authored curves and a fixed-address input/request/token adapter; **no Gamma callee is stubbed**. Native logging/assertion is a test failure. |
| [Shared owner report](shared-owner-instruction-probe.json) / [probe](probe_shared_owner.py) | Six real `B2E73E/B2EA2C` constructors and both enqueue copies; two complete basis-event copies; snapshot-mutation negative control | Only `51013C` queue insertion returns synthetic success. No worker executes. Native `61E824` memcpy executes. |
| [Source lifetime slices](source-lifetime-boundaries.json) / [extractor](inspect_source_lifetime.py) | Snapshot overwrite, later cached-busy guards and three distinct task queues | Static disassembly only; no claim of a reachable race or whole-scheduler exclusion. |
| [Independent CP consumer review](../format/cp-cross-review.md) | 252 matrix/CC1 cases and 68 compiled controller/MMU tests | Synthetic context/basis and an explicit harness callback; no production scheduler hook. |
| [Studio scheduler evidence](../studio/REPORT.md) | Field adapters, independent collector branches, queue rejection and prepared-buffer relay | Each probe documents its native slices and substituted functions. The relay negative control shows that an old working flag can be copied again. |

`tools/native_recipe/cp_gamma.py` builds a 66-byte Thumb wrapper. It calls the
original five-argument `42B340` selector, preserves its `r0` return, and allows
an external context-bound callback to replace the two selected table indices.
The prototype fragments replace only the direct selector call at `42B5D0`,
five native Gamma table-address pairs and three bounds; authored curves live
in the copied 64-row table. The fragments are restricted to the proposed code
window and existing call/table sites. They never contain a capability write.
The independent Gamma and colour probes reuse test address `125000`; their
fragments are not a combined installation layout. The
[independent Gamma review](../format/cp-gamma-cross-review.md) additionally
checks the fifth argument, stack alignment, output extents and global writes.

The Gamma probe's oracle executes the original selector and builder after
changing only the native ST route's data indices to the authored row. Every
accepted result is byte-identical to that native oracle and differs from the
original native default. Every rejected result is byte-identical to the
unmodified native builder and revokes the token. The checks also preserve the
selector return, callee registers and stack. Rejected inputs cover missing
token, owner/slot mismatch, disabled raw mode, native priority branches,
changed matrix basis and CC1 override.

The callback binds a synthetic registered input pointer to a synthetic
request. This is deliberately not a camera producer implementation. It cannot
establish that Gamma, matrix, CC1 and residual belong to one real update, nor
undo a component already written before a later failure. The Gamma report's
external-write list applies only to its enumerated inputs; it is not a proof
that other builder paths lack global or hardware side effects.

## Reproduce

Run from the repository root with Python 3.12 and the dependencies in
`requirements-sd-lut.txt`. The recorded environment used Unicorn 2.1.4,
Capstone 5.0.6, pyelftools 0.32 and Zig 0.13.0. The C controller always uses
pinned Zig; Thumb assembly supports Clang and the pinned Zig backend. Select
Zig explicitly on hosts without a compatible Clang:

```sh
export A7CR_THUMB_ASSEMBLER=zig
export A7CR_NATIVE_CP_SOURCE=/path/to/pinned/cpapp-b.bin
python -m tools.native_recipe.cp_gamma_probe "$A7CR_NATIVE_CP_SOURCE" \
  --json /tmp/native-gamma-probe.json
python research/native-bin/native/probe_shared_owner.py \
  --cp "$A7CR_NATIVE_CP_SOURCE" --output /tmp/native-shared-owner.json
python -m pytest -q tests/test_native_cp_gamma.py
```

The shared-owner output must be a new file. Both reports omit timestamps and
local paths. Run without `-O` to retain the probes' assertions. The optional
tests skip if `A7CR_NATIVE_CP_SOURCE` is not set; they never substitute an
unverified CP. The Gamma report can be compared byte-for-byte with its recorded
JSON when using the same instruction assembler. Matrix/CC1 and page-table
reproduction commands are in the [format review README](../format/README.md).

The currently tested memory proposal uses file `A000..1B280` for the 70272-byte
pack, `1B300..1B340` for a future 64-byte capability, and `1C000..20000` for
code. Only VA `124000..128000` is proposed executable. The original bootstrap
and main memory initializer preserve these bytes in the instruction replay;
pack and capability pages remain execute-never. Hardware MMU/cache behaviour,
post-initialization ownership and immutable pack lifetime remain unaccepted.

Complete firmware activation requires the joint transaction, residual
integration and recovery conditions in the design document. Passing these
component probes or desktop BIN contract reviews cannot issue the capability.

The separate [frozen Studio contract reviewer](review_studio_contract.py)
accepts explicitly supplied Mac/Windows CI archives, GitHub artifact metadata
and the pinned CP. It validates the actual archived BIN/project payloads,
integer strength/reset behaviour and compiled CP eligibility. Its fixed
artifact identities apply to run `48932767329`, source `c9b0e8b`; its review
JSON is sealed under `docs/validation/bin-studio/1.1.0-rc1/`. It does not execute
desktop binaries or change the firmware acceptance boundary.

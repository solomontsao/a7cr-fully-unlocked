# Firmware component implementation checkpoint

This is the historical `535e6e3` checkpoint. See the [current runtime and recovery guide](../../../docs/NATIVE-RUNTIME.zh-CN.md) for the linked worker, collector, frame and recovery tests.

This directory accompanies the new native CP components, common linkage audit,
and their independent instruction reviews. The exact base CP is A7CR 2.53,
SHA256 `1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`.

The components implement absolute matrix/CC1 reconstruction, the independent
Gamma fallback table, explicit package classification, epoch-carrying native
queue records, deferred outer selectors, residual descriptor accounting and
pre-collection checks. These are firmware-side changes; they are not included
in the previously published BIN Studio 1.1.0-rc1 binaries or 2.53 DAT.

Read [the Chinese development and reproduction guide](../../../docs/NATIVE-FIRMWARE-COMPONENTS.zh-CN.md)
for the implementation details and commands. `scripts/verify_native_firmware.py`
runs every listed CP suite with the pinned real source and rejects skipped
tests. `cp_bundle` links the actual callbacks together, checks all spans and
does not write a CP image or capability.

Individual evidence under `absolute/`, `lifecycle/`, `commit/` and `core/`
distinguishes original executed instructions, constructed RAM state, modeled
RTOS boundaries and source-only findings. Source hashes bind every report to
the code actually reviewed. Earlier evidence under `../format`, `../native`
and `../studio` retains its original scope and source identity; newer tests do
not retroactively change those historical results.

The [cross-platform CI record](ci/README.md) preserves the exact original
macOS and Windows artifact ZIPs, source and machine-code identities, independent
reviews and a separate Windows faulthandler control experiment. Each platform
ran the same 207 cases in ten modules with no failures, errors or skips. The
original Windows stderr and its diagnostic limits remain explicitly recorded.

Full native workers and real forced recovery scheduling, cross-queue collector
exclusion, and all reader entry paths remain unaccepted. No new DAT is emitted,
and no fixture-generated capability is installed. Camera, physical SD, ISP/DMA,
hardware MMU, frame-boundary publication and complete recovery remain pending.

# Native recipe SD BIN implementation evidence

This directory records offline work toward a six-slot A7CR native recipe plus
residual-LUT format. The current work does not install a native capability
descriptor and does not produce an accepted v8 DAT. See the
[Chinese implementation and recovery guide](../../docs/NATIVE-SD-BIN.zh-CN.md)
for the current product boundary.

The evidence distinguishes portable-format roundtrips, actual compiled
instructions with constructed RAM/filesystem inputs, native desktop-package
tests, and camera acceptance. No camera I/O or physical SD-card writing was
performed in these probes.

- [Gamma/color source and completion analysis](studio/REPORT.md) includes 48
  original checks plus 14 prepared-state/apply checks. The shared source vector
  and field paths are established; copying the vector does not freeze its
  pointed-to data. Independent output collection, failed queue admission and
  reuse of an old prepared flag prevent treating the existing busy flags as a
  joint success barrier. Constructed schedules are distinguished from observed
  camera behaviour.
  The separate [publication boundary report](studio/PUBLICATION-BOUNDARY.md)
  follows native event locks, software selectors and register-window helpers;
  static disassembly does not establish a shared hardware frame latch.
- [AP transactions and independent CP review](format/README.md) records 590
  format/transaction tests, six replays with pinned real resource files, 252
  matrix/CC1 consumer cases and 68 controller/memory tests. In-memory synthetic
  capability descriptors authorize only the fault-test fixture; they are not
  evidence that real CP consumers have been installed.
- [Gamma consumer and shared-owner analysis](native/README.md) includes 41
  complete original Gamma-builder cases with no stubbed Gamma callees. The
  [joint-update design](native/joint-update-design.md) identifies real worker
  and adjacent apply boundaries, and the missing input-lifetime, fallback and
  hardware-publication evidence. The controller and component wrappers are
  not a production producer/collector.
- Desktop release acceptance is separately bound to the exact source commit,
  native CI run, artifact digests and three independent review records in the
  BIN Studio publication. It cannot establish firmware activation or color
  accuracy.
- [Firmware component checkpoint](firmware/README.md) adds absolute consumers,
  real admission/acquire call-site integration, a Gamma table independent of
  AP pack clearing, explicit package modes, epoch-carrying queue records,
  residual/collector adapters and common linkage with read-only mappings.
  The new source and tests are separately reviewed; full worker recovery,
  cross-queue collection and all reader paths remain unaccepted. The older
  70-test/41-case/94-execution counts below describe their original checkpoint,
  not the new firmware component suite.

Counts use different units and are not a combined coverage total. The 70
controller/memory/Gamma pytest cases consist of the earlier 68 plus two Gamma
tests. One Gamma test runs the 41 builder cases; the independent ABI review
executes their custom/reference/native paths 94 times (`12*3 + 29*2`) and
observes 41 wrapper calls. These are repeated execution and extra observations
of the same cases, not additional independent cases. The Mac and Windows
273-test results likewise run the same desktop suite on separate platforms.

Individual historical probes use an explicitly supplied, hash-pinned A7CR
2.53 CP file. The newer `scripts/verify_native_firmware.py` also supports
downloading the fixed public 2.52 DAT and reconstructing that exact CP when
`--cp` is omitted; see the [firmware guide](../../docs/NATIVE-FIRMWARE-COMPONENTS.zh-CN.md).
Scripts do not discover cameras, scan SD cards or extract credentials.
Individual READMEs identify the compiler/emulator dependencies and any
constructed inputs or stubbed native functions. Real-device scheduling,
ISP/DMA behavior, image quality and complete recovery remain pending.

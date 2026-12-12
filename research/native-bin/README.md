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

- [Gamma/color source and completion analysis](studio/README.md) includes 48
  original-instruction checks. The shared input snapshot is established;
  independent output collection and failed queue admission prevent treating
  the old busy flags as a joint success barrier.
- The AP transaction and CP cross-review material is documented in the
  implementation guide and its accompanying validation records. In-memory
  synthetic capability descriptors authorize only the fault-test fixture;
  they are not evidence that real CP consumers have been installed.
- Desktop release acceptance is separately bound to the exact source commit,
  native CI run, artifact digests and three independent review records in the
  BIN Studio publication. It cannot establish firmware activation or color
  accuracy.

Reproduction uses an explicitly supplied, hash-pinned A7CR 2.53 CP file.
Scripts do not discover cameras, scan SD cards or extract credentials.
Individual READMEs identify the compiler/emulator dependencies and any
constructed inputs or stubbed native functions. Real-device scheduling,
ISP/DMA behavior, image quality and complete recovery remain pending.

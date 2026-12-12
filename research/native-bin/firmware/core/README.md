# Package, Gamma fallback and memory protection

These results use the exact 2.53 CP identified in the parent directory.
`source-manifest.json` binds the component sources and tests at capture time.
The full verification runner separately records all transitive native-recipe
sources, assets, compiler adapter and test fixture hashes.

- `gamma-probe.json`: 12 authored slot/domain cases, 29 context-rejection
  cases, 36 zero/invalid/inactive-pack fallback cases, and 12 three-generation
  pack-clear/reinstall sequences. The sequences preserve output buffers
  between generations. The reference retains the original 52-row selector
  bounds, substitutes ST row data and verifies four explicit row-index words
  before comparing all output bytes. These groups execute the original full
  Gamma builder 214 times in total, including references and baselines; 214 is
  not a count of independent cases.
- `memory-original.json` and `memory-protected.json`: original bootstrap,
  native registry and native mapper execution. Only startup locks, hardware
  preparation and cache/TLB instruction boundaries are modeled. Protection
  asks the real mapper for 18 RO/XN data pages and 4 RO/executable code pages.
  The ticket remains writable; register/flag, reserved-byte and ticket-byte
  preservation are checked.
- `tests/test_native_cp_protection.py` additionally compares the complete
  16 KiB L1 table and all seven reachable L2 tables from the two executions.
  Exactly 22 small-page entries change; descriptor differences are limited to
  the expected AP bits and the code pages' XN bit.
- `tests/test_native_cp_policy.py` executes the actual Thumb classifier and
  validator. Nonzero invalid native bytes cannot enter LEGACY even if the old
  A7L6 payload is valid. All six old grids must pass FNV and canonical signed
  byte checks before an entirely zero native window can select LEGACY.

Run the full, no-skips suite with `scripts/verify_native_firmware.py` as described
in the [development guide](../../../../docs/NATIVE-FIRMWARE-COMPONENTS.zh-CN.md).
To regenerate just the Gamma report, use the same environment and a new output
path:

```text
python -m tools.native_recipe.cp_gamma_probe <pinned-CP-path> --json <new-report.json>
```

For memory records, call `replay_main_mmu(cp_bytes)` and
`replay_main_mmu(cp_bytes, executable_code=True, immutable=True)` from
`tools.native_recipe.cp_memory`; the protection pytest performs both and
checks the whole page-table difference. These APIs return JSON-serializable
reports and do not write a CP file or access a camera.

Software descriptor replay does not model physical MMU enforcement, DMA,
cache coherency or the entire firmware's allocation lifetime. Gamma component
fallback does not establish whole-generation rollback. No installation
capability is emitted by these probes.

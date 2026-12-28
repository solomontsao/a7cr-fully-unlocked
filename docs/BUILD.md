# Rebuilding A7CR Firmware Studio 1.1.0-rc4

Use the same `v1.1.0-rc4` source tag to reproduce the historical release on both platforms. Build locally on Apple Silicon with macOS 14+ or on Windows with x64 CPython. Record compatibility-layer results separately. Use fresh output and evidence directories and preserve existing applications, jobs and backups.

Read the [local release process in English and Chinese](LOCAL-RELEASE.zh-CN.md) before checking out an older tag. Keep all candidates local through independent review and acceptance.

## Shared fixed inputs

Git omits `AppIcon.icns` and two large updater images. The complete platform source ZIPs already contain them. When using a Git checkout, restore the three assets from the original fixed Mac source archive:

```sh
python scripts/restore_release_assets.py --source-archive /absolute/path/A7CR-Firmware-Studio-1.0.0-rc1-source.zip
```

This script accepts only that original ZIP with SHA-256 `8f658cd0e9a445bf928c52b91eaf20936eea6862ccb494bbdbbaeaa1b20ef1c9`. It does not accept either new rc4 source ZIP. GitHub's automatically generated Source code ZIP is not the complete attached source archive.

The original Sony 2.01 DAT is 1,140,252,120 bytes with SHA-256 `6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128`. Obtain it from a verified existing package, or use the hash-pinned input preparation scripts. Custom firmware 2.30 is not a substitute for `--official-dat`.

Keep `.gitattributes` and the exact bytes of assets and the compressed legacy test fixture. The fixture is a bounded XOR delta used only by tests; it reconstructs a legacy image with its existing fixed SHA and is not an application runtime resource. No private signing key or camera-specific backup belongs in the release.

## Windows x64

Use CPython 3.12.10 x64 (with Tcl/Tk), `requirements-windows-build.txt` and NSIS 3.13. NSIS ZIP SHA-256 is `ba63dffc4410ee89193e1cb5a41989991bd77c61068da17e3156d136b7b0b3d8`. The build checks PE architecture, fixed inputs and actual frozen entry points.

The Windows build tests ACL recovery with synthetic records, a real restricted token, and both source and frozen versions of Task Runner. Use an authorized elevated **isolated local test account** with empty application data directories and no existing jobs or ACL-repair records. The verifier refuses to remove or repurpose existing records. Preserve them and keep the check enabled. The product GUI normally runs unelevated and requests UAC only for explicit maintenance actions.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements-windows-build.txt
# Restore fixed assets only if this is an incomplete Git checkout.
& .\.venv\Scripts\python.exe scripts\build_windows.py --official-dat '<Sony DAT>' --output '<new output>' --makensis '<nsis-3.13\makensis.exe>'
if ($LASTEXITCODE -ne 0) { throw 'Native build or program/ACL validation failed' }
& .\.venv\Scripts\python.exe scripts\verify_windows_install.py --release-dir '<same output>' --output '<same output>\validation\installer'
if ($LASTEXITCODE -ne 0) { throw 'Install/uninstall validation failed' }
& .\.venv\Scripts\python.exe scripts\finalize_windows_release.py --release-dir '<same output>' --commit '<verified actual source commit>'
if ($LASTEXITCODE -ne 0) { throw 'Finalization failed' }
```

Replace placeholders before executing; stop dependent steps after any failed command, including environment/dependency setup. The installer verifier also requires no existing application installation in that test account. Do not delete registry entries or user data to bypass it.

`build_windows.py` runs source tests, PyInstaller, native x64 checks, actual engine selfcheck, original DAT validation, GUI checks, frozen entry-point tests and `verify_windows_permissions.py`. It creates portable ZIP and NSIS Setup only after these pass. Installation uses an exact file manifest; only the root original DAT is stored uncompressed, so nested `docs/firmware` files are included. Finalization additionally requires the actual installer result, then archives source/evidence and hashes.

## macOS Apple Silicon

Use arm64 CPython 3.12.10, Xcode Command Line Tools and `requirements-build.txt`. The GUI targets macOS 14.0. macOS `v1.0.0-rc1` remains a historical package; its tag is used only when reproducing that older package or restoring its fixed source assets.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
# Restore fixed assets only if this is an incomplete Git checkout.
.venv/bin/python scripts/build_macos.py --official-dat '<Sony DAT>' --output '<new output>' --dmg
.venv/bin/python scripts/finalize_macos_release.py --release-dir '<same output>' --commit '<verified actual source commit>'
```

Run sequentially and stop after a failure. The builder runs source tests and 15 Terminal protocol checks generated from the actual Swift source. Those protocol checks deliberately use test substitutes for sudo and the camera engine; they are not real privilege prompts. It then builds and tests the real App/engine, original DAT, GUI, Mach-O architecture/dependencies, ad-hoc signature, DMG and read-only mounted file/link equality. It verifies the source asset manifest without rewriting it.

`validation/result.json`, `terminal-protocol/result.json`, actual DMG verification and mounted-content matching must all pass before finalization. The package is ad-hoc signed and not Apple notarized. The build and checks do not connect to a camera.

## Local review and manual release

The finalization scripts above produce local archives and checksums. Record the full source commit, verified inputs, platform, actual test results, file names, byte counts and SHA-256 values. Have an independent reviewer check the final packages against the local manifest, source tree, test results and installation evidence. Keep the final archive digest outside that archive.

Keep candidates out of remote repositories, build services and draft releases. After the agreed acceptance checks pass, manually upload the exact files covered by the agreed release scope. Verify the tag’s commit and compare the downloaded files to the local manifest. Rebuilding, signing or repackaging can change the bytes. Changed files need fresh checks and acceptance.

The [rc4 validation report](RC4-VALIDATION.zh-CN.md) records the original build and publication. Historical run IDs and test counts apply only to those packages.

## Runtime boundaries

Shared engine code preserves target identity, firmware signatures and version conditions, complete original backups, bounded updater write windows, exact pre-write comparison and final raw readback. rc4 admits only the four valid DAT2/DAT3 FAT time words through a complete-image canonical SHA check; no other FAT/data field is ignored. The Windows permission repair is a local host action with explicit UAC, not a device command. Detailed scope and evidence distinctions are in [RC4-FIELD-REPORT.zh-CN.md](RC4-FIELD-REPORT.zh-CN.md).

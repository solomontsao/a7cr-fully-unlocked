# A7CR Firmware Studio · macOS and Windows source builds

Desktop applications for internal A7CR service evaluation. Use the source tag for the intended release: macOS `v1.0.0-rc1`, Windows `v1.1.0-rc2`.
The app imports research-signed custom DAT firmware, installs or repairs the
reviewed A7CR updater, prepares a verified update card, and provides the original
updater plus Sony 2.01 DAT for the staged factory restoration workflow.

This release is a hardware-acceptance candidate. No new camera flash, USB takeover,
cold-start or complete restoration was performed during this build. Offline tests
and file checks never set `factory_restored` or `hardware_acceptance` to true.

## Shared assets

The Git repository omits two large updater images and the original Mac icon. Download `A7CR-Firmware-Studio-1.0.0-rc1-source.zip` from the Mac Release and restore the hash-pinned assets:

```sh
python scripts/restore_release_assets.py --source-archive /absolute/path/A7CR-Firmware-Studio-1.0.0-rc1-source.zip
```

This exact original ZIP remains the common asset source for Windows 1.1.0-rc2. The complete Windows source archive already contains these assets; restoring them is unnecessary if they are present and valid. The build also needs the genuine Sony A7CR 2.01 DAT with the hash shown below.

## Windows x64

Use x64 CPython 3.12 on Windows, including Tcl/Tk, and NSIS 3.13. From the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements-windows-build.txt
& .\.venv\Scripts\python.exe scripts\build_windows.py --official-dat 'C:\inputs\BODYDATA.DAT' --output 'C:\fresh-output' --makensis 'C:\tools\nsis-3.13\makensis.exe'
& .\.venv\Scripts\python.exe scripts\verify_windows_install.py --release-dir 'C:\fresh-output' --output 'C:\fresh-output\validation\installer'
& .\.venv\Scripts\python.exe scripts\finalize_windows_release.py --release-dir 'C:\fresh-output' --commit '<actual source commit>'
```

Replace the example paths. Build output must be empty and each evidence directory must be new. The installer test refuses to proceed if the test account already has the application installed.

The build runs the test suite, freezes three EXEs with one shared runtime, inspects host PE architectures, verifies the original DAT with the actual packaged engine, exercises GUI and Task Runner entrypoints, and builds a portable ZIP plus installer. The separate installer test verifies every installed file, rejection of a non-empty destination, the installed engine, uninstall, and preservation of user-created files and synthetic job backups. These scripts never access a camera or write an update card.

The NSIS installer and uninstaller use exact generated file lists. Only the root `firmware/BODYDATA-2.01.DAT` switches compression off; nested directories or files named `firmware` remain included and are verified against the same package manifest.

Finalization requires the package, frozen-entrypoint and installer checks to pass before creating source/validation archives and final checksums. Inspect `validation/environment.json`, `tests.stdout.txt`, `pytest.xml`, `host-binaries.json`, `frozen-entrypoints/result.json`, `installer/result.json` and `provenance.json` for the actual environment, evidence and source commit. Windows binaries have no Authenticode signature.

`.github/workflows/windows-native.yml` uses a Windows x64 runner and pinned action commits. `scripts/fetch_windows_inputs.ps1` obtains verified existing Release inputs through the runner's GitHub authorization and extracts the DAT using 7-Zip's DMG/APFS support. Normal `windows-native` pushes verify software; an explicit publish workflow input or release commit marker publishes a new prerelease after the checks, without replacing an existing tag/release.

See [Windows usage and driver installation](WINDOWS.zh-CN.md) for the WinUSB steps and device workflows.

## macOS Apple Silicon

To reproduce the published Mac package, first check out `v1.0.0-rc1`. Current shared source can produce a newer candidate; do not identify it as the original Release.

Use macOS on Apple Silicon, Xcode Command Line Tools and Python 3.12. Create a venv,
install `requirements-build.txt`, and run:

```sh
python -m pytest -q tests
python scripts/build_macos.py --official-dat /absolute/path/BODYDATA.DAT --output /absolute/path/fresh-output --dmg
```

The official input must have SHA-256
`6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128`.
The app bundles its Python runtime and dependencies. Users need not install Python.
Build output uses ad-hoc signing; Developer ID notarization is not claimed.

## Components

`ui/App.swift` is the native AppKit frontend and one-shot Terminal launcher.
`engine/main.py` owns the command interface, asset checks and host operation lock.
`engine/firmware.py` verifies DAT framing, signatures and every encrypted block.
`engine/device.py` implements strict device responses, verified backups, updater
writes and recovery preparation. `engine/card.py` stages files without replacing
existing firmware. `engine/transport` retains the supplied A7CR transport code,
with original sources and notices preserved.

Firmware flashing is initiated on the camera after card preparation. Two updater
backups stored on one computer are reported as two copies on the same storage
device. Per-device identity and calibration are not replaced with generic images.

See `docs/USAGE.zh-CN.txt`, `docs/WINDOWS.zh-CN.md`, the delivered audit report, and `licenses/` for scope and
provenance. The research private signing key is not distributed.

## 跨平台检出注意事项

仓库的 `.gitattributes` 固定源码换行，并要求 `assets/` 保持逐字节原样。不要对已固定 SHA-256 的 JSON、PEM、updater 或 worker 自动转换换行；Windows 的 `core.autocrlf` 也不应改写这些资产。完整 source ZIP 同样带有该属性文件。


# A7CR Firmware Studio 1.0.0-rc1

Native macOS 14+ Apple Silicon application for internal A7CR service evaluation.
The app imports research-signed custom DAT firmware, installs or repairs the
reviewed A7CR updater, prepares a verified update card, and provides the original
updater plus Sony 2.01 DAT for the staged factory restoration workflow.

This release is a hardware-acceptance candidate. No new camera flash, USB takeover,
cold-start or complete restoration was performed during this build. Offline tests
and file checks never set `factory_restored` or `hardware_acceptance` to true.

## Rebuild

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

See `docs/使用说明.txt`, the delivered audit report, and `licenses/` for scope and
provenance. The research private signing key is not distributed.

"""Restore hash-pinned large build assets from the matching Release source ZIP.

Download A7CR-Firmware-Studio-1.0.0-rc1-source.zip from this repository's
Release, then run this script. No network, USB or camera commands are used.
"""
from pathlib import Path
import argparse
import hashlib
import zipfile
import json
import os

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_SHA = "8f658cd0e9a445bf928c52b91eaf20936eea6862ccb494bbdbbaeaa1b20ef1c9"
NAMES = ("AppIcon.icns", "assets/nflasha1.factory.bin", "assets/nflasha1.pin.bin")


def restore(path):
    with Path(path).open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE_SHA:
            raise ValueError("Source archive SHA-256 does not match v1.0.0-rc1")
    manifest = json.loads((ROOT / "docs/RELEASE-SOURCE-MANIFEST.json").read_text())
    with zipfile.ZipFile(path) as archive:
        for name in NAMES:
            data = archive.read("A7CR-Firmware-Studio-source/" + name)
            if hashlib.sha256(data).hexdigest() != manifest[name]:
                raise ValueError("Asset hash mismatch: " + name)
            target = ROOT / name
            if target.is_symlink():
                raise ValueError("Asset target is a symlink: " + name)
            if target.exists():
                if hashlib.sha256(target.read_bytes()).hexdigest() != manifest[name]:
                    raise ValueError("Existing asset differs; preserved: " + name)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
            print("verified", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-archive", required=True, type=Path)
    restore(parser.parse_args().source_archive)

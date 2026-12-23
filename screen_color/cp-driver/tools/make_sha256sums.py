#!/usr/bin/env python3
"""make_sha256sums.py — (re)write round7/v2b/cp-driver/SHA256SUMS.

Covers every regular file under round7/v2b/cp-driver/ except SHA256SUMS itself and
the self-referential evidence/sha256sums_check.txt (and __pycache__ / .DS_Store
junk).  Format is `shasum -a 256 -c` compatible.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CP = HERE.parent
OUT = CP / "SHA256SUMS"
EXCLUDE = {"SHA256SUMS", "evidence/sha256sums_check.txt"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    files = []
    for p in CP.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(CP)
        if rel.as_posix() in EXCLUDE:
            continue
        if "__pycache__" in rel.parts or p.name == ".DS_Store" or p.name.endswith(".pyc"):
            continue
        files.append(rel)
    files.sort(key=lambda r: r.as_posix())
    lines = [f"{sha256_file(CP / r)}  ./{r.as_posix()}" for r in files]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT} ({len(lines)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

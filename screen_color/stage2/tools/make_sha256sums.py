#!/usr/bin/env python3
"""make_sha256sums.py — write SHA256SUMS for round7/v2b/stage2 (V2-B UXC).

Covers everything under v2b/stage2/ except volatile/build dirs and the files
that are regenerated after the manifest is written:
  excluded dirs:  out/  build/  __pycache__/  .git/
  excluded files: SHA256SUMS  evidence/sha256sums_check.txt  .DS_Store
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE2 = HERE.parent
EXCLUDE_DIRS = {"out", "build", "__pycache__", ".git"}
# volatile run logs (timings / random temp paths / regenerated after the sums)
EXCLUDE_FILES = {
    "SHA256SUMS", "evidence/sha256sums_check.txt", ".DS_Store",
    "evidence/test_worker_host.log", "evidence/test_driver_mock.log",
    "evidence/test_remount_probe_host.log",
}


def main() -> int:
    rows = []
    for p in sorted(STAGE2.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(STAGE2).as_posix()
        parts = set(rel.split("/")[:-1])
        if parts & EXCLUDE_DIRS:
            continue
        if rel in EXCLUDE_FILES or p.name == ".DS_Store":
            continue
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        rows.append((h, rel))
    out = HERE.parent / "SHA256SUMS"
    out.write_text("".join(f"{h}  {rel}\n" for h, rel in rows), encoding="utf-8")
    print(f"wrote {out} ({len(rows)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

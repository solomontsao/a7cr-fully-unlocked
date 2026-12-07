"""Small, device-independent primitives shared by the desktop helper."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
import pwd
from pathlib import Path

VERSION = "1.0.0-rc1"
SCHEMA = "a7cr-studio/1"
AUTHORIZATION = "A7CR_INTERNAL_SERVICE"


def digest_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for data in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_json(path: Path, data: dict) -> None:
    """Create a receipt once. Never replace an existing operation record."""
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(path, 0o600)
    if os.geteuid() == 0 and os.environ.get("SUDO_UID", "").isdigit():
        uid = int(os.environ["SUDO_UID"])
        if uid > 0:
            os.chown(path, uid, pwd.getpwuid(uid).pw_gid)


def assert_regular(path: Path) -> Path:
    path = Path(path).absolute()
    if path.is_symlink() or not path.is_file():
        raise ValueError("请选择本机上的普通文件，不能使用符号链接。")
    return path

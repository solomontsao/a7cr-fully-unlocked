#!/usr/bin/env python3
"""Exercise Linux ext2 transaction primitives in a newly created temporary image.

Run with sudo on Linux. This is a real filesystem regression, not a camera test
or an execution of the ARM worker. The only block device ever mounted/detached
is a new loop mapping verified to belong to this invocation's temporary image.
There is deliberately no option accepting a block device, image, or mount root.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "a7cr-ext2-transactions-v1"
CASE_NAMES = (
    "hardlink_preserves_inode_and_payload",
    "same_inode_rename_is_noop",
    "rename_preserves_open_old_inode",
    "unlink_held_inode_retains_allocation",
    "close_held_inode_reclaims_allocation",
    "directory_growth_persists_and_reuses",
)
IMAGE_BYTES = 128 * 1024 * 1024
BLOCK_SIZE = 1024


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def command(arguments: list[str]) -> str:
    result = subprocess.run(arguments, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise RuntimeError(f"{Path(arguments[0]).name} failed ({result.returncode}): "
                           f"{result.stderr.strip()}")
    return result.stdout


def source_metadata() -> dict:
    # sudo may run a checkout owned by the ordinary GitHub runner account.
    base = ["git", "-c", f"safe.directory={ROOT}", "-C", str(ROOT)]
    commit = command(base + ["rev-parse", "HEAD"]).strip()
    require(re.fullmatch(r"[0-9a-f]{40}", commit) is not None, "Invalid source commit")
    dirty = bool(command(base + ["status", "--porcelain", "--untracked-files=all"]).strip())
    return {"source_commit": commit, "source_dirty": dirty,
            "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def unescape_mount(value: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), value)


def mount_record(mount_root: Path) -> dict | None:
    found = []
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ", 1)
        before, after = left.split(), right.split()
        if unescape_mount(before[4]) == str(mount_root):
            found.append({"major_minor": before[2], "filesystem": after[0],
                          "source": unescape_mount(after[1])})
    require(len(found) <= 1, "Unexpected stacked temporary mount")
    return found[0] if found else None


def verify_loop(loop: str, image: Path) -> None:
    require(re.fullmatch(r"/dev/loop[0-9]+", loop) is not None, "Unexpected loop path")
    rows = json.loads(command(["losetup", "--list", "--json", "--output",
                               "NAME,BACK-FILE,RO", loop])).get("loopdevices", [])
    require(len(rows) == 1, "Temporary loop mapping is missing or ambiguous")
    row = rows[0]
    require(row["name"] == loop and Path(row["back-file"]).resolve() == image.resolve(),
            "Loop backing file does not match this invocation's temporary image")
    require(row["ro"] in (False, 0), "Temporary loop is unexpectedly read-only")
    require(stat.S_ISREG(image.stat().st_mode), "Temporary image is not a regular file")


def verify_mount(loop: str, image: Path, mount_root: Path) -> None:
    verify_loop(loop, image)
    record = mount_record(mount_root)
    require(record is not None, "Temporary mount is missing")
    loop_stat = os.stat(loop)
    expected = f"{os.major(loop_stat.st_rdev)}:{os.minor(loop_stat.st_rdev)}"
    require(record["filesystem"] == "ext2" and record["major_minor"] == expected,
            "Temporary mount is not the newly attached ext2 image")
    require(Path(record["source"]).resolve() == Path(loop).resolve(),
            "Temporary mount source is not this invocation's loop mapping")


class Filesystem:
    def __init__(self, mount_root: Path):
        self.root = mount_root
        self.fd = os.open(mount_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.libc.syncfs.argtypes = [ctypes.c_int]
        self.libc.syncfs.restype = ctypes.c_int

    def close(self) -> None:
        os.close(self.fd)

    def sync(self, directory: Path | None = None) -> None:
        if directory is not None:
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        if self.libc.syncfs(self.fd):
            raise OSError(ctypes.get_errno(), "syncfs failed on temporary ext2 image")

    def space(self) -> dict:
        result = os.fstatvfs(self.fd)
        require(result.f_bsize == BLOCK_SIZE and result.f_frsize == BLOCK_SIZE,
                "Expected 1 KiB ext2 allocation units")
        return {"free_blocks": result.f_bfree, "available_blocks": result.f_bavail,
                "free_inodes": result.f_ffree}


def fingerprint(path: Path) -> dict:
    info = path.stat(follow_symlinks=False)
    require(stat.S_ISREG(info.st_mode), "Expected a regular test file")
    return {"inode": info.st_ino, "device": info.st_dev, "links": info.st_nlink,
            "size": info.st_size, "allocated_blocks": info.st_blocks * 512 // BLOCK_SIZE,
            "mode": stat.S_IMODE(info.st_mode), "uid": info.st_uid, "gid": info.st_gid,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def write_dense(path: Path, size: int, value: int) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    try:
        chunk = bytes([value]) * 65536
        at = 0
        while at < size:
            written = os.write(fd, chunk[:min(len(chunk), size - at)])
            require(written > 0, "Short write made no progress")
            at += written
        os.fchmod(fd, 0o644)
        os.fsync(fd)
    finally:
        os.close(fd)


def run_cases(fs: Filesystem, cases: list[dict]) -> None:
    transaction = fs.root / "transaction"
    transaction.mkdir(mode=0o700)
    live, back, stage = (transaction / name for name in ("live", "back", "stage"))
    write_dense(live, 6 * 1024 * 1024 + 333, 0x31)
    fs.sync(transaction)
    original, before = fingerprint(live), fs.space()
    directory_before = transaction.stat().st_blocks
    os.link(live, back, follow_symlinks=False)
    # The firmware flushes its verified original/backup through read-only FDs.
    for path in (live, back):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    fs.sync(transaction)
    linked, link_space = fingerprint(back), fs.space()
    directory_growth = (transaction.stat().st_blocks - directory_before) * 512 // BLOCK_SIZE
    require(linked["inode"] == original["inode"] and linked["device"] == original["device"],
            "Hard link unexpectedly created a different inode")
    for key in ("size", "allocated_blocks", "mode", "uid", "gid", "sha256"):
        require(linked[key] == original[key], f"Hard link changed {key}")
    require(linked["links"] == 2 and live.stat().st_nlink == 2, "Hard link count is wrong")
    require(link_space["free_inodes"] == before["free_inodes"], "Hard link allocated an inode")
    require(before["free_blocks"] - link_space["free_blocks"] == directory_growth,
            "Hard link allocated blocks beyond directory growth")
    cases.append({"name": CASE_NAMES[0], "ok": True,
                  "details": {"payload_bytes": original["size"],
                              "payload_allocated_blocks": original["allocated_blocks"],
                              "additional_inodes": 0, "additional_payload_blocks": 0,
                              "directory_growth_blocks": directory_growth,
                              "readonly_descriptor_fsync": True}})

    os.rename(back, live)
    fs.sync(transaction)
    require(live.exists() and back.exists(), "Same-inode rename unexpectedly removed a name")
    require(fingerprint(back) == linked and fingerprint(live) == linked,
            "Same-inode rename changed the file or metadata")
    require(fs.space() == link_space, "Same-inode rename changed allocation")
    cases.append({"name": CASE_NAMES[1], "ok": True,
                  "details": {"both_names_remain": True, "link_count": 2}})

    old_fd = os.open(live, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        write_dense(stage, original["size"], 0x72)
        new = fingerprint(stage)
        fs.sync(transaction)
        staged_space = fs.space()
        os.rename(stage, live)
        fs.sync(transaction)
        require(fingerprint(live) == new and not stage.exists(), "Stage rename did not install new inode")
        require(fingerprint(back)["sha256"] == original["sha256"], "Backup lost original content")
        require(os.pread(old_fd, 64, 0) == bytes([0x31]) * 64, "Open old descriptor changed content")
        require(fs.space() == staged_space, "Rename unexpectedly reclaimed the linked old inode")
        cases.append({"name": CASE_NAMES[2], "ok": True,
                      "details": {"live_is_new_inode": True, "backup_is_old_inode": True,
                                  "old_descriptor_reads_original": True}})

        os.unlink(back)
        fs.sync(transaction)
        held = os.fstat(old_fd)
        unlinked_space = fs.space()
        require(held.st_nlink == 0, "Old descriptor did not become an unlinked inode")
        require(unlinked_space == staged_space, "Unlink reclaimed an inode still held open")
        require(os.pread(old_fd, 64, 0) == bytes([0x31]) * 64, "Unlinked descriptor lost its content")
        cases.append({"name": CASE_NAMES[3], "ok": True,
                      "details": {"unlinked_inode_still_allocated": True,
                                  "retained_blocks": original["allocated_blocks"],
                                  "free_blocks_increase": 0, "free_inodes_increase": 0}})
        os.close(old_fd)
        old_fd = -1
        fs.sync(transaction)
        closed_space = fs.space()
        freed_blocks = closed_space["free_blocks"] - unlinked_space["free_blocks"]
        freed_inodes = closed_space["free_inodes"] - unlinked_space["free_inodes"]
        require(freed_blocks == original["allocated_blocks"] and freed_inodes == 1,
                "Closing the last old descriptor did not reclaim exactly its allocation")
        require(fingerprint(live) == new, "Reclaiming the old inode changed the new live file")
        cases.append({"name": CASE_NAMES[4], "ok": True,
                      "details": {"freed_blocks": freed_blocks, "freed_inodes": freed_inodes,
                                  "new_live_payload_preserved": True}})
    finally:
        if old_fd >= 0:
            os.close(old_fd)

    entries = fs.root / "directory-growth"
    entries.mkdir(mode=0o700)
    seed = entries / "seed"
    write_dense(seed, 1, 0x53)
    fs.sync(entries)
    seed_before = fingerprint(seed)
    initial_directory = entries.stat()
    initial_space = fs.space()
    names = [entries / (f"link-{index:04d}-" + "x" * 200) for index in range(1024)]
    for name in names:
        os.link(seed, name, follow_symlinks=False)
    fs.sync(entries)
    grown_directory = entries.stat()
    grown_space = fs.space()
    growth_blocks = (grown_directory.st_blocks - initial_directory.st_blocks) * 512 // BLOCK_SIZE
    require(growth_blocks > 0 and grown_directory.st_size > initial_directory.st_size,
            "Directory did not grow in the real ext2 filesystem")
    require(grown_space["free_inodes"] == initial_space["free_inodes"],
            "Hard-link directory growth allocated file inodes")
    require(initial_space["free_blocks"] - grown_space["free_blocks"] == growth_blocks,
            "Directory growth allocation is not explained by its block tree")
    require(fingerprint(seed)["allocated_blocks"] == seed_before["allocated_blocks"],
            "Directory entries duplicated seed payload allocation")
    for name in names:
        os.unlink(name)
    fs.sync(entries)
    emptied_directory = entries.stat()
    require(emptied_directory.st_size == grown_directory.st_size and
            emptied_directory.st_blocks == grown_directory.st_blocks,
            "Expected ext2 directory allocation to persist after unlink")
    require(fs.space() == grown_space and seed.stat().st_nlink == 1,
            "Unlinking hard-link names changed persistent directory accounting")
    # The same free directory slots must be reusable across another cycle.
    for name in names:
        os.link(seed, name, follow_symlinks=False)
    fs.sync(entries)
    require(fs.space() == grown_space, "Repeated entries caused unexpected further growth")
    for name in names:
        os.unlink(name)
    fs.sync(entries)
    require(fs.space() == grown_space, "Repeated cleanup changed directory allocation")
    cases.append({"name": CASE_NAMES[5], "ok": True,
                  "details": {"entry_count": len(names), "entry_name_bytes": len(names[0].name),
                              "growth_blocks": growth_blocks,
                              "growth_persists_after_unlink": True,
                              "second_cycle_reuses_directory_slots": True,
                              "additional_file_inodes": 0}})


def verify() -> dict:
    report = {"schema": SCHEMA, "ok": False, "platform": platform.system(),
              "block_size": BLOCK_SIZE, "camera_io": False,
              "scope": "Real Linux ext2 filesystem primitives in a fresh temporary image; "
                       "not ARM worker execution or camera acceptance",
              "image_bytes": IMAGE_BYTES, "cases": [], "isolation": {}}
    report.update(source_metadata())
    require(platform.system() == "Linux", "This regression requires Linux; it must not be skipped in Linux CI")
    require(os.geteuid() == 0, "This regression requires sudo to attach and mount its new loop image")
    for executable in ("mkfs.ext2", "losetup", "mount", "umount"):
        require(shutil.which(executable) is not None, f"Required executable is missing: {executable}")
    temporary = Path(tempfile.mkdtemp(prefix="a7cr-ext2-transaction-"))
    image, mount_root = temporary / "new-image.ext2", temporary / "mount"
    loop = None
    fs = None
    failure = None
    try:
        mount_root.mkdir(mode=0o700)
        with image.open("xb") as stream:
            stream.truncate(IMAGE_BYTES)
            stream.flush()
            os.fsync(stream.fileno())
        report["isolation"]["created_temporary_image"] = True
        command(["mkfs.ext2", "-q", "-F", "-b", str(BLOCK_SIZE), "-m", "0", "-I", "256", str(image)])
        loop = command(["losetup", "--find", "--show", "--nooverlap", str(image)]).strip()
        report["isolation"]["attached_new_loop"] = True
        verify_loop(loop, image)
        report["isolation"]["verified_loop_backing"] = True
        command(["mount", "-t", "ext2", "-o", "rw,nosuid,nodev,noexec,noatime", loop, str(mount_root)])
        verify_mount(loop, image, mount_root)
        report["isolation"]["verified_ext2_mount"] = True
        fs = Filesystem(mount_root)
        run_cases(fs, report["cases"])
        require(tuple(case["name"] for case in report["cases"]) == CASE_NAMES, "Incomplete ext2 regression")
    except BaseException as error:
        failure = error
    finally:
        try:
            if fs is not None:
                fs.close()
            if mount_record(mount_root) is not None:
                require(loop is not None, "Refusing to unmount an unowned mount")
                verify_mount(loop, image, mount_root)
                command(["umount", str(mount_root)])
            require(mount_record(mount_root) is None, "Temporary ext2 mount remains active")
            report["isolation"]["unmounted"] = True
            if loop is not None:
                verify_loop(loop, image)
                command(["losetup", "--detach", loop])
                associated = json.loads(command(["losetup", "--list", "--json", "--output",
                                                  "NAME,BACK-FILE", "--associated", str(image)]))
                require(not associated.get("loopdevices"), "Temporary image remains attached")
            report["isolation"]["loop_detached"] = True
            shutil.rmtree(temporary)
            report["isolation"]["temporary_tree_removed"] = True
        except BaseException as cleanup_error:
            # Never recursively remove a still-mounted tree or detach an unverified device.
            if failure is None:
                failure = cleanup_error
            else:
                report["cleanup_error"] = f"{type(cleanup_error).__name__}: {cleanup_error}"
    if failure is not None:
        report["error"] = f"{type(failure).__name__}: {failure}"
    else:
        report["ok"] = True
    # Artifacts need no absolute workspace path or transient device identifier.
    encoded = json.dumps(report, ensure_ascii=False)
    encoded = encoded.replace(str(temporary), "<temporary-root>").replace(str(ROOT), "<source-root>")
    if loop is not None:
        encoded = encoded.replace(loop, "<temporary-loop>")
    return json.loads(encoded)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New JSON report path; an existing file is never overwritten")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Output already exists; choose a new report path")
    try:
        report = verify()
    except BaseException as error:
        report = {"schema": SCHEMA, "ok": False, "platform": platform.system(),
                  "camera_io": False, "error": f"{type(error).__name__}: {error}"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"ok": report["ok"], "case_count": len(report.get("cases", [])),
                      "platform": report["platform"]}, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

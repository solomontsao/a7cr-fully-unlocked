#!/usr/bin/env python3
"""mock_camera.py — in-process mock JIRITSU camera for stage2_driver tests (V4).

Emulates cmd 2/15/16/17/18 and the two camera-side workers, so the REAL
stage2_driver.py flow (request staging -> worker upload -> result parse ->
in-session enumerate + ext2 readback -> WBI drop -> verify/rollback) can be
tested on a Mac with no camera, no root, no USB:

  * a7apwrite.so upload   -> the x86_64 host-shim worker (build/host_runner)
                             runs against the mock camera root (same a7apwrite.c)
  * dump worker upload    -> emulated: mode1 enumerate text; mode0 read from a
                             virtual nflasha15 ext2 image (APFS-cloned from the
                             real dump), synced from the mock root's 3 files
                             with tools/ext2.py semantics (block map + i_size)
  * wbi.so upload         -> writes a valid 192 B A7WBR001 drop result
                             (drop1 -> mode0; before "*wbi4")

The mock root layout mirrors a real camera under a temp dir:
  <root>/usr/lib/appFw.so
  <root>/usr/share/app/string_english_f.uxc
  <root>/usr/share/app/string_simplifiedchinese_f.uxc
  <root>/tmp/jiritsu/...            (select/write/read/delete targets)
  <root>/dev/cnflasha15             -> symlink to the cloned ext2 image

Test-only fault knobs (env S2_MOCK_OPTS json):
  {"host_faults": ["--fail-pwrite-at", "1"]}   extra args for host_runner
  {"skip_sync": true}                           do not sync ext2 image from root
  {"wbi_bad": true}                             return an invalid WBI result
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE2 = HERE.parent
WS = STAGE2.parents[4]
sys.path.insert(0, str(STAGE2))
sys.path.insert(0, str(WS / "work" / "live" / "orch"))

import protocol  # noqa: E402

RUNNER = STAGE2 / "build" / "host_runner"
PROBE_RUNNER = STAGE2 / "build" / "host_runner_probe"
DUMP_WORKER_SHA = "593c89e56215c1f5ddeea2a8082d98d607f5745ea812d60f77b7f90fa158042f"
WBI_WORKER_SHA = "e8b98ff570c92e4e06ce8b70d4fdc2ecfc7af6dbba3228be35df92eb210044c4"
NFLASHA15_SIZE = 807403520

S2_REQUEST = "/tmp/jiritsu/a7cr.s2.request"
S2_RESULT = "/tmp/jiritsu/a7cr.s2.result"
S2_REMOUNT = "/tmp/jiritsu/a7cr.s2.remount"
PROBE_REQ_MAGIC = b"A7RPW001"
WBI_REQUEST = "/tmp/jiritsu/a7cr.wbi.request"
WBI_RESULT = "/tmp/jiritsu/a7cr.wbi.result"
G1_REQUEST = "/tmp/jiritsu/a7cr.g1.request"
G1_RESULT = "/tmp/jiritsu/a7cr.g1.result"
UPD_REQUEST = "/tmp/jiritsu/a7cr.updater.request"
UPD_RESULT = "/tmp/jiritsu/a7cr.updater.result"
UPD_CHUNK = "/tmp/jiritsu/a7cr.updater.chunk"
WORKER_PATH = "/tmp/jiritsu/libJit.so"
ALLOWED = {
    S2_REQUEST, S2_RESULT, S2_REMOUNT, WBI_REQUEST, WBI_RESULT,
    G1_REQUEST, G1_RESULT, UPD_REQUEST, UPD_RESULT, UPD_CHUNK, WORKER_PATH,
}

TARGET_PART = {
    "/usr/lib/appFw.so": "/lib/appFw.so",
    "/usr/share/app/string_english_f.uxc": "/share/app/string_english_f.uxc",
    "/usr/share/app/string_simplifiedchinese_f.uxc":
        "/share/app/string_simplifiedchinese_f.uxc",
}


class MockJiritsuError(Exception):
    pass


# ---------------------------------------------------------------------------
# ext2 in-place patch helper (block map + i_size) — mirrors the semantics the
# worker has on the real camera: write data blocks in place + set i_size.
# No block allocation: all three targets already own every block they need.
# ---------------------------------------------------------------------------
def _load_ext2():
    sys.path.insert(0, str(WS / "tools"))
    import ext2  # noqa: E402
    return ext2


def _iter_blocks(fs, ino):
    i = fs.inode(ino)
    bp = i["blocks"]
    bs4 = fs.bs // 4

    def ptrs(block):
        if not block:
            return []
        return list(struct.unpack("<%dI" % bs4, fs.block(block)))

    for b in bp[:12]:
        yield b
    for b in ptrs(bp[12]):
        yield b
    for p in ptrs(bp[13]):
        for b in ptrs(p):
            yield b
    for p2 in ptrs(bp[14]):
        for p1 in ptrs(p2):
            for b in ptrs(p1):
                yield b


def _alloc_free_block(fs, ino: int, img_path: Path) -> int:
    """Pick a free block from the group's block bitmap (mock allocation only).

    The real kernel allocates a free block during ftruncate(); the mock picks
    the first zero bit in a block group that has free blocks (starting with
    the inode's own group, like ext2's inode-goal allocator) and wires it into
    the inode's indirect block.  Bitmap/superblock counters are not updated —
    only the ext2 reader used for readback matters.
    """
    sb = fs.pread(1024, 1024)
    blocks_count = struct.unpack_from("<I", sb, 4)[0]
    ngroups = (blocks_count + fs.blocks_per_group - 1) // fs.blocks_per_group
    own = (ino - 1) // fs.inodes_per_group
    order = [own] + [g for g in range(ngroups) if g != own]
    for g in order:
        gd = fs.pread(fs.gd_block * fs.bs + g * 32, 32)
        bm_block = struct.unpack_from("<I", gd, 0)[0]
        free_b = struct.unpack_from("<H", gd, 12)[0]
        if free_b == 0 or bm_block == 0:
            continue
        bm = fs.pread(bm_block * fs.bs, fs.bs)
        for bit in range(fs.blocks_per_group):
            if not (bm[bit >> 3] >> (bit & 7)) & 1:
                blk = fs.first_data_block + g * fs.blocks_per_group + bit
                # Mark the bitmap bit used so a second growing file (V4 EN + ZH both
                # need one new block) cannot be given the same block.  Only the mock
                # reader's bitmap matters; superblock/group counters are not used.
                with open(img_path, "r+b") as _f:
                    _f.seek(bm_block * fs.bs + (bit >> 3))
                    cur = _f.read(1)[0]
                    _f.seek(bm_block * fs.bs + (bit >> 3))
                    _f.write(bytes([cur | (1 << (bit & 7))]))
                    _f.flush()
                return blk
    raise MockJiritsuError("no free block found in any group bitmap")


def ext2_patch_file(img_path: Path, part_path: str, data: bytes) -> dict:
    """Overwrite an existing ext2 file's blocks in place + set its i_size.

    If the new size needs one more data block than the inode currently maps
    (uxc_en: 155 -> 156 blocks; the REAL worker's ftruncate() also needs the
    kernel to allocate that block), one free block is allocated from the
    group-0 bitmap and linked through the single-indirect block — mirroring
    what ext2 does on a writable mount.
    """
    ext2 = _load_ext2()
    fs = ext2.Ext2(str(img_path))
    ino = fs.resolve(part_path)
    inc = fs.inode(ino)
    bs = fs.bs
    bp = inc["blocks"]
    mapped = [b for b in _iter_blocks(fs, ino) if b]
    have = len(mapped)
    need = (len(data) + bs - 1) // bs
    allocated = []
    if need > have:
        # only the single-indirect area may need growth (uxc_en: 155 -> 156);
        # appFw never changes size and files with double indirect are not grown.
        if bp[13] or bp[14]:
            raise MockJiritsuError("growth with double/triple indirect unsupported in mock")
        ind_block = bp[12]
        ind = list(struct.unpack("<%dI" % (bs // 4), fs.block(ind_block)))
        for k in range(have, need):
            nb = _alloc_free_block(fs, ino, img_path)
            ind[k - 12] = nb
            allocated.append(nb)
        with open(img_path, "r+b") as f:
            f.seek(ind_block * bs)
            f.write(struct.pack("<%dI" % (bs // 4), *ind))
            f.flush()
        mapped = [b for b in (list(bp[:12]) + [x for x in ind if x])]
    logical = mapped
    if len(logical) < need:
        raise MockJiritsuError(f"ext2_patch_file: {part_path} needs {need} blocks, "
                               f"have {len(logical)}")
    group = (ino - 1) // fs.inodes_per_group
    index = (ino - 1) % fs.inodes_per_group
    gd = fs.pread(fs.gd_block * bs + group * 32, 32)
    table = struct.unpack("<I", gd[8:12])[0]
    inode_off = table * bs + index * fs.inode_size
    old_size = inc["size"]
    # emulated i_blocks update: 1 indirect block + data blocks, 2 sectors/1 KiB block
    old_ib = struct.unpack("<I", fs.pread(inode_off + 28, 4))[0]
    new_ib = old_ib
    if bs == 1024 and not bp[13] and not bp[14]:
        new_ib = (need + (1 if bp[12] else 0)) * 2
    with open(img_path, "r+b") as f:
        for k in range(need):
            chunk = data[k * bs:(k + 1) * bs]
            f.seek(logical[k] * bs)
            f.write(chunk)
        f.seek(inode_off + 4)
        f.write(struct.pack("<I", len(data)))
        if new_ib != old_ib:
            f.seek(inode_off + 28)
            f.write(struct.pack("<I", new_ib))
        f.flush()
        os.fsync(f.fileno())
    return {"inode": ino, "old_size": old_size, "new_size": len(data),
            "blocks_used": need, "blocks_allocated": len(logical),
            "new_blocks_allocated": allocated,
            "i_blocks_sectors_before": old_ib, "i_blocks_sectors_after": new_ib}


def rebuild_mock_image(src_image: Path, dst_image: Path) -> None:
    """APFS-clone the 770 MB nflasha15 dump -> mock virtual image."""
    dst_image.parent.mkdir(parents=True, exist_ok=True)
    if dst_image.exists():
        dst_image.unlink()
    try:
        proc = subprocess.run(["cp", "-c", str(src_image), str(dst_image)],
                              capture_output=True, text=True)
        if proc.returncode == 0 and dst_image.is_file():
            return
    except Exception:  # noqa: BLE001
        pass
    shutil.copyfile(src_image, dst_image)


# ---------------------------------------------------------------------------
# MockSession / MockBackend
# ---------------------------------------------------------------------------
class MockSession:
    def __init__(self, root: Path, opts: dict | None = None):
        self.root = Path(root)
        self.opts = opts or {}
        self.mounted = False
        self.selected: str | None = None
        self.entered = True
        self.worker_runs = 0
        self.probe_runs = 0
        self.dump_runs = 0
        self.wbi_runs = 0
        self._synced = {}
        self.commands: list[tuple[int, str]] = []
        self.on_command = None
        self.image = self.root / "dev" / "cnflasha15"
        if "host_faults" in self.opts:
            self.host_faults = list(self.opts["host_faults"])
        else:
            self.host_faults = []
        self.probe_faults = list(self.opts.get("probe_faults", []))

    # -- path mapping -----------------------------------------------------
    def _cam_path(self, path: str) -> Path:
        return self.root / path.lstrip("/")

    def _read(self, path: str) -> bytes:
        p = self._cam_path(path)
        if not p.is_file():
            return b""
        return p.read_bytes()

    def _write(self, path: str, data: bytes) -> None:
        p = self._cam_path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def _delete(self, path: str) -> bool:
        p = self._cam_path(path)
        if p.is_file():
            p.unlink()
            return True
        return False

    # -- JIRITSU ----------------------------------------------------------
    def jiritsu(self, cmd: int, payload: bytes) -> bytes:
        if cmd == 2:
            if payload == protocol.MOUNT_PAYLOAD:
                self.mounted = True
                self.commands.append((cmd, "mount"))
            elif payload == protocol.UMOUNT_PAYLOAD:
                self.mounted = False
                self.commands.append((cmd, "umount"))
            else:
                raise MockJiritsuError(f"bad mount payload {payload!r}")
            return b""
        if cmd == 15:  # select
            if not payload.startswith(b"\x00") or not payload.endswith(b"\x00"):
                raise MockJiritsuError("bad select payload")
            path = payload[1:-1].decode("ascii")
            if path not in ALLOWED:
                raise MockJiritsuError(f"path not allowed: {path!r}")
            self.selected = path
            self.commands.append((cmd, path))
            return b""
        if cmd == 16:  # write selected + trigger
            if self.selected is None:
                raise MockJiritsuError("cmd16 without select")
            if not payload.startswith(b"\x00\xff\x00"):
                raise MockJiritsuError("bad cmd16 prefix")
            data = payload[3:]
            path = self.selected
            self.commands.append((cmd, path))
            self._write(path, data)
            if path == WORKER_PATH:
                self._run_worker(data)
            return b""
        if cmd == 17:  # read selected
            if self.selected is None:
                raise MockJiritsuError("cmd17 without select")
            self.commands.append((cmd, self.selected))
            return self._read(self.selected)
        if cmd == 18:  # delete selected
            if self.selected is None:
                raise MockJiritsuError("cmd18 without select")
            self.commands.append((cmd, self.selected))
            if not self._delete(self.selected):
                raise MockJiritsuError("delete: not found")
            return b""
        raise MockJiritsuError(f"cmd {cmd} not supported")

    def jiritsu_allow_command_failure(self, cmd: int, payload: bytes):
        """Same as jiritsu() but a missing-file select/read/delete -> None."""
        try:
            if cmd == 15:
                if not payload.startswith(b"\x00") or not payload.endswith(b"\x00"):
                    raise MockJiritsuError("bad select payload")
                path = payload[1:-1].decode("ascii")
                if path not in ALLOWED:
                    raise MockJiritsuError(f"path not allowed: {path!r}")
                self.selected = path
                if not self._cam_path(path).is_file():
                    return None
                return b""
            if cmd == 17:
                if self.selected is None:
                    return None
                p = self._cam_path(self.selected)
                if not p.is_file():
                    return None
                return p.read_bytes()
            if cmd == 18:
                if self.selected is None:
                    return None
                if not self._cam_path(self.selected).is_file():
                    return None
                self._cam_path(self.selected).unlink()
                return b""
            return self.jiritsu(cmd, payload)
        except MockJiritsuError:
            raise

    # -- camera-side worker emulation ------------------------------------
    def _run_worker(self, data: bytes) -> None:
        sha = hashlib.sha256(data).hexdigest()
        if sha == DUMP_WORKER_SHA:
            self._run_dump_worker()
        elif sha == WBI_WORKER_SHA:
            self._run_wbi_worker()
        elif self._read(S2_REQUEST)[:8] == PROBE_REQ_MAGIC:
            self._run_remount_probe_worker(data)
        elif data[:4] == b"\x7fELF" or len(data) > 1000:
            self._run_a7ap_worker()
        else:
            raise MockJiritsuError(f"unknown worker sha={sha}")

    def _run_remount_probe_worker(self, data: bytes) -> None:
        """Run the x86_64 host-shim build of a7remountprobe.c against the root."""
        if not PROBE_RUNNER.is_file():
            raise MockJiritsuError(f"host_runner_probe missing: {PROBE_RUNNER}")
        self.probe_runs += 1
        cmd = [str(PROBE_RUNNER), str(self.root), *self.probe_faults]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise MockJiritsuError(f"host_runner_probe rc={proc.returncode}: "
                                   f"{proc.stderr}")

    def _run_a7ap_worker(self) -> None:
        """Run the x86_64 host-shim build of the same a7apwrite.c."""
        if not RUNNER.is_file():
            raise MockJiritsuError(f"host_runner missing: {RUNNER}")
        self.worker_runs += 1
        extra = []
        try:
            reqraw = self._read(S2_REQUEST)
            tid = struct.unpack_from("<I", reqraw, 16)[0] if len(reqraw) >= 20 else None
            extra = list((self.opts.get("target_faults") or {}).get(str(tid), []))
        except Exception:  # noqa: BLE001
            extra = []
        cmd = [str(RUNNER), str(self.root), *self.host_faults, *extra]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise MockJiritsuError(f"host_runner rc={proc.returncode}: {proc.stderr}")
        # host shim worker self-deletes <root>/tmp/jiritsu/libJit.so
        if not self._cam_path(WORKER_PATH).exists():
            pass
        # leave a copy of the uploaded worker bytes as evidence? no

    def _sync_image(self) -> None:
        if self.opts.get("skip_sync"):
            return
        img = self.image.resolve() if self.image.exists() else None
        if img is None or not img.is_file():
            return
        for runtime_path, part_path in TARGET_PART.items():
            p = self._cam_path(runtime_path)
            if not p.is_file():
                continue
            data = p.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            if self._synced.get(runtime_path) == sha:
                continue
            ext2_patch_file(img, part_path, data)
            self._synced[runtime_path] = sha

    def _run_dump_worker(self) -> None:
        """Emulate a7cr-partdump.so: mode1 enumerate / mode0 read from image."""
        self.dump_runs += 1
        raw = self._read(UPD_REQUEST)
        req = protocol.unpack_request(raw)
        if req["mode"] == protocol.MODE_ENUMERATE:
            lines = ["/dev/cnflasha15\t%d\tok\tlseek" % NFLASHA15_SIZE]
            chunk = ("\n".join(lines) + "\n").encode("utf-8")
            result = protocol.RESULT_STRUCT.pack(
                protocol.RESULT_MAGIC, 1, b"\x00" * 20, 0, 0, 0, 0, len(chunk), 0,
                b"\x00" * 8)
        elif req["mode"] == protocol.MODE_READ:
            if req["path"] != "/dev/cnflasha15":
                raise MockJiritsuError(f"mock dump worker: unsupported device {req['path']!r}")
            self._sync_image()
            off, ln = req["offset"], req["length"]
            with open(self.image, "rb") as f:
                f.seek(off)
                chunk = f.read(ln)
            if len(chunk) != ln:
                raise MockJiritsuError("mock dump worker: short read")
            result = protocol.RESULT_STRUCT.pack(
                protocol.RESULT_MAGIC, 1, b"\x00" * 20, NFLASHA15_SIZE, 0, off, ln,
                len(chunk), 0, b"\x00" * 8)
        else:
            raise MockJiritsuError(f"mock dump worker: bad request mode {req['mode']}")
        self._write(UPD_RESULT, result)
        self._write(UPD_CHUNK, chunk)
        # worker self-deletes libJit.so
        self._delete(WORKER_PATH)

    def _run_wbi_worker(self) -> None:
        self.wbi_runs += 1
        wreq = self._read(WBI_REQUEST)
        if not wreq.startswith(b"A7WBI001"):
            raise MockJiritsuError(f"mock wbi: bad request {wreq[:8]!r}")
        if self.opts.get("wbi_bad"):
            raw = b"\x00" * 192
        else:
            raw = struct.pack(
                "<8sII9q16s16s32s32sII", b"A7WBR001", 1, 1, 0, 0, 0, 4242,
                1, 0, 1, 0, 0,
                b"2\n" + b"\x00" * 14, b"0\n" + b"\x00" * 14,
                b"*wbi4\n" + b"\x00" * 26, b"*wbi4\n" + b"\x00" * 26, 1, 0)
        self._write(WBI_RESULT, raw)
        self._delete(WORKER_PATH)

    # -- context manager ---------------------------------------------------
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def close(self):
        pass


class MockBackend:
    def __init__(self, root: Path):
        self.root = Path(root)
        opts = {}
        env = os.environ.get("S2_MOCK_OPTS")
        if env:
            try:
                opts = json.loads(env)
            except Exception:  # noqa: BLE001
                opts = {}
        self.opts = opts

    def open(self, record=None):
        session = MockSession(self.root, self.opts)
        session.on_command = record

        class _Ctx:
            def __enter__(self_inner):
                return session

            def __exit__(self_inner, *exc):
                return False

        return _Ctx()

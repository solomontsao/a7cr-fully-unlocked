"""Explicit A7CR USB transactions. Importing this module never enumerates USB.

The supplied dump/write workers retain their original bytes. Their wire layouts
are checked against the workers' DWARF and C declarations, not the old host parser.
"""
from __future__ import annotations

import hashlib
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import struct
import sys
import time
from datetime import datetime, timezone

try:
    from . import platform_ops
    from .updater_image import (SIZE, FACTORY_SHA, PIN_SHA, LEGACY_SHA, classify,
                                identify as identify_updater, target_preserving_times)
except ImportError:
    import platform_ops
    from updater_image import (SIZE, FACTORY_SHA, PIN_SHA, LEGACY_SHA, classify,
                               identify as identify_updater, target_preserving_times)

SECTOR = 4096
WRITE_CHUNK = 64 * 1024
READ_CHUNK = 8 * 1024 * 1024
OFFICIAL_DAT_SHA = "6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128"
REFERENCE_SHA = "a360357e05e65c6b46f7e7ddd84c797111ba6d3f8879104b2fbcd5b1b5fcba7e"
WORKERS = {
    "updater_dump.so": "42c3436d084f0f29b7b992030156e613a2cf227924a6a1076e1b7e35ee553af1",
    "updater_write.so": "e5458ce2101dd0438502921c9e5c6e341647e1568ebfd14effbb5263086f87ea",
}
DUMP_REQ = struct.Struct("<8sIIII")
# C status and euid are BOTH int64. The supplied old Python parser used int32
# for status and shifted the remaining fields by four bytes.
DUMP_REP = struct.Struct("<8sIIqqQIIIIq")
WRITE_REQ = struct.Struct("<8sIIQII32s32s32s")
WRITE_REP = struct.Struct("<8sIIqQIIII32s32sII")
MISSING = 0x10000006
PREFIX = "/tmp/jiritsu/"
DAT4 = PREFIX + "../../setting/updater/dat4"
BOOT = PREFIX + "../../proc/sys/kernel/random/boot_id"
TEMP_NAMES = ("libJit.so", "a7cr.updater.request", "a7cr.updater.result",
              "a7cr.updater.chunk", "a7cr.updater.write.request",
              "a7cr.updater.write.result", "a7cr.dat4.request", "a7cr.dat4.result")
WRITE_ACTIONS = frozenset(("pin", "repair-pin", "restore-updater", "prepare-restore"))
ACTIONS = WRITE_ACTIONS | {"backup", "verify-device", "verify-factory"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def version(raw: bytes) -> str:
    if len(raw) != 2 or raw[1] > 9 or any((v & 15) > 9 or (v >> 4) > 9 for v in raw):
        raise ValueError("相机 dat4 不是有效的两字节 Sony BCD 版本。")
    return f"{raw[1]}.{raw[0]:02x}"


def _boot_id_fields(raw: bytes | None) -> dict:
    """Parse optional diagnostics only; this is not proof of a cold restart.

    A successful file-service response can be empty for a procfs pseudo-file.
    Transport errors are deliberately not handled here or at the read call.
    """
    boot_id = None
    if raw is None:
        reason = "missing"
    else:
        try:
            value = raw.decode("ascii").strip()
        except UnicodeDecodeError:
            reason = "non_ascii"
        else:
            if not value:
                reason = "empty"
            elif not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", value):
                reason = "invalid_uuid"
            else:
                boot_id, reason = value, None
    return dict(source_boot_id=boot_id,
                source_boot_id_status="available" if boot_id is not None else "unavailable",
                source_boot_id_reason=reason)


def validate_dump_result(raw: bytes, offset: int, length: int) -> dict:
    if len(raw) != DUMP_REP.size:
        raise ValueError("更新器读取 worker 返回长度不符；不重试。")
    magic, revision, pad, status, euid, size, off, count, got, reserved, err = DUMP_REP.unpack(raw)
    if (magic, revision, pad, status, euid, size, off, count, got, reserved, err) != (
            b"A7UPD001", 1, 0, 0, 0, SIZE, offset, length, length, 0, 0):
        raise ValueError("更新器读取 worker 返回字段与本次请求不符；不重试。")
    return dict(offset=off, length=count, read_bytes=got, device_size=size)


def validate_write_result(raw: bytes, offset: int, before: bytes, after: bytes,
                          original_sha: bytes, first: bool) -> dict:
    if len(raw) != WRITE_REP.size:
        raise ValueError("更新器写入 worker 返回长度不符；结果未知，不重试。")
    fields = WRITE_REP.unpack(raw)
    expected = (b"A7UPW001", 1, 10, 0, offset, len(before), len(before) // SECTOR,
                0, 0, original_sha if first else bytes(32), bytes.fromhex(sha(after)),
                int(first), len(before) // SECTOR)
    if fields != expected:
        raise ValueError("更新器写入 worker 未完整确认本次请求；保留记录，不重试。")
    return dict(offset=offset, length=len(before), sectors=len(before) // SECTOR,
                phase=10, status=0, readback_verified=True)


def _checksum_blocks(raw: bytes) -> set[int]:
    """Locate p1chksum from the known FAT12 image and publish its blocks last."""
    ss, reserved, fats, entries, spf = (struct.unpack_from("<H", raw, 11)[0],
        struct.unpack_from("<H", raw, 14)[0], raw[16],
        struct.unpack_from("<H", raw, 17)[0], struct.unpack_from("<H", raw, 22)[0])
    spc = raw[13]
    if ss != 512 or not spc or not reserved or not spf or fats != 2 or raw[510:512] != b"\x55\xaa":
        raise ValueError("更新器 FAT 布局不符。")
    root = (reserved + fats * spf) * ss
    end = root + entries * 32
    if not 0 < root < end < len(raw):
        raise ValueError("更新器 FAT 根目录越界。")
    matches = [raw[p:p+32] for p in range(root, end, 32) if raw[p:p+11] == b"P1CHKSUM   "]
    if len(matches) != 1:
        raise ValueError("更新器 p1chksum 记录不唯一。")
    row = matches[0]
    cluster, left = struct.unpack_from("<H", row, 26)[0], struct.unpack_from("<I", row, 28)[0]
    if not 0 < left <= 65536:
        raise ValueError("更新器 p1chksum 大小不符。")
    table = raw[reserved * ss:(reserved + spf) * ss]
    data_start = (end + ss - 1) // ss * ss
    result, seen = set(), set()
    while left:
        if not 2 <= cluster < 0xff8 or cluster in seen:
            raise ValueError("更新器 p1chksum 分配链损坏。")
        seen.add(cluster)
        at = data_start + (cluster - 2) * spc * ss
        count = min(left, spc * ss)
        if at < data_start or at + count > len(raw):
            raise ValueError("更新器 p1chksum 分配越界。")
        result.update(range(at // SECTOR * SECTOR, (at + count + SECTOR - 1) // SECTOR * SECTOR, SECTOR))
        fat_offset = cluster + cluster // 2
        if fat_offset + 2 > len(table):
            raise ValueError("更新器 FAT 索引越界。")
        word = int.from_bytes(table[fat_offset:fat_offset+2], "little")
        cluster = (word >> 4 if cluster & 1 else word) & 0xfff
        left -= count
    return result


def write_plan(current: bytes, target: bytes) -> list[tuple[int, bytes, bytes]]:
    if len(current) != SIZE or len(target) != SIZE:
        raise ValueError("更新器大小不符。")
    checksum = _checksum_blocks(current) | _checksum_blocks(target)
    changed = [at for at in range(0, SIZE, SECTOR) if current[at:at+SECTOR] != target[at:at+SECTOR]]
    result = []
    for last in (False, True):
        selected = [at for at in changed if (at in checksum) == last]
        index = 0
        while index < len(selected):
            at = selected[index]
            end = at + SECTOR
            index += 1
            while index < len(selected) and selected[index] == end and end - at < WRITE_CHUNK:
                end += SECTOR
                index += 1
            result.append((at, current[at:end], target[at:end]))
    return result


def _private_owner(path: Path, *, directory=False) -> None:
    platform_ops.private_owner(path, directory)


def _durable(path: Path, data: bytes) -> None:
    with path.open("xb") as stream:
        _private_owner(path)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    if path.read_bytes() != data:
        raise ValueError("本机备份回读不一致；尚未写入相机。")


def _asset(assets: Path, name: str, expected: str, size: int | None = None) -> bytes:
    path = assets / name
    if path.is_symlink() or not path.is_file():
        raise ValueError("应用资产缺失或为符号链接：" + name)
    raw = path.read_bytes()
    if sha(raw) != expected or (size is not None and len(raw) != size):
        raise ValueError("应用资产校验失败：" + name)
    return raw


def _load_reference(assets: Path) -> dict:
    reference = json.loads(_asset(assets, "official-files.json", REFERENCE_SHA))
    if (reference.get("schema"), reference.get("model"), reference.get("version"),
            reference.get("official_dat_sha256")) != (1, "ILCE-7CR", "2.01", OFFICIAL_DAT_SHA):
        raise ValueError("原厂文件清单身份不符。")
    files = reference.get("files")
    if not isinstance(files, list) or len(files) != 1050:
        raise ValueError("原厂文件清单数量不符。")
    seen = set()
    for row in files:
        path = row.get("device_path", "")
        if (not isinstance(path, str) or not path.startswith(("/cp/", "/usr/", "/system/"))
                or any(part in ("", ".", "..") for part in path.split("/")[1:])
                or not path.isascii() or "\x00" in path or path in seen or path != row.get("path")):
            raise ValueError("原厂清单含重复或越界路径。")
        if type(row.get("size")) is not int or not 0 <= row["size"] <= 128 * 1024 * 1024:
            raise ValueError("原厂清单文件大小不符。")
        if not re.fullmatch(r"[0-9a-f]{64}", row.get("sha256", "")):
            raise ValueError("原厂清单摘要无效。")
        seen.add(path)
    return reference


def _verify_factory_files(camera, root, reference, record, save):
    results = []
    total = len(reference["files"])
    try:
        for index, row in enumerate(reference["files"]):
            path = row["device_path"]
            try:
                data = camera.read(PREFIX + "../.." + path, optional=True)
            except BaseException as exc:
                results.append(dict(path=path, matched=False, readable=False, error_type=type(exc).__name__))
                raise
            result = dict(path=path, expected_bytes=row["size"], expected_sha256=row["sha256"],
                          bytes=len(data) if data is not None else None,
                          sha256=sha(data) if data is not None else None, readable=data is not None)
            result["matched"] = result["bytes"] == row["size"] and result["sha256"] == row["sha256"]
            results.append(result)
            record("factory_file_readback", index=index + 1, total=total, **result)
            save("READING_FACTORY_FILES", factory_files_checked=index + 1,
                 factory_files_total=total, factory_files_matching=sum(item["matched"] for item in results))
            if not result["matched"]:
                raise ValueError("原厂文件缺失或内容不符：" + path + "；此次原厂文件核验未完成。")
        save(factory_file_reference_verified=True, factory_files_checked=total,
             factory_files_matching=total, factory_files_total=total,
             factory_reference_coverage_complete=False,
             factory_reference_limitations=reference.get("limitations", []))
    finally:
        _durable(root / "factory-file-results.json", (json.dumps(dict(
            schema="a7cr-factory-file-readback/1", reference_sha256=REFERENCE_SHA,
            expected_files=total, files=results, all_matching=len(results) == total and all(
                item["matched"] for item in results), complete_factory_state=False,
            hardware_acceptance=False), ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


class _Hardware:
    """Strict service adapter; no inherited unsafe Cam select/status fallbacks."""
    camera_io = True

    def __init__(self, record, workers, evidence):
        transport = Path(__file__).resolve().parent / "transport"
        sys.path.insert(0, str(transport))
        import read_backup
        self.module = read_backup
        self.reader = read_backup.Reader(record=record, mac_capture=sys.platform == "darwin")
        self.record, self.workers, self.evidence = record, workers, evidence
        self.sequence = 0
        self.mounted = False

    def __enter__(self):
        self.reader.__enter__()
        try:
            self.identity = dict(self.reader.identity)
            self.identity["physical_port"] = [self.reader.location[0], list(self.reader.location[1])]
            snapshot = self.reader.snapshot(True)
            sections = self.module.backup_sections(snapshot)
            serial = sections[0][0x00e70003].data
            if len(serial) != 4:
                raise ValueError("服务模式机身序列号属性不符。")
            self.identity["service_serial_sha256"] = sha(serial.hex().encode("ascii"))
            self.command(2, bytes((0, 0, 0)), "mount service work area")
            self.mounted = True
            if self.read(PREFIX + "../../etc/ld.so.preload", optional=True) is not None:
                raise ValueError("相机存在未审阅的 preload；停止操作。")
            for name in TEMP_NAMES:
                if self.read(PREFIX + name, optional=True) is not None:
                    self.reader.healthy = False
                    raise ValueError("相机存在此前未清理的任务文件：" + name + "；保留现场，不重放。")
            return self
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise

    def __exit__(self, *exc):
        try:
            if self.mounted and self.reader.healthy:
                self.command(2, bytes((0, 1, 0)), "unmount service work area")
                self.mounted = False
        finally:
            self.reader.__exit__(*exc)

    def unknown(self):
        self.reader.healthy = False

    def command(self, code, payload, label, *, missing=False):
        status, response = self.reader.call(label, self.reader.channel.sendSenserPacket,
            0x40, struct.pack("<HH", 0x1001, code) + payload)
        if status or len(response) < 4:
            self.unknown()
            raise ValueError("USB 服务返回错误或短包；结果未知，不重试。")
        word = struct.unpack_from("<I", response)[0]
        if word != 0 and not (missing and word == MISSING):
            self.unknown()
            raise ValueError(f"USB 服务返回错误 0x{word:08x}；不重试。")
        return word, response[4:]

    def select(self, path, *, missing=False):
        return self.command(15, b"\0" + path.encode("ascii") + b"\0", "select " + path, missing=missing)[0]

    def read(self, path, optional=False):
        if self.select(path, missing=optional) == MISSING:
            return None
        word, data = self.command(17, b"\0\xff\0", "read " + path, missing=optional)
        return None if word == MISSING else data

    def write(self, path, raw):
        create_paths = {PREFIX + name for name in ("libJit.so", "a7cr.updater.request", "a7cr.updater.write.request")}
        if path not in create_paths | {DAT4}:
            raise ValueError("相机写入路径不在固定允许范围。")
        if path == DAT4 and raw != b"\x00\x02":
            raise ValueError("版本准备仅允许完整写入两字节 00 02。")
        # SET_FILE_NAME can report a known absent file before SET_FILE2 creates
        # it. Only our three fresh temporary paths may take this branch.
        self.select(path, missing=path in create_paths)
        self.command(16, b"\0\xff\0" + raw, "write " + path)

    def delete(self, path):
        if self.select(path, missing=True) != MISSING:
            self.command(18, b"\0\xff", "delete " + path)
        if self.read(path, optional=True) is not None:
            self.unknown()
            raise ValueError("相机任务文件删除未确认；不继续。")

    def _invoke(self, request_name, result_name, request, worker_name):
        for name in (request_name, result_name, "libJit.so"):
            if self.read(PREFIX + name, optional=True) is not None:
                self.unknown()
                raise ValueError("任务临时文件发生冲突；不覆盖或重放。")
        self.sequence += 1
        _durable(self.evidence / f"{self.sequence:04d}-request.bin", request)
        self.write(PREFIX + request_name, request)
        if self.read(PREFIX + request_name) != request:
            self.unknown()
            raise ValueError("相机任务请求回读不一致；尚未执行 worker。")
        self.write(PREFIX + "libJit.so", self.workers[worker_name])
        deadline = time.monotonic() + 60
        while True:
            raw = self.read(PREFIX + result_name, optional=True)
            if raw is not None:
                _durable(self.evidence / f"{self.sequence:04d}-result.bin", raw)
                # Worker unlinks its staging file before work. Its result is
                # published after target descriptors are closed.
                if self.read(PREFIX + "libJit.so", optional=True) is not None:
                    self.unknown()
                    raise ValueError("worker 临时库仍存在；保留现场。")
                return raw
            if time.monotonic() >= deadline:
                self.unknown()
                raise TimeoutError("worker 未返回完整结果；不重试。")
            time.sleep(.2)

    def read_partition(self):
        chunks = []
        for offset in range(0, SIZE, READ_CHUNK):
            length = min(READ_CHUNK, SIZE - offset)
            raw = self._invoke("a7cr.updater.request", "a7cr.updater.result",
                DUMP_REQ.pack(b"A7UPD001", 1, offset, length, 0), "updater_dump.so")
            try:
                info = validate_dump_result(raw, offset, length)
                data = self.read(PREFIX + "a7cr.updater.chunk")
                if len(data) != length:
                    raise ValueError("更新器完整读回数据长度不符。")
            except BaseException:
                self.unknown()
                raise
            chunks.append(data)
            self.record("updater_read_chunk_verified", **info)
            for name in ("a7cr.updater.chunk", "a7cr.updater.result", "a7cr.updater.request"):
                self.delete(PREFIX + name)
        return b"".join(chunks)

    def write_window(self, offset, before, after, full_sha, first):
        request = WRITE_REQ.pack(b"A7UPW001", 1, 0, offset, len(before), int(first),
            full_sha, bytes.fromhex(sha(before)), bytes.fromhex(sha(after))) + before + after
        raw = self._invoke("a7cr.updater.write.request", "a7cr.updater.write.result", request, "updater_write.so")
        try:
            result = validate_write_result(raw, offset, before, after, full_sha, first)
        except BaseException:
            self.unknown()
            raise
        for name in ("a7cr.updater.write.request", "a7cr.updater.write.result"):
            self.delete(PREFIX + name)
        return result


@contextmanager
def _session(backend, state):
    with backend as camera:
        try:
            yield camera
        except BaseException:
            # Set this before the backend context exits, so an unknown write
            # never triggers cleanup, unmount or another service command.
            if state["write_attempted"]:
                camera.unknown()
            raise


def operate(action: str, workdir: Path, assets: Path, authorize: str | None = None,
            firmware: dict | None = None, *, expected_usb_serial_sha256: str | None = None,
            backend_factory=None) -> dict:
    """A fresh one-shot transaction. ``authorize`` must equal a write action.

    The frontend owns power confirmation and its process-wide operation lock.
    A new directory is mandatory even after failure; no operation is replayed.
    ``backend_factory`` is an offline-test seam, never accepted from CLI JSON.
    """
    if action not in ACTIONS:
        raise ValueError("未知设备操作。")
    if action in WRITE_ACTIONS and authorize != action:
        raise ValueError("缺少与本次写入操作相符的授权。")
    if backend_factory is None and (sys.platform not in ("darwin", "win32") or not platform_ops.is_admin()):
        raise PermissionError("设备操作必须由前台 Terminal 或 Windows UAC 管理员任务启动。")
    if (backend_factory is None or expected_usb_serial_sha256 is not None) and not re.fullmatch(
            r"[0-9a-f]{64}", expected_usb_serial_sha256 or ""):
        raise ValueError("请先在应用中识别相机；缺少本次任务绑定的 USB 序列号。")
    assets = Path(assets)
    workers = {name: _asset(assets, "workers/" + name, digest) for name, digest in WORKERS.items()}
    pin = _asset(assets, "nflasha1.pin.bin", PIN_SHA, SIZE)
    factory = _asset(assets, "nflasha1.factory.bin", FACTORY_SHA, SIZE)
    reference = _load_reference(assets) if action == "verify-factory" else None
    if action in ("pin", "prepare-restore"):
        if not isinstance(firmware, dict) or not all(firmware.get(key) is True for key in ("ok", "signature_valid", "checksums_valid")):
            raise ValueError("请先完成待安装固件的签名与完整内容校验。")
    if action == "pin":
        if (firmware.get("kind"), firmware.get("model")) != ("research", "ILCE-7CR"):
            raise ValueError("安装 pin 需选择与应用公钥匹配的 ILCE-7CR 自定义固件。")
        if not re.fullmatch(r"[0-9]\.[0-9]{2}", firmware.get("version", "")) or not re.fullmatch(r"[0-9a-f]{64}", firmware.get("sha256", "")):
            raise ValueError("待安装固件的版本或内容标识不完整。")
    if action == "prepare-restore":
        if (firmware.get("kind"), firmware.get("model"), firmware.get("version"), firmware.get("sha256")) != (
                "official", "ILCE-7CR", "2.01", OFFICIAL_DAT_SHA):
            raise ValueError("恢复准备仅接受已核实的 Sony 原始 ILCE-7CR 2.01 DAT。")
    root = Path(workdir)
    root.mkdir(parents=True, exist_ok=False)
    _private_owner(root, directory=True)
    evidence = root / "evidence"
    evidence.mkdir(mode=0o700)
    _private_owner(evidence, directory=True)
    state = dict(schema="a7cr-device-transaction/1", action=action, phase="PREPARING", ok=False,
        camera_io=backend_factory is None, write_attempted=False, updater_write_bytes=0,
        version_write_bytes=0, factory_restored=False, hardware_acceptance=False,
        updater_boot_verified=False, factory_file_reference_verified=False,
        job_directory=str(root.resolve()), events=[], event_count=0)

    def save(phase=None, **values):
        if phase:
            state["phase"] = phase
        state.update(values)
        target = root / "transaction.json"
        temp = root / "transaction.new"
        with temp.open("w", encoding="utf-8") as stream:
            _private_owner(temp)
            json.dump(state, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(target)

    def record(event, **values):
        row = dict(event=event, at=datetime.now(timezone.utc).isoformat(), **values)
        journal = root / "events.jsonl"
        with journal.open("a", encoding="utf-8") as stream:
            _private_owner(journal)
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        state["event_count"] += 1
        state["events"] = (state["events"] + [row])[-50:]
        state["complete_event_log"] = "events.jsonl"
        save()

    save()
    backend = None
    try:
        backend = (backend_factory or _Hardware)(record, workers, evidence)
        if backend_factory is None:
            # Reader checks this immediately after normal USB descriptors,
            # before unmount, detach or the first authentication packet.
            backend.reader.expected_usb_serial_sha256 = expected_usb_serial_sha256
        with _session(backend, state) as camera:
            identity = dict(camera.identity)
            if identity.get("model") != "ILCE-7CR" or not re.fullmatch(r"[0-9a-f]{64}", identity.get("usb_serial_sha256", "")):
                raise ValueError("实时机身型号或序列号绑定不符。")
            if not identity.get("physical_port") or not re.fullmatch(r"[0-9a-f]{64}", identity.get("service_serial_sha256", "")):
                raise ValueError("相机物理端口或服务序列号绑定不完整。")
            if expected_usb_serial_sha256 is not None and identity["usb_serial_sha256"] != expected_usb_serial_sha256:
                raise ValueError("当前机身与应用确认的 USB 序列号不同；未读取分区或写入。")
            before_dat4 = camera.read(DAT4)
            current_version = version(before_dat4)
            boot_fields = _boot_id_fields(camera.read(BOOT, optional=True))
            save("READING_UPDATER", identity=identity, version=current_version,
                 dat4_before=before_dat4.hex(), **boot_fields)
            current = camera.read_partition()
            updater_identity = identify_updater(current)
            kind = updater_identity["kind"]
            save("BACKING_UP", updater_before_sha256=sha(current), updater_kind=kind,
                 updater_before_identity=updater_identity)
            _durable(root / "updater-before.bin", current)
            _durable(root / "updater-before-copy.bin", current)
            _durable(root / "dat4-before.bin", before_dat4)
            save("PREFLIGHT_COMPLETE", backup_verified=True, backup_copies=2,
                 backups_on_same_storage_device=True)
            if action == "pin":
                selected_version = tuple(map(int, firmware["version"].split(".")))
                live_version = tuple(map(int, current_version.split(".")))
                if selected_version <= live_version:
                    raise ValueError("所选自定义固件版本必须严格高于相机实时版本标记；已备份，未修改 updater。")
                save(firmware_sha256=firmware["sha256"], firmware_version=firmware["version"],
                     firmware_kind="research")
            if action == "verify-factory":
                if kind != "factory" or current_version != "2.01":
                    raise ValueError("原厂文件核验要求实时 updater 为原厂且版本标记为 2.01；请先完成恢复流程。")
                _verify_factory_files(camera, root, reference, record, save)
                save("FACTORY_FILE_REFERENCE_VERIFIED", ok=True,
                    message="清单内 1050 个原厂文件、updater 与 2.01 版本标记全部匹配。此清单不覆盖所有分区和校准数据；冷启动、拍摄与回放仍需真机验收。")
            elif action in ("backup", "verify-device"):
                save("READBACK_COMPLETE", ok=True, updater_known=kind != "unknown",
                    message="完整 updater 与版本标记已读回；本结果不代表固件安装、冷启动或整机功能验收。")
            elif action == "prepare-restore":
                if kind != "factory":
                    raise ValueError("请先恢复原厂 updater；当前更新器不能用于 Sony 原始恢复 DAT。")
                if camera.read(DAT4) != before_dat4:
                    raise ValueError("版本标记在准备期间改变；尚未写入。")
                target_dat4 = b"\x00\x02"
                if before_dat4 != target_dat4:
                    save("WRITING_VERSION", write_attempted=True, write_outcome="unknown")
                    camera.write(DAT4, target_dat4)
                    save(version_write_bytes=2)
                actual = camera.read(DAT4)
                if actual != target_dat4:
                    camera.unknown()
                    raise ValueError("版本准备回读不一致；结果未知，不重试。")
                _durable(root / "dat4-after.bin", actual)
                save("AWAITING_OFFICIAL_CARD_UPDATE", ok=True, version="2.00", dat4_after=actual.hex(),
                    write_outcome="readback_verified", card_update_required=True,
                    dat4_write_protocol="JIRITSU_SET_FILE2_complete_two_byte_file",
                    message="版本准备为 2.00，原厂 updater 已核实。请按应用指引手动卡刷 Sony 原始 2.01；机身程序尚未恢复。")
            else:
                allowed = {"factory", "pin"}
                if action in ("repair-pin", "restore-updater"):
                    allowed.add("legacy-stub")
                if kind not in allowed:
                    raise ValueError("当前 updater 不属于已审阅的原厂、pin 或允许的旧版本；已备份，未写入。")
                if action in ("pin", "repair-pin") and current_version != "2.01":
                    raise ValueError("安装或修正 pin 目前仅支持实时版本标记 2.01；已备份，未写入。")
                if action == "restore-updater" and kind == "factory":
                    target = current
                else:
                    target = target_preserving_times(current, factory if action == "restore-updater" else pin)
                rows = write_plan(current, target)
                save("PLANNED", target_sha256=sha(target), changed_windows=len(rows),
                    target_identity=identify_updater(target),
                    windows=[dict(offset=at, bytes=len(old)) for at, old, new in rows])
                if rows:
                    if camera.read(DAT4) != before_dat4 or camera.read_partition() != current:
                        raise ValueError("相机内容在备份后改变；尚未开始分区写入。")
                    for index, (offset, before, after) in enumerate(rows):
                        save("WRITING_UPDATER", write_attempted=True, write_outcome="unknown", current_window=index)
                        result = camera.write_window(offset, before, after, bytes.fromhex(sha(current)), index == 0)
                        state["updater_write_bytes"] += len(after)
                        record("updater_window_verified", index=index, **result)
                    actual = camera.read_partition()
                    if actual != target:
                        camera.unknown()
                        raise ValueError("完整 updater 回读不一致；保留记录，不重试。")
                else:
                    actual = current
                _durable(root / "updater-after.bin", actual)
                save("AWAITING_COLD_RESTART", ok=True, write_outcome="readback_verified", updater_after_sha256=sha(actual),
                    updater_kind=classify(actual), updater_after_identity=identify_updater(actual), reload_required=True,
                    original_updater_restored=action == "restore-updater", no_changes=not rows,
                    message="完整 updater 已核对。读写结束后按应用提示断电重开，再执行读回检查；原厂机身固件恢复仍需官方卡刷。")
        save(normal_usb_returned=True)
        return state
    except BaseException as error:
        if backend is not None and state["write_attempted"]:
            backend.unknown()
        save("NEEDS_REVIEW_NO_REPLAY", ok=False, error_type=type(error).__name__, error=str(error),
             message=str(error), physical_action_required=bool(state["write_attempted"]))
        return state

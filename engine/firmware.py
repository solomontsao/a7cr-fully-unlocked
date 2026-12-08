"""Streaming, read-only validation of Sony A7CR DAT containers.

No camera or storage-card operations occur here. Validation covers the outer
container, RSA signature, encrypted block framing/checksums, firmware header
and region extents. It does not claim boot acceptance or per-file semantics.
The FDAT format follows the supplied research and ma1co/fwtool.py's reader.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import struct
import zlib

import numpy as np
from Cryptodome.Cipher import AES
from Cryptodome.Hash import SHA256
from Cryptodome.PublicKey import RSA
from Cryptodome.Signature import pkcs1_15

MAGIC = b"\x89UFU\r\n\x1a\n"
CHUNKS = (b"DATV", b"PROV", b"UDID", b"FDAT", b"DEND")
MODEL_A7CR = 0x20030013
KEY_AES = bytes.fromhex("e3b0c44298fc1c149afbf4c8996fb924")
KEY_K8 = bytes.fromhex("434589432d319010f1132727353286ce4d7ede8b9c4f7217a0e0226e0f0edc69")
BLOCK = 1024
PAYLOAD = 1020
TAIL = 272
BATCH = 4096 * BLOCK
MAX_DAT_BYTES = 4 * 1024 * 1024 * 1024
PUBLIC_KEYS = (("official", "sony-original-public.pem"),
               ("research", "updater-research-pub.pem"))


class FirmwareError(ValueError):
    pass


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise FirmwareError(message)


def _read(stream, size: int) -> bytes:
    data = stream.read(size)
    _require(len(data) == size, "文件被截断或读取期间发生变化")
    return data


def _identity(st) -> tuple:
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _stat_evidence(st) -> dict:
    """Keep exact integer identity fields; auxiliary metadata is diagnostic only."""
    return {name: getattr(st, name, None) for name in (
        "st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns",
        "st_atime_ns", "st_mode", "st_nlink", "st_flags")}


def _check_identity(before, original, reopened, evidence: dict, stage: str) -> None:
    evidence["stage"] = stage
    matched = _identity(before) == _identity(original) == _identity(reopened)
    evidence["identity_checks"][stage] = {
        "before": _stat_evidence(before), "original_handle": _stat_evidence(original),
        "reopened_handle": _stat_evidence(reopened), "matched": matched}
    if not matched:
        evidence.update(status="failed", failure_reason="identity_mismatch")
    _require(matched, "固件在验证期间发生变化，请重新选择文件")


def _recheck_content(stream, size: int, expected_sha256: str,
                     evidence: dict | None = None) -> None:
    """Re-read a fresh handle, independent of buffered data and cached times."""
    record = {"expected_sha256": expected_sha256, "expected_bytes": size,
              "bytes_read": 0, "sha256_of_bytes_read": None, "eof": None,
              "extra_bytes_read": 0, "complete": False, "matched": False}
    if evidence is not None:
        evidence["stage"] = "final_digest"
        evidence["content_recheck"] = record
    digest = hashlib.sha256()
    stream.seek(0)
    remaining = size
    while remaining:
        requested = min(BATCH, remaining)
        chunk = stream.read(requested)
        digest.update(chunk)
        record["bytes_read"] += len(chunk)
        if len(chunk) != requested:
            record.update(sha256_of_bytes_read=digest.hexdigest(),
                          short_read={"requested": requested, "returned": len(chunk)},
                          eof=True if not chunk else None)
            if evidence is not None:
                evidence.update(status="failed", failure_reason="short_read")
            _require(False, "文件被截断或读取期间发生变化")
        remaining -= len(chunk)
    extra = stream.read(1)
    digest.update(extra)
    record.update(bytes_read=record["bytes_read"] + len(extra),
                  sha256_of_bytes_read=digest.hexdigest(), eof=extra == b"",
                  extra_bytes_read=len(extra), complete=extra == b"")
    record["matched"] = record["eof"] and record["sha256_of_bytes_read"] == expected_sha256
    if not record["matched"] and evidence is not None:
        evidence.update(status="failed", failure_reason="trailing_data" if extra else "digest_mismatch")
    _require(record["matched"], "固件在验证期间发生变化，请重新选择文件")


def _bcd(value: int) -> int:
    _require(value >> 4 <= 9 and value & 15 <= 9, "版本号不是有效 BCD 编码")
    return 10 * (value >> 4) + (value & 15)


def _container(stream, size: int) -> dict:
    _require(_read(stream, 8) == MAGIC, "不是 Sony DAT 文件")
    parts = {}
    for kind in CHUNKS:
        length, observed = struct.unpack(">I4s", _read(stream, 8))
        _require(observed == kind, "DAT 分块顺序或名称不受支持")
        offset = stream.tell()
        _require(offset + length <= size, "DAT 分块超出文件范围")
        parts[kind] = (offset, length)
        if kind in (b"DATV", b"PROV"):
            _require(length == 4, "DATV / PROV 长度无效")
            _require(_read(stream, 4) == b"\x01\x00\x00\x00",
                     "不支持的 DAT 格式或镜头固件")
        elif kind == b"UDID":
            _require(4 <= length <= 8196 and (length - 4) % 8 == 0,
                     "UDID 长度无效")
            data = _read(stream, length)
            count = struct.unpack_from(">I", data)[0]
            _require(count > 0 and 4 + count * 8 == length, "UDID 记录数无效")
            for n in range(count):
                pid, vid, mode = struct.unpack_from(">HHB", data, 4 + n * 8)
                _require(vid == 0x054C and pid != 0 and mode in (1, 2),
                         "UDID 含有不支持的设备描述")
                _require(data[9 + n * 8:12 + n * 8] == b"\0\0\0",
                         "UDID 保留字段非零")
        elif kind == b"FDAT":
            _require(length >= BLOCK + TAIL and (length - TAIL) % BLOCK == 0,
                     "FDAT 加密数据长度无效")
            stream.seek(length, 1)
        else:
            _require(length == 4, "DEND 长度必须为 4")
            parts["crc"] = struct.unpack(">I", _read(stream, 4))[0]
    _require(stream.tell() == size, "DEND 后有额外数据")
    return parts


def _hashes(stream, parts: dict, size: int) -> tuple:
    """Whole-file SHA, outer CRC and FDAT signature digest in one pass."""
    whole, signed = hashlib.sha256(), SHA256.new()
    fdat_start, fdat_len = parts[b"FDAT"]
    signed_end = fdat_start + fdat_len - 256
    crc_end = parts[b"DEND"][0] - 8
    stream.seek(0)
    at, crc = 0, 0
    while at < size:
        data = _read(stream, min(BATCH, size - at))
        whole.update(data)
        if at < crc_end:
            crc = zlib.crc32(data[:min(len(data), crc_end-at)], crc)
        lo, hi = max(at, fdat_start), min(at+len(data), signed_end)
        if lo < hi:
            signed.update(data[lo-at:hi-at])
        at += len(data)
    _require((crc & 0xffffffff) == parts["crc"], "DAT 外层 CRC32 校验失败")
    stream.seek(signed_end)
    return whole.hexdigest(), signed, _read(stream, 256)


def _signature(digest, signature: bytes, assets: Path) -> str:
    matches = []
    for kind, name in PUBLIC_KEYS:
        path = assets / name
        _require(path.is_file(), "缺少验证公钥：" + name)
        _require(path.stat().st_size <= 8192, "验证公钥文件异常：" + name)
        try:
            key = RSA.import_key(path.read_bytes())
        except (ValueError, IndexError, TypeError) as exc:
            raise FirmwareError("验证公钥无法解析：" + name) from exc
        _require(key.size_in_bits() == 2048 and not key.has_private(),
                 "验证资产必须是 RSA-2048 公钥：" + name)
        try:
            pkcs1_15.new(key).verify(digest, signature)
            matches.append(kind)
        except (ValueError, TypeError):
            pass
    _require(len(matches) == 1, "固件签名无效、密钥不匹配或验证资产冲突")
    return matches[0]


def _header(data: bytes) -> dict:
    _require(len(data) == 512 and data[:8] == b"UDTRFIRM", "FDAT 固件头无效")
    _require(data[12:16] == b"0100", "FDAT 固件头格式不受支持")
    crc = struct.unpack_from("<I", data, 8)[0]
    _require(zlib.crc32(data[12:]) & 0xffffffff == crc, "FDAT 固件头 CRC32 校验失败")
    _require(data[16:17] == b"U" and data[20:21] == b"N",
             "只支持正常用户升级固件")
    minor, major = _bcd(data[32]), _bcd(data[33])
    model, region = struct.unpack_from("<II", data, 36)
    _require(model == MODEL_A7CR, "固件机型不是 ILCE-7CR (0x20030013)")
    _require(region == 0, "只支持 region 0 的 A7CR 固件")
    firmware_offset, firmware_size, count = struct.unpack_from("<III", data, 48)
    _require(count <= 28, "固件文件系统数量超出范围")
    file_systems = []
    for n in range(count):
        at = 64 + n * 16
        mode = data[at:at+1]
        _require(mode in (b"U", b"P"), "文件系统模式无效")
        offset, size = struct.unpack_from("<II", data, at+4)
        file_systems.append({"mode": mode.decode(), "offset": offset, "bytes": size})
    _require(data[64+count*16:] == bytes(448-count*16), "未使用的文件系统描述非零")
    return {"model": "ILCE-7CR", "model_id": model, "region": region,
            "version": f"{major}.{minor:02d}", "version_major": major,
            "version_minor": minor, "firmware_offset": firmware_offset,
            "firmware_bytes": firmware_size, "file_systems": file_systems}


def _decrypt_validate(stream, parts: dict) -> dict:
    offset, size = parts[b"FDAT"]
    body_size = size - TAIL
    stream.seek(offset + body_size)
    iv = _read(stream, 16)
    ecb = AES.new(KEY_AES, AES.MODE_ECB)
    cbc = AES.new(KEY_K8, AES.MODE_CBC, iv)
    stream.seek(offset)
    done, plain_size = 0, 0
    digest = hashlib.sha256()
    header = None
    while done < body_size:
        take = min(BATCH, body_size - done)
        cipher = _read(stream, take)
        plain = ecb.decrypt(cipher[:512]) + cbc.decrypt(cipher[512:]) if done == 0 else cbc.decrypt(cipher)
        array = np.frombuffer(plain, dtype=np.uint8).reshape(-1, BLOCK)
        words = array.view("<u2").reshape(-1, BLOCK//2)
        sums = (words[:, 1:].sum(axis=1, dtype=np.uint64) & 0xffff).astype(np.uint16)
        _require(np.array_equal(sums, words[:, 0]),
                 "FDAT 加密块校验失败（起始块 %d）" % (done//BLOCK))
        sizes = words[:, 1] & 0x7fff
        ends = (words[:, 1] & 0x8000) != 0
        final = done + take == body_size
        _require(not ends[:-1].any() and bool(ends[-1]) == final, "FDAT 结束标记无效")
        _require(np.all(sizes[:-1] == PAYLOAD), "FDAT 中间块长度无效")
        _require((1 <= int(sizes[-1]) <= PAYLOAD) if final else int(sizes[-1]) == PAYLOAD,
                 "FDAT 最后块长度无效")
        if final:
            _require(np.all(array[-1, 4+int(sizes[-1]):] == 0xff), "FDAT 末块填充无效")
        payload = array[:, 4:].tobytes()
        if final:
            payload = payload[:(len(array)-1)*PAYLOAD + int(sizes[-1])]
        if header is None:
            header = _header(payload[:512])
        digest.update(payload)
        plain_size += len(payload)
        done += take
    _require(header is not None, "FDAT 明文缺少固件头")
    extents = [(header["firmware_offset"], header["firmware_bytes"], "firmware")]
    extents += [(r["offset"], r["bytes"], "filesystem") for r in header["file_systems"] if r["bytes"]]
    _require(header["firmware_bytes"] > 0, "固件内容为空")
    previous = 512
    for at, length, name in sorted(extents):
        _require(at >= previous and at + length <= plain_size, "固件区域重叠或超出明文范围")
        previous = at + length
    _require(header["firmware_offset"] + header["firmware_bytes"] == plain_size,
             "固件内容后有未声明数据或内容被截断")
    return {**header, "plaintext_bytes": plain_size, "plaintext_sha256": digest.hexdigest(),
            "encrypted_blocks": body_size//BLOCK}


def inspect_dat(path: Path, assets: Path) -> dict:
    """Validate DAT with bounded memory (about 40 MB + Python/numpy runtime).

    Both public keys must be packaged in assets. Signature hashing, block
    validation and a final SHA-256 re-read use bounded streaming passes, with
    no plaintext file written. Invalid inputs return ok=False.
    """
    path, assets = Path(path), Path(assets)
    result = {"ok": False, "kind": None, "model": None, "version": None,
              "path": str(path), "sha256": None, "bytes": None,
              "signature_valid": False, "checksums_valid": False,
              "validation_scope": ["container_crc32", "rsa_pkcs1_v1_5_sha256",
                                   "fdat_block_sums", "fdat_header_crc32", "region_extents",
                                   "final_file_sha256"],
              "file_stability": {"status": "pending", "stage": "initial_open",
                                 "identity_checks": {}, "content_recheck": None},
              "hardware_verified": False, "message": "尚未验证"}
    stability = result["file_stability"]
    try:
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            stability["before"] = _stat_evidence(before)
            _require(stat.S_ISREG(before.st_mode), "固件必须是普通文件")
            result["bytes"] = before.st_size
            _require(0 < before.st_size <= MAX_DAT_BYTES, "DAT 文件大小超出支持范围")
            parts = _container(stream, before.st_size)
            digest, signed, signature = _hashes(stream, parts, before.st_size)
            result["sha256"] = digest
            result["kind"] = _signature(signed, signature, assets)
            result["signature_valid"] = True
            result.update(_decrypt_validate(stream, parts))
            # Compare snapshots obtained through the same handle-based API.
            # On Windows CPython 3.12, path.stat().st_ctime can report birthtime
            # while fstat().st_ctime reports ChangeTime. Reopening also binds the
            # current pathname to a real file ID instead of trusting cached path
            # metadata. Keep every original dev/inode/size/mtime/ctime check.
            with path.open("rb", buffering=0) as current_path:
                _check_identity(before, os.fstat(stream.fileno()), os.fstat(current_path.fileno()),
                                stability, "pre_recheck_identity")
                # NTFS metadata can lag a concurrent in-place write. Verify
                # actual bytes through the new unbuffered handle as well.
                _recheck_content(current_path, before.st_size, digest, stability)
                _check_identity(before, os.fstat(stream.fileno()), os.fstat(current_path.fileno()),
                                stability, "post_recheck_identity")
        stability.update(status="passed", stage="complete")
        result.update(ok=True, checksums_valid=True,
                      message="A7CR DAT 结构、签名与全部加密块校验通过；未代表真机安装验收")
    except (OSError, ValueError, IndexError, struct.error) as exc:
        if stability["status"] == "pending":
            stability["status"] = "incomplete"
        result["message"] = str(exc)
    return result

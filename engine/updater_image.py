"""Identify reviewed updater bytes with one bounded FAT time compatibility rule.

Only the four 16-bit creation/write time words of DAT2/DAT3 may vary. Dates,
fractional creation time, names, allocation, file contents and all other bytes
still bind to an existing complete-image SHA-256. This module performs no I/O.
"""
from __future__ import annotations

import hashlib
import struct

SIZE = 25_100_288
FACTORY_SHA = "273817df8362f94add8606b1cbc84afa8dcd46ad4ad7eb5b82ca027b54548b01"
# Early-batch Sony A7CR factory updater (version.txt 700.100.047, built 2023-06-07).
# Functionally identical to 700.110.048 (2024-04-22); differs only in build paths,
# timestamps, GNU build-ids, and FAT12 volume serial / directory mtimes.
FACTORY_2023_SHA = "6a2463ff10e8dc1fec999ff32b70be659ea3a423adc408b79098abd1a97a47d5"
PIN_SHA = "266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3"
LEGACY_SHA = "93ccb9950cffef2da396f0a79802d6f13e702389bacfe97efd91b9db25fa936a"
KNOWN_IMAGES = {
    FACTORY_SHA: "factory",
    FACTORY_2023_SHA: "factory",
    PIN_SHA: "pin",
    LEGACY_SHA: "legacy-stub",
}
TIME_POLICY = "a7cr-dat2-dat3-fat-times/1"
REFERENCE_TIME = b"\x45\x00"
TIME_FIELDS = (
    (0x82ae, "DAT2", "creation_time"), (0x82b6, "DAT2", "last_write_time"),
    (0x82ee, "DAT3", "creation_time"), (0x82f6, "DAT3", "last_write_time"),
)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _has_reviewed_time_layout(raw: bytes) -> bool:
    """Bind fixed offsets to the reviewed FAT12 root entries before masking."""
    sector, reserved, fats, entries, sectors_per_fat = (
        struct.unpack_from("<H", raw, 11)[0], struct.unpack_from("<H", raw, 14)[0],
        raw[16], struct.unpack_from("<H", raw, 17)[0], struct.unpack_from("<H", raw, 22)[0],
    )
    if ((sector, raw[13], reserved, fats, entries, sectors_per_fat) != (512, 32, 1, 2, 512, 32)
            or raw[54:62] != b"FAT12   " or raw[510:512] != b"\x55\xaa"):
        return False
    root = (reserved + fats * sectors_per_fat) * sector
    if root != 0x8200:
        return False
    for name, expected_offset, cluster in ((b"DAT2       ", 0x82a0, 992),
                                           (b"DAT3       ", 0x82e0, 993)):
        offsets = [at for at in range(root, root + entries * 32, 32) if raw[at:at + 11] == name]
        if offsets != [expected_offset]:
            return False
        row = raw[expected_offset:expected_offset + 32]
        if (row[11] != 0x23 or row[20:22] != bytes(2)
                or struct.unpack_from("<H", row, 26)[0] != cluster
                or struct.unpack_from("<I", row, 28)[0] != 4):
            return False
    return True


def identify(raw: bytes) -> dict:
    """Return evidence without treating normalization as a raw hash match.

    Unknown full-size images remain available for backup. Invalid time words
    are unknown too; no optional diagnostic can make their payload acceptable.
    """
    if len(raw) != SIZE:
        raise ValueError("更新器分区大小不符，停止操作。")
    original_sha = _sha(raw)
    result = dict(kind=KNOWN_IMAGES.get(original_sha, "unknown"), match="unknown",
                  raw_sha256=original_sha, canonical_sha256=None,
                  timestamp_policy=TIME_POLICY, timestamp_changes=[])
    if original_sha in KNOWN_IMAGES:
        result.update(match="exact_sha256", canonical_sha256=original_sha)
        return result
    if not _has_reviewed_time_layout(raw):
        result["rejection_reason"] = "unsupported_fat_layout"
        return result
    for at, _, _ in TIME_FIELDS:
        value = struct.unpack_from("<H", raw, at)[0]
        if (value >> 11) > 23 or ((value >> 5) & 63) > 59 or (value & 31) > 29:
            result["rejection_reason"] = "invalid_fat_time"
            return result
    normalized = bytearray(raw)
    for at, filename, field in TIME_FIELDS:
        for index, reference in enumerate(REFERENCE_TIME):
            observed = raw[at + index]
            if observed != reference:
                result["timestamp_changes"].append(dict(
                    offset=at + index, offset_hex=f"0x{at + index:x}", file=filename,
                    field=field, reference=f"{reference:02x}", observed=f"{observed:02x}"))
        normalized[at:at + 2] = REFERENCE_TIME
    canonical_sha = _sha(normalized)
    result["canonical_sha256"] = canonical_sha
    if canonical_sha not in KNOWN_IMAGES:
        result["rejection_reason"] = "non_timestamp_difference"
        return result
    result.update(kind=KNOWN_IMAGES[canonical_sha], match="dat2_dat3_fat_times")
    return result


def classify(raw: bytes) -> str:
    return identify(raw)["kind"]


def target_preserving_times(current: bytes, reference: bytes) -> bytes:
    """Keep observed metadata when applying an already reviewed target image.

    The caller still compares the original bytes before writing and the entire
    concrete target after writing. Normalization must not replace either check.
    """
    source = identify(current)
    if source["kind"] == "unknown":
        raise ValueError("当前 updater 不是已审阅镜像，不能生成写入目标。")
    reference_sha = _sha(reference)
    if len(reference) != SIZE or reference_sha not in (FACTORY_SHA, PIN_SHA):
        raise ValueError("目标 updater 必须为已校验的原厂或指定 pin 参考镜像。")
    target = bytearray(reference)
    for at, _, _ in TIME_FIELDS:
        target[at:at + 2] = current[at:at + 2]
    target = bytes(target)
    identity = identify(target)
    if identity["kind"] != KNOWN_IMAGES[reference_sha] or identity["canonical_sha256"] != reference_sha:
        raise ValueError("保留 FAT 时间字段后的目标 updater 校验失败。")
    return target

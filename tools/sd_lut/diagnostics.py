"""Read bounded legacy and native-candidate A7CSDG01 snapshots, without I/O.

2.51 exports on exit; 2.52 also records stages in /tmp. Neither is the durable
recovery journal nor proof of a recent boot,
UI refresh, or successful capture. A CRC detects accidental corruption; it is
not an authenticated identity. The legacy 32-byte A7CSYN02 reader is unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import zlib

from .a7cr6 import A7CR6, FILE_SIZES, MAX_BIN_SIZE


MAGIC = b"A7CSDG01"
SCHEMA_VERSION = 1
RECORD_SIZE = 256
FIRMWARE_BCD = 0x251
SUPPORTED_SCHEMAS = {1: frozenset((0x251,)), 2: frozenset((0x252, 0x253)),
                     3: frozenset((0x253, 0x260, 0x270))}
FIRMWARE_VERSIONS = {0x251: "2.51", 0x252: "2.52", 0x253: "2.53", 0x260: "2.60", 0x270: "2.70"}
TARGET_COUNT = 71
NOT_REACHED = 0x7FFFFFFF
IN_PROGRESS = 0x7FFFFFFE
NO_TARGET = 0xFFFFFFFF
NO_STAGE = 0xFFFFFFFF
UNKNOWN_MOUNT = 0xFFFFFFFFFFFFFFFF
FLAG_VALID_BIN = 1
FLAG_MOUNT_KNOWN = 2
FLAG_WORKER_FINISHED = 4
STAGES = (
    "allocation", "mount_inspect", "startup_recovery", "bin_validate",
    "preflight", "sidecars", "space_before", "remount", "space_after",
    "journal_prepare", "stage_files", "commit_files", "verify_live",
    "commit_marker", "cleanup", "rollback", "restore_mount", "finished",
)
STAGE_COUNT = len(STAGES)


class DiagnosticError(ValueError):
    """The supplied bytes do not satisfy the published diagnostic schema."""


def _read_regular_file(path, limit, label):
    """Bound reads and reject devices/FIFOs before reading any payload.

    O_NONBLOCK prevents opening a POSIX FIFO from waiting for a writer. fstat
    checks the opened object, so a path replacement cannot bypass the type
    check. The limit+1 read also catches growth after the initial size check.
    """
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(os.fspath(path), flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise DiagnosticError(f"{label} must be a locally saved regular file")
        if info.st_size > limit:
            raise DiagnosticError(f"{label} exceeds the {limit}-byte limit")
        with os.fdopen(fd, "rb") as stream:
            fd = None
            data = stream.read(limit + 1)
        if len(data) > limit:
            raise DiagnosticError(f"{label} exceeds the {limit}-byte limit")
        return data
    finally:
        if fd is not None:
            os.close(fd)


def _stage_state(value):
    if value == NOT_REACHED:
        return "not_reached"
    if value == IN_PROGRESS:
        return "in_progress"
    return "passed" if value == 0 else "failed"


def _valid_status(value):
    return value <= 0 or value in (NOT_REACHED, IN_PROGRESS)


def _target(index):
    if index == NO_TARGET:
        return None
    if index < 68:
        return {"index": index, "kind": "language", "language_index": index}
    if index < 70:
        return {"index": index, "kind": "image_bank",
                "path": f"/usr/share/app/image_0{index - 68}_32_IPSX.uxc"}
    return {"index": index, "kind": "cp", "path": "/cp/cpapp-b.bin"}


def parse(data):
    """Validate exactly one 256-byte versioned record and return JSON-safe data.

    ``ok`` / ``record_valid`` concern the record, while ``transaction_ok``
    concerns the recorded worker status. Neither establishes record freshness.
    """
    if len(data) != RECORD_SIZE:
        raise DiagnosticError("Expected exactly 256 bytes; legacy 32-byte results use inspect_sd_sync_result.py")
    if data[:8] != MAGIC:
        raise DiagnosticError("Not an A7CSDG01 diagnostic")
    u32 = lambda at: struct.unpack_from("<I", data, at)[0]
    i32 = lambda at: struct.unpack_from("<i", data, at)[0]
    u64 = lambda at: struct.unpack_from("<Q", data, at)[0]
    schema = u32(8)
    firmware = u32(16)
    if schema not in SUPPORTED_SCHEMAS or u32(12) != RECORD_SIZE:
        raise DiagnosticError("Unsupported diagnostic schema or record size")
    if zlib.crc32(data[:252]) & 0xFFFFFFFF != u32(252):
        raise DiagnosticError("Diagnostic CRC mismatch")
    if firmware not in SUPPORTED_SCHEMAS[schema]:
        raise DiagnosticError("Unsupported diagnostic firmware BCD for this schema")
    flags = u32(20)
    if flags & ~7:
        raise DiagnosticError("Unknown diagnostic flags")
    if schema == 1 and any(data[216:252]):
        raise DiagnosticError("Diagnostic reserved bytes must be zero")

    final, primary, recovery, rollback, restore = struct.unpack_from("<5i", data, 24)
    finished = bool(flags & FLAG_WORKER_FINISHED)
    if any(value > 0 and not (schema in (2, 3) and not finished and value in (NOT_REACHED, IN_PROGRESS))
           for value in (final, primary)):
        raise DiagnosticError("Final and primary status must be zero or negative")
    if any(not _valid_status(value) for value in (recovery, rollback, restore)):
        raise DiagnosticError("Invalid recovery, rollback, or mount-restore status")
    failure_stage, failure_target, changed = struct.unpack_from("<3I", data, 44)
    if failure_stage != NO_STAGE and failure_stage >= STAGE_COUNT:
        raise DiagnosticError("Failure stage is outside the 18-stage schema")
    if failure_target != NO_TARGET and failure_target >= TARGET_COUNT:
        raise DiagnosticError("Failure target is outside the 71-target schema")
    if failure_stage == NO_STAGE and failure_target != NO_TARGET:
        raise DiagnosticError("A failure target requires a failure stage")
    if changed > TARGET_COUNT:
        raise DiagnosticError("Changed target count exceeds 71")

    version, size, whole_crc, drive = struct.unpack_from("<4I", data, 56)
    valid_bin = bool(flags & FLAG_VALID_BIN)
    if not ord("A") <= drive <= ord("Z"):
        raise DiagnosticError("BIN drive must be an ASCII letter A through Z")
    if valid_bin:
        if firmware == 0x270:
            from .native_bin_v9 import FILE_SIZE as V9_SIZE
            supported_sizes = {9: V9_SIZE}
        else:
            supported_sizes = {**FILE_SIZES, 8: 191452} if schema == 3 else FILE_SIZES
        if version not in supported_sizes or size != supported_sizes[version]:
            raise DiagnosticError("Validated BIN version and size do not agree")
    elif version or size or whole_crc:
        raise DiagnosticError("Unvalidated BIN fields must be zero")

    block_size, free_blocks, required_blocks, free_inodes, required_inodes = struct.unpack_from("<5Q", data, 72)
    if block_size:
        if block_size < 512 or block_size > 65536 or block_size & (block_size - 1):
            raise DiagnosticError("Invalid capacity block size")
    elif any((free_blocks, required_blocks, free_inodes, required_inodes)):
        raise DiagnosticError("Unavailable capacity fields must be zero")
    original_mount, final_mount = u64(112), u64(120)
    mount_known = bool(flags & FLAG_MOUNT_KNOWN)
    if mount_known:
        if original_mount == UNKNOWN_MOUNT:
            raise DiagnosticError("Known mount requires original mount flags")
    elif original_mount != UNKNOWN_MOUNT or final_mount != UNKNOWN_MOUNT:
        raise DiagnosticError("Unknown mount flags must use UINT64_MAX")

    stage_results = struct.unpack_from("<18i", data, 128)
    if any(not _valid_status(value) for value in stage_results):
        raise DiagnosticError("Invalid stage result")
    if failure_stage != NO_STAGE and stage_results[failure_stage] >= 0:
        raise DiagnosticError("Failure stage must identify a failed stage")
    worker_finished = bool(flags & FLAG_WORKER_FINISHED)
    if worker_finished != (stage_results[17] == 0):
        raise DiagnosticError("Worker-finished flag and finished stage disagree")

    lifecycle = None
    if schema in (2, 3):
        attempts, waits, wait_ms = struct.unpack_from("<3I", data, 216)
        last_wait, interrupts, state, last_attempt, scans, last_open = struct.unpack_from("<iIIiIi", data, 228)
        if attempts > 31 or waits > 30 or wait_ms != waits * 1000:
            raise DiagnosticError("Invalid bounded retry counters")
        if waits > attempts or attempts > waits + 1:
            raise DiagnosticError("Attempt and wait counters disagree")
        if interrupts > waits * 4:
            raise DiagnosticError("Wait interrupt count exceeds the finite budget")
        if not waits and (last_wait != NOT_REACHED or interrupts):
            raise DiagnosticError("No wait requires an unattempted wait result")
        if waits and not (last_wait <= 0 or last_wait == IN_PROGRESS):
            raise DiagnosticError("Invalid wait result")
        if state not in (1, 2, 3) or (state == 3) != worker_finished:
            raise DiagnosticError("Lifecycle and worker-finished state disagree")
        if not _valid_status(last_attempt) or scans > attempts:
            raise DiagnosticError("Invalid attempt status or BIN scan count")
        if state == 2 and (not waits or waits != attempts or last_attempt != -130):
            raise DiagnosticError("Waiting requires a completed missing-BIN attempt")
        if state == 3 and last_wait == IN_PROGRESS:
            raise DiagnosticError("A finished worker cannot have an unfinished wait")
        if state == 3 and (last_attempt > 0 or (final == 0 and last_attempt != 0)):
            raise DiagnosticError("A finished worker needs its completed attempt result")
        if state == 1 and last_attempt != IN_PROGRESS:
            raise DiagnosticError("A running attempt must be marked in progress")
        if not attempts:
            if valid_bin or mount_known or changed or block_size:
                raise DiagnosticError("Allocation-only snapshots cannot contain attempted resource work")
            if state == 3 and (final != -160 or primary != -160 or last_attempt != -160
                               or failure_stage != 0 or stage_results[0] != -160):
                raise DiagnosticError("A finished worker with no attempts must be an allocation failure")
        if state == 3 and final == 0 and (not valid_bin or not mount_known or not scans):
            raise DiagnosticError("A successful worker requires a validated BIN and mount")
        lifecycle = {
            "state": {1: "running", 2: "waiting", 3: "finished"}[state],
            "attempt_count": attempts, "attempt_limit": 31,
            "wait_count": waits, "wait_limit": 30,
            "requested_wait_ms": wait_ms,
            "last_wait_result": last_wait, "wait_interrupts": interrupts,
            "last_attempt_status": last_attempt, "bin_scan_count": scans,
            "last_bin_open_result": last_open,
            "timing_note": "Requested wait budget only; not elapsed time or a bound on a Sony SDK call.",
        }

    sink = u32(200)
    sd_open, sd_write, sd_close = struct.unpack_from("<3i", data, 204)
    if sink not in (0, 1):
        raise DiagnosticError("Unknown diagnostic sink")
    if sink == 0 and (sd_open != 0 or sd_write != NOT_REACHED or sd_close != NOT_REACHED):
        raise DiagnosticError("SD snapshot must precede its own write and close results")

    first_failure = None if failure_stage == NO_STAGE else {
        "stage_id": failure_stage, "stage": STAGES[failure_stage],
        "result": stage_results[failure_stage], "target": _target(failure_target),
    }
    report = {
        "ok": True, "record_valid": True,
        "schema_version": schema, "record_bytes": RECORD_SIZE,
        "record_sha256": hashlib.sha256(data).hexdigest(),
        "firmware_bcd": f"0x{firmware:08x}", "firmware_version": FIRMWARE_VERSIONS[firmware],
        "flags": {"raw": flags, "valid_bin": valid_bin, "mount_known": mount_known,
                  "worker_finished": worker_finished},
        "transaction_ok": worker_finished and final == 0,
        "final_status": final, "primary_status": primary,
        "initial_recovery_status": recovery, "rollback_status": rollback,
        "restore_mount_status": restore,
        "failure_stage": failure_stage, "failure_target": failure_target,
        "first_failure": first_failure, "changed_targets": changed,
        "changed_targets_meaning": "Targets found to require changes during preflight; not a count of committed or successfully updated files.",
        "targets": TARGET_COUNT,
        "bin": {"validated": valid_bin, "format_version": version, "size": size,
                "whole_crc32": f"{whole_crc:08x}", "drive": chr(drive)},
        "capacity": {"available": bool(block_size), "block_size": block_size,
                     "free_blocks": free_blocks, "required_blocks": required_blocks,
                     "free_inodes": free_inodes, "required_inodes": required_inodes},
        "mount": {"known": mount_known,
                  "original_flags": None if original_mount == UNKNOWN_MOUNT else original_mount,
                  "final_flags": None if final_mount == UNKNOWN_MOUNT else final_mount},
        "stages": [{"id": i, "name": name, "result": stage_results[i],
                    "state": _stage_state(stage_results[i])} for i, name in enumerate(STAGES)],
        "sink": "sd" if sink == 0 else "tmp",
        "sd_io": {"open_result": sd_open, "write_result": sd_write, "close_result": sd_close,
                  "write_result_recorded": sd_write != NOT_REACHED,
                  "close_result_recorded": sd_close != NOT_REACHED},
        "lifecycle": lifecycle,
        "camera_io": False,
        "evidence_limits": {
            "freshness": "May be left from an earlier boot; this record has no boot identity or timestamp.",
            "timing": ("Snapshot after transaction exit and the mount-restoration attempt; not a live progress or power-loss log."
                       if schema == 1 else "SD is an exit snapshot; /tmp may be an intermediate stage. Neither survives every fault or proves power-loss durability."),
            "recovery": "Informational only; the persistent transaction journal remains the recovery authority.",
            "identity": "CRC32 is not a secure identity; a matching local BIN is not authenticated by this record.",
            "hardware": "Does not establish current UI labels, image appearance, capture success, or camera acceptance.",
            "sd_write": "The SD snapshot cannot contain the result of its own write or close; only the tmp snapshot can report those attempts.",
        },
    }
    if schema == 3:
        report["native_candidate"] = {
            "base_firmware_version": FIRMWARE_VERSIONS[firmware],
            "scope": "AP native-pack/LUT/icon persistence and recovery only",
            "persistence_reported_ok": report["transaction_ok"],
            "runtime_activation_verified": False,
            "consumer_and_device_acceptance": "pending",
        }
        report["evidence_limits"]["native"] = (
            "Schema 3 identifies a native transaction candidate based on the stated firmware; "
            "it does not change the historical release identity or prove Gamma, matrix, CC1, "
            "residual-grid consumption, cold-boot activation, or rendered camera output."
        )
    return report


def inspect(path, *, bin_path=None):
    """Inspect local files; the 2.70 identity requires a strict v9 BIN.

    A comparison mismatch is returned as data so the decoded failure record is
    still available. The command-line wrapper exits with status 1 on mismatch.
    """
    report = parse(_read_regular_file(path, RECORD_SIZE, "Diagnostic"))
    if bin_path is not None:
        if report["firmware_version"] == '2.70':
            from .native_bin_v9 import FILE_SIZE, NativeBIN9
            raw = _read_regular_file(bin_path, FILE_SIZE, "BIN")
            doc = NativeBIN9.parse(raw)
        elif report["schema_version"] == 3:
            from .native_bin import FILE_SIZE, parse_package
            raw = _read_regular_file(bin_path, FILE_SIZE, "BIN")
            doc = parse_package(raw)
        else:
            raw = _read_regular_file(bin_path, MAX_BIN_SIZE, "BIN")
            doc = A7CR6.parse(raw)
        crc = zlib.crc32(raw) & 0xFFFFFFFF
        comparable = report["bin"]["validated"]
        checks = {
            "format_version": comparable and doc.format_version == report["bin"]["format_version"],
            "size": comparable and len(raw) == report["bin"]["size"],
            "whole_crc32": comparable and f"{crc:08x}" == report["bin"]["whole_crc32"],
        }
        report["bin_comparison"] = {
            "comparable": comparable, "matches": all(checks.values()), "checks": checks,
            "local_format_version": doc.format_version, "local_size": len(raw),
            "local_whole_crc32": f"{crc:08x}", "local_sha256": hashlib.sha256(raw).hexdigest(),
            "identity_note": "The SHA256 identifies this local file only; no BIN SHA256 is stored in the camera record.",
        }
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="Locally copied A7CRSYN.LOG or a7cr.sd-diagnostic (exactly 256 bytes)")
    parser.add_argument("--bin", dest="bin_path", type=Path, help="Compare one locally saved, strictly valid A7CR6.BIN")
    args = parser.parse_args(argv)
    try:
        report = inspect(args.record, bin_path=args.bin_path)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "message": str(exc), "camera_io": False}, ensure_ascii=False))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("bin_comparison", {}).get("matches", True) else 1

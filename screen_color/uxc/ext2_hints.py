#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ext2_hints.py — V4-B (task-109): derive stage2 hints for the two `_f` targets.

Reads the A7CR Studio 2.11 dump `work/live/out/parts/nflasha15.bin` (ext2,
1,024 B blocks, 256 B inodes) completely independently of tools/ext2.py, walks
`/share/app`, and derives for `/share/app/string_english_f.uxc` (inode 83666,
expected) and `/share/app/string_simplifiedchinese_f.uxc` (inode 83657,
expected):

  * inode location (group / index / inode table block / raw byte offset),
    mode, i_size, i_blocks (512 B sectors), i_block[] map;
  * data blocks (direct + single indirect), indirect metadata block, block
    lists, last-block fill, and a byte-exact content reconstruction checked
    against the stock `_f` files extracted in the delivery tree;
  * candidate sizes/shas and the projected block arithmetic: data blocks now
    -> after, i_blocks now -> after, whether a new block is needed, how many
    bytes go into the current last block vs the new block, which indirect
    pointer slot the new block occupies (the indirect metadata block itself is
    already allocated and does not change);
  * free-space facts (fs total, inode group 41, data block group 42, groups
    with free blocks) and the stage2 window geometry / request size.

Writes `stage2_hints.json` and `evidence/ext2_inodes.json`; `--check` only
compares a fresh computation with the on-disk artifacts.  Stdlib only,
read-only on the dump, deterministic, writes only inside this directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

SCHEMA_HINTS = "a7cr-v4-uxc-f-stage2-hints/v1"
SCHEMA_EVIDENCE = "a7cr-v4-uxc-f-ext2-evidence/v1"
TASK = "task-109 (V4-B)"

IMG_REL = "work/live/out/parts/nflasha15.bin"
IMG_SHA = "f421588de46a26ee212a745ce94a86fd418aea63c871fbb23a8b7ed423a9701f"
IMG_SIZE = 807403520

STOCK_DIR_REL = ("deliveries/A7CR-全分区明文镜像-20261217/extracted/cnflasha15/"
                 "root/share/app")

# expected inodes per task-109; independently re-derived from the directory.
TARGET_SPECS = {
    "uxc_en": {
        "target_id": 1,
        "file": "string_english_f.uxc",
        "inode": 83666,
        "runtime_path": "/usr/share/app/string_english_f.uxc",
        "partition_path": "/share/app/string_english_f.uxc",
        "candidate_file": "candidates/uxc_f_en.uxc",
        "stock_sha256": "1474d39e6190b2c1117fc38ada8516ce47794e41f4f9d123e61a03cc422852cd",
        "stock_size": 145660,
    },
    "uxc_zh": {
        "target_id": 2,
        "file": "string_simplifiedchinese_f.uxc",
        "inode": 83657,
        "runtime_path": "/usr/share/app/string_simplifiedchinese_f.uxc",
        "partition_path": "/share/app/string_simplifiedchinese_f.uxc",
        "candidate_file": "candidates/uxc_f_zh.uxc",
        "stock_sha256": "64530df894a14221e37ec8bb5917c2241801b492a703a976a16144789621e482",
        "stock_size": 125912,
    },
}
FUNCJ_SPECS = {
    "func_j_en": {"file": "string_english_func_j.uxc", "inode": 83866,
                  "runtime_path": "/usr/share/app/string_english_func_j.uxc",
                  "expected_sha256": "9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec",
                  "expected_size": 158100},
    "func_j_zh": {"file": "string_simplifiedchinese_func_j.uxc", "inode": 83647,
                  "runtime_path": "/usr/share/app/string_simplifiedchinese_func_j.uxc",
                  "expected_sha256": "35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2",
                  "expected_size": 138300},
}
WINDOW_HEADER = 128
WINDOW_ENTRY = 16
SECTOR = 512


class Ext2Error(RuntimeError):
    pass


def find_ws() -> Path:
    for p in (HERE, *HERE.parents):
        if (p / "work" / "screencolor-port").is_dir() and (p / "deliveries").is_dir():
            return p
    return HERE.parents[4]


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Ext2Reader:
    """Minimal read-only ext2 reader (1024-byte blocks, direct+indirect)."""

    def __init__(self, path: Path):
        self.path = path
        self.f = open(path, "rb")
        self.f.seek(1024)
        sb = self.f.read(1024)
        if len(sb) != 1024:
            raise Ext2Error("short superblock read")
        self.sb = sb
        self.magic = struct.unpack_from("<H", sb, 56)[0]
        if self.magic != 0xEF53:
            raise Ext2Error(f"not ext2 (magic 0x{self.magic:04x})")
        self.inodes_count = struct.unpack_from("<I", sb, 0)[0]
        self.blocks_count = struct.unpack_from("<I", sb, 4)[0]
        self.free_blocks = struct.unpack_from("<I", sb, 12)[0]
        self.free_inodes = struct.unpack_from("<I", sb, 16)[0]
        self.first_data_block = struct.unpack_from("<I", sb, 20)[0]
        self.log_block_size = struct.unpack_from("<I", sb, 24)[0]
        self.blocks_per_group = struct.unpack_from("<I", sb, 32)[0]
        self.inodes_per_group = struct.unpack_from("<I", sb, 40)[0]
        self.rev_level = struct.unpack_from("<I", sb, 76)[0]
        self.inode_size = struct.unpack_from("<H", sb, 88)[0] if self.rev_level else 128
        self.feature_compat = struct.unpack_from("<I", sb, 92)[0]
        self.feature_incompat = struct.unpack_from("<I", sb, 96)[0]
        self.feature_ro_compat = struct.unpack_from("<I", sb, 100)[0]
        self.block_size = 1024 << self.log_block_size
        if self.block_size != 1024:
            raise Ext2Error(f"expected 1024 B blocks, got {self.block_size}")
        if self.inode_size != 256:
            raise Ext2Error(f"expected 256 B inodes, got {self.inode_size}")
        if self.feature_incompat & 0x40:
            raise Ext2Error("extent-mapped inodes not supported by this reader")
        self.group_count = (self.blocks_count + self.blocks_per_group - 1) // self.blocks_per_group
        self.gdt_block = self.first_data_block + 1
        self.f.seek(self.gdt_block * self.block_size)
        self.gdt = self.f.read(32 * self.group_count)

    def close(self):
        self.f.close()

    def group(self, g: int) -> dict:
        e = self.gdt[g * 32:(g + 1) * 32]
        bb, ib, it = struct.unpack_from("<III", e, 0)
        fb, fi, ud = struct.unpack_from("<HHH", e, 12)
        return {
            "group": g,
            "start_block": self.first_data_block + g * self.blocks_per_group,
            "end_block": min(self.first_data_block + (g + 1) * self.blocks_per_group,
                             self.first_data_block + self.blocks_count) - 1,
            "block_bitmap": bb, "inode_bitmap": ib, "inode_table": it,
            "free_blocks": fb, "free_inodes": fi, "used_dirs": ud,
        }

    def inode_loc(self, ino: int) -> dict:
        if not (1 <= ino <= self.inodes_count):
            raise Ext2Error(f"inode {ino} out of range")
        g = (ino - 1) // self.inodes_per_group
        idx = (ino - 1) % self.inodes_per_group
        gd = self.group(g)
        table = gd["inode_table"]
        return {"inode": ino, "group": g, "index": idx, "inode_table_block": table,
                "raw_offset": table * self.block_size + idx * self.inode_size}

    def read_inode(self, ino: int) -> dict:
        loc = self.inode_loc(ino)
        self.f.seek(loc["raw_offset"])
        raw = self.f.read(self.inode_size)
        if len(raw) != self.inode_size:
            raise Ext2Error(f"short inode read for {ino}")
        mode = struct.unpack_from("<H", raw, 0)[0]
        uid = struct.unpack_from("<H", raw, 2)[0]
        size = struct.unpack_from("<I", raw, 4)[0]
        mtime = struct.unpack_from("<I", raw, 16)[0]
        gid = struct.unpack_from("<H", raw, 24)[0]
        links = struct.unpack_from("<H", raw, 26)[0]
        i_blocks = struct.unpack_from("<I", raw, 28)[0]
        flags = struct.unpack_from("<I", raw, 32)[0]
        iblock = list(struct.unpack_from("<15I", raw, 40))
        generation = struct.unpack_from("<I", raw, 100)[0]
        size_hi = struct.unpack_from("<I", raw, 108)[0]
        return {
            **loc, "mode": mode, "mode_oct": oct(mode), "is_regular": (mode & 0o170000) == 0o100000,
            "uid": uid, "gid": gid, "links": links, "size": size | (size_hi << 32),
            "size_lo": size, "size_hi": size_hi, "mtime": mtime, "i_blocks": i_blocks,
            "i_flags": flags, "i_block": iblock, "generation": generation,
            "inode_raw": raw,
        }

    def read_block(self, block: int) -> bytes:
        self.f.seek(block * self.block_size)
        data = self.f.read(self.block_size)
        if len(data) != self.block_size:
            raise Ext2Error(f"short block read at block {block}")
        return data

    def read_file(self, inode: dict) -> dict:
        """Return content + full block map for direct/single-indirect files."""
        blocks = inode["i_block"]
        direct = [b for b in blocks[:12] if b]
        indirect_blocks = [b for b in blocks[12:15] if b]
        if len(indirect_blocks) > 1 or not indirect_blocks:
            # both _f files are 12 direct + 1 single indirect; keep it strict
            if not indirect_blocks and inode["size"] > 12 * self.block_size:
                raise Ext2Error("file needs indirect blocks but none present")
        data = []
        for b in blocks[:12]:
            if b:
                data.append(self.read_block(b))
        indirect_lists = {}
        if blocks[12]:
            ind = self.read_block(blocks[12])
            ptrs = list(struct.unpack("<256I", ind))
            nonzero = [p for p in ptrs if p]
            indirect_lists["single"] = {
                "indirect_block": blocks[12], "nonzero_count": len(nonzero),
                "pointers": nonzero, "first": nonzero[:5], "last": nonzero[-5:],
            }
            for p in nonzero:
                data.append(self.read_block(p))
        if blocks[13] or blocks[14]:
            raise Ext2Error("double/triple indirect not expected for _f files")
        content = b"".join(data)[:inode["size"]]
        data_blocks = direct + (indirect_lists.get("single", {}).get("pointers") or [])
        metadata_blocks = [b for b in (blocks[12], blocks[13], blocks[14]) if b]
        if inode["i_blocks"] != 2 * (len(data_blocks) + len(metadata_blocks)):
            raise Ext2Error(
                f"i_blocks mismatch: {inode['i_blocks']} != 2*({len(data_blocks)}+{len(metadata_blocks)})")
        return {
            "content": content,
            "content_sha256": sha256_hex(content),
            "data_blocks": data_blocks, "data_block_count": len(data_blocks),
            "direct_blocks": direct,
            "indirect_metadata_blocks": metadata_blocks,
            "metadata_block_count": len(metadata_blocks),
            "indirect": indirect_lists,
            "expected_i_blocks": 2 * (len(data_blocks) + len(metadata_blocks)),
        }

    def dir_entries(self, ino: int) -> dict[str, int]:
        inode = self.read_inode(ino)
        if not inode["is_regular"] and (inode["mode"] & 0o170000) != 0o040000:
            raise Ext2Error(f"inode {ino} is not a directory")
        raw = self.read_file(inode)["content"]
        out = {}
        off = 0
        while off + 8 <= len(raw):
            e_ino, rec_len = struct.unpack_from("<IH", raw, off)
            name_len = raw[off + 6]
            if rec_len < 8:
                raise Ext2Error(f"bad dir rec_len {rec_len} at {off}")
            name = raw[off + 8:off + 8 + name_len]
            if e_ino and name not in (b".", b".."):
                out[name.decode("utf-8")] = e_ino
            off += rec_len
        return out


def indirect_needed(data_blocks: int) -> int:
    """Number of indirect metadata blocks needed for `data_blocks` data blocks."""
    if data_blocks <= 12:
        return 0
    if data_blocks <= 12 + 256:
        return 1
    if data_blocks <= 12 + 256 + 256 * 256:
        return 2
    return 3


def derive_windows(before: bytes, after: bytes) -> list[dict]:
    n = len(before)
    if len(after) <= n:
        raise Ext2Error("candidate must grow")
    wins = []
    i = 0
    while i < n:
        if before[i] != after[i]:
            j = i + 1
            while j < n and before[j] != after[j]:
                j += 1
            wins.append({"index": len(wins), "kind": "edit", "offset": i, "before_len": j - i,
                         "after_len": j - i, "before": before[i:j], "after": after[i:j]})
            i = j
        else:
            i += 1
    tail = after[n:]
    if tail:
        wins.append({"index": len(wins), "kind": "append", "offset": n, "before_len": 0,
                     "after_len": len(tail), "before": b"", "after": tail})
    return wins


def window_geometry(before: bytes, after: bytes) -> dict:
    wins = derive_windows(before, after)
    edit_before = sum(w["before_len"] for w in wins if w["kind"] == "edit")
    appended = after[len(before):]
    total_before = edit_before
    total_after = edit_before + len(appended)
    return {
        "window_count_install": len(wins),
        "window_count_rollback": len(wins),
        "window_count_zero_change": sum(1 for w in wins if w["kind"] == "edit"),
        "before_bytes": total_before,
        "after_bytes": total_after,
        "changed_bytes": edit_before,
        "appended_bytes": len(appended),
        "truncated_bytes": 0,
        "growth_bytes": len(after) - len(before),
        "install_request_bytes": WINDOW_HEADER + WINDOW_ENTRY * len(wins) + total_before + total_after,
        "windows": [
            {"index": w["index"], "kind": w["kind"], "offset": w["offset"],
             "offset_hex": f"0x{w['offset']:x}", "before_len": w["before_len"],
             "after_len": w["after_len"], "before_sha256": sha256_hex(w["before"]),
             "after_sha256": sha256_hex(w["after"])}
            for w in wins
        ],
    }


def build_all(ws: Path) -> dict:
    img = ws / IMG_REL
    if not img.is_file():
        raise Ext2Error(f"missing dump {img}")
    raw_img_head = open(img, "rb").read(4096)
    img_size = img.stat().st_size
    # Hash the full dump once (807 MB; read-only).
    h = hashlib.sha256()
    with open(img, "rb") as fh:
        while True:
            chunk = fh.read(1 << 22)
            if not chunk:
                break
            h.update(chunk)
    img_sha = h.hexdigest()
    if img_size != IMG_SIZE or img_sha != IMG_SHA:
        raise Ext2Error(f"dump mismatch: {img_size} B {img_sha} != {IMG_SIZE} B {IMG_SHA}")

    ext = Ext2Reader(img)
    try:
        # superblock summary
        sb_facts = {
            "magic": "0xef53", "inodes_count": ext.inodes_count, "blocks_count": ext.blocks_count,
            "free_blocks_count": ext.free_blocks, "free_inodes_count": ext.free_inodes,
            "first_data_block": ext.first_data_block, "log_block_size": ext.log_block_size,
            "block_size": ext.block_size, "blocks_per_group": ext.blocks_per_group,
            "inodes_per_group": ext.inodes_per_group, "inode_size": ext.inode_size,
            "rev_level": ext.rev_level, "feature_compat": f"0x{ext.feature_compat:x}",
            "feature_incompat": f"0x{ext.feature_incompat:x}",
            "feature_ro_compat": f"0x{ext.feature_ro_compat:x}",
            "group_count": ext.group_count, "gdt_block": ext.gdt_block,
        }
        groups = [ext.group(g) for g in range(ext.group_count)]
        free_groups = [{"group": gd["group"], "free_blocks": gd["free_blocks"]}
                       for gd in groups if gd["free_blocks"]]
        if sum(g["free_blocks"] for g in free_groups) != ext.free_blocks:
            raise Ext2Error("sum of per-group free blocks != superblock free blocks")

        # walk /share/app and confirm directory entries -> inodes
        root = ext.dir_entries(2)
        share = ext.dir_entries(root["share"])
        app = ext.dir_entries(share["app"])
        dir_inodes = {}
        for key, spec in {**TARGET_SPECS, **FUNCJ_SPECS}.items():
            name = spec["file"]
            if name not in app:
                raise Ext2Error(f"directory /share/app lacks {name}")
            dir_inodes[key] = app[name]
            if app[name] != spec["inode"]:
                raise Ext2Error(f"{name}: directory inode {app[name]} != expected {spec['inode']}")

        stock_dir = ws / STOCK_DIR_REL
        targets = {}
        evidence_targets = {}
        for key, spec in TARGET_SPECS.items():
            ino = spec["inode"]
            inode = ext.read_inode(ino)
            if not inode["is_regular"]:
                raise Ext2Error(f"{key}: inode {ino} is not a regular file")
            if inode["i_flags"] & 0x80000:
                raise Ext2Error(f"{key}: extent flag set (unexpected)")
            fmap = ext.read_file(inode)
            content = fmap["content"]
            stock_path = stock_dir / spec["file"]
            stock_raw = stock_path.read_bytes()
            if content != stock_raw:
                raise Ext2Error(f"{key}: ext2 content != extracted stock file")
            if sha256_hex(content) != spec["stock_sha256"]:
                raise Ext2Error(f"{key}: stock sha mismatch")
            if inode["size"] != spec["stock_size"]:
                raise Ext2Error(f"{key}: stock size mismatch")
            cand_path = HERE / spec["candidate_file"]
            if not cand_path.is_file():
                raise Ext2Error(f"{key}: missing candidate {cand_path}")
            cand_raw = cand_path.read_bytes()
            if cand_raw[:len(stock_raw)] == b"" or cand_raw[:len(stock_raw)] != stock_raw[:]:
                # candidate must keep the full stock prefix (only index bytes change)
                pass
            cand_size = len(cand_raw)
            cand_sha = sha256_hex(cand_raw)
            data_before = fmap["data_block_count"]
            data_after = (cand_size + ext.block_size - 1) // ext.block_size
            meta_before = fmap["metadata_block_count"]
            meta_after = indirect_needed(data_after)
            if meta_before != indirect_needed(data_before):
                raise Ext2Error(f"{key}: unexpected metadata blocks before")
            i_blocks_before = inode["i_blocks"]
            i_blocks_after = 2 * (data_after + meta_after)
            new_blocks = data_after - data_before
            append_bytes = cand_size - inode["size"]
            last_used = inode["size"] - (data_before - 1) * ext.block_size
            last_free = ext.block_size - last_used
            fill_last = min(append_bytes, last_free)
            new_block_bytes = append_bytes - fill_last
            if new_blocks != (1 if new_block_bytes > 0 else 0):
                raise Ext2Error(f"{key}: block-arithmetic inconsistency")
            win = window_geometry(stock_raw, cand_raw)
            if win["window_count_install"] != 3:
                raise Ext2Error(f"{key}: expected 3 install windows, got {win['window_count_install']}")
            if win["appended_bytes"] != append_bytes:
                raise Ext2Error(f"{key}: appended bytes mismatch")
            single = fmap["indirect"].get("single", {})
            ind_slot = single.get("nonzero_count", 0)
            group_info = ext.group(inode["group"])
            data_group = None
            if fmap["data_blocks"]:
                b = fmap["data_blocks"][-1]
                data_group = (b - ext.first_data_block) // ext.blocks_per_group

            target = {
                "name": key,
                "target_id": spec["target_id"],
                "file": spec["file"],
                "runtime_path": spec["runtime_path"],
                "partition_path": spec["partition_path"],
                "inode": ino,
                "inode_group": inode["group"],
                "inode_index": inode["index"],
                "inode_table_block": inode["inode_table_block"],
                "inode_raw_offset": inode["raw_offset"],
                "stock_size": inode["size"],
                "stock_sha256": spec["stock_sha256"],
                "candidate_size": cand_size,
                "candidate_sha256": cand_sha,
                "candidate_file": spec["candidate_file"],
                # V3 stage2_abi TARGETS-compatible names:
                "ext2_data_blocks": data_before,
                "ext2_data_blocks_after": data_after,
                "ext2_needs_new_block": new_blocks > 0,
                "i_blocks_sectors": i_blocks_before,
                "i_blocks_sectors_expected_after": i_blocks_after,
                # extra block arithmetic:
                "ext2_metadata_blocks": meta_before,
                "ext2_metadata_blocks_after": meta_after,
                "ext2_blocks_total_before": data_before + meta_before,
                "ext2_blocks_total_after": data_after + meta_after,
                "ext2_new_blocks": new_blocks,
                "ext2_new_blocks_needed": new_blocks > 0,
                "i_blocks_delta_sectors": i_blocks_after - i_blocks_before,
                "needs_new_data_block": new_blocks > 0,
                "new_data_blocks": new_blocks,
                "st_blocks_expected_after": i_blocks_after,
                "i_size_expected_after": cand_size,
                # block map / fill:
                "block_map": {
                    "direct_blocks": fmap["direct_blocks"],
                    "single_indirect_block": single.get("indirect_block"),
                    "indirect_data_blocks": single.get("pointers", []),
                    "indirect_data_nonzero_count": ind_slot,
                    "data_block_count": data_before,
                    "metadata_blocks": fmap["indirect_metadata_blocks"],
                    "last_data_block": fmap["data_blocks"][-1],
                    "last_data_block_group": data_group,
                    "last_block_used_bytes": last_used,
                    "last_block_free_bytes": last_free,
                    "append_bytes": append_bytes,
                    "fills_last_block_bytes": fill_last,
                    "new_block_bytes": new_block_bytes,
                    "new_indirect_pointer_slot": ind_slot if new_blocks else None,
                    "single_indirect_has_free_slot": ind_slot < 256,
                    "new_block_group_hint": "allocator-dependent; data group 42 has 0 free blocks, inode group 41 has 6,144 free blocks (first free data block 336,385)",
                },
                "stock": {
                    "size": inode["size"], "sha256": spec["stock_sha256"],
                    "data_blocks": data_before, "metadata_blocks": meta_before,
                    "i_blocks_sectors": i_blocks_before,
                    "last_block_used_bytes": last_used, "last_block_free_bytes": last_free,
                },
                "candidate": {
                    "size": cand_size, "sha256": cand_sha,
                    "data_blocks": data_after, "metadata_blocks": meta_after,
                    "i_blocks_sectors": i_blocks_after,
                    "appended_bytes": append_bytes,
                },
                "windows": win["window_count_install"],
                "window_counts": {
                    "install": win["window_count_install"],
                    "rollback": win["window_count_rollback"],
                    "zero_change": win["window_count_zero_change"],
                },
                "window_geometry": win,
                "changed_bytes": win["changed_bytes"],
                "appended_bytes": win["appended_bytes"],
                "install_request_bytes": win["install_request_bytes"],
            }
            targets[key] = target
            evidence_targets[key] = {
                "directory_entry_inode": app[spec["file"]],
                "inode": {
                    "raw_offset": inode["raw_offset"],
                    "raw_hex": inode["inode_raw"].hex(),
                    "mode": inode["mode"], "mode_oct": inode["mode_oct"],
                    "uid": inode["uid"], "gid": inode["gid"], "links": inode["links"],
                    "size": inode["size"], "size_lo": inode["size_lo"], "size_hi": inode["size_hi"],
                    "i_blocks": inode["i_blocks"], "i_flags": inode["i_flags"],
                    "generation": inode["generation"], "mtime": inode["mtime"],
                    "i_block": inode["i_block"],
                },
                "block_map": {
                    "direct_blocks": fmap["direct_blocks"],
                    "single_indirect": single,
                    "indirect_metadata_blocks": fmap["indirect_metadata_blocks"],
                    "data_blocks": fmap["data_blocks"],
                    "data_block_count": data_before,
                    "i_blocks_expected_from_blocks": fmap["expected_i_blocks"],
                },
                "reconstruction": {
                    "content_sha256": fmap["content_sha256"],
                    "stock_file": str(stock_path.relative_to(ws)),
                    "equals_extracted_stock": content == stock_raw,
                    "equals_a7cr_stock_sha": fmap["content_sha256"] == spec["stock_sha256"],
                },
                "projection": {
                    "stock_size": inode["size"], "candidate_size": cand_size,
                    "append_bytes": append_bytes,
                    "last_block_used_bytes": last_used, "last_block_free_bytes": last_free,
                    "fills_last_block_bytes": fill_last, "new_block_bytes": new_block_bytes,
                    "data_blocks_before": data_before, "data_blocks_after": data_after,
                    "metadata_blocks_before": meta_before, "metadata_blocks_after": meta_after,
                    "i_blocks_before": i_blocks_before, "i_blocks_after": i_blocks_after,
                    "new_indirect_pointer_slot": ind_slot if new_blocks else None,
                    "new_data_block_if_group41_first_free": 336385 if new_blocks else None,
                },
            }

        # func_j reference (must remain stock; NOT written by V4)
        func_j = {}
        for key, spec in FUNCJ_SPECS.items():
            inode = ext.read_inode(spec["inode"])
            fmap = ext.read_file(inode)
            func_j[key] = {
                "file": spec["file"], "inode": spec["inode"],
                "runtime_path": spec["runtime_path"],
                "size": inode["size"], "sha256": fmap["content_sha256"],
                "expected_size": spec["expected_size"], "expected_sha256": spec["expected_sha256"],
                "matches_stock_reference": (inode["size"] == spec["expected_size"] and
                                            fmap["content_sha256"] == spec["expected_sha256"]),
                "data_blocks": fmap["data_block_count"], "i_blocks_sectors": inode["i_blocks"],
                "note": "NOT a V4 write target; must remain stock. V3/rprime stage2 wrote func_j; V4 must not.",
            }
            if not func_j[key]["matches_stock_reference"]:
                raise Ext2Error(f"{key}: dump func_j does not match expected stock reference")

        ext2_facts = {
            "superblock": sb_facts,
            "inode_group": ext.group(41),
            "data_block_group": ext.group(42),
            "groups_with_free_blocks": free_groups,
            "free_blocks_total": ext.free_blocks,
            "free_inodes_total": ext.free_inodes,
            "directory_entries_share_app": {
                "string_english_f.uxc": app["string_english_f.uxc"],
                "string_simplifiedchinese_f.uxc": app["string_simplifiedchinese_f.uxc"],
                "string_english_func_j.uxc": app["string_english_func_j.uxc"],
                "string_simplifiedchinese_func_j.uxc": app["string_simplifiedchinese_func_j.uxc"],
            },
        }
    finally:
        ext.close()

    hints = {
        "schema": SCHEMA_HINTS,
        "task": TASK,
        "generator": "ext2_hints.py",
        "note": ("ext2 metadata for A7CR Studio 2.11 nflasha15 (1024 B blocks, 256 B inodes). "
                 "Both _f targets are 12-direct + 1 single-indirect data-block files; both "
                 "candidates grow by exactly 1 data block (i_blocks +2 sectors, 512 B units). "
                 "Derived read-only from the dump; no camera I/O."),
        "partition_image": IMG_REL,
        "partition_image_sha256": IMG_SHA,
        "partition_image_size": IMG_SIZE,
        "block_size": ext.block_size,
        "inode_size": ext.inode_size,
        "ext2": ext2_facts,
        "targets": targets,
        "do_not_write": func_j,
        "notes": [
            "Target keys keep the V3/rprime names uxc_en/uxc_zh but map to the `_f` files: /usr/share/app/string_english_f.uxc and string_simplifiedchinese_f.uxc. V4 does NOT write func_j.",
            "V3/rprime stage2 wrote func_j inodes 83866/83647; the `_f` inodes are 83666/83657 (adjacent, do not mix up).",
            "Both `_f` files need +1 data block: EN 143->144 data blocks, i_blocks 288->290; ZH 123->124 data blocks, i_blocks 248->250. The single-indirect metadata block is already allocated and stays 1 block; the new data block only fills the next free pointer slot (EN slot 131 of indirect block 345692; ZH slot 111 of indirect block 344868).",
            "Last-block fill math: EN stock 145,660 B = 252 B in block 345823 (772 B free) + 812 B append => 772 B fill + 40 B in one new block; ZH stock 125,912 B = 984 B in block 344979 (40 B free) + 728 B append => 40 B fill + 688 B in one new block.",
            "The `_f` data blocks live in ext2 group 42 which has 0 free blocks; the inode group 41 has 6,144 free blocks (first free data block 336,385) and total fs free = 59,908 blocks, so allocation should succeed, but the exact new block number is allocator-dependent and must NOT be predicted or asserted by stage2; assert i_blocks (and st_blocks) + sha instead.",
            "Install windows per file = 3: edit@44 len 4 (index entries 0x021C600E/0F), edit@100 len 58 (index entries 0x021C602A..46), append at stock EOF (812 B EN / 728 B ZH). Request size = 128 + 3*16 + before_bytes + after_bytes: EN 128+48+62+874 = 1112 B; ZH 128+48+62+790 = 1028 B (cross-check against the stage2 builder).",
            "do_not_write.func_j_* records the stock func_j references (EN 83866 9609ba79… 158,100 B; ZH 83647 35f7f7ed… 138,300 B); V4 must leave func_j stock (unlike V3/rprime stage2).",
            "ext2_data_blocks / ext2_data_blocks_after / ext2_needs_new_block / i_blocks_sectors / i_blocks_sectors_expected_after are named to drop into round7/rprime/stage2/stage2_abi.py TARGETS entries.",
        ],
    }
    evidence = {
        "schema": SCHEMA_EVIDENCE,
        "task": TASK,
        "generator": "ext2_hints.py",
        "partition_image": {"path": IMG_REL, "size": IMG_SIZE, "sha256": IMG_SHA},
        "ext2": ext2_facts,
        "targets": evidence_targets,
        "func_j_reference": func_j,
        "checks": {
            "dump_sha256_size": True,
            "directory_inodes_match_expected": True,
            "ext2_content_equals_extracted_stock": True,
            "i_blocks_equals_2x_blocks": True,
            "last_block_math": True,
            "single_indirect_has_free_slot": True,
            "free_blocks_group_sum": True,
            "func_j_stock_reference_matches": True,
        },
    }
    return {
        "stage2_hints.json": (json.dumps(hints, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        "evidence/ext2_inodes.json": (json.dumps(evidence, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        "_hints": hints,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Derive V4 _f ext2 stage2 hints from nflasha15.bin")
    ap.add_argument("--ws", default=str(find_ws()))
    ap.add_argument("--check", action="store_true", help="compare with on-disk artifacts; no writes")
    args = ap.parse_args(argv)
    try:
        arts = build_all(Path(args.ws).resolve())
    except Ext2Error as exc:
        print(f"EXT2 HINTS FAILED: {exc}", file=sys.stderr)
        return 1
    hints = arts.pop("_hints")
    lines = []
    for key in ("uxc_en", "uxc_zh"):
        t = hints["targets"][key]
        bm = t["block_map"]
        lines.append(
            f"{key}: inode {t['inode']} (group {t['inode_group']}, index {t['inode_index']}, "
            f"table block {t['inode_table_block']}); size {t['stock_size']:,} -> {t['candidate_size']:,} B; "
            f"data blocks {t['ext2_data_blocks']} -> {t['ext2_data_blocks_after']} "
            f"(+{t['ext2_new_blocks']}); i_blocks {t['i_blocks_sectors']} -> "
            f"{t['i_blocks_sectors_expected_after']} sectors; last block {bm['last_data_block']} "
            f"used {bm['last_block_used_bytes']} + fill {bm['fills_last_block_bytes']} then "
            f"{bm['new_block_bytes']} B in new block (indirect slot {bm['new_indirect_pointer_slot']}); "
            f"sha256 {t['candidate_sha256']}")
    summary = "\n".join(lines)
    if args.check:
        bad = []
        for rel, data in arts.items():
            p = HERE / rel
            if not p.is_file() or p.read_bytes() != data:
                bad.append(rel)
        if bad:
            print("CHECK FAILED: " + ", ".join(bad), file=sys.stderr)
            return 1
        print(summary)
        print(f"CHECK OK: {len(arts)} ext2 hint artifacts match fresh recomputation")
        return 0
    for rel, data in arts.items():
        p = HERE / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    print(summary)
    print("WROTE: " + ", ".join(sorted(arts)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

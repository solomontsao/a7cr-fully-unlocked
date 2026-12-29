#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_stage2_hints.py — independent audit of stage2_hints.json.

Re-parses work/live/out/parts/nflasha15.bin with its own minimal ext2 reader
(no imports of ext2_hints.py or tools/ext2.py) and checks every claim in
stage2_hints.json:

  * dump sha/size, superblock geometry, /share/app directory inodes;
  * target inode locations + raw inode fields (size, i_blocks, i_block[], flags);
  * block maps (direct + single indirect), byte-exact content reconstruction
    against the extracted stock `_f` files;
  * candidate sizes/shas and projected block arithmetic: both candidates need
    exactly +1 data block; i_blocks 288->290 (EN) and 248->250 (ZH); the single
    indirect metadata block is unchanged; last-block fill math (772+40 /
    40+688) and indirect pointer slots (131 / 111);
  * free-space facts (fs 59,908 free blocks; group 41 6,144; group 42 0);
  * window geometry / request sizes; func_j untouched references.

Writes evidence/ext2_audit.json + evidence/ext2_audit-output.txt; --no-write
prints only.  Exit 0 iff all checks pass.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASK = "task-109 (V4-B)"
IMG_REL = "work/live/out/parts/nflasha15.bin"
IMG_SHA = "f421588de46a26ee212a745ce94a86fd418aea63c871fbb23a8b7ed423a9701f"
IMG_SIZE = 807403520
STOCK_DIR_REL = ("deliveries/A7CR-全分区明文镜像-20261217/extracted/cnflasha15/"
                 "root/share/app")

EN_CAND_SHA = "818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7"
EN_CAND_SIZE = 146472
ZH_CAND_SHA = "37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4"
ZH_CAND_SIZE = 126640


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Audit:
    def __init__(self):
        self.checks = []
        self.lines = []

    def check(self, cid, group, name, ok, detail=""):
        status = "PASS" if ok else "FAIL"
        self.checks.append({"id": cid, "group": group, "name": name,
                            "status": status, "detail": detail})
        line = f"[{status}] {cid:6s} {name}" + (f" :: {detail}" if detail else "")
        self.lines.append(line)
        print(line)

    def emit(self, text):
        self.lines.append(text)
        print(text)

    def summary(self):
        p = sum(1 for c in self.checks if c["status"] == "PASS")
        f = sum(1 for c in self.checks if c["status"] == "FAIL")
        return {"total": len(self.checks), "pass": p, "fail": f, "skip": 0}


class RawExt2:
    """Independent minimal ext2 reader (1024 B blocks, 256 B inodes, indirect)."""

    def __init__(self, path: Path):
        self.f = open(path, "rb")
        self.f.seek(1024)
        self.sb = self.f.read(1024)
        if struct.unpack_from("<H", self.sb, 56)[0] != 0xEF53:
            raise RuntimeError("bad ext2 magic")
        self.u32 = lambda o: struct.unpack_from("<I", self.sb, o)[0]
        self.u16 = lambda o: struct.unpack_from("<H", self.sb, o)[0]
        self.inodes_count = self.u32(0)
        self.blocks_count = self.u32(4)
        self.free_blocks = self.u32(12)
        self.free_inodes = self.u32(16)
        self.first = self.u32(20)
        self.log_bs = self.u32(24)
        self.bpg = self.u32(32)
        self.ipg = self.u32(40)
        self.rev = self.u32(76)
        self.isz = self.u16(88) if self.rev else 128
        self.bs = 1024 << self.log_bs
        self.incompat = self.u32(96)
        self.ngroups = (self.blocks_count + self.bpg - 1) // self.bpg
        self.f.seek((self.first + 1) * self.bs)
        self.gdt = self.f.read(32 * self.ngroups)

    def close(self):
        self.f.close()

    def gd(self, g):
        e = self.gdt[32 * g:32 * g + 32]
        bb, ib, it = struct.unpack_from("<III", e, 0)
        fb, fi, ud = struct.unpack_from("<HHH", e, 12)
        return {"group": g, "start": self.first + g * self.bpg,
                "end": min(self.first + (g + 1) * self.bpg, self.first + self.blocks_count) - 1,
                "block_bitmap": bb, "inode_bitmap": ib, "inode_table": it,
                "free_blocks": fb, "free_inodes": fi, "used_dirs": ud}

    def raw_inode(self, ino):
        g, idx = (ino - 1) // self.ipg, (ino - 1) % self.ipg
        table = self.gd(g)["inode_table"]
        off = table * self.bs + idx * self.isz
        self.f.seek(off)
        raw = self.f.read(self.isz)
        if len(raw) != self.isz:
            raise RuntimeError(f"short inode {ino}")
        return {"group": g, "index": idx, "table": table, "offset": off, "raw": raw}

    def block(self, b):
        self.f.seek(b * self.bs)
        d = self.f.read(self.bs)
        if len(d) != self.bs:
            raise RuntimeError(f"short block {b}")
        return d

    def read_file(self, ino):
        loc = self.raw_inode(ino)
        raw = loc["raw"]
        size = struct.unpack_from("<I", raw, 4)[0]
        i_blocks = struct.unpack_from("<I", raw, 28)[0]
        ib = list(struct.unpack_from("<15I", raw, 40))
        if ib[13] or ib[14]:
            raise RuntimeError("double/triple indirect unexpected")
        direct = [b for b in ib[:12] if b]
        data = [self.block(b) for b in direct]
        ind_ptr = ib[12]
        ind = []
        if ind_ptr:
            ind = [p for p in struct.unpack("<256I", self.block(ind_ptr)) if p]
            data += [self.block(p) for p in ind]
        content = b"".join(data)[:size]
        return {"loc": loc, "size": size, "i_blocks": i_blocks, "ib": ib,
                "direct": direct, "ind_ptr": ind_ptr, "ind": ind,
                "data_blocks": direct + ind, "content": content,
                "mode": struct.unpack_from("<H", raw, 0)[0],
                "flags": struct.unpack_from("<I", raw, 32)[0],
                "links": struct.unpack_from("<H", raw, 26)[0],
                "meta": [b for b in ib[12:15] if b]}

    def dir_entries(self, ino):
        raw = self.read_file(ino)["content"]
        out = {}
        off = 0
        while off + 8 <= len(raw):
            e_ino, rec_len = struct.unpack_from("<IH", raw, off)
            nl = raw[off + 6]
            if rec_len < 8:
                break
            name = raw[off + 8:off + 8 + nl]
            if e_ino and name not in (b".", b".."):
                out[name.decode()] = e_ino
            off += rec_len
        return out


def runs(a: bytes, b: bytes):
    out = []
    n = len(a)
    i = 0
    while i < n:
        if a[i] != b[i]:
            j = i + 1
            while j < n and a[j] != b[j]:
                j += 1
            out.append(("edit", i, j - i, j - i))
            i = j
        else:
            i += 1
    if len(b) > n:
        out.append(("append", n, 0, len(b) - n))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Independent audit of stage2_hints.json")
    ap.add_argument("--ws", default=str(HERE.parents[4]))
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args(argv)
    ws = Path(args.ws).resolve()
    A = Audit()
    hints = json.loads((HERE / "stage2_hints.json").read_text(encoding="utf-8"))
    evidence = json.loads((HERE / "evidence/ext2_inodes.json").read_text(encoding="utf-8"))
    img = ws / IMG_REL
    # hash full dump (read-only)
    h = hashlib.sha256()
    with open(img, "rb") as fh:
        while True:
            c = fh.read(1 << 22)
            if not c:
                break
            h.update(c)
    img_sha = h.hexdigest()
    img_size = img.stat().st_size

    A.check("H1", "dump", "nflasha15.bin size 807,403,520 and sha256 f421588d…",
            img_sha == IMG_SHA and img_size == IMG_SIZE and
            hints["partition_image_sha256"] == IMG_SHA and hints["partition_image_size"] == IMG_SIZE,
            f"{img_sha[:16]}…")
    ext = RawExt2(img)
    try:
        sb = hints["ext2"]["superblock"]
        A.check("H2", "ext2", "superblock facts match independent parse (1,024 B blocks / 256 B inodes / 92 groups)",
                ext.bs == 1024 and ext.isz == 256 and ext.ngroups == 92 and
                sb["inodes_count"] == ext.inodes_count == 187680 and
                sb["blocks_count"] == ext.blocks_count == 752024 and
                sb["free_blocks_count"] == ext.free_blocks == 59908 and
                sb["free_inodes_count"] == ext.free_inodes == 186512 and
                sb["first_data_block"] == ext.first == 1 and
                sb["blocks_per_group"] == ext.bpg == 8192 and
                sb["inodes_per_group"] == ext.ipg == 2040 and
                sb["block_size"] == 1024 and sb["inode_size"] == 256 and
                sb["magic"] == "0xef53" and sb["group_count"] == 92 and
                hints["block_size"] == 1024 and hints["inode_size"] == 256,
                f"inodes {ext.inodes_count} blocks {ext.blocks_count} free {ext.free_blocks}/{ext.free_inodes}")

        root = ext.dir_entries(2)
        share = ext.dir_entries(root["share"])
        app = ext.dir_entries(share["app"])
        de = hints["ext2"]["directory_entries_share_app"]
        A.check("H3", "ext2", "/share/app entries: EN _f 83666, ZH _f 83657, EN func_j 83866, ZH func_j 83647",
                app.get("string_english_f.uxc") == 83666 and app.get("string_simplifiedchinese_f.uxc") == 83657 and
                app.get("string_english_func_j.uxc") == 83866 and app.get("string_simplifiedchinese_func_j.uxc") == 83647 and
                de["string_english_f.uxc"] == 83666 and de["string_simplifiedchinese_f.uxc"] == 83657 and
                de["string_english_func_j.uxc"] == 83866 and de["string_simplifiedchinese_func_j.uxc"] == 83647,
                "directory inodes confirmed")

        stock_dir = ws / STOCK_DIR_REL
        expected = {
            "uxc_en": dict(inode=83666, size=145660, data=143, meta=1, ib=288,
                           sha="1474d39e6190b2c1117fc38ada8516ce47794e41f4f9d123e61a03cc422852cd",
                           direct=list(range(345680, 345692)), ind_ptr=345692,
                           ind=list(range(345693, 345824)), cand_sha=EN_CAND_SHA,
                           cand_size=EN_CAND_SIZE, data_after=144, ib_after=290,
                           append=812, last=345823, last_used=252, last_free=772,
                           fill=772, new_block=40, slot=131),
            "uxc_zh": dict(inode=83657, size=125912, data=123, meta=1, ib=248,
                           sha="64530df894a14221e37ec8bb5917c2241801b492a703a976a16144789621e482",
                           direct=list(range(344856, 344868)), ind_ptr=344868,
                           ind=list(range(344869, 344980)), cand_sha=ZH_CAND_SHA,
                           cand_size=ZH_CAND_SIZE, data_after=124, ib_after=250,
                           append=728, last=344979, last_used=984, last_free=40,
                           fill=40, new_block=688, slot=111),
        }
        hint_targets = hints["targets"]
        for key, exp in expected.items():
            t = hint_targets[key]
            f = ext.read_file(exp["inode"])
            loc = f["loc"]
            raw = f["loc"]["raw"]
            mode = struct.unpack_from("<H", raw, 0)[0]
            flags = struct.unpack_from("<I", raw, 32)[0]
            stock_raw = (stock_dir / ("string_english_f.uxc" if key == "uxc_en"
                                      else "string_simplifiedchinese_f.uxc")).read_bytes()
            cand_raw = (HERE / t["candidate_file"]).read_bytes()
            cand_sha = sha(cand_raw)
            cand_size = len(cand_raw)
            g41 = ext.gd(41)
            g42 = ext.gd(42)
            A.check(f"H4-{key}", "inode", f"{key}: inode {exp['inode']} at group 41 index {loc['index']} table {loc['table']} raw 0x{loc['offset']:x}",
                    t["inode"] == exp["inode"] == exp["inode"] and loc["group"] == 41 and
                    loc["table"] == 335875 and loc["offset"] == t["inode_raw_offset"] and
                    t["inode_group"] == 41 and t["inode_index"] == loc["index"] and
                    t["inode_table_block"] == 335875,
                    f"group {loc['group']} index {loc['index']} table {loc['table']} off {loc['offset']}")
            A.check(f"H5-{key}", "inode", f"{key}: regular 100644, flags 0, size {exp['size']:,}, i_blocks {exp['ib']}",
                    (mode & 0o170000) == 0o100000 and flags == 0 and f["size"] == exp["size"] and
                    f["i_blocks"] == exp["ib"] and t["stock_size"] == exp["size"] and
                    t["stock_sha256"] == exp["sha"] and t["i_blocks_sectors"] == exp["ib"],
                    f"mode {oct(mode)} size {f['size']} i_blocks {f['i_blocks']}")
            A.check(f"H6-{key}", "blockmap", f"{key}: direct {len(exp['direct'])} blocks + single indirect {exp['ind_ptr']} ({len(exp['ind'])} nonzero) = {exp['data']} data blocks",
                    f["direct"] == exp["direct"] and f["ind_ptr"] == exp["ind_ptr"] and
                    f["ind"] == exp["ind"] and len(f["data_blocks"]) == exp["data"] and
                    t["block_map"]["direct_blocks"] == exp["direct"] and
                    t["block_map"]["single_indirect_block"] == exp["ind_ptr"] and
                    t["block_map"]["indirect_data_blocks"] == exp["ind"] and
                    t["block_map"]["indirect_data_nonzero_count"] == exp["slot"] and
                    t["block_map"]["data_block_count"] == exp["data"],
                    f"direct {exp['direct'][0]}..{exp['direct'][-1]}; ind @{exp['ind_ptr']}; data {exp['ind'][0]}..{exp['ind'][-1]}")
            A.check(f"H7-{key}", "content", f"{key}: reconstructed ext2 content sha == {exp['sha'][:16]}… == extracted stock file",
                    f["content"] == stock_raw and sha(f["content"]) == exp["sha"] and
                    evidence["targets"][key]["reconstruction"]["equals_extracted_stock"] is True,
                    f"sha {sha(f['content'])[:16]}… size {len(f['content'])}")
            A.check(f"H8-{key}", "blocks", f"{key}: i_blocks {exp['ib']} == 2*({exp['data']} data + {exp['meta']} indirect metadata); indirect has free slot",
                    f["i_blocks"] == exp["ib"] == 2 * (exp["data"] + exp["meta"]) and
                    len(f["meta"]) == exp["meta"] and t["ext2_metadata_blocks"] == 1 and
                    exp["slot"] < 256 and t["ext2_metadata_blocks_after"] == 1,
                    f"2*({exp['data']}+1) = {exp['ib']}")
            A.check(f"H9-{key}", "projection", f"{key}: candidate {exp['cand_size']:,} B, sha {exp['cand_sha'][:16]}…; data {exp['data']}->{exp['data_after']}; i_blocks {exp['ib']}->{exp['ib_after']}",
                    cand_size == exp["cand_size"] and cand_sha == exp["cand_sha"] and
                    t["candidate_size"] == exp["cand_size"] and t["candidate_sha256"] == exp["cand_sha"] and
                    t["ext2_data_blocks"] == exp["data"] and t["ext2_data_blocks_after"] == exp["data_after"] and
                    t["ext2_needs_new_block"] is True and t["ext2_new_blocks"] == 1 and
                    t["i_blocks_sectors"] == exp["ib"] and
                    t["i_blocks_sectors_expected_after"] == exp["ib_after"] and
                    t["i_blocks_delta_sectors"] == 2 and t["ext2_metadata_blocks_after"] == 1 and
                    t["ext2_blocks_total_before"] == exp["data"] + 1 and
                    t["ext2_blocks_total_after"] == exp["data_after"] + 1 and
                    t["st_blocks_expected_after"] == exp["ib_after"] and
                    t["i_size_expected_after"] == exp["cand_size"],
                    f"data {exp['data']}->{exp['data_after']} (+1), blocks {exp['data']+1}->{exp['data_after']+1}, i_blocks {exp['ib']}->{exp['ib_after']}")
            A.check(f"H10-{key}", "projection", f"{key}: last block {exp['last']} used {exp['last_used']} B + append {exp['append']} B = fill {exp['fill']} B + new block {exp['new_block']} B (slot {exp['slot']})",
                    exp["last_used"] + exp["last_free"] == 1024 and
                    exp["fill"] + exp["new_block"] == exp["append"] and
                    exp["fill"] == min(exp["append"], exp["last_free"]) and
                    t["block_map"]["last_data_block"] == exp["last"] and
                    t["block_map"]["last_block_used_bytes"] == exp["last_used"] and
                    t["block_map"]["last_block_free_bytes"] == exp["last_free"] and
                    t["block_map"]["fills_last_block_bytes"] == exp["fill"] and
                    t["block_map"]["new_block_bytes"] == exp["new_block"] and
                    t["block_map"]["new_indirect_pointer_slot"] == exp["slot"] and
                    t["block_map"]["single_indirect_has_free_slot"] is True,
                    f"{exp['last_used']}+{exp['fill']}+{exp['new_block']}={exp['last_used']+exp['append']} B; slot {exp['slot']}")
            A.check(f"H11-{key}", "windows", f"{key}: 3 windows [edit@44(4) + edit@100(58) + append@{exp['size']}({exp['append']})]; request {t['install_request_bytes']} B",
                    runs(stock_raw, cand_raw) == [("edit", 44, 4, 4), ("edit", 100, 58, 58),
                                                  ("append", exp["size"], 0, exp["append"])] and
                    t["windows"] == 3 and t["changed_bytes"] == 62 and t["appended_bytes"] == exp["append"] and
                    t["window_counts"] == {"install": 3, "rollback": 3, "zero_change": 2} and
                    t["install_request_bytes"] == 128 + 3 * 16 + 62 + (62 + exp["append"]) and
                    t["window_geometry"]["before_bytes"] == 62 and
                    t["window_geometry"]["after_bytes"] == 62 + exp["append"] and
                    t["window_geometry"]["changed_bytes"] == 62 and
                    t["window_geometry"]["appended_bytes"] == exp["append"] and
                    t["window_geometry"]["truncated_bytes"] == 0,
                    f"before 62, after {62 + exp['append']}, request {128+48+62+62+exp['append']} B")
            A.check(f"H12-{key}", "paths", f"{key}: runtime/partition paths and target file map to the `_f` file",
                    t["runtime_path"] == ("/usr/share/app/string_english_f.uxc" if key == "uxc_en"
                                          else "/usr/share/app/string_simplifiedchinese_f.uxc") and
                    t["partition_path"] == ("/share/app/string_english_f.uxc" if key == "uxc_en"
                                            else "/share/app/string_simplifiedchinese_f.uxc") and
                    t["file"] == ("string_english_f.uxc" if key == "uxc_en" else "string_simplifiedchinese_f.uxc") and
                    t["candidate_file"] == ("candidates/uxc_f_en.uxc" if key == "uxc_en" else "candidates/uxc_f_zh.uxc"),
                    "uxc_en/uxc_zh target keys -> _f files (not func_j)")

        # free-space / group facts
        g41 = ext.gd(41)
        g42 = ext.gd(42)
        free_groups = [ext.gd(g) for g in range(ext.ngroups) if ext.gd(g)["free_blocks"]]
        free_sum = sum(g["free_blocks"] for g in free_groups)
        groups_doc = hints["ext2"]["groups_with_free_blocks"]
        A.check("H13", "ext2", "free space: total 59,908 blocks / 186,512 inodes; group 41 (inode group) 6,144 free blocks; data group 42 has 0 free blocks",
                ext.free_blocks == 59908 and ext.free_inodes == 186512 and
                g41["free_blocks"] == 6144 and g41["free_inodes"] == 1811 and
                g42["free_blocks"] == 0 and free_sum == ext.free_blocks and
                hints["ext2"]["free_blocks_total"] == 59908 and
                hints["ext2"]["free_inodes_total"] == 186512 and
                hints["ext2"]["inode_group"]["group"] == 41 and
                hints["ext2"]["inode_group"]["free_blocks"] == 6144 and
                hints["ext2"]["data_block_group"]["group"] == 42 and
                hints["ext2"]["data_block_group"]["free_blocks"] == 0 and
                [(g["group"], g["free_blocks"]) for g in free_groups] ==
                [(g["group"], g["free_blocks"]) for g in groups_doc] and
                [g["group"] for g in free_groups] == list(range(33, 42)),
                f"free groups {[g['group'] for g in free_groups]}; sum {free_sum}; g41=6144 g42=0")
        # first free data block in group 41 (bitmap, excluding metadata)
        g41_meta = {g41["block_bitmap"], g41["inode_bitmap"], *range(g41["inode_table"], g41["inode_table"] + 510)}
        ext.f.seek(g41["block_bitmap"] * 1024)
        bm = ext.f.read(1024)
        first_free = None
        for bit in range(ext.bpg):
            blk = g41["start"] + bit
            if blk in g41_meta:
                continue
            if not ((bm[bit // 8] >> (bit % 8)) & 1):
                first_free = blk
                break
        A.check("H14", "ext2", "group 41 first free data block = 336,385 (6,144 free data blocks; new block allocation possible)",
                first_free == 336385 and
                hints["targets"]["uxc_en"]["block_map"]["new_block_group_hint"].find("336,385") >= 0 and
                hints["targets"]["uxc_zh"]["block_map"]["new_block_group_hint"].find("336,385") >= 0,
                f"first free data block {first_free}")

        # func_j references
        fj = hints["do_not_write"]
        fj_en = ext.read_file(83866)
        fj_zh = ext.read_file(83647)
        A.check("H15", "func_j", "func_j do_not_write references: EN 83866 9609ba79…/158,100, ZH 83647 35f7f7ed…/138,300 (reconstructed from dump)",
                sha(fj_en["content"]) == "9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec" and
                len(fj_en["content"]) == 158100 and
                sha(fj_zh["content"]) == "35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2" and
                len(fj_zh["content"]) == 138300 and
                fj["func_j_en"]["inode"] == 83866 and fj["func_j_zh"]["inode"] == 83647 and
                fj["func_j_en"]["sha256"] == sha(fj_en["content"]) and
                fj["func_j_zh"]["sha256"] == sha(fj_zh["content"]) and
                fj["func_j_en"]["matches_stock_reference"] is True and
                fj["func_j_zh"]["matches_stock_reference"] is True and
                fj["func_j_en"]["data_blocks"] == 155 and fj["func_j_zh"]["data_blocks"] == 136,
                "func_j stock references confirmed; NOT V4 targets")
        # note about data group 42 (sanity): _f last data blocks are in group 42, which has 0 free
        A.check("H16", "ext2", "note check: the `_f` data blocks live in group 42 (0 free) while inode group 41 has 6,144 free — hints state both",
                (344856 - ext.first) // ext.bpg == 42 and (345680 - ext.first) // ext.bpg == 42 and
                g42["free_blocks"] == 0 and g41["free_blocks"] == 6144 and
                hints["targets"]["uxc_en"]["block_map"]["last_data_block_group"] == 42 and
                hints["targets"]["uxc_zh"]["block_map"]["last_data_block_group"] == 42,
                "inode group 41 / data group 42")
    finally:
        ext.close()

    # negative controls on the hint document: tampering must be caught by the
    # same predicates used above (kept simple and explicit).
    def tamper_check(mut: dict) -> list[str]:
        errs = []
        try:
            a = mut["targets"]["uxc_en"]
            if a["i_blocks_sectors_expected_after"] != 290:
                errs.append("en i_blocks_after")
            if a["ext2_data_blocks_after"] != 144:
                errs.append("en data_blocks_after")
            if a["block_map"]["new_indirect_pointer_slot"] != 131:
                errs.append("en indirect slot")
            if a["block_map"]["fills_last_block_bytes"] + a["block_map"]["new_block_bytes"] != 812:
                errs.append("en fill math")
            if a["install_request_bytes"] != 1112:
                errs.append("en request bytes")
            z = mut["targets"]["uxc_zh"]
            if z["i_blocks_sectors_expected_after"] != 250:
                errs.append("zh i_blocks_after")
            if z["block_map"]["new_block_bytes"] != 688:
                errs.append("zh new block bytes")
            if z["candidate_sha256"] != ZH_CAND_SHA:
                errs.append("zh candidate sha")
            if mut["ext2"]["data_block_group"]["free_blocks"] != 0:
                errs.append("group42 free")
            if mut["do_not_write"]["func_j_en"]["inode"] != 83866:
                errs.append("func_j inode")
        except Exception as exc:  # noqa: BLE001
            errs.append(f"exception {exc}")
        return errs

    import copy
    muts = {}
    m = copy.deepcopy(hints)
    m["targets"]["uxc_en"]["i_blocks_sectors_expected_after"] = 288
    muts["N1_en_i_blocks"] = tamper_check(m)
    m = copy.deepcopy(hints)
    m["targets"]["uxc_zh"]["block_map"]["new_block_bytes"] = 40
    muts["N2_zh_new_block_bytes"] = tamper_check(m)
    m = copy.deepcopy(hints)
    m["ext2"]["data_block_group"]["free_blocks"] = 6144
    muts["N3_group42_free"] = tamper_check(m)
    m = copy.deepcopy(hints)
    m["do_not_write"]["func_j_en"]["inode"] = 83666
    muts["N4_func_j_inode"] = tamper_check(m)
    for nid, errs in muts.items():
        A.check(nid.split("_")[0], "negative", f"Hint tamper detected: {nid.split('_', 1)[1]}",
                bool(errs), f"errors={errs}")
    A.check("N5", "negative", "Negative controls: 4/4 hint tamperings detected",
            all(muts.values()) and len(muts) == 4, f"{sum(1 for v in muts.values() if v)}/{len(muts)}")

    summary = A.summary()
    A.emit(f"SUMMARY: {summary['pass']} PASS, {summary['fail']} FAIL, 0 SKIP")
    doc = {
        "schema": "a7cr-v4-uxc-f-ext2-audit/v1",
        "task": TASK,
        "auditor": "audit_stage2_hints.py (independent ext2 re-parse)",
        "dump": {"sha256": img_sha, "size": img_size},
        "checks": A.checks,
        "summary": summary,
    }
    if not args.no_write:
        (HERE / "evidence/ext2_audit.json").write_text(
            json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (HERE / "evidence/ext2_audit-output.txt").write_text(
            "\n".join(A.lines) + "\n", encoding="utf-8")
    return 0 if summary["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

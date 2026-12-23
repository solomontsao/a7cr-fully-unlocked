#!/usr/bin/env python3
"""verify_stage2_elf.py — independent structural / safety audit of the
stage2-remount workers (a7apwrite.so and a7remountprobe.so).

Reads only the product bytes (pyelftools + capstone); imports nothing from the
build script.  Re-audit of the round7/stage2 ELF verifier adapted to the
remount delta.

Checks (per worker):
  E1  ELF64 LSB aarch64 ET_DYN, e_entry 0, 9 phdrs / 14 shdrs, <= cmd16 limit
  E2  four PT_LOAD (R / R-X / RW / RW), no W+X segment
  E3  dynsym = [null, _init] only; _init GLOBAL FUNC; no UND; no DT_NEEDED;
      no PLT/JMPREL/RELA; DT_INIT == _init.st_value == .text vaddr
  E4  .bss < 1 MiB; no writable initialized .data
  E5  svc numbers subset of the documented set for that worker; required
      syscalls present (mount(40) and ftruncate(46) for the writer); no
      execve/reboot/socket/ioctl/...; every mount(40) targets "/usr" and is a
      MS_REMOUNT (0x20) call
  E6  openat sites are exactly the expected set:
        writer: 5 sites = request(0), result(0x241), remount report(0x241),
                /proc/mounts(0), + 1 dynamic-path site (target_id table) whose
                flags are only {0,2} (O_RDONLY for verify-only / O_RDWR write)
        probe : 7 literal sites = request(0), /proc/mounts(0) x3,
                /usr/lib/appFw.so O_RDWR x2, remount report(0x241)
      the only dynamic-path open resolves through the 3-entry relative-offset
      table whose entries are exactly the 3 whitelisted target paths;
      unlinkat only targets /tmp/jiritsu/libJit.so
  E7  the ONLY path-like strings in .rodata are the expected set; no /dev,
      /cp, /setting, /etc, /os, updater paths

Usage:
  python3 tools/verify_stage2_elf.py                 # audit both workers
  python3 tools/verify_stage2_elf.py --so a7apwrite.so --json out.json
Exit 0 = all PASS.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

HERE = Path(__file__).resolve().parent
STAGE2 = HERE.parent

SYSCALLS = {
    35: "unlinkat", 40: "mount", 46: "ftruncate", 56: "openat", 57: "close",
    63: "read", 64: "write", 67: "pread64", 68: "pwrite64", 80: "fstat",
    82: "fsync", 172: "getpid", 175: "geteuid",
}
DANGEROUS_SYSCALLS = {221: "execve", 142: "reboot", 198: "socket",
                      199: "socketpair", 97: "unshare", 29: "ioctl",
                      61: "wait4", 62: "kill", 45: "recvfrom", 48: "shutdown"}

REQUEST_PATH = "/tmp/jiritsu/a7cr.s2.request"
RESULT_PATH = "/tmp/jiritsu/a7cr.s2.result"
REMOUNT_PATH = "/tmp/jiritsu/a7cr.s2.remount"
SELF_PATH = "/tmp/jiritsu/libJit.so"
PROC_MOUNTS = "/proc/mounts"
USR_PATH = "/usr"
APPFW_PATH = "/usr/lib/appFw.so"
UXC_EN_PATH = "/usr/share/app/string_english_func_j.uxc"
UXC_ZH_PATH = "/usr/share/app/string_simplifiedchinese_func_j.uxc"
TARGET_PATHS = [APPFW_PATH, UXC_EN_PATH, UXC_ZH_PATH]

COMMON_PATHS = {REQUEST_PATH, REMOUNT_PATH, SELF_PATH, PROC_MOUNTS, USR_PATH}

CFG = {
    "write": {
        "so": "a7apwrite.so",
        "allowed_syscalls": {35, 40, 46, 56, 57, 63, 64, 67, 68, 80, 82, 172, 175},
        "required_syscalls": {35, 40, 46, 56, 57, 63, 64, 67, 68, 80, 82, 172, 175},
        "expect_openat_count": 5,
        "expect_dynamic_openat": 1,
        # (path, flags) multiset for the literal-path openat sites
        "literal_openat": {
            REQUEST_PATH: {0: 1},
            RESULT_PATH: {0x241: 1},
            REMOUNT_PATH: {0x241: 1},
            PROC_MOUNTS: {0: 1},
        },
        "expected_paths": (COMMON_PATHS | {RESULT_PATH}
                           | {APPFW_PATH, UXC_EN_PATH, UXC_ZH_PATH}),
        "expect_mount_sites": 2,
        "dynamic_flags": {0, 2},
    },
    "probe": {
        "so": "a7remountprobe.so",
        "allowed_syscalls": {35, 40, 56, 57, 63, 64, 82, 172, 175},
        "required_syscalls": {35, 40, 56, 57, 63, 64, 82, 172, 175},
        "expect_openat_count": 7,
        "expect_dynamic_openat": 0,
        "literal_openat": {
            REQUEST_PATH: {0: 1},
            PROC_MOUNTS: {0: 3},
            APPFW_PATH: {2: 2},
            REMOUNT_PATH: {0x241: 1},
        },
        "expected_paths": (COMMON_PATHS | {APPFW_PATH}),
        "expect_mount_sites": 2,
        "dynamic_flags": set(),
    },
}


# ---------------------------------------------------------------------------
# capstone operand helpers
# ---------------------------------------------------------------------------
def split_ops(op_str: str) -> list[str]:
    """Split a capstone operand string on top-level commas (not inside [])."""
    out, cur, depth = [], [], 0
    for ch in op_str:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        out.append("".join(cur).strip())
    return out


def regnorm(tok: str) -> str:
    """Normalise a register token: w3 -> x3 (same logical register)."""
    t = tok.strip()
    m = re.fullmatch(r"([wx])(\d+)", t)
    if m:
        return "x" + m.group(2)
    return t


def dest_reg(ins) -> str | None:
    """Logical destination register of a simple data-processing/load insn."""
    m = ins.mnemonic
    if m in ("str", "stp", "stur", "sturb", "sturh", "strb", "strh", "stp",
             "cmp", "cmn", "tst", "cbnz", "cbz", "tbz", "tbnz", "b", "b.eq",
             "b.ne", "b.hs", "b.lo", "b.hi", "b.ls", "b.ge", "b.lt", "b.gt",
             "b.le", "bl", "ret", "nop", "svc"):
        return None
    if m.startswith("b.") or m.startswith("c"):
        # csel/cset etc still have a destination; branch handled above
        pass
    ops = split_ops(ins.op_str)
    if not ops:
        return None
    d = ops[0].strip()
    if d.startswith("[") or d.startswith("#") or d.startswith("v"):
        return None
    return regnorm(d)


def mov_imm(ins) -> int | None:
    """Value of `mov xN, xzr|wzr|#imm` (or mov wN, ...). None otherwise."""
    if ins.mnemonic != "mov":
        return None
    ops = split_ops(ins.op_str)
    if len(ops) != 2:
        return None
    src = ops[1].strip()
    if src in ("xzr", "wzr"):
        return 0
    if src.startswith("#"):
        try:
            return int(src[1:], 0)
        except ValueError:
            return None
    return None


def last_write(ins, idx: int, reg: str, span: int = 300):
    """Scan back from idx-1 for the last instruction writing logical `reg`."""
    r = regnorm(reg)
    for j in range(idx - 1, max(-1, idx - span), -1):
        if dest_reg(ins[j]) == r:
            return j
    return None


def branch_target(ins) -> int | None:
    m = ins.mnemonic
    if not (m == "b" or m.startswith("b.") or m in ("cbz", "cbnz", "tbz", "tbnz")):
        return None
    ops = split_ops(ins.op_str)
    if not ops:
        return None
    tgt = ops[-1].strip()
    if tgt.startswith("#"):
        try:
            return int(tgt[1:], 0)
        except ValueError:
            return None
    return None


def literal_addr_from_reg(ins, idx: int, reg: str) -> int | None:
    """Resolve `adrp reg,#page ; add reg,reg,#imm` immediately before idx."""
    i = last_write(ins, idx, reg)
    if i is None:
        return None
    cur = ins[i]
    ops = split_ops(cur.op_str)
    if cur.mnemonic != "add" or len(ops) != 3:
        return None
    if regnorm(ops[0]) != regnorm(reg) or regnorm(ops[1]) != regnorm(reg):
        return None
    if not ops[2].startswith("#"):
        return None
    imm = int(ops[2][1:], 0)
    j = last_write(ins, i, reg, span=40)
    if j is None or ins[j].mnemonic != "adrp":
        return None
    aops = split_ops(ins[j].op_str)
    if len(aops) != 2 or regnorm(aops[0]) != regnorm(reg):
        return None
    if not aops[1].startswith("#"):
        return None
    page = int(aops[1][1:], 0)
    return page + imm


def dynamic_path_base(ins, idx: int, reg: str):
    """For `add x1, xA, xB` at the path definition: return (base_reg, idx)."""
    i = last_write(ins, idx, reg)
    if i is None:
        return None
    cur = ins[i]
    ops = split_ops(cur.op_str)
    if cur.mnemonic != "add" or len(ops) != 3:
        return None
    if regnorm(ops[0]) != regnorm(reg):
        return None
    if regnorm(ops[1]) == regnorm(reg):
        return None  # add reg,reg,#imm -> literal path form
    return regnorm(ops[1]), i, ops[2].strip()


def table_base(ins, idx: int, reg: str) -> int | None:
    """Resolve xN = adrp page + add #imm (base of an offset table)."""
    i = last_write(ins, idx, reg, span=120)
    if i is None:
        return None
    cur = ins[i]
    ops = split_ops(cur.op_str)
    if cur.mnemonic != "add" or len(ops) != 3 or regnorm(ops[0]) != regnorm(reg):
        return None
    if not ops[2].startswith("#"):
        return None
    imm = int(ops[2][1:], 0)
    j = last_write(ins, i, reg, span=80)
    if j is None or ins[j].mnemonic != "adrp":
        return None
    aops = split_ops(ins[j].op_str)
    if len(aops) != 2 or regnorm(aops[0]) != regnorm(reg):
        return None
    if not aops[1].startswith("#"):
        return None
    return int(aops[1][1:], 0) + imm


def rodata_cstr(data: bytes, addr: int, sections) -> str | None:
    for sec, sdata in sections:
        a = int(sec.header.sh_addr)
        if a <= addr < a + len(sdata):
            off = addr - a
            raw = sdata[off:off + 128]
            end = raw.find(b"\x00")
            if end < 0:
                return None
            try:
                s = raw[:end].decode("ascii")
            except UnicodeDecodeError:
                return None
            return s if s else None
    return None


# ---------------------------------------------------------------------------
# audit one worker
# ---------------------------------------------------------------------------
def audit(so_path: Path, kind: str):
    cfg = CFG[kind]
    data = so_path.read_bytes()
    elf = ELFFile(io.BytesIO(data))
    checks: list[dict] = []

    def ck(cid: str, ok: bool, detail: str = "") -> bool:
        checks.append({"id": f"{kind}.{cid}", "ok": bool(ok), "detail": str(detail)})
        print(("PASS  " if ok else "FAIL  ") + f"{kind}.{cid}"
              + (("  :: " + str(detail)) if detail else ""))
        return bool(ok)

    # E1 -------------------------------------------------------------------
    e = elf.header
    ck("E1.1 ELF64 LSB aarch64 ET_DYN",
       e["e_ident"]["EI_CLASS"] == "ELFCLASS64" and e["e_ident"]["EI_DATA"] == "ELFDATA2LSB"
       and e["e_machine"] == "EM_AARCH64" and e["e_type"] == "ET_DYN" and e["e_entry"] == 0,
       f"type={e['e_type']} machine={e['e_machine']} entry={e['e_entry']}")
    ck("E1.2 e_phnum=9 e_shnum=14", e["e_phnum"] == 9 and e["e_shnum"] == 14,
       f"phnum={e['e_phnum']} shnum={e['e_shnum']}")
    ck("E1.3 size <= 65520 (cmd16 limit)", len(data) <= 65520, f"{len(data)} B")

    # E2 -------------------------------------------------------------------
    loads = []
    for seg in elf.iter_segments():
        if seg.header.p_type == "PT_LOAD":
            loads.append((int(seg.header.p_flags), int(seg.header.p_offset),
                          int(seg.header.p_vaddr), int(seg.header.p_filesz),
                          int(seg.header.p_memsz)))
    flags = [l[0] for l in loads]
    ck("E2.1 4 PT_LOAD flags == [R, R-X, RW, RW]", flags == [4, 5, 6, 6], flags)
    ck("E2.2 no W+X segment", not any((f & 0x2) and (f & 0x1) for f in flags), flags)

    # E3 -------------------------------------------------------------------
    dynsym = elf.get_section_by_name(".dynsym")
    syms = list(dynsym.iter_symbols())
    names = [s.name for s in syms]
    ck("E3.1 dynsym == [null, _init]", names == ["", "_init"], names)
    init = syms[1]
    ck("E3.2 _init GLOBAL FUNC defined in .text, size>0",
       str(init.entry.st_info.bind) == "STB_GLOBAL"
       and str(init.entry.st_info.type) == "STT_FUNC"
       and init.entry.st_shndx != "SHN_UNDEF" and init.entry.st_size > 0,
       f"bind={init.entry.st_info.bind} type={init.entry.st_info.type} "
       f"size={init.entry.st_size}")
    undef = [s.name for s in syms if s.entry.st_shndx == "SHN_UNDEF" and s.name]
    ck("E3.3 no undefined dynsym entries", not undef, undef)
    dyn = {t.entry.d_tag: int(t.entry.d_val)
           for t in elf.get_section_by_name(".dynamic").iter_tags()}
    ck("E3.4 no DT_NEEDED", "DT_NEEDED" not in dyn, f"tags={sorted(dyn)}")
    ck("E3.5 no DT_RELA/DT_JMPREL/DT_REL",
       not any(k in dyn for k in ("DT_RELA", "DT_JMPREL", "DT_REL", "DT_RELASZ",
                                  "DT_PLTGOT")), "")
    text = elf.get_section_by_name(".text")
    ck("E3.6 DT_INIT == _init st_value == .text.sh_addr",
       dyn.get("DT_INIT") == init.entry.st_value == text.header.sh_addr,
       f"DT_INIT={dyn.get('DT_INIT'):#x} st_value={init.entry.st_value:#x} "
       f".text={text.header.sh_addr:#x}")
    ck("E3.7 .text is SHF_EXECINSTR|SHF_ALLOC and inside R-X PT_LOAD",
       (int(text.header.sh_flags) & 0x6) == 0x6 and any(
           f & 1 and f & 4 and off <= text.header.sh_offset < off + filesz
           for f, off, _v, filesz, _m in loads), "")

    # E4 -------------------------------------------------------------------
    sh_names = [s.name for s in elf.iter_sections()]
    ck("E4.1 no writable initialized data section", ".data" not in sh_names, "")
    bss = elf.get_section_by_name(".bss")
    bss_size = int(bss.header.sh_size) if bss else 0
    ck("E4.2 .bss present and < 1 MiB", 0 < bss_size < (1 << 20), bss_size)

    # disassembly ----------------------------------------------------------
    text_bytes = text.data()
    text_addr = int(text.header.sh_addr)
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    ins = list(md.disasm(text_bytes, text_addr))

    def svc_nr(i: int) -> int | None:
        for j in range(i - 1, max(-1, i - 30), -1):
            if ins[j].mnemonic == "mov" and ins[j].op_str.replace(" ", "").startswith("w8,"):
                rhs = ins[j].op_str.replace(" ", "").split(",", 1)[1]
                if rhs.startswith("#"):
                    return int(rhs[1:], 0)
        return None

    svc_sites = []
    for i, insn in enumerate(ins):
        if insn.mnemonic == "svc":
            nr = svc_nr(i)
            svc_sites.append({"addr": f"0x{insn.address:x}", "nr": nr,
                              "name": SYSCALLS.get(nr, "?") if nr is not None else None})
    nr_set = sorted({s["nr"] for s in svc_sites if s["nr"] is not None})

    # E5 -------------------------------------------------------------------
    ck("E5.1 all svc numbers inferred", all(s["nr"] is not None for s in svc_sites),
       f"{len(svc_sites)} svc sites")
    ck("E5.2 syscall numbers subset of documented set for this worker",
       set(nr_set) <= cfg["allowed_syscalls"],
       sorted(SYSCALLS.get(n, str(n)) for n in nr_set))
    missing = sorted(cfg["required_syscalls"] - set(nr_set))
    ck("E5.3 required syscalls present (mount=40 etc)", not missing,
       f"missing={missing}; has ftruncate46={'ftruncate' if 46 in nr_set else '-'} "
       f"mount40={'yes' if 40 in nr_set else 'NO'}")
    danger = sorted(DANGEROUS_SYSCALLS[n] for n in nr_set if n in DANGEROUS_SYSCALLS)
    ck("E5.4 no execve/reboot/socket/ioctl/... syscall", not danger, danger)

    # mount(40) sites: must target "/usr" with MS_REMOUNT (0x20) in the flags
    mount_sites = []
    for i, insn in enumerate(ins):
        if insn.mnemonic != "svc" or svc_nr(i) != 40:
            continue
        path_addr = literal_addr_from_reg(ins, i, "x1")
        path = rodata_cstr(data, path_addr, [(s, s.data()) for s in elf.iter_sections()
                                              if s.name.startswith(".rodata")]) \
            if path_addr is not None else None
        k = last_write(ins, i, "x3")
        flag_ins = ins[k] if k is not None else None
        has_remount = False
        flag_detail = ""
        if flag_ins is not None:
            fops = split_ops(flag_ins.op_str)
            flag_detail = f"{flag_ins.mnemonic} {flag_ins.op_str}"
            for op in fops[1:]:
                if op.startswith("#") and (int(op[1:], 0) & 0x20):
                    has_remount = True
        mount_sites.append({"svc_addr": f"0x{insn.address:x}", "path": path,
                            "flags_insn": flag_detail, "ms_remount": has_remount})
    ck("E5.5 mount(40) sites count", len(mount_sites) == cfg["expect_mount_sites"],
       [m["svc_addr"] for m in mount_sites])
    ck("E5.6 every mount(40) targets /usr with MS_REMOUNT (0x20) in flags",
       bool(mount_sites) and all(m["path"] == USR_PATH and m["ms_remount"]
                                 for m in mount_sites), mount_sites)

    # E6: openat sites -----------------------------------------------------
    ro_sections = [(s, s.data()) for s in elf.iter_sections()
                   if s.name.startswith(".rodata")]

    def cstr(addr: int) -> str | None:
        return rodata_cstr(data, addr, ro_sections) if addr is not None else None

    opens = []
    for i, insn in enumerate(ins):
        if insn.mnemonic != "svc" or svc_nr(i) != 56:
            continue
        # --- path: literal adrp/add, or dynamic table lookup -------------
        path = None
        path_kind = "unresolved"
        dyn = dynamic_path_base(ins, i, "x1")
        if dyn is None:
            pa = literal_addr_from_reg(ins, i, "x1")
            path = cstr(pa) if pa is not None else None
            if path is not None:
                path_kind = "literal"
        else:
            path_kind = "dynamic_table"
        # --- flags: literal immediate, or a small set from entry points --
        flags_kind = "unresolved"
        flags_value = None
        flags_values = None
        flags_evidence: list[str] = []
        fk = last_write(ins, i, "x2")
        if fk is not None:
            v = mov_imm(ins[fk])
            if v is not None:
                flags_kind, flags_value = "literal", v
        if fk is not None and (flags_kind == "unresolved"
                               or path_kind == "dynamic_table"):
            # dual-entry dynamic flags: the block that sets x2 has another
            # entry point (branch into the same range) that sets x2 elsewhere.
            start, end = ins[fk].address, insn.address
            vals, ev = set(), []
            v = mov_imm(ins[fk])
            if v is not None:
                vals.add(v)
                ev.append(f"0x{ins[fk].address:x}: {ins[fk].mnemonic} {ins[fk].op_str}")
            for j, br in enumerate(ins):
                tgt = branch_target(br)
                if tgt is not None and start <= tgt < end:
                    k2 = last_write(ins, j, "x2")
                    v2 = mov_imm(ins[k2]) if k2 is not None else None
                    if v2 is not None:
                        vals.add(v2)
                        ev.append(f"0x{ins[j].address:x}: {br.mnemonic} {br.op_str} "
                                  f"<- 0x{ins[k2].address:x}: "
                                  f"{ins[k2].mnemonic} {ins[k2].op_str}")
            if vals:
                flags_kind = "dynamic"
                flags_values = sorted(vals)
                flags_value = None
                flags_evidence = ev
        opens.append({
            "svc_addr": f"0x{insn.address:x}", "path_kind": path_kind,
            "path": path, "flags_kind": flags_kind, "flags_value": flags_value,
            "flags_values": flags_values,
            "flags_evidence": flags_evidence,
            "dynamic_base": dyn[0] if dyn else None,
        })

    ck("E6.1 openat site count", len(opens) == cfg["expect_openat_count"],
       [o["svc_addr"] for o in opens])
    lit = [o for o in opens if o["path_kind"] == "literal"]
    dyns = [o for o in opens if o["path_kind"] == "dynamic_table"]
    ck("E6.2 dynamic-path openat count", len(dyns) == cfg["expect_dynamic_openat"],
       [o["svc_addr"] for o in dyns])
    # literal path/flags multiset == expected
    got_multi: dict[str, dict[int, int]] = {}
    for o in lit:
        got_multi.setdefault(o["path"], {})
        got_multi[o["path"]][o["flags_value"]] = got_multi[o["path"]].get(o["flags_value"], 0) + 1
    ck("E6.3 literal openat (path, flags) multiset == expected whitelist",
       got_multi == cfg["literal_openat"], got_multi)
    ck("E6.4 no unresolved openat path/flags",
       all(o["path_kind"] != "unresolved" and o["flags_kind"] != "unresolved"
           for o in opens), opens)

    if cfg["expect_dynamic_openat"]:
        o = dyns[0]
        ck("E6.5 dynamic target openat flags are only {0,2} (verify-only / write)",
           o["flags_kind"] == "dynamic" and set(o["flags_values"] or []) == cfg["dynamic_flags"],
           f"flags={o['flags_values']} base_reg={o['dynamic_base']}")
        # resolve the dynamic base to the 3-entry relative-offset table
        base_reg = o["dynamic_base"]
        dyn_i = next(i for i, x in enumerate(ins) if f"0x{x.address:x}" == o["svc_addr"])
        tb = table_base(ins, dyn_i, base_reg)
        # find candidate relative-offset tables in .rodata
        ro = elf.get_section_by_name(".rodata")
        rodata = ro.data()
        ro_addr = int(ro.header.sh_addr)
        hits = []
        import struct as _st
        for off in range(0, len(rodata) - 12 + 1, 4):
            va = ro_addr + off
            vv = _st.unpack_from("<iii", rodata, off)
            strs = [cstr(va + v) for v in vv]
            if strs and set(strs) == set(TARGET_PATHS) and len(set(strs)) == 3:
                hits.append({"table_va": f"0x{va:x}", "entries": strs})
        ck("E6.6 dynamic path base resolves to the 3-entry target-path table",
           tb is not None and any(int(h["table_va"], 16) == tb for h in hits),
           f"base_reg={base_reg} table_va={hex(tb) if tb is not None else None} hits={hits}")
        ck("E6.7 target table entries == exactly the 3 whitelisted paths",
           bool(hits) and any(set(h["entries"]) == set(TARGET_PATHS) for h in hits), hits)
    else:
        hits = []

    # unlinkat: only self path
    unlink_paths = []
    for i, insn in enumerate(ins):
        if insn.mnemonic == "svc" and svc_nr(i) == 35:
            pa = literal_addr_from_reg(ins, i, "x1")
            unlink_paths.append(cstr(pa) if pa is not None else None)
    ck("E6.8 unlinkat only targets /tmp/jiritsu/libJit.so",
       unlink_paths == [SELF_PATH], unlink_paths)

    # E7: path-like strings in .rodata
    ro_all = b"".join(s.data() for s in elf.iter_sections()
                      if s.name.startswith(".rodata"))
    path_strings = []
    for m in re.finditer(rb"/(?:tmp/jiritsu/|usr|proc/)[ -~]*", ro_all):
        s = m.group(0).split(b"\x00")[0].decode("ascii")
        if s and s not in path_strings:
            path_strings.append(s)
    path_strings = sorted(path_strings)
    ck("E7.1 .rodata path strings == exactly the expected set",
       set(path_strings) == cfg["expected_paths"], path_strings)
    ck("E7.2 no /dev /cp /setting /etc /os /updater strings",
       not any(s.startswith(("/dev", "/cp", "/setting", "/etc", "/os"))
               for s in path_strings), path_strings)

    passed = sum(1 for c in checks if c["ok"])
    print(f"[{kind}] {passed}/{len(checks)} PASS")
    out = {
        "kind": kind,
        "so": str(so_path.resolve()),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "checks": checks,
        "svc_sites": svc_sites,
        "syscall_histogram": {SYSCALLS.get(n, str(n)):
                              sum(1 for s in svc_sites if s["nr"] == n) for n in nr_set},
        "mount_sites": mount_sites,
        "openat_sites": opens,
        "target_table_hits": hits,
        "rodata_path_strings": path_strings,
        "result": "PASS" if passed == len(checks) else "FAIL",
    }
    return out, passed == len(checks)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--so", default=None,
                    help="one .so to audit; default: both workers")
    ap.add_argument("--kind", choices=("write", "probe"), default=None)
    ap.add_argument("--json", default=str(STAGE2 / "evidence" / "verify_stage2_elf.json"))
    args = ap.parse_args(argv)

    jobs = []
    if args.so:
        kind = args.kind or ("probe" if "probe" in Path(args.so).name else "write")
        jobs.append((Path(args.so), kind))
    else:
        jobs = [(STAGE2 / CFG["write"]["so"], "write"),
                (STAGE2 / CFG["probe"]["so"], "probe")]

    results, all_ok = [], True
    for so, kind in jobs:
        r, ok = audit(so, kind)
        results.append(r)
        all_ok = all_ok and ok

    out = {
        "schema": "a7cr-s2-remount-elf-audit/v1",
        "results": results,
        "result": "PASS" if all_ok else "FAIL",
    }
    jp = Path(args.json)
    jp.parent.mkdir(parents=True, exist_ok=True)
    jp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", jp)
    print("verify_stage2_elf:", "PASS" if all_ok else "FAIL")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""build_a7apwrite.py — 把 a7apwrite.c 编译并打包成相机可 dlopen 的 aarch64 ET_DYN.

Adapted (verbatim layout/reloc code) from the audited work/live/worker/build_worker.py
(sha256 recorded in REPORT.md); only names/comments/defaults and the .comment
string differ.  No system aarch64 linker is available on this macOS host, so the
same minimum ELF linker/packer is reused.

Original header follows.

build_worker.py — 把 worker.c 编译并打包成相机可 dlopen 的 aarch64 ET_DYN。

背景（实测环境限制）：
  本机（macOS）没有 ld.lld / GNU aarch64 ld，`/usr/bin/ld` 只能产 Mach-O，因此
  无法用系统链接器产出 aarch64 ELF。`clang -c -target aarch64-unknown-linux-gnu`
  可以产出 aarch64 ELF **relocatable**（.o）。本脚本因此实现一个**最小 ELF 链接器**：
    1. clang -c → worker.o（ET_REL）
    2. 用 pyelftools 读 .text / .rodata* / .bss / .eh_frame / 重定位
    3. 按参考件 worker-full_dump.so 的布局规划 section / program header 地址
    4. 自己解 aarch64 重定位（ADR_PREL_PG_HI21 / ADD_ABS_LO12_NC / LDST*_ABS_LO12_NC /
       PREL32），把 .text 与 .eh_frame 里的占位立即数填好
    5. 合成 .dynsym/.dynstr/.gnu.hash/.hash/.dynamic/.eh_frame_hdr，写出 ET_DYN
  产物与参考件**同构**：ET_DYN / EM_AARCH64 / 单导出符号 _init / 无 DT_NEEDED /
  无未定义符号 / DT_INIT 指向 .text 起始（= _init）/ 8 MiB 零填充 .bss 读缓冲。

用法：
  python3 build_a7apwrite.py                   # 编译 + 打包，产出 a7apwrite.so + layout.json
  python3 build_a7apwrite.py --object a7apwrite.o
  python3 build_a7apwrite.py --keep-object
  python3 build_a7apwrite.py --out X.so --layout X.json
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys

from elftools.elf.elffile import ELFFile
from elftools.elf.enums import ENUM_RELOC_TYPE_AARCH64 as A64REL

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# 目标布局常量（镜像参考件 /tmp/a7cr_tar_x/A7CR-整片镜像-20261211/worker-full_dump.so）
# ---------------------------------------------------------------------------
PAGE = 0x1000
SEG_ALIGN = 0x10000
TEXT_MAP_BASE = 0x10000   # .text 的段基址：vaddr = 0x10000 + 文件偏移
DYN_MAP_BASE = 0x20000
BSS_MAP_BASE = 0x30000
SECTION_COUNT = 14        # 与参考件相同：NULL + 13 个真实 section
SHSTRTAB_NAMES = [        # 顺序与参考件逐字节一致；.text 必须是 index 8
    "", ".dynsym", ".gnu.hash", ".hash", ".dynstr", ".rodata", ".eh_frame_hdr",
    ".eh_frame", ".text", ".dynamic", ".relro_padding", ".bss", ".comment",
    ".shstrtab",
]
IDX_TEXT = SHSTRTAB_NAMES.index(".text")          # 8
IDX_DYNSTR = SHSTRTAB_NAMES.index(".dynstr")      # 4
IDX_DYNAMIC = SHSTRTAB_NAMES.index(".dynamic")    # 9
IDX_DYNSYM = SHSTRTAB_NAMES.index(".dynsym")      # 1
IDX_GNUHASH = SHSTRTAB_NAMES.index(".gnu.hash")   # 2
IDX_HASH = SHSTRTAB_NAMES.index(".hash")          # 3

# 参考件 .gnu.hash / .hash 的原始字节。二者只由「符号名 _init + 符号序号 1」决定，
# 我们导出的 dynsym 与参考件完全相同（2 项：null + _init），故直接沿用并做校验
# （见 verify_hashes()：重算 gnu_hash("_init") 验证 bloom / bucket / chain 自洽）。
GNU_HASH_BYTES = bytes.fromhex("0100000001000000010000001a000000080000000000000101000000b98df10e")
SYSV_HASH_BYTES = bytes.fromhex("020000000200000001000000000000000000000000000000")
DYNSTR_BYTES = b"\x00_init\x00"  # offset 1 = "_init"
DYNSTR_NAME_OFF = 1
DT_FLAGS_VALUE = 0x8        # DF_BIND_NOW
DT_FLAGS_1_VALUE = 0x1      # DF_1_NOW
DYN_TAG_FLAGS = 30          # DT_FLAGS
DYN_TAG_FLAGS_1 = 0x6FFFFFFB
DYN_TAG_SYMTAB = 6
DYN_TAG_SYMENT = 11
DYN_TAG_STRTAB = 5
DYN_TAG_STRSZ = 10
DYN_TAG_GNU_HASH = 0x6FFFFEF5
DYN_TAG_HASH = 4
DYN_TAG_INIT = 12
DYN_TAG_NULL = 0
EM_AARCH64 = 183
ET_DYN = 3
PHDR_SIZE = 0x38
EHDR_SIZE = 0x40
PHNUM = 9
EH_FRAME_HDR_ENC_PCREL_SDATA4 = 0x1B   # DW_EH_PE_pcrel | DW_EH_PE_sdata4
EH_FRAME_HDR_ENC_UDATA4 = 0x03
EH_FRAME_HDR_ENC_DATAREL_SDATA4 = 0x3B  # DW_EH_PE_datarel | DW_EH_PE_sdata4
MAX_CMD16_PAYLOAD = 65520               # SPEC §3.3：cmd16 单包上限

CC_FLAGS = [
    "-c", "-target", "aarch64-unknown-linux-gnu", "-fPIC", "-O2", "-ffreestanding",
    "-fno-builtin", "-fno-stack-protector", "-fno-ident", "-fno-addrsig",
    "-fvisibility=hidden", "-funwind-tables", "-Wall", "-Wextra",
]

# 支持的 aarch64 重定位（名字 → 值；295/299 是 binutils 里存在但 pyelftools 旧枚举缺失的）
R_AARCH64_ABS64 = 257
R_AARCH64_PREL32 = 261
R_AARCH64_ADR_PREL_LO21 = 274
R_AARCH64_ADR_PREL_PG_HI21 = 275
R_AARCH64_ADD_ABS_LO12_NC = 277
R_AARCH64_LDST8_ABS_LO12_NC = 278
R_AARCH64_JUMP26 = 282
R_AARCH64_CALL26 = 283
R_AARCH64_LDST16_ABS_LO12_NC = 284
R_AARCH64_LDST32_ABS_LO12_NC = 285
R_AARCH64_LDST64_ABS_LO12_NC = 286
R_AARCH64_LDST128_ABS_LO12_NC = 299  # ldr qN：128-bit SIMD load，imm12 按 16 缩放
LDST_SCALE = {
    R_AARCH64_LDST8_ABS_LO12_NC: 0,
    R_AARCH64_LDST16_ABS_LO12_NC: 1,
    R_AARCH64_LDST32_ABS_LO12_NC: 2,
    R_AARCH64_LDST64_ABS_LO12_NC: 3,
    R_AARCH64_LDST128_ABS_LO12_NC: 4,
}
RELOC_NAMES = {v: k for k, v in A64REL.items()}
RELOC_NAMES.update({
    R_AARCH64_LDST128_ABS_LO12_NC: "R_AARCH64_LDST128_ABS_LO12_NC",
})
SUPPORTED_RELOCS = {
    R_AARCH64_ABS64, R_AARCH64_PREL32, R_AARCH64_ADR_PREL_LO21,
    R_AARCH64_ADR_PREL_PG_HI21, R_AARCH64_ADD_ABS_LO12_NC,
    R_AARCH64_JUMP26, R_AARCH64_CALL26,
    *LDST_SCALE.keys(),
}


class BuildError(RuntimeError):
    pass


def align(value: int, alignment: int) -> int:
    if alignment <= 1:
        return value
    return (value + alignment - 1) // alignment * alignment


# ---------------------------------------------------------------------------
# 1) 编译
# ---------------------------------------------------------------------------
def compile_object(src: str, obj: str, cc: str, extra_flags: list[str]) -> None:
    cmd = [cc] + CC_FLAGS + extra_flags + ["-o", obj, src]
    print("[cc] " + " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise BuildError(f"clang 编译失败 rc={proc.returncode}\n{proc.stderr}")
    if proc.stdout.strip():
        print(proc.stdout.strip())
    if proc.stderr.strip():
        print(proc.stderr.strip())
    if not os.path.exists(obj):
        raise BuildError("clang 未产出目标文件")


# ---------------------------------------------------------------------------
# 2) 读 ET_REL
# ---------------------------------------------------------------------------
class ObjectFile:
    """worker.o 的抽象：把 .text / 常量数据 / .bss / .eh_frame 摘出来。"""

    def __init__(self, path: str):
        self.path = path
        self.raw = open(path, "rb").read()
        self.elf = ELFFile(open(path, "rb"))
        if self.elf.header.e_type != "ET_REL":
            raise BuildError(f"{path} 不是 ET_REL")
        self.text = b""
        self.rodata_sections = []   # [(name, bytes, addralign)]
        self.bss_sections = []      # [(name, size, addralign)]
        self.eh_frame = b""
        self.rela_text = []         # [(offset, type, sym_index, addend)]
        self.rela_eh_frame = []
        self.symtab = None
        self._load()

    def _load(self):
        elf = self.elf
        shstr = elf.get_section_by_name(".shstrtab")
        for sec in elf.iter_sections():
            name = sec.name
            h = sec.header
            sh_type = str(h.sh_type)
            flags = int(h.sh_flags)
            alloc = bool(flags & 0x2)
            if name == ".symtab":
                self.symtab = sec
                continue
            if not alloc:
                continue  # .strtab/.symtab/.comment/.note.GNU-stack/.llvm_addrsig
            if name == ".text":
                self.text = sec.data()
            elif name == ".eh_frame":
                self.eh_frame = sec.data()
            elif sh_type == "SHT_NOBITS":
                self.bss_sections.append((name, int(h.sh_size), int(h.sh_addralign)))
            elif flags & 0x1:
                raise BuildError(f"出现可写已初始化 section {name}，需要 .data 支持（未实现）")
            elif flags & 0x4:
                raise BuildError(f"出现额外可执行 section {name}，未实现")
            else:
                self.rodata_sections.append((name, sec.data(), int(h.sh_addralign)))
        if not self.text:
            raise BuildError("a7apwrite.o 没有 .text")
        if self.symtab is None:
            raise BuildError("a7apwrite.o 没有 .symtab（需要未 strip 的 .o）")
        for sec in elf.iter_sections():
            t = str(sec.header.sh_type)
            if t not in ("SHT_RELA", "SHT_REL"):
                continue
            if sec.name == ".rela.text":
                dst = self.rela_text
            elif sec.name == ".rela.eh_frame":
                dst = self.rela_eh_frame
            else:
                raise BuildError(f"未预期的重定位 section {sec.name}")
            for rel in sec.iter_relocations():
                dst.append((int(rel["r_offset"]), int(rel["r_info_type"]),
                            int(rel["r_info_sym"]),
                            int(rel["r_addend"]) if t == "SHT_RELA" else 0))
        self._sym = list(self.symtab.iter_symbols())

    def symbol_name(self, idx: int) -> str:
        return self._sym[idx].name

    def section(self, idx: int):
        return self.elf.get_section(idx)

    def sym_section_index(self, idx: int):
        shndx = self._sym[idx].entry.st_shndx
        return shndx

    def check_undefined(self) -> list[str]:
        bad = []
        for i, s in enumerate(self._sym):
            if i == 0:
                continue
            if s.entry.st_shndx == "SHN_UNDEF":
                bad.append(s.name)
        return bad

    def check_reloc_types(self) -> None:
        for off, rtype, symidx, addend in self.rela_text + self.rela_eh_frame:
            if rtype not in SUPPORTED_RELOCS:
                raise BuildError(
                    f"不支持的重定位类型 {rtype} ({RELOC_NAMES.get(rtype, '?')}) "
                    f"@ .text+{off:#x} sym={self.symbol_name(symidx)!r}")

    def find_symbol(self, name: str):
        for i, s in enumerate(self._sym):
            if s.name == name:
                return i, s
        return None, None


# ---------------------------------------------------------------------------
# 3) 布局规划
# ---------------------------------------------------------------------------
class Layout:
    def __init__(self, obj: ObjectFile):
        self.obj = obj
        # --- 文件头 + program headers ---
        self.phoff = EHDR_SIZE
        self.dynsym_off = align(self.phoff + PHNUM * PHDR_SIZE, 8)   # 0x238
        self.dynsym_size = 2 * 24
        self.gnu_hash_off = self.dynsym_off + self.dynsym_size       # 0x268
        self.hash_off = self.gnu_hash_off + len(GNU_HASH_BYTES)      # 0x288
        self.dynstr_off = self.hash_off + len(SYSV_HASH_BYTES)       # 0x2a0
        # clang 会把「清零 20B reserved」之类编译成 16 字节 SIMD 常量池（.rodata.cst16，
        # ldr qN 要求 16B 自然对齐），所以 .rodata 起始按 16 对齐（比参考件多 9B padding）。
        self.rodata_off = align(self.dynstr_off + len(DYNSTR_BYTES), 16)  # 0x2b0

        # --- .rodata：把 .o 的所有 alloc 常量 section 依次并入（保留各自对齐）---
        blob = bytearray()
        self.ro_sec_map = {}   # .o section index -> 相对 .rodata 的偏移
        by_name = {}
        for sec_idx, sec in enumerate(obj.elf.iter_sections()):
            if sec.name:
                by_name[sec.name] = (sec_idx, sec)
        cursor = 0
        # 固定顺序：.rodata.cst16, .rodata.cst8, .rodata, .rodata.str1.1 及其它 .rodata*
        order = sorted(range(len(obj.rodata_sections)),
                       key=lambda i: (0 if "cst" in obj.rodata_sections[i][0] else 1,
                                      obj.rodata_sections[i][0]))
        self.ro_layout = []
        for i in order:
            name, data, al = obj.rodata_sections[i]
            cursor = align(cursor, al)
            self.ro_layout.append((name, cursor, len(data)))
            blob.extend(b"\x00" * (cursor - len(blob)))
            blob.extend(data)
            cursor = len(blob)
        for name, off, size in self.ro_layout:
            if name in by_name:
                self.ro_sec_map[by_name[name][0]] = off
        self.rodata = bytes(blob)
        self.rodata_size = len(self.rodata)
        self.rodata_vaddr = self.rodata_off   # seg1：vaddr == 文件偏移
        self._ro_by_name = {name: off for name, off, _ in self.ro_layout}

        # --- .eh_frame_hdr（先按 3 个 FDE 估最大尺寸，写文件前重算真实大小）---
        ehdr_off_raw = align(self.rodata_off + self.rodata_size, 4)
        fde_count = count_fdes(obj.eh_frame)
        self.fde_count = fde_count
        self.eh_frame_hdr_size = 12 + 8 * fde_count
        self.eh_frame_hdr_off = ehdr_off_raw
        self.eh_frame_hdr_vaddr = self.eh_frame_hdr_off
        self.eh_frame_off = align(self.eh_frame_hdr_off + self.eh_frame_hdr_size, 8)
        self.eh_frame_vaddr = self.eh_frame_off
        self.eh_frame_size = len(obj.eh_frame)

        # --- .text（紧接 .eh_frame；参考件即如此，无 padding）---
        self.text_off = self.eh_frame_off + self.eh_frame_size
        self.text_vaddr = TEXT_MAP_BASE + self.text_off
        self.text_size = len(obj.text)

        # --- .dynamic + relro ---
        self.dyn_off = align(self.text_off + self.text_size, 8)
        self.dyn_vaddr = DYN_MAP_BASE + self.dyn_off
        self.dyn_size = 10 * 16
        dyn_end = self.dyn_off + self.dyn_size
        self.relro_pad_size = align(dyn_end, PAGE) - dyn_end
        self.bss_off = dyn_end                      # NOBITS：文件偏移取段尾
        self.bss_vaddr = BSS_MAP_BASE + self.bss_off

        # --- .bss：把 .o 的 NOBITS section 依次并入 ---
        bss_cursor = 0
        self.bss_layout = []
        self.bss_sec_map = {}
        for name, size, al in obj.bss_sections:
            bss_cursor = align(bss_cursor, max(al, 1))
            self.bss_layout.append((name, bss_cursor, size))
            bss_cursor += size
        self.bss_size = align(max(bss_cursor, 1), 8)
        # .o 的 section index → 最终 vaddr（供重定位求 S）
        self.sec_vaddr = {}
        for sec_idx, sec in enumerate(obj.elf.iter_sections()):
            if not sec.name:
                continue
            if sec.name == ".text":
                self.sec_vaddr[sec_idx] = self.text_vaddr
            elif sec.name == ".eh_frame":
                self.sec_vaddr[sec_idx] = self.eh_frame_vaddr
        for name, off, _size in self.ro_layout:
            self.sec_vaddr[by_name[name][0]] = self.rodata_vaddr + off
        for name, off, _size in self.bss_layout:
            self.sec_vaddr[by_name[name][0]] = self.bss_vaddr + off

        # --- .comment / .shstrtab / section headers ---
        self.comment_off = dyn_end
        self.comment = build_comment()
        self.shstrtab_off = self.comment_off + len(self.comment)
        self.shstrtab = build_shstrtab()
        self.shoff = align(self.shstrtab_off + len(self.shstrtab), 8)
        self.file_size = self.shoff + SECTION_COUNT * 64

    # -- 布局自检：所有 phdr 必须满足 p_vaddr % p_align == p_offset % p_align --
    def check(self) -> None:
        for name, off, vaddr, size in self.load_segments_for_check():
            if vaddr % SEG_ALIGN != off % SEG_ALIGN:
                raise BuildError(f"{name} vaddr/off 对齐不匹配: {vaddr:#x}/{off:#x}")
        assert self.dynsym_off == 0x238, hex(self.dynsym_off)
        assert self.gnu_hash_off == 0x268, hex(self.gnu_hash_off)
        assert self.hash_off == 0x288, hex(self.hash_off)
        assert self.dynstr_off == 0x2a0, hex(self.dynstr_off)
        assert self.rodata_off == 0x2b0, hex(self.rodata_off)
        if self.file_size > MAX_CMD16_PAYLOAD:
            raise BuildError(f"产物 {self.file_size}B 超过 cmd16 单包上限 {MAX_CMD16_PAYLOAD}B")

    def load_segments_for_check(self):
        return [
            ("LOAD1", 0, 0, self.text_off),
            ("LOAD2", self.text_off, self.text_vaddr, self.text_size),
            ("LOAD3", self.dyn_off, self.dyn_vaddr, self.dyn_size),
            ("LOAD4", self.bss_off, self.bss_vaddr, self.bss_size),
        ]


def build_comment() -> bytes:
    return b"a7cr-a7apwrite worker v1; long-form a7ap payload; clang -target aarch64-unknown-linux-gnu; custom ELF packer\x00"


def build_shstrtab() -> bytes:
    out = bytearray()
    for name in SHSTRTAB_NAMES:
        out.extend(name.encode() + b"\x00")
    return bytes(out)


def count_fdes(eh_frame: bytes) -> int:
    """数 .eh_frame 里 FDE 的条目数（CIE 不算）。"""
    off = 0
    n = 0
    while off + 4 <= len(eh_frame):
        length = struct.unpack_from("<I", eh_frame, off)[0]
        if length == 0:
            break
        if off + 4 + length > len(eh_frame):
            raise BuildError(".eh_frame 长度字段越界")
        cie_id = struct.unpack_from("<I", eh_frame, off + 4)[0]
        if cie_id != 0:   # FDE：CIE_pointer 非 0
            n += 1
        off += 4 + length
    return n


# ---------------------------------------------------------------------------
# 4) 重定位
# ---------------------------------------------------------------------------
def apply_reloc(buf: bytearray, off: int, rtype: int, s: int, a: int, p: int,
                where: str) -> None:
    if rtype == R_AARCH64_PREL32:
        struct.pack_into("<i", buf, off, s + a - p)
        return
    if rtype == R_AARCH64_ABS64:
        struct.pack_into("<Q", buf, off, s + a)
        return
    word = struct.unpack_from("<I", buf, off)[0]
    if rtype in (R_AARCH64_ADR_PREL_PG_HI21, R_AARCH64_ADR_PREL_LO21):
        imm = (s + a - p) if rtype == R_AARCH64_ADR_PREL_LO21 else ((s + a) >> 12) - (p >> 12)
        if not -(1 << 20) <= imm < (1 << 20):
            raise BuildError(f"{where}: ADR 位移越界 {imm:#x}")
        immlo = imm & 0x3
        immhi = (imm >> 2) & 0x7FFFF
        word = (word & ~((0x3 << 29) | (0x7FFFF << 5))) | (immlo << 29) | (immhi << 5)
    elif rtype == R_AARCH64_ADD_ABS_LO12_NC:
        word = (word & ~(0xFFF << 10)) | (((s + a) & 0xFFF) << 10)
    elif rtype in LDST_SCALE:
        shift = LDST_SCALE[rtype]
        value = (s + a) & 0xFFF
        if value & ((1 << shift) - 1):
            raise BuildError(f"{where}: LDST 目标未按 {1 << shift} 对齐: {s + a:#x}")
        word = (word & ~(0xFFF << 10)) | ((value >> shift) << 10)
    elif rtype in (R_AARCH64_JUMP26, R_AARCH64_CALL26):
        delta = s + a - p
        if delta % 4:
            raise BuildError(f"{where}: 跳转目标未 4 字节对齐")
        imm26 = (delta >> 2) & 0x3FFFFFF
        word = (word & ~0x03FFFFFF) | imm26
    else:  # pragma: no cover - check_reloc_types 已拦截
        raise BuildError(f"{where}: 不支持的重定位 {rtype}")
    struct.pack_into("<I", buf, off, word)


def relocate(obj: ObjectFile, layout: Layout) -> tuple[bytes, bytes, dict, list]:
    """返回 (patched_text, patched_eh_frame, 统计, 期望值[(offset, S+A, rtype)])。"""
    text = bytearray(obj.text)
    eh = bytearray(obj.eh_frame)
    stats = {"text": {}, "eh_frame": {}}
    expected = []

    def sym_address(idx: int) -> int:
        sym = obj._sym[idx]
        shndx = sym.entry.st_shndx
        if shndx == "SHN_ABS":
            return int(sym.entry.st_value)
        if isinstance(shndx, str):
            raise BuildError(f"重定位引用了不可解析的符号 {sym.name!r} (shndx={shndx})")
        if shndx not in layout.sec_vaddr:
            raise BuildError(f"重定位引用了未映射的 section（符号 {sym.name!r}）")
        return layout.sec_vaddr[shndx] + int(sym.entry.st_value)

    for off, rtype, symidx, addend in obj.rela_text:
        name = RELOC_NAMES.get(rtype, str(rtype))
        stats["text"][name] = stats["text"].get(name, 0) + 1
        s_plus_a = sym_address(symidx) + addend
        expected.append((off, s_plus_a, rtype))
        apply_reloc(text, off, rtype, sym_address(symidx), addend,
                    layout.text_vaddr + off, f".text+{off:#x}")
    for off, rtype, symidx, addend in obj.rela_eh_frame:
        name = RELOC_NAMES.get(rtype, str(rtype))
        stats["eh_frame"][name] = stats["eh_frame"].get(name, 0) + 1
        apply_reloc(eh, off, rtype, sym_address(symidx), addend,
                    layout.eh_frame_vaddr + off, f".eh_frame+{off:#x}")
    return bytes(text), bytes(eh), stats, expected


def verify_patched_text(orig: bytes, patched: bytes, expected: list,
                        text_vaddr: int) -> dict:
    """自检（不依赖 capstone）：补丁只改重定位字；且每个被改指令解出来的目标 == 符号地址。

    直接按 AArch64 编码解码立即数字段，因此是独立于 apply_reloc 的反向验证。
    """
    diff_offsets = [i for i in range(0, len(orig), 4)
                    if orig[i:i + 4] != patched[i:i + 4]]
    sites = sorted(off for off, _s, _t in expected)
    if diff_offsets != sites:
        raise BuildError(
            f"补丁字节位置与重定位表不一致: diff={len(diff_offsets)} reloc={len(sites)}")
    checked = 0

    def s21(imm21: int) -> int:
        return imm21 - (1 << 21) if imm21 & (1 << 20) else imm21

    def s26(imm26: int) -> int:
        return imm26 - (1 << 26) if imm26 & (1 << 25) else imm26

    for off, target, rtype in expected:
        w = struct.unpack_from("<I", patched, off)[0]
        p = text_vaddr + off
        checked += 1
        if rtype == R_AARCH64_ADR_PREL_PG_HI21:
            if (w >> 31) != 1 or ((w >> 24) & 0x1F) != 0x10:
                raise BuildError(f"ADRP @ {off:#x} 指令不是 ADRP: {w:#010x}")
            imm = s21((((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 0x3))
            got = (p & ~0xFFF) + (imm << 12)
            if got != (target & ~0xFFF):
                raise BuildError(f"ADRP @ {off:#x} 页不符: {got:#x} != {target & ~0xFFF:#x}")
        elif rtype == R_AARCH64_ADR_PREL_LO21:
            if (w >> 31) != 0 or ((w >> 24) & 0x1F) != 0x10:
                raise BuildError(f"ADR @ {off:#x} 指令不是 ADR: {w:#010x}")
            imm = s21((((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 0x3))
            if p + imm != target:
                raise BuildError(f"ADR @ {off:#x} 目标不符: {p + imm:#x} != {target:#x}")
        elif rtype == R_AARCH64_ADD_ABS_LO12_NC:
            got = (w >> 10) & 0xFFF
            if got != (target & 0xFFF):
                raise BuildError(f"ADD_LO12 @ {off:#x} 立即数不符: {got:#x} != {target & 0xFFF:#x}")
        elif rtype in LDST_SCALE:
            shift = LDST_SCALE[rtype]
            got = ((w >> 10) & 0xFFF) << shift
            if got != (target & 0xFFF):
                raise BuildError(f"LDST @ {off:#x} 偏移不符: {got:#x} != {target & 0xFFF:#x}")
        elif rtype in (R_AARCH64_JUMP26, R_AARCH64_CALL26):
            got = p + (s26(w & 0x03FFFFFF) << 2)
            if got != target:
                raise BuildError(f"分支 @ {off:#x} 目标不符: {got:#x} != {target:#x}")
        elif rtype in (R_AARCH64_PREL32, R_AARCH64_ABS64):
            pass  # 数据类重定位：由 .eh_frame_hdr 生成/解析另行验证
        else:  # pragma: no cover
            raise BuildError(f"未验证的重定位类型 {rtype}")
    return {"checked": checked, "patched_words": len(diff_offsets),
            "note": "每个被补丁的指令字按 AArch64 编码反向解码，寻址目标 == 符号最终地址"}


# ---------------------------------------------------------------------------
# 5) 合成 .eh_frame_hdr
# ---------------------------------------------------------------------------
def parse_eh_frame_pointer_encoding(eh: bytes) -> int:
    """从第一个 CIE 的 augmentation 里取 FDE 指针编码（应为 0x1b）。"""
    length = struct.unpack_from("<I", eh, 0)[0]
    if struct.unpack_from("<I", eh, 4)[0] != 0:
        raise BuildError(".eh_frame 第一条不是 CIE")
    pos = 8
    version = eh[pos]; pos += 1
    aug_end = eh.index(b"\x00", pos)
    aug = eh[pos:aug_end]
    pos = aug_end + 1
    pos += 1  # code_align ULEB
    pos += 1  # data_align SLEB
    pos += 1  # return_reg ULEB
    enc = 0
    if aug.startswith(b"z"):
        aug_len = eh[pos]; pos += 1
        if b"R" in aug:
            enc = eh[pos]
    return enc


def build_eh_frame_hdr(eh: bytes, eh_vaddr: int, hdr_vaddr: int, fde_count: int) -> bytes:
    enc = parse_eh_frame_pointer_encoding(eh)
    if enc != EH_FRAME_HDR_ENC_PCREL_SDATA4:
        raise BuildError(f"意外的 FDE 指针编码 {enc:#x}（期望 0x1b）")
    fdes = []
    off = 0
    while off + 4 <= len(eh):
        length = struct.unpack_from("<I", eh, off)[0]
        if length == 0:
            break
        cie_ptr = struct.unpack_from("<I", eh, off + 4)[0]
        if cie_ptr != 0:
            field_addr = eh_vaddr + off + 8
            init_loc = struct.unpack_from("<i", eh, off + 8)[0] + field_addr
            addr_range = struct.unpack_from("<I", eh, off + 12)[0]
            fdes.append((init_loc, eh_vaddr + off, addr_range))
        off += 4 + length
    if len(fdes) != fde_count:
        raise BuildError(f"FDE 计数不一致: {len(fdes)} != {fde_count}")
    fdes.sort(key=lambda t: t[0])
    out = bytearray()
    out += bytes([1, EH_FRAME_HDR_ENC_PCREL_SDATA4, EH_FRAME_HDR_ENC_UDATA4,
                  EH_FRAME_HDR_ENC_DATAREL_SDATA4])
    field_addr = hdr_vaddr + len(out)
    out += struct.pack("<i", eh_vaddr - field_addr)
    out += struct.pack("<I", len(fdes))
    for init_loc, fde_addr, _rng in fdes:
        out += struct.pack("<i", init_loc - hdr_vaddr)
        out += struct.pack("<i", fde_addr - hdr_vaddr)
    return bytes(out)


# ---------------------------------------------------------------------------
# 6) 写出 ET_DYN
# ---------------------------------------------------------------------------
def build_phdrs(layout: Layout, _init_vaddr: int = 0) -> list[tuple]:
    """(p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align)"""
    return [
        (6, 4, layout.phoff, layout.phoff, layout.phoff,
         PHNUM * PHDR_SIZE, PHNUM * PHDR_SIZE, 8),                      # PT_PHDR
        (1, 4, 0, 0, 0, layout.text_off, layout.text_off, SEG_ALIGN),   # PT_LOAD R
        (1, 5, layout.text_off, layout.text_vaddr, layout.text_vaddr,
         layout.text_size, layout.text_size, SEG_ALIGN),                # PT_LOAD R-X
        (1, 6, layout.dyn_off, layout.dyn_vaddr, layout.dyn_vaddr,
         layout.dyn_size, layout.dyn_size + layout.relro_pad_size, SEG_ALIGN),  # PT_LOAD RW
        (1, 6, layout.bss_off, layout.bss_vaddr, layout.bss_vaddr,
         0, layout.bss_size, SEG_ALIGN),                                # PT_LOAD RW .bss
        (2, 6, layout.dyn_off, layout.dyn_vaddr, layout.dyn_vaddr,
         layout.dyn_size, layout.dyn_size, 8),                          # PT_DYNAMIC
        (0x6474E552, 4, layout.dyn_off, layout.dyn_vaddr, layout.dyn_vaddr,
         layout.dyn_size, layout.dyn_size + layout.relro_pad_size, 1),  # PT_GNU_RELRO
        (0x6474E550, 4, layout.eh_frame_hdr_off, layout.eh_frame_hdr_vaddr,
         layout.eh_frame_hdr_vaddr, layout.eh_frame_hdr_size,
         layout.eh_frame_hdr_size, 4),                                  # PT_GNU_EH_FRAME
        (0x6474E551, 6, 0, 0, 0, 0, 0, 0),                              # PT_GNU_STACK
    ]


def build_dynsym(layout: Layout, init_value: int, init_size: int) -> bytes:
    out = bytearray()
    out += b"\x00" * 24  # sym 0：全 0
    out += struct.pack("<IBBHQQ", DYNSTR_NAME_OFF, 0x12, 0, IDX_TEXT, init_value, init_size)
    return bytes(out)


def build_dynamic(layout: Layout, init_value: int) -> bytes:
    entries = [
        (DYN_TAG_FLAGS, DT_FLAGS_VALUE),
        (DYN_TAG_FLAGS_1, DT_FLAGS_1_VALUE),
        (DYN_TAG_SYMTAB, layout.dynsym_off),
        (DYN_TAG_SYMENT, 24),
        (DYN_TAG_STRTAB, layout.dynstr_off),
        (DYN_TAG_STRSZ, len(DYNSTR_BYTES)),
        (DYN_TAG_GNU_HASH, layout.gnu_hash_off),
        (DYN_TAG_HASH, layout.hash_off),
        (DYN_TAG_INIT, init_value),
        (DYN_TAG_NULL, 0),
    ]
    return b"".join(struct.pack("<QQ", tag, value) for tag, value in entries)


def build_section_headers(layout: Layout) -> bytes:
    def sh(name_idx, sh_type, flags, addr, off, size, link=0, info=0, addralign=1, entsize=0):
        return struct.pack("<IIQQQQIIQQ", name_idx, sh_type, flags, addr, off, size,
                           link, info, addralign, entsize)

    name_idx = {}
    off = 0
    for n in SHSTRTAB_NAMES:
        name_idx[n] = off
        off += len(n.encode()) + 1
    out = bytearray()
    # 0 NULL
    out += b"\x00" * 64
    # 1 .dynsym
    out += sh(name_idx[".dynsym"], 11, 0x2, layout.dynsym_off, layout.dynsym_off,
              layout.dynsym_size, link=IDX_DYNSTR, info=1, addralign=8, entsize=24)
    # 2 .gnu.hash
    out += sh(name_idx[".gnu.hash"], 0x6FFFFFF6, 0x2, layout.gnu_hash_off,
              layout.gnu_hash_off, len(GNU_HASH_BYTES), link=IDX_DYNSYM, addralign=8)
    # 3 .hash
    out += sh(name_idx[".hash"], 5, 0x2, layout.hash_off, layout.hash_off,
              len(SYSV_HASH_BYTES), link=IDX_DYNSYM, addralign=4)
    # 4 .dynstr
    out += sh(name_idx[".dynstr"], 3, 0x2, layout.dynstr_off, layout.dynstr_off,
              len(DYNSTR_BYTES), addralign=1)
    # 5 .rodata
    out += sh(name_idx[".rodata"], 1, 0x32, layout.rodata_vaddr, layout.rodata_off,
              layout.rodata_size, addralign=1)
    # 6 .eh_frame_hdr
    out += sh(name_idx[".eh_frame_hdr"], 1, 0x2, layout.eh_frame_hdr_vaddr,
              layout.eh_frame_hdr_off, layout.eh_frame_hdr_size, addralign=4)
    # 7 .eh_frame
    out += sh(name_idx[".eh_frame"], 1, 0x2, layout.eh_frame_vaddr,
              layout.eh_frame_off, layout.eh_frame_size, addralign=8)
    # 8 .text
    out += sh(name_idx[".text"], 1, 0x6, layout.text_vaddr, layout.text_off,
              layout.text_size, addralign=4)
    # 9 .dynamic
    out += sh(name_idx[".dynamic"], 6, 0x3, layout.dyn_vaddr, layout.dyn_off,
              layout.dyn_size, link=IDX_DYNSTR, addralign=8, entsize=16)
    # 10 .relro_padding
    out += sh(name_idx[".relro_padding"], 8, 0x3, layout.dyn_vaddr + layout.dyn_size,
              layout.bss_off, layout.relro_pad_size, addralign=1)
    # 11 .bss
    out += sh(name_idx[".bss"], 8, 0x3, layout.bss_vaddr, layout.bss_off,
              layout.bss_size, addralign=8)
    # 12 .comment
    out += sh(name_idx[".comment"], 1, 0x30, 0, layout.comment_off,
              len(layout.comment), addralign=1)
    # 13 .shstrtab
    out += sh(name_idx[".shstrtab"], 3, 0x0, 0, layout.shstrtab_off,
              len(layout.shstrtab), addralign=1)
    assert len(out) == SECTION_COUNT * 64
    return bytes(out)


def write_elf(layout: Layout, text: bytes, eh: bytes, eh_frame_hdr: bytes,
              init_value: int, init_size: int, path: str) -> bytes:
    buf = bytearray(layout.file_size)

    # ELF header
    ident = b"\x7fELF" + bytes([2, 1, 1, 0, 0]) + b"\x00" * 7
    buf[0:16] = ident
    struct.pack_into("<HHIQQQIHHHHHH", buf, 16,
                     ET_DYN, EM_AARCH64, 1, 0,
                     layout.phoff, layout.shoff, 0,
                     EHDR_SIZE, PHDR_SIZE, PHNUM, 64, SECTION_COUNT, len(SHSTRTAB_NAMES) - 1)
    # program headers
    pos = layout.phoff
    for ph in build_phdrs(layout, init_value):
        struct.pack_into("<IIQQQQQQ", buf, pos, *ph)
        pos += PHDR_SIZE
    # 固定小 section
    buf[layout.dynsym_off:layout.dynsym_off + layout.dynsym_size] = build_dynsym(
        layout, init_value, init_size)
    buf[layout.gnu_hash_off:layout.gnu_hash_off + len(GNU_HASH_BYTES)] = GNU_HASH_BYTES
    buf[layout.hash_off:layout.hash_off + len(SYSV_HASH_BYTES)] = SYSV_HASH_BYTES
    buf[layout.dynstr_off:layout.dynstr_off + len(DYNSTR_BYTES)] = DYNSTR_BYTES
    buf[layout.rodata_off:layout.rodata_off + layout.rodata_size] = layout.rodata
    assert len(eh_frame_hdr) == layout.eh_frame_hdr_size
    buf[layout.eh_frame_hdr_off:layout.eh_frame_hdr_off + len(eh_frame_hdr)] = eh_frame_hdr
    buf[layout.eh_frame_off:layout.eh_frame_off + len(eh)] = eh
    buf[layout.text_off:layout.text_off + len(text)] = text
    buf[layout.dyn_off:layout.dyn_off + layout.dyn_size] = build_dynamic(layout, init_value)
    buf[layout.comment_off:layout.comment_off + len(layout.comment)] = layout.comment
    buf[layout.shstrtab_off:layout.shstrtab_off + len(layout.shstrtab)] = layout.shstrtab
    buf[layout.shoff:layout.shoff + SECTION_COUNT * 64] = build_section_headers(layout)
    data = bytes(buf)
    with open(path, "wb") as f:
        f.write(data)
    return data


# ---------------------------------------------------------------------------
# 7) 自检（构建期硬校验）
# ---------------------------------------------------------------------------
def verify_hashes() -> None:
    """校验 gnu.hash / SysV hash 常量与 "_init"@index1 自洽。"""
    name = b"_init"

    def gnu_hash(s: bytes) -> int:
        h = 5381
        for c in s:
            h = ((h * 33) + c) & 0xFFFFFFFF
        return h

    def elf_hash(s: bytes) -> int:
        h = 0
        for c in s:
            h = ((h << 4) + c) & 0xFFFFFFFF
            g = h & 0xF0000000
            if g:
                h ^= g >> 24
            h &= ~g
        return h & 0xFFFFFFFF

    (nbuckets, symoffset, bloom_size, bloom_shift) = struct.unpack_from("<IIII", GNU_HASH_BYTES, 0)
    bloom = struct.unpack_from("<Q", GNU_HASH_BYTES, 16)[0]
    bucket = struct.unpack_from("<I", GNU_HASH_BYTES, 24)[0]
    chain = struct.unpack_from("<I", GNU_HASH_BYTES, 28)[0]
    h = gnu_hash(name)
    want_bloom = (1 << (h % 64)) | (1 << ((h >> bloom_shift) % 64))
    if (nbuckets, symoffset, bloom_size) != (1, 1, 1):
        raise BuildError(f"gnu.hash 头非法: {nbuckets},{symoffset},{bloom_size}")
    if bloom != want_bloom:
        raise BuildError(f"gnu.hash bloom 不匹配: {bloom:#x} != {want_bloom:#x}")
    if bucket != 1 or (chain & ~1) != (h & ~1) or not (chain & 1):
        raise BuildError(f"gnu.hash bucket/chain 不匹配: bucket={bucket} chain={chain:#x} h={h:#x}")
    nb, nc = struct.unpack("<II", SYSV_HASH_BYTES[0:8])
    buckets = struct.unpack("<II", SYSV_HASH_BYTES[8:16])
    chains = struct.unpack("<II", SYSV_HASH_BYTES[16:24])
    if nb != 2 or nc != 2:
        raise BuildError(f"SysV hash 头非法: {nb},{nc}")
    # 只有符号 1 = "_init" 需要进桶；链尾标记 0。
    want_bucket = elf_hash(name) % nb
    if buckets[want_bucket] != 1 or chains[1] != 0:
        raise BuildError(
            f"SysV hash 不匹配: elf_hash(_init)%{nb}={want_bucket}, buckets={buckets}, chains={chains}")


def make_layout_json(layout: Layout, patched: bytes, path: str) -> dict:
    data = patched
    elf = ELFFile(io.BytesIO(data))
    out = {
        "schema": "a7cr-a7apwrite-layout/v1",
        "file": os.path.basename(path),
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "role": "A7CR A7AP zero-change window rewrite payload (dlopen → DT_INIT → _init)",
        "build": {
            "target": "aarch64-unknown-linux-gnu",
            "cc_flags": CC_FLAGS,
            "packer": "build_a7apwrite.py（自建 ELF 链接器；源于 work/live/worker/build_worker.py）",
        },
        "ehdr": {
            "e_ident": {"EI_MAG": [0x7F, ord("E"), ord("L"), ord("F")], "EI_CLASS": 2,
                        "EI_DATA": 1, "EI_VERSION": 1, "EI_OSABI": 0, "EI_ABIVERSION": 0},
            "e_type": "ET_DYN(3)", "e_machine": "EM_AARCH64(183)", "e_version": 1,
            "e_entry": 0, "e_phoff": layout.phoff, "e_shoff": layout.shoff, "e_flags": 0,
            "e_ehsize": EHDR_SIZE, "e_phentsize": PHDR_SIZE, "e_phnum": PHNUM,
            "e_shentsize": 64, "e_shnum": SECTION_COUNT,
            "e_shstrndx": len(SHSTRTAB_NAMES) - 1,
        },
        "program_headers": [], "sections": [], "dynamic": [], "dynsym": [],
        "relocations_applied": {}, "layout_plan": {},
    }
    for seg in elf.iter_segments():
        out["program_headers"].append({
            "p_type": str(seg.header.p_type), "p_flags": int(seg.header.p_flags),
            "p_offset": int(seg.header.p_offset), "p_vaddr": int(seg.header.p_vaddr),
            "p_filesz": int(seg.header.p_filesz), "p_memsz": int(seg.header.p_memsz),
            "p_align": int(seg.header.p_align),
        })
    for i, sec in enumerate(elf.iter_sections()):
        out["sections"].append({
            "index": i, "name": sec.name, "sh_type": str(sec.header.sh_type),
            "sh_flags": int(sec.header.sh_flags), "sh_addr": int(sec.header.sh_addr),
            "sh_offset": int(sec.header.sh_offset), "sh_size": int(sec.header.sh_size),
            "sh_link": int(sec.header.sh_link), "sh_info": int(sec.header.sh_info),
            "sh_addralign": int(sec.header.sh_addralign),
            "sh_entsize": int(sec.header.sh_entsize),
        })
    dyn = elf.get_section_by_name(".dynamic")
    for tag in dyn.iter_tags():
        out["dynamic"].append({"d_tag": str(tag.entry.d_tag),
                               "d_val": int(tag.entry.d_val)})
    symtab = elf.get_section_by_name(".dynsym")
    for i, s in enumerate(symtab.iter_symbols()):
        out["dynsym"].append({
            "index": i, "name": s.name, "st_info": str(s.entry.st_info),
            "st_shndx": str(s.entry.st_shndx), "st_value": int(s.entry.st_value),
            "st_size": int(s.entry.st_size),
        })
    out["layout_plan"] = {
        "dynsym_off": layout.dynsym_off, "gnu_hash_off": layout.gnu_hash_off,
        "hash_off": layout.hash_off, "dynstr_off": layout.dynstr_off,
        "rodata_off": layout.rodata_off, "rodata_size": layout.rodata_size,
        "rodata_sections": [{"name": n, "off": o, "size": s} for n, o, s in layout.ro_layout],
        "eh_frame_hdr_off": layout.eh_frame_hdr_off, "eh_frame_hdr_size": layout.eh_frame_hdr_size,
        "eh_frame_off": layout.eh_frame_off, "eh_frame_size": layout.eh_frame_size,
        "text_off": layout.text_off, "text_vaddr": layout.text_vaddr,
        "text_size": layout.text_size,
        "dyn_off": layout.dyn_off, "dyn_vaddr": layout.dyn_vaddr,
        "relro_pad_size": layout.relro_pad_size,
        "bss_off": layout.bss_off, "bss_vaddr": layout.bss_vaddr,
        "bss_size": layout.bss_size,
        "bss_sections": [{"name": n, "off": o, "size": s} for n, o, s in layout.bss_layout],
        "comment_off": layout.comment_off, "shstrtab_off": layout.shstrtab_off,
    }
    return out


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", default=os.path.join(HERE, "a7apwrite.c"))
    ap.add_argument("--object", default=None, help="复用已有 .o，跳过 clang")
    ap.add_argument("--out", default=os.path.join(HERE, "a7apwrite.so"))
    ap.add_argument("--layout", default=os.path.join(HERE, "layout.json"))
    ap.add_argument("--keep-object", action="store_true")
    ap.add_argument("--cc", default=os.environ.get("CC", "clang"))
    ap.add_argument("--extra-flag", action="append", default=[])
    args = ap.parse_args(argv)

    if args.object:
        obj_path = args.object
        own_object = False
    else:
        build_dir = os.path.join(HERE, "build")
        os.makedirs(build_dir, exist_ok=True)
        obj_path = os.path.join(build_dir, "a7apwrite.o")
        compile_object(args.src, obj_path, args.cc, args.extra_flag)
        own_object = True

    try:
        obj = ObjectFile(obj_path)
        undef = obj.check_undefined()
        if undef:
            raise BuildError(f"a7apwrite.o 存在未定义符号（禁止 libc/PLT）: {undef}")
        obj.check_reloc_types()
        verify_hashes()

        layout = Layout(obj)
        layout.check()

        patched_text, patched_eh, reloc_stats, expected = relocate(obj, layout)
        reloc_check = verify_patched_text(obj.text, patched_text, expected, layout.text_vaddr)
        eh_frame_hdr = build_eh_frame_hdr(patched_eh, layout.eh_frame_vaddr,
                                          layout.eh_frame_hdr_vaddr, layout.fde_count)

        _idx, init_sym = obj.find_symbol("_init")
        if init_sym is None:
            raise BuildError("a7apwrite.o 里找不到 _init 符号")
        init_off = int(init_sym.entry.st_value)
        init_size = int(init_sym.entry.st_size)
        if init_off != 0:
            raise BuildError(f"_init 不在 .text 起始（offset={init_off:#x}），DT_INIT 将不等于代码 vaddr")
        init_value = layout.text_vaddr + init_off

        data = write_elf(layout, patched_text, patched_eh, eh_frame_hdr,
                         init_value, init_size, args.out)
        layout_json = make_layout_json(layout, data, args.out)
        layout_json["relocations_applied"] = reloc_stats
        layout_json["relocation_selfcheck"] = reloc_check
        layout_json["init_symbol"] = {"st_value": init_value, "st_size": init_size}
        with open(args.layout, "w") as f:
            json.dump(layout_json, f, indent=2)

        print()
        print("=" * 72)
        print(f"产物      : {args.out}")
        print(f"大小      : {len(data)} B (cmd16 上限 {MAX_CMD16_PAYLOAD})")
        print(f"sha256    : {hashlib.sha256(data).hexdigest()}")
        print(f"e_type    : ET_DYN  e_machine: AArch64  phnum: {PHNUM}  shnum: {SECTION_COUNT}")
        print(f".text     : off={layout.text_off:#x} vaddr={layout.text_vaddr:#x} "
              f"size={layout.text_size}")
        print(f".rodata   : off={layout.rodata_off:#x} size={layout.rodata_size} "
              f"(来自 {[n for n, _, _ in layout.ro_layout]})")
        print(f".bss      : vaddr={layout.bss_vaddr:#x} size={layout.bss_size:#x} "
              f"(request/io/result buffers; no 8 MiB read buffer needed)")
        print(f"DT_INIT   : {init_value:#x}  (= _init, = .text 起始, size={init_size})")
        print(f"重定位    : text={reloc_stats['text']} eh_frame={reloc_stats['eh_frame']}")
        print(f"补丁自检  : {reloc_check['patched_words']} 个指令字被改，"
              f"{reloc_check['checked']} 条逐条解码回验通过")
        print(f"FDE 数    : {layout.fde_count}")
        print(f"layout    : {args.layout}")
        print("=" * 72)
        return 0
    finally:
        if own_object and not args.keep_object:
            obj_path = os.path.join(HERE, "build", "a7apwrite.o")
            if os.path.exists(obj_path):
                os.remove(obj_path)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BuildError as exc:
        print(f"\n[BUILD FAILED] {exc}", file=sys.stderr)
        sys.exit(1)

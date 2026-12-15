#!/usr/bin/env python3
"""Keystone-compatible assembler shim built on clang's integrated assembler.

Why: `keystone-engine` ships no macOS/arm64 wheel (the 0.9.2 package imports,
then fails to load its native library).  clang can assemble Thumb/AArch64, but
it rejects dot-relative expressions in conditional branches, so absolute
targets are handled with a two-pass label placement instead of hand-encoding:

  pass 1  assemble with fixed-size `.byte` placeholders for every PC-relative
          instruction that has a *numeric* target, with a marker label before
          each placeholder; read marker/label addresses from the symbol table;
          choose the narrow/wide encoding from the real offset; repeat until the
          layout is stable.
  pass 2  replace each placeholder with the original instruction, pointing its
          target at a local source label when one sits at that address, or at an
          absolute label emitted with `.org <target>`; assemble and cut
          [__asm_start, __asm_end).

API (drop-in for keystone's `Ks.asm(text, addr=...)`):
    asm(text, addr)   -> bytes  (ARM/Thumb)
    asm64(text, addr) -> bytes  (AArch64)
"""
from __future__ import annotations

import re
import os
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from elftools.elf.elffile import ELFFile

NUM = re.compile(r"^(?:0[xX][0-9a-fA-F]+|\d+)$")
LABEL = re.compile(r"^([A-Za-z_.$][\w.$]*):\s*(.*)$")
PCREL = re.compile(
    r"^\s*(b|b\.[a-z]{2}|b\.n|b\.w|bl|b[a-z]{2}(?:\.w)?|cbnz|cbz|tbz|tbnz|adr|adrp)\s+(.+)$")
REG_LAST = {"cbnz", "cbz", "tbz", "tbnz", "adr", "adrp"}
UNCOND = {"b", "b.n", "b.w", "bl"}
COND = {"beq", "bne", "bcs", "bcc", "bmi", "bpl", "bvs", "bvc",
        "bhi", "bls", "bge", "blt", "bgt", "ble",
        "beq.w", "bne.w", "bcs.w", "bcc.w", "bmi.w", "bpl.w", "bvs.w", "bvc.w",
        "bhi.w", "bls.w", "bge.w", "blt.w", "bgt.w", "ble.w"}


def _split(text: str) -> list:
    lines = []
    for raw in text.splitlines():
        for part in raw.split(";"):
            part = part.strip()
            if not part:
                continue
            m = LABEL.match(part)
            if m and m.group(2):
                lines.append(m.group(1) + ":")
                lines.append(m.group(2))
            else:
                lines.append(part)
    return lines


def _adrp_rd(line: str) -> int:
    first = line.split()[1].split(",")[0].strip().lower()
    names = {"x": None}
    if first.startswith("x"):
        return int(first[1:])
    raise ValueError("adrp destination must be a general register")


def _compile(src: str, arch: str) -> bytes:
    with tempfile.TemporaryDirectory() as td:
        s, o = Path(td) / "a.s", Path(td) / "a.o"
        s.write_text(src + "\n")
        if arch == "thumb":
            backend = os.environ.get('A7CR_THUMB_ASSEMBLER', 'clang')
            if backend == 'zig':
                # requirements-sd-lut.txt pins ziglang 0.13.0 on every host.
                cmd = [sys.executable, '-m', 'ziglang', 'cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9']
            elif backend == 'clang':
                cmd = [os.environ.get('A7CR_THUMB_CLANG', 'clang'), '--target=arm-none-eabi', '-march=armv7-a']
            else:
                raise ValueError('A7CR_THUMB_ASSEMBLER must be clang or zig')
            cmd += ["-mthumb", "-c", str(s), "-o", str(o)]
        else:
            cmd = ["clang", "--target=aarch64-none-elf", "-march=armv8-a", "-c", str(s), "-o", str(o)]
        # Each .org file is unique to a TemporaryDirectory and is already
        # cached by the in-process assembler. Zig otherwise retains up to
        # the full address span of every such object in the user cache.
        environment = None
        if arch == 'thumb' and backend == 'zig':
            environment = dict(os.environ,
                               ZIG_GLOBAL_CACHE_DIR=str(Path(td) / 'zig-global'),
                               ZIG_LOCAL_CACHE_DIR=str(Path(td) / 'zig-local'))
        p = subprocess.run(cmd, capture_output=True, text=True, env=environment)
        if p.returncode:
            raise RuntimeError("clang assembly failed (%s):\n%s\n--- source ---\n%s"
                               % (arch, p.stderr[:4000], src))
        with o.open("rb") as f:
            e = ELFFile(f)
            for section in e.iter_sections():
                if (section['sh_type'] in ('SHT_REL', 'SHT_RELA')
                        and section['sh_info'] == e.get_section_index('.text')
                        and section.num_relocations()):
                    raise ValueError('Unresolved clang text relocations; instruction bytes cannot be extracted safely')
            txt = e.get_section_by_name(".text").data()
            syms = {x.name: x["st_value"] for x in e.get_section_by_name(".symtab").iter_symbols()
                    if x.name}
    start, end = syms["__asm_start"], syms["__asm_end"]
    return txt[start:end], syms


def _header(arch: str, addr: int) -> list:
    head = ([".syntax unified", ".thumb", ".arch armv7-a"] if arch == "thumb"
            else [".arch armv8-a"])
    return head + [".text", f".org {addr:#x}", ".global __asm_start", "__asm_start:"]


def _layout(lines, addr, arch, sizes, externals, with_end=True):
    """Assemble one layout; `sizes` maps line index -> placeholder byte count."""
    src = ([".syntax unified", ".thumb", ".arch armv7-a"] if arch == "thumb"
           else [".arch armv8-a"])
    src.append(".text")
    low = sorted((t, n) for n, t in externals.items() if t < addr)
    for t, n in low:
        src += [f".org {t:#x}", f"{n}:"]
    src += [f".org {addr:#x}", ".global __asm_start", "__asm_start:"]
    for i, line in enumerate(lines):
        if i in sizes:
            src.append(f"__m{i}:")
            src.append(".byte " + ",".join(["0"] * sizes[i]))
        else:
            src.append(line)
    if with_end:
        src.append("__asm_end:")
    high = sorted((t, n) for n, t in externals.items() if t >= addr)
    for t, n in high:
        src += [f".org {t:#x}", f"{n}:"]
    code, syms = _compile("\n".join(src), arch)
    marks = {int(k[3:]): v for k, v in syms.items() if k.startswith("__m") and k[3:].isdigit()}
    return code, syms, marks


def _assemble(text: str, addr: int, arch: str) -> bytes:
    lines = _split(text)
    thumb = arch == "thumb"
    def target_of(line):
        """(mnemonic, absolute target) for a PC-relative line with a numeric target."""
        m = PCREL.match(line)
        if not m:
            return None
        mn, rest = m.group(1), m.group(2).strip()
        if mn in REG_LAST:
            rest = rest.rsplit(",", 1)[-1].strip()
        if not NUM.match(rest):
            return None
        return mn, int(rest, 0)

    targets = {}   # line index -> absolute target
    for i, line in enumerate(lines):
        got = target_of(line)
        if got:
            targets[i] = got[1]
    sizes = {}
    for i in targets:
        mn = target_of(lines[i])[0]
        if not thumb:
            sizes[i] = 4
        elif mn in ("bl", "b.w", "b"):
            sizes[i] = 4
        else:
            sizes[i] = 2
    externals = {}
    label_at = {}
    for _ in range(4):
        code, syms, marks = _layout(lines, addr, arch, sizes, externals)
        changed = False
        for i, target in targets.items():
            pos = marks[i] - addr
            off = target - (addr + pos + 4)
            mn = target_of(lines[i])[0]
            if thumb:
                if mn in ("bl", "b.w"):
                    need = 4
                elif mn == "b":
                    need = 2 if (-2048 <= off <= 2046 and off % 2 == 0) else 4
                elif mn in COND:
                    need = 2 if (-256 <= off <= 254 and off % 2 == 0) else 4
                elif mn in ("cbnz", "cbz", "tbz", "tbnz"):
                    need = 2
                elif mn in ("adr", "adrp"):
                    need = 4
                else:
                    need = 4
            else:
                need = 4
            if sizes.get(i) != need:
                sizes[i] = need
                changed = True
        if not changed:
            break
    # labels that exist in the source (address -> name), skip markers
    label_at = {v: k for k, v in syms.items() if not k.startswith("__")}
    final = list(lines)
    externals = {}
    adrp_patch = {}
    for i, target in targets.items():
        mn = target_of(lines[i])[0]
        if mn == "adrp":
            adrp_patch[i] = target
            final[i] = ".byte 0,0,0,0"
            continue
        name = label_at.get(target)
        if name is None:
            name = "__ext_%x" % target
            externals[name] = target
        line = final[i]
        m = PCREL.match(line)
        mn, rest = m.group(1), m.group(2)
        if mn in REG_LAST:
            cut = line.rfind(",") + 1
            final[i] = line[:cut] + " " + name
        else:
            final[i] = line[:line.index(rest)] + name
    code, syms, marks = _layout(final, addr, arch, {i: 4 for i in adrp_patch}, externals)
    if adrp_patch:
        import struct as _struct
        buf = bytearray(code)
        for i, target in adrp_patch.items():
            pos = marks[i] - addr
            insn = addr + pos
            rd = _adrp_rd(lines[i])
            delta = ((target & ~0xFFF) - (insn & ~0xFFF)) >> 12
            assert -0x40000 <= delta < 0x40000, "adrp range"
            word = 0x90000000 | ((delta & 3) << 29) | (((delta >> 2) & 0x7FFFF) << 5) | rd
            buf[pos:pos + 4] = _struct.pack("<I", word)
        code = bytes(buf)
    return code


@lru_cache(maxsize=512)
def _pinned_thumb(text: str, addr: int) -> bytes:
    # Keep only final instruction bytes. The temporary two-pass sections
    # can be many MiB. Never share a result between assembler backends.
    return _assemble(text, addr, "thumb")


def asm(text: str, addr: int) -> bytes:
    if os.environ.get('A7CR_THUMB_ASSEMBLER') == 'zig':
        return _pinned_thumb(text, addr)
    return _assemble(text, addr, "thumb")


def asm64(text: str, addr: int) -> bytes:
    return _assemble(text, addr, "aarch64")


if __name__ == "__main__":
    import capstone
    checks = [
        ("thumb", 0x23d4d8, "movw r2,#0x29b0; bl 0x23d4e8; cbnz r4,0x23d4f2; b.w 0x23d58c", 4 + 4 + 2 + 4),
        ("thumb", 0x23d4d8, "movw r2,#0x29b0", 4),
        ("a64", 0x3528cd8, "cmp w0,#16; b.eq 0x3528d00; ret", 12),
    ]
    for arch, at, text, want in checks:
        out = asm(text, at) if arch == "thumb" else asm64(text, at)
        md = (capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB) if arch == "thumb"
              else capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM))
        dis = ["%s %s" % (i.mnemonic, i.op_str) for i in md.disasm(out, at)]
        print(arch, "len", len(out), "want", want, "ok", len(out) == want, "|", "; ".join(dis))

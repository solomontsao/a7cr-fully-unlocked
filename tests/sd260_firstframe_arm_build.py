"""Build only the project's portable queue and two-role test harness.

No camera code, production linker files, or installed device resources are used.
The executable sections live only in the caller's temporary test directory.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import sys

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "tools" / "native_recipe"
APP = ROOT / "tests" / "sd260_firstframe_relay.c"
UNITS = ("firstframe_batch", "firstframe_defer", "firstframe_post", "colour_handoff",
         "continuity_isp", "firstframe_colour", "firstframe_budget")
KEEP = tuple("ffq_" + f for f in
             "open submit stage publish prepare take copy return tick abort".split())
TARGET = {
    "ap": ["-target", "aarch64-freestanding-none", "-mcpu=cortex_a53", "-mgeneral-regs-only"],
    # The minus before neon is a Zig feature disable. No FP/SIMD state in this test.
    "cp": ["-target", "thumb-freestanding-eabi", "-mcpu=cortex_a9-neon",
           "-mthumb", "-mfloat-abi=soft", "-mfpu=none"],
}


def prepare(work):
    def put(name, data):
        (work / name).write_bytes(data.encode("utf8"))

    put('string.h','''#ifndef STRING_H
#define STRING_H
#include <stddef.h>
void *memcpy(void *, const void *, size_t);
void *memset(void *, int, size_t);
int memcmp(const void *, const void *, size_t);
#endif
''')
    put('plain.c','''#include <string.h>
void *memcpy(void *v, const void *a, size_t n) {
 unsigned char *x=v; const unsigned char *y=a; for (size_t k=0;k<n;k++) x[k]=y[k];return v;
}
void *memset(void *v,int c,size_t n) {unsigned char *x=v; for(size_t k=0;k<n;k++) x[k]=(unsigned char)c;return v;}
int memcmp(const void *a,const void *b,size_t n){
 const unsigned char *x=a,*y=b;for(size_t k=0;k<n;k++) if(x[k]!=y[k])return (int)x[k]-(int)y[k];return 0;}
#if defined(__arm__)
#define COPY(S) void __aeabi_memcpy##S(void *d,const void *s,size_t n){memcpy(d,s,n);}
#define CLEAR(S) void __aeabi_memclr##S(void *d,size_t n){memset(d,0,n);}
#define SET(S) void __aeabi_memset##S(void *d,size_t n,int c){memset(d,c,n);}
COPY() COPY(4) COPY(8)
CLEAR() CLEAR(4) CLEAR(8)
SET() SET(4) SET(8)
#endif
''')
    put('sizes.c','''#include "firstframe_defer.h"
#include "firstframe_budget.h"
#include "firstframe_post.h"
unsigned int values[]={sizeof(FfQueue),sizeof(FfqJob),sizeof(FfqPass),sizeof(FfBatchQueue),sizeof(FFBudget),sizeof(FfAp),sizeof(FfReceiver)};
''')
    put('test.ld','''SECTIONS {
 . = 0x1000000;
 .ro : { *(.text*) *(.rodata*) }
 . = ALIGN(4096);
 .rw : { *(.data*) }
 .zeros (NOLOAD) : { *(.bss*) *(COMMON) }
 /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) *(.eh_frame*) }
}
''')


def describe(path, names):
    with path.open("rb") as f:
        elf = ELFFile(f)
        symbols = {s.name for s in elf.get_section_by_name(".symtab").iter_symbols()
                   if s.entry.st_shndx != "SHN_UNDEF"}
        required = set(names) - symbols
        assert not required, required
        sections = {s.name: s.data_size for s in elf.iter_sections()
                    if s.header.sh_flags & 2 and s.data_size}
        assert not set(sections) - {".ro", ".zeros", ".rw"}, sections
        return dict(ro_bytes=sections[".ro"],
                    static_bytes=sections.get(".rw", 0) + sections.get(".zeros", 0),
                    entries=len(names),
                    ro_sha256=sha256(elf.get_section_by_name(".ro").data()).hexdigest())


def build(work, arch, lto=False, *, chain=False):
    root = work / (arch + ("-lto" if lto else ""))
    root.mkdir()
    flags = [sys.executable, "-m", "ziglang", "cc", *TARGET[arch], "-std=c11", "-Oz",
             "-fno-stack-protector", "-fno-pic", "-fno-pie", "-fno-builtin",
             "-ffreestanding", "-fno-vectorize", "-fno-slp-vectorize",
             "-Wall", "-Wextra", "-Werror", "-g", "-fdata-sections", "-ffunction-sections",
             "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
             "-I" + str(work), "-I" + str(SRC)]

    def run(*params, regular=False):
        compile_flags = flags + (["-flto"] if lto and not regular else [])
        subprocess.run(compile_flags + list(map(str, params)), cwd=root, timeout=90,
                       stdout=subprocess.DEVNULL, check=True)

    run("-c", work / "sizes.c", "-o", "sizes.o", regular=True)
    with (root / "sizes.o").open("rb") as f:
        sizes = struct.unpack("<7I", ELFFile(f).get_section_by_name(".data.values").data())
    out = dict(sizes=dict(zip("queue job pass batch budget ap receiver".split(), sizes)))
    for s in UNITS:
        run("-c", SRC / (s + ".c"), "-o", s + ".o")
    run("-DHANDOFF_AP=1", "-c", SRC / "firstframe_post.c", "-o", "appost.o")
    run("-c", APP, "-o", "relay.o")
    # Keep the byte operations available to the backend in both link modes.
    run("-c", work / "plain.c", "-o", "plain.o", regular=True)
    targets = [("queue", UNITS[:2], KEEP),
               ("harness", UNITS + ("appost", "relay"), ("relay",))]
    if chain:
        run("-c", SRC / "firstframe_output.c", "-o", "firstframe_output.o")
        run("-DFF_TEST_CPU=1", "-c", APP.with_name("sd260_firstframe_chain.c"), "-o", "chain.o")
        targets.append(("chain", UNITS + ("appost", "firstframe_output", "chain"),
                        ("chain", "test_exchange")))
        targets.append(("output", UNITS + ("firstframe_output",),
                        KEEP + ("ffo_open", "ffo_read", "ffo_send", "ffo_finish", "ffo_stop")))
    for name, mods, entries in targets:
        path = root / (name + ".elf")
        run("-nostdlib", "-Wl,--no-undefined", "-Wl,--gc-sections", "-Wl,--build-id=none",
            "-Wl,--script=" + str(work / "test.ld"), "-Wl,--entry=" + entries[0],
            *["-Wl,-u," + x for x in entries], *[m + ".o" for m in mods],
            "plain.o", "-o", path)
        out[name] = describe(path, entries)
    return out

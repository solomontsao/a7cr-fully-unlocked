"""Prove evaluator/IPC interoperability without assigning any device pages.

Build both protocols under one C ABI and in one ELF. The decoder entry
points and BOTH code regions must match what the integrated test runs.
The application CPU core and all private test pages remain disjoint.
"""
from pathlib import Path
import subprocess
import sys

from elftools.elf.elffile import ELFFile

from sd260_session import sha
from sd260_continuity_ipc import TEST_BASE, image
from sd260_continuity_isp_support import IMAGE, STATE, PORT, SNAPSHOT_VA, cpu, TARGETS
from tools.native_recipe.cp_publication import STATE_VA

HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent / 'tools/native_recipe'


def combined(folder, service, functions):
    """Build in the interpreter's existing two page windows, never a camera address."""
    folder.mkdir(parents=True, exist_ok=True)
    folder = folder.resolve()
    ipc = image()
    args = [sys.executable, '-m', 'ziglang', 'cc', '-target', 'thumb-freestanding-eabi',
            '-mcpu=cortex_a9', '-mthumb', '-mfloat-abi=soft', '-mfpu=none', '-Oz', '-g',
            '-fno-vectorize', '-fno-slp-vectorize', '-ffreestanding', '-std=c11',
            '-fno-lto', '-fno-builtin', '-fno-pic', '-fno-pie', '-fno-stack-protector',
            '-fno-unwind-tables', '-fno-asynchronous-unwind-tables', '-Wall', '-Wextra', '-Werror']
    defines = dict(R2_RECEIVER_LAB=1, LAB_PORT=PORT, LAB_STATE=STATE, LAB_ACK=cpu.STATE,
                   LAB_PUBLICATION=STATE_VA, TEST_FIRST=SNAPSHOT_VA)
    defines.update({'TEST_TARGET'+str(i): t for i, t in enumerate(TARGETS)})
    probe = folder/'abi.c'
    probe.write_text('#include "continuity_ipc.h"\n#include "continuity_isp.h"\n'
                     '_Static_assert(sizeof(CiReceiver)==5456 && sizeof(CiEvent)==20, "IPC");\n'
                     '_Static_assert(sizeof(CISPState)==1784 && sizeof(CISPPort)==32, "ISP");\n'
                     '_Static_assert(sizeof(CISPSample)==1652, "sample");\n', encoding='ascii')
    inputs = (NATIVE/'continuity_ipc.c', NATIVE/'colour_transport.c', NATIVE/'colour_handoff.c',
              HERE/'sd260_continuity_isp_client.c', NATIVE/'continuity_isp.c',
              HERE/'sd260_continuity_judge.c', probe)
    objects = []
    for i, src in enumerate(inputs):
        obj = folder/f'side{i}.o'
        subprocess.run([*args, '-I', str(NATIVE), *[f'-D{k}={v}u' for k,v in defines.items()],
                        '-c', str(src), '-o', str(obj)], check=True)
        objects.append(str(obj))
    script = folder/'both.ld'
    script.write_text('SECTIONS {\n'
                      f' .ipc {TEST_BASE} : {{ *side[012].o(.text*) *side[012].o(.rodata*) }}\n'
                      f' .isp {IMAGE} : {{ KEEP(*(.text*)) *(.rodata*) }}\n'
                      ' /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }\n')
    elf = folder/'both.elf'
    subprocess.run([*args, '-nostdlib', '-Wl,--no-undefined', '-Wl,--entry=ci_begin',
                    '-Wl,--build-id=none', '-Wl,--script='+str(script), *objects, '-o', str(elf)], check=True)
    with elf.open('rb') as stream:
        obj = ELFFile(stream)
        assert obj.little_endian and obj.header['e_machine'] == 'EM_ARM'
        assert all(not s['sh_size'] or
                   s['sh_type'] not in ('SHT_REL', 'SHT_RELA') and
                   (not (s['sh_flags'] & 2) or s.name in ('.ipc', '.isp')) for s in obj.iter_sections())
        sizes = {}
        for section, base, code, entries in (('.ipc', TEST_BASE, ipc.code, ipc.entries),
                                               ('.isp', IMAGE, service, functions)):
            sec = obj.get_section_by_name(section)
            assert sec['sh_addr'] == base and sec['sh_flags'] == 6
            assert sec.data() == code and 0 < len(code) <= 4096, (section, len(code), sec.data_size)
            calls = {s.name:s['st_value'] for s in obj.get_section_by_name('.symtab').iter_symbols()
                     if s.name in entries and s['st_info']['type'] == 'STT_FUNC'}
            assert calls == entries and len(set(calls.values())) == len(entries)
            sizes[section[1:]] = dict(bytes=len(code), sha256=sha(code), entries=len(calls))
    return dict(images=sizes, combined_bytes=len(service)+len(ipc.code), private_state=5456+1784,
                shared_layout=False, interop=True, platform_bound=False, installable=False)

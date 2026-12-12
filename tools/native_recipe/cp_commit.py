"""Build source-pinned collector and real-Gamma execution adapters.

No parent admission or reader exclusion is invented here. The combined runtime
must wire nc_begin and the lifecycle at the proven native boundaries before
these fragments can be installed. There is no success-returning worker stub.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from .cp_pack import CP_BASE, CP_SHA256

CODE_VA = 0x127000
CODE_LIMIT = 0x127D00
STATE_VA = 0x111D80
STATE_BYTES = 256
MASK_STORE = 0x4DD01C
PREPARED_GATE = 0x89DA06
GAMMA_ENTRY = 0x42BE40


@dataclass(frozen=True)
class CommitImage:
    base: int
    code: bytes
    entries: dict[str, int]
    source_sha256: str
    assembly: dict[str, str]
    lifecycle_entries: dict[str, int]
    policy_entry: int


def build_commit(lifecycle, policy) -> CommitImage:
    from elftools.elf.elffile import ELFFile
    from tools.video_lut.clang_thumb import asm

    names = ('nl_pair_returned', 'nl_publish_banks')
    if any(not 0x126100 <= lifecycle.entries[n] < 0x127000 for n in names):
        raise ValueError('Lifecycle callbacks must belong to their assigned code window')
    if not 0x124C00 <= policy.entry < 0x125000:
        raise ValueError('Classifier must belong to its assigned code window')
    source = Path(__file__).with_suffix('.c')
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output(zig+['version'], text=True).strip() != '0.13.0':
        raise ValueError('Commit adapters require pinned Zig 0.13.0')
    with tempfile.TemporaryDirectory() as temporary:
        output, linker = Path(temporary)/'commit.elf', Path(temporary)/'commit.ld'
        linker.write_text(f'SECTIONS {{ . = {CODE_VA}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        defines = {'NR_CLASSIFY': policy.entry,
                   'NL_PAIR': lifecycle.entries['nl_pair_returned'],
                   'NL_PUBLISH': lifecycle.entries['nl_publish_banks']}
        subprocess.run(zig+['cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9',
            '-mthumb', '-mfloat-abi=soft', '-mfpu=none', '-fno-vectorize', '-fno-slp-vectorize',
            '-Oz', '-g', '-fno-lto', '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin',
            '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
            '-nostdlib', '-Wl,--no-undefined', '-Wl,--build-id=none', '-Wl,--entry=nc_begin',
            '-Wl,--script='+str(linker), *[f'-D{k}={v}u' for k,v in defines.items()],
            str(source), '-o', str(output)], check=True)
        with output.open('rb') as stream:
            elf = ELFFile(stream)
            section = elf.get_section_by_name('.code')
            code = bytearray(section.data())
            entries = {s.name: s['st_value'] & ~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                       if s.name.startswith('nc_') and s['st_info']['type'] == 'STT_FUNC'}
            if elf.header['e_machine'] != 'EM_ARM' or section['sh_addr'] != CODE_VA:
                raise ValueError('Commit architecture or address differs')
            if any(s['sh_flags'] & 2 and s['sh_size'] and s.name != '.code' for s in elf.iter_sections()):
                raise ValueError('Commit adapters have unowned runtime storage')
            if any(s['sh_type'] in ('SHT_REL','SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Commit adapters have unresolved relocations')

    sources = {}
    def append(name, instructions):
        while len(code) & 3:
            code.extend(b'\x00\xbf')
        at = CODE_VA + len(code)
        text = '\n'.join(instructions)
        entries[name], sources[name] = at, text
        code.extend(asm(text, at))

    def call(name):
        address = entries[name]
        return (f'bl {address}',)

    append('nc_mask_hook', (
        'push {r1-r3, r12, lr}', 'mrs r1, apsr', 'push {r1}',
        *call('nc_collector_mask'), 'pop {r1}', 'msr APSR_nzcvq, r1',
        'pop {r1-r3, r12, lr}', 'str.w r0, [r11, r1]', f'b.w {MASK_STORE+4}',
    ))
    append('nc_prepared_hook', (
        'push {r0-r3, r12, lr}', 'mov r0, r9', *call('nc_prepared_allowed'),
        'cmp r0, #0', 'beq hold', 'pop {r0-r3, r12, lr}',
        'ldrsb.w r3, [r3]', f'b.w {PREPARED_GATE+4}',
        'hold:', 'pop {r0-r3, r12, lr}', 'b.w 0x89dc7c',
    ))
    append('nc_original_gamma', (
        'push {r4-r7, lr}', 'add r7, sp, #12', f'b.w {GAMMA_ENTRY+4}',
    ))
    append('nc_gamma_builder', (
        'push {r0-r8, lr}', 'mov r2, r0', 'mov r0, r1', 'mov r1, r2',
        *call('nc_gamma_enter'), 'mov r6, sp', 'ldmia r6, {r0-r3}',
        *call('nc_original_gamma'), 'mov r8, r0',
        'ldr r0, [sp, #4]', 'ldr r1, [sp]', 'ldr r2, [sp, #8]', 'ldr r3, [sp, #12]',
        *call('nc_gamma_return'), 'str r8, [sp]', 'pop {r0-r8, pc}',
    ))
    if not code or CODE_VA + len(code) > CODE_LIMIT:
        raise ValueError(f'Commit adapters exceed assigned budget: {len(code)} bytes')
    return CommitImage(CODE_VA, bytes(code), entries, hashlib.sha256(source.read_bytes()).hexdigest(),
                       sources, {n:lifecycle.entries[n] for n in names}, policy.entry)


def commit_patches(cp: bytes, image: CommitImage) -> dict[int, bytes]:
    """Return bounded experimental fragments, without an activation capability.

    Missing admission/status/ownership wiring intentionally leaves collector
    readiness false. Never install these fragments alone into a camera image.
    """
    from tools.video_lut.clang_thumb import asm

    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP is required')
    if image.base != CODE_VA or image.base+len(image.code) > CODE_LIMIT:
        raise ValueError('Commit adapter allocation differs')
    if any(cp[STATE_VA-CP_BASE:STATE_VA-CP_BASE+STATE_BYTES]):
        raise ValueError('Commit state is not an independently vacant source range')
    result = {image.base-CP_BASE:image.code, STATE_VA-CP_BASE:bytes(STATE_BYTES)}
    hooks = (
        (MASK_STORE, 'str.w r0, [r11, r1]', 'nc_mask_hook'),
        (PREPARED_GATE, 'ldrsb.w r3, [r3]', 'nc_prepared_hook'),
        (GAMMA_ENTRY, 'push {r4-r7, lr}\nadd r7, sp, #12', 'nc_gamma_builder'),
    )
    for address, original, entry in hooks:
        expected = asm(original, address)
        if len(expected) != 4 or cp[address-CP_BASE:address-CP_BASE+4] != expected:
            raise ValueError(f'Native hook instruction differs at {address:08x}')
        result[address-CP_BASE] = asm(f'b.w {image.entries[entry]}', address)
    return result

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
PUBLICATION_CODE_LIMIT = 0x127F00
FRAME_CODE_LIMIT = 0x128000
STATE_VA = 0x111D80
STATE_BYTES = 256
MASK_STORE = 0x4DD01C
PREPARED_GATE = 0x89DA06
GAMMA_ENTRY = 0x42BE40
ALTERNATE_STORE = 0x4DDC3A
COLOUR_APPLY = 0x4DD3AC
GAMMA_APPLY = 0x4DD3B2
EVENT_FINISH = 0x4DD4BC


@dataclass(frozen=True)
class CommitImage:
    base: int
    code: bytes
    entries: dict[str, int]
    source_sha256: str
    assembly: dict[str, str]
    lifecycle_entries: dict[str, int]
    policy_entry: int
    publication_entries: dict[str, int] | None = None
    allocation_limit: int = CODE_LIMIT
    expanded_stage: int | None = None
    sd260_profile21: bool = False


def build_commit(lifecycle, policy, publication=None, *, frame_pool=None,
                 sd260_profile21=False) -> CommitImage:
    from elftools.elf.elffile import ELFFile
    from tools.video_lut.clang_thumb import asm

    if type(sd260_profile21) is not bool or (sd260_profile21 and (
            frame_pool is None or getattr(policy, 'sd260', False) is not True)):
        raise ValueError('Profile 21 policy requires a strict 2.60 classifier and frame storage')
    names = ('nl_pair_returned', 'nl_publish_banks')
    stage = None
    if frame_pool is not None:
        from .cp_memory import FRAME_CODE_VA, FRAME_CODE_BYTES
        stage = frame_pool.entries['nf_expanded_stage']
        available = frame_pool.entries['nf_snapshot_available']
        names += ('nl_publication_seal',)
        if (publication is None or not lifecycle.source_guard or frame_pool.base!=FRAME_CODE_VA or
                not 0<len(frame_pool.code)<=FRAME_CODE_BYTES or any(at&1 or not
                frame_pool.base<=at<frame_pool.base+len(frame_pool.code) for at in (stage,available))):
            raise ValueError('Frame staging requires owned code and source/publication guards')
    if publication is not None:
        names += ('nl_commit_retire',)
        from .cp_publication import FRAME_CODE_VA as pub_frame, FRAME_LIMIT as pub_end
        lo,hi=(pub_frame,pub_end) if frame_pool is not None else (0x125900,0x126000)
        if any(not lo <= publication.entries[n] < hi
               for n in ('np_write_try','np_write_end','np_cancel','np_publication_active',
                         'np_source_active')):
            raise ValueError('Publication callbacks must belong to their assigned code window')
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
        if publication is not None:
            defines.update(NL_RETIRE=lifecycle.entries['nl_commit_retire'],
                NP_WRITE=publication.entries['np_write_try'],
                NP_END=publication.entries['np_write_end'],
                NP_CANCEL=publication.entries['np_cancel'],
                NP_ACTIVE=publication.entries['np_publication_active'],
                NP_SOURCE=publication.entries['np_source_active'])
        if stage is not None:
            from .cp_absolute import CODE_START
            defines['NR_PROFILE_ENTRY'] = CODE_START
            if sd260_profile21:
                defines['NR_SD260_PROFILE21'] = 1
            defines['NF_STAGE'] = stage
            defines['NF_AVAILABLE'] = available
            defines['NL_SEAL'] = lifecycle.entries['nl_publication_seal']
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
    if publication is not None:
        append('nc_alternate_hook', (
            'push {r0-r3, r12, lr}', 'mrs r3, apsr', 'push {r3, r4}',
            'mov r0, r2', *call('nc_alternate_busy'), 'str r0, [sp, #16]',
            'ldr r1, [sp, #12]', 'orr.w r1, r1, r0, lsl #2', 'str r1, [sp, #12]',
            'pop {r3, r4}', 'msr APSR_nzcvq, r3', 'pop {r0-r3, r12, lr}',
            'str r1, [r6, r0]', 'movs r0, #4', f'b.w {ALTERNATE_STORE+4}',
        ))
        for name, original, component in (('nc_colour_apply',0x74C830,1),
                                           ('nc_gamma_apply',0xADB18C,2)):
            append(name, (
                'push {r0-r4, lr}', *call('nc_prepared_allowed'), 'cmp r0, #0',
                'beq held', 'ldmia sp, {r0-r3}', f'bl {original}', 'mov r4, r0',
                f'movs r0, #{component}', *call('nc_apply_return'), 'mov r0, r4',
                'add sp, #16', 'pop {r4, pc}',
                'held:', 'movs r0, #0', 'add sp, #16', 'pop {r4, pc}',
            ))
        append('nc_event_hook', (
            'push {r0-r3, r12, lr}', *call('nc_event_finish'),
            'pop {r0-r3, r12, lr}', 'b.w 0xb0a46e',
        ))
    limit=FRAME_CODE_LIMIT if stage is not None else PUBLICATION_CODE_LIMIT if publication is not None else CODE_LIMIT
    if not code or CODE_VA + len(code) > limit:
        raise ValueError(f'Commit adapters exceed assigned budget: {len(code)} bytes')
    return CommitImage(CODE_VA, bytes(code), entries, hashlib.sha256(source.read_bytes()).hexdigest(),
                       sources, {n:lifecycle.entries[n] for n in names}, policy.entry,
                       None if publication is None else dict(publication.entries),limit,stage,sd260_profile21)


def commit_patches(cp: bytes, image: CommitImage) -> dict[int, bytes]:
    """Return bounded experimental fragments, without an activation capability.

    Missing admission/status/ownership wiring intentionally leaves collector
    readiness false. Never install these fragments alone into a camera image.
    """
    from tools.video_lut.clang_thumb import asm

    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP is required')
    expected_limit=PUBLICATION_CODE_LIMIT if image.publication_entries is not None else CODE_LIMIT
    if image.expanded_stage is not None:
        if image.publication_entries is None or not 0x10E000 <= image.expanded_stage < 0x10F000:
            raise ValueError('Unbound frame storage callback')
        expected_limit=FRAME_CODE_LIMIT
    if image.base != CODE_VA or image.allocation_limit!=expected_limit or image.base+len(image.code) > expected_limit:
        raise ValueError('Commit adapter allocation differs')
    if any(cp[STATE_VA-CP_BASE:STATE_VA-CP_BASE+STATE_BYTES]):
        raise ValueError('Commit state is not an independently vacant source range')
    result = {image.base-CP_BASE:image.code, STATE_VA-CP_BASE:bytes(STATE_BYTES)}
    hooks = [
        (MASK_STORE, 'str.w r0, [r11, r1]', 'nc_mask_hook','b.w'),
        (PREPARED_GATE, 'ldrsb.w r3, [r3]', 'nc_prepared_hook','b.w'),
        (GAMMA_ENTRY, 'push {r4-r7, lr}\nadd r7, sp, #12', 'nc_gamma_builder','b.w'),
    ]
    if image.publication_entries is not None:
        hooks += [(ALTERNATE_STORE,'str r1, [r6, r0]\nmovs r0, #4','nc_alternate_hook','b.w'),
                  (COLOUR_APPLY,'bl 0x74c830','nc_colour_apply','bl'),
                  (GAMMA_APPLY,'bl 0xadb18c','nc_gamma_apply','bl'),
                  (EVENT_FINISH,'bl 0xb0a46e','nc_event_hook','bl')]
    for address, original, entry, branch in hooks:
        expected = asm(original, address)
        if len(expected) != 4 or cp[address-CP_BASE:address-CP_BASE+4] != expected:
            raise ValueError(f'Native hook instruction differs at {address:08x}')
        result[address-CP_BASE] = asm(f'{branch} {image.entries[entry]}', address)
    return result

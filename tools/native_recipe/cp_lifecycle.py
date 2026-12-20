"""Build actual dispatch/queue lifecycle hooks, without firmware or camera I/O.

The hooks close queue-epoch aliasing and observe re-entry through 4D76A0. They do
not freeze external source referents, attest recipe stages, install a collector
or issue a capability. Only the combined installer may enable these fragments.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from .cp_pack import CP_BASE, CP_SHA256

CODE_VA = 0x126100
CODE_BYTES = 0xF00
STATE_VA = 0x111D00
STATE_BYTES = 128
MAGIC = 0x314C524E
ENTRY_SITES = {0x4D76A0: 'nl_dispatch', 0x8C6F1A: 'nl_gamma_enqueue',
               0x74C42E: 'nl_colour_enqueue'}
QUEUE_SITES = {0x8C6F72: 'nl_gamma_queue', 0x74C486: 'nl_colour_queue'}
BANK_SITES = {0x8C6FE2: ('nl_gamma_bank', '207005eb6300'),
              0x74C4F0: ('nl_colour_bank', '287004eb6300')}
STATE_FIELDS = ('magic', 'serial', 'epoch', 'owner', 'request', 'dispatch_open',
                'gamma', 'colour', 'gamma_bank', 'colour_bank', 'failed', 'denied',
                'deferred_request', 'rejected_callbacks', 'recovery_pending', 'native_only', 'lock',
                'source_serial', 'source_lease', 'source_tick', 'source_pending_tick',
                'source_pending', 'source_phase', 'source_request', 'source_epoch',
                'source_committed', 'source_denied', 'source_pack_mode',
                'recovery_queued_epoch', 'source_aux', 'source_irq_open', 'source_collected')


@dataclass(frozen=True)
class LifecycleImage:
    base: int
    code: bytes
    entries: dict[str, int]
    source_sha256: str
    state: int = STATE_VA
    source_guard: bool = False
    bounded_start: bool = False


def build_lifecycle(base=CODE_VA, state=STATE_VA, *, source_guard=False, bounded_start=False):
    from elftools.elf.elffile import ELFFile
    if type(bounded_start) is not bool or (bounded_start and source_guard is not True):
        raise ValueError('Bounded startup requires the guarded source lifecycle')
    if base & 3 or state & 3 or base < CODE_VA or base >= CODE_VA+CODE_BYTES:
        raise ValueError('Lifecycle code/state alignment or dedicated code window differs')
    if state != STATE_VA:
        raise ValueError('Only independently reserved 128-byte external state is supported')
    source=Path(__file__).with_suffix('.c')
    zig=[sys.executable,'-m','ziglang']
    if subprocess.check_output(zig+['version'],text=True).strip()!='0.13.0':
        raise ValueError('Lifecycle requires Zig 0.13.0')
    with tempfile.TemporaryDirectory() as td:
        output=Path(td)/'lifecycle.elf'; linker=Path(td)/'lifecycle.ld'
        linker.write_text(f'SECTIONS {{ . = {base}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9',
            '-mthumb','-mfloat-abi=soft','-mfpu=none','-fno-vectorize','-fno-slp-vectorize',
            '-Oz','-g','-fno-lto','-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
            '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
            '-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none','-Wl,--entry=nl_dispatch',
            '-Wl,--script='+str(linker),'-DNL_STATE='+str(state),
            *(['-DNL_SOURCE_GUARD=1'] if source_guard else []),
            *(['-DNL_BOUNDED_START=1'] if bounded_start else []),
            str(source),'-o',str(output)],check=True)
        with output.open('rb') as stream:
            elf=ELFFile(stream); section=elf.get_section_by_name('.code'); code=section.data()
            entries={s.name:s['st_value']&~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                     if s.name.startswith('nl_') and s['st_info']['type']=='STT_FUNC'}
            if elf.header['e_machine']!='EM_ARM' or section['sh_addr']!=base or base+len(code)>CODE_VA+CODE_BYTES:
                raise ValueError(f'Lifecycle code exceeds dedicated window or architecture differs ({len(code)} bytes)')
            if any(s['sh_flags']&2 and s['sh_size'] and s.name!='.code' for s in elf.iter_sections()):
                raise ValueError('Lifecycle has unowned runtime storage')
            if any(s['sh_type'] in ('SHT_REL','SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Lifecycle has unresolved relocations')
    return LifecycleImage(base,code,entries,hashlib.sha256(source.read_bytes()).hexdigest(),state,source_guard,bounded_start)


def initial_state():
    return struct.pack('<I',MAGIC)+bytes(STATE_BYTES-4)


def prototype_patches(cp, image, *, experimental_parent_guard=False, experimental_source_guard=False):
    """Return probe fragments; the parent observer is an opt-in experiment.

    The parent observer preserves original dispatch on every path. It still
    lacks a proven collector/reader ownership and native recovery rearm, so
    cannot be enabled as a production patch. Default fragments do not include
    its entry hook. Admission in probes is explicitly recorded, not implicit
    proof of producer integration.
    """
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP is required')
    if any(cp[STATE_VA-CP_BASE:STATE_VA-CP_BASE+STATE_BYTES]):
        raise ValueError('Lifecycle state source is not vacant')
    if image.base<CODE_VA or image.base+len(image.code)>CODE_VA+CODE_BYTES or image.state!=STATE_VA:
        raise ValueError('Lifecycle code/state allocation differs')
    patches={image.base-CP_BASE:image.code, image.state-CP_BASE:initial_state()}
    if experimental_source_guard:
        if not image.source_guard or experimental_parent_guard:
            raise ValueError('Source experiment requires its own image and owns parent admission')
        if cp[0x4D6CB4-CP_BASE:0x4D6CB8-CP_BASE] != bytes.fromhex('f0b503af'):
            raise ValueError('Original source IRQ entry differs')
        if cp[0x4D71DC-CP_BASE:0x4D71E0-CP_BASE] != asm('bl 0x51013c',0x4D71DC):
            raise ValueError('Original initial-parent queue call differs')
        patches[0x4D6CB4-CP_BASE]=asm(f'b.w {image.entries["nl_source_irq"]}',0x4D6CB4)
        patches[0x4D71DC-CP_BASE]=asm(f'bl {image.entries["nl_source_queue_hook"]}',0x4D71DC)
    for at,name in ENTRY_SITES.items():
        if at == 0x4D76A0 and not experimental_parent_guard:
            continue
        if cp[at-CP_BASE:at-CP_BASE+4]!=bytes.fromhex('f0b503af'):
            raise ValueError('Original native entry prologue differs')
        patches[at-CP_BASE]=asm(f'b.w {image.entries[name]}',at)
    for at,name in QUEUE_SITES.items():
        expected=asm('bl 0x51013c',at)
        if cp[at-CP_BASE:at-CP_BASE+4]!=expected:
            raise ValueError('Original child queue call differs')
        patches[at-CP_BASE]=asm(f'bl {image.entries[name]}',at)
    for at,(name,expected) in BANK_SITES.items():
        if cp[at-CP_BASE:at-CP_BASE+6]!=bytes.fromhex(expected):
            raise ValueError('Native bank publication tail differs')
        patches[at-CP_BASE]=asm(f'b.w {image.entries[name]}\nnop',at)
    return patches

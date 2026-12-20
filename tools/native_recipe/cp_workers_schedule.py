"""Link source/parent adapters inside the audited code-page gap.

This is a bounded component builder. It does not emit a capability or certify
the remaining native recovery drain, complete parent, or reader exclusion.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from .cp_pack import CP_BASE, CP_SHA256

CODE_VA=0x1248D0
CODE_LIMIT=0x124C00


@dataclass(frozen=True)
class SourceAdapters:
    base:int
    code:bytes
    entries:dict[str,int]
    source_sha256:str
    bindings:dict[str,int]
    timer:object=None


def build_source_adapters(lifecycle,commit,publication,runtime,recovery=None,*,frame_pool=None):
    """Bind real image entries, validating both neighboring allocations."""
    from elftools.elf.elffile import ELFFile
    if not lifecycle.source_guard:
        raise ValueError('Source adapters require the optional source lifecycle')
    if runtime.base!=0x124000 or runtime.base+len(runtime.code)>CODE_VA:
        raise ValueError('Runtime overlaps the reserved source-adapter gap')
    if not 0x127000<=commit.entries['nc_begin']<0x128000:
        raise ValueError('Begin callback is outside the collector allocation')
    definitions={
        'NL_SOURCE_TRY':lifecycle.entries['nl_source_try'],
        'NL_REJECTED_END':lifecycle.entries['nl_source_rejected_end'],
        'NL_COLLECTOR_END':lifecycle.entries['nl_source_collector_end'],
        'NL_ADMIT_MODE':lifecycle.entries['nl_admit_mode'],
        'NL_CANCEL':lifecycle.entries['nl_cancel'],
        'NL_QUEUE_HOOK':lifecycle.entries['nl_source_queue_hook'],
        'NL_AUX_QUEUE':lifecycle.entries['nl_aux_queue'],
        'NL_DRAINED':lifecycle.entries['nl_source_drained'],
        'NL_QUIESCENT':lifecycle.entries['nl_source_quiescent'],
        'NP_SOURCE_TRY':publication.entries['np_source_try'],
        'NP_SOURCE_END':publication.entries['np_source_end'],
        'NP_SOURCE_ACTIVE':publication.entries['np_source_active'],
        'NC_BEGIN':commit.entries['nc_begin'],
        'NQ_PUMP':recovery.entries['nq_pump'] if recovery else 0x124D70,
    }
    if frame_pool is not None:
        from .cp_frame_pool import CODE_VA as frame_base, CODE_LIMIT as frame_limit
        entry=frame_pool.entries.get('nf_admission_ready',0)
        if (entry&1 or not frame_base==frame_pool.base<=entry<frame_base+len(frame_pool.code)<=frame_limit):
            raise ValueError('Frame admission callback allocation differs')
        definitions['NF_READY']=entry
        if lifecycle.bounded_start:
            definitions['NS_COLD_ADMISSION']=1
    if any(not 0x126100<=v<0x127000 for k,v in definitions.items() if k.startswith('NL_')):
        raise ValueError('Lifecycle callback allocation differs')
    from .cp_publication import CODE_VA as pub_default, FRAME_CODE_VA, CODE_LIMIT as pub_limit
    pub_base=FRAME_CODE_VA if frame_pool is not None else pub_default
    if frame_pool is not None:
        from .cp_publication import FRAME_LIMIT as pub_limit
    if publication.base!=pub_base or any(not pub_base<=v<pub_base+len(publication.code)<=pub_limit
                                        for k,v in definitions.items() if k.startswith('NP_')):
        raise ValueError('Publication callback allocation differs')
    if not 0x124D70<=definitions['NQ_PUMP']<0x125000:
        raise ValueError('Recovery callback allocation differs')
    source=Path(__file__).with_suffix('.c')
    zig=[sys.executable,'-m','ziglang']
    if subprocess.check_output(zig+['version'],text=True).strip()!='0.13.0':
        raise ValueError('Source adapters require Zig 0.13.0')
    with tempfile.TemporaryDirectory() as temporary:
        output=Path(temporary)/'source.elf';linker=Path(temporary)/'source.ld'
        linker.write_text(f'SECTIONS {{ . = {CODE_VA}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9',
            '-mthumb','-mfloat-abi=soft','-mfpu=none','-fno-vectorize','-fno-slp-vectorize',
            '-Oz','-g','-fno-lto','-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
            '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
            '-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none','-Wl,--entry=ns_irq',
            '-Wl,--script='+str(linker),*[f'-D{k}={v}u' for k,v in definitions.items()],
            str(source),'-o',str(output)],check=True)
        with output.open('rb') as stream:
            elf=ELFFile(stream);section=elf.get_section_by_name('.code');code=section.data()
            entries={s.name:s['st_value']&~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                     if s.name.startswith('ns_') and s['st_info']['type']=='STT_FUNC'}
            if elf.header['e_machine']!='EM_ARM' or section['sh_addr']!=CODE_VA or CODE_VA+len(code)>CODE_LIMIT:
                raise ValueError(f'Source adapters exceed the reserved gap: {len(code)} bytes')
            if any(s['sh_flags']&2 and s['sh_size'] and s.name!='.code' for s in elf.iter_sections()):
                raise ValueError('Source adapters have unowned runtime storage')
            if any(s['sh_type'] in ('SHT_REL','SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Source adapters have unresolved relocations')
    return SourceAdapters(CODE_VA,code,entries,hashlib.sha256(source.read_bytes()).hexdigest(),definitions)


def source_adapter_patches(cp,image):
    """Experimental fragments: no firmware output or activation capability."""
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP required')
    if image.base!=CODE_VA or image.base+len(image.code)>CODE_LIMIT:
        raise ValueError('Source adapter allocation differs')
    if cp[0x4D6CB4-CP_BASE:0x4D6CB8-CP_BASE]!=bytes.fromhex('f0b503af'):
        raise ValueError('Original source IRQ prologue differs')
    if cp[0x4D9C9E-CP_BASE:0x4D9CA2-CP_BASE]!=asm('movw r4,#0x19ac',0x4D9C9E):
        raise ValueError('Original post-vector instruction differs')
    if cp[0x4D71DC-CP_BASE:0x4D71E0-CP_BASE]!=asm('bl 0x51013c',0x4D71DC):
        raise ValueError('Original initial-parent queue call differs')
    aux={}
    if image.timer is not None:
        from .cp_workers_timer import timer_patches
        aux.update(timer_patches(cp,image.timer))
    for site in (0x4D71FA,0x4D7228,0x4D7258,0x4D7286,0x4D72A4):
        if cp[site-CP_BASE:site+4-CP_BASE]!=asm('bl 0x51013c',site):
            raise ValueError('Original companion queue call differs')
        aux[site-CP_BASE]=asm(f'bl {image.bindings["NL_AUX_QUEUE"]}',site)
    return {image.base-CP_BASE:image.code, **aux,
            0x4D6CB4-CP_BASE:asm(f'b.w {image.entries["ns_irq"]}',0x4D6CB4),
            0x4D71DC-CP_BASE:asm(f'bl {image.bindings["NL_QUEUE_HOOK"]}',0x4D71DC),
            0x4D9C9E-CP_BASE:asm(f'b.w {image.entries["ns_begin_hook"]}',0x4D9C9E)}


def build_schedule_images(*,frame_pool=None,sd260=False,sd260_profile21=False):
    """Resolve the publication-return cycle and verify the final bindings."""
    from types import SimpleNamespace
    from .cp_lifecycle import build_lifecycle
    from .cp_runtime import build_runtime
    from .cp_policy import build_policy
    from .cp_commit import build_commit
    from .cp_publication import build_publication
    from .cp_workers_recovery import build_recovery
    if type(sd260_profile21) is not bool or (sd260_profile21 and (sd260 is not True or frame_pool is None)):
        raise ValueError('Profile 21 policy requires a frame-linked 2.60 runtime')
    lifecycle=build_lifecycle(source_guard=True, bounded_start=sd260)
    runtime=build_runtime(immutable=frame_pool is not None,sd260=sd260)
    policy=build_policy(runtime.entries['nr_validate_pack'],sd260=sd260)
    preliminary=build_publication(frame_pool=frame_pool)
    first_commit=build_commit(lifecycle,policy,preliminary,frame_pool=frame_pool,
                              sd260_profile21=sd260_profile21)
    first_source=build_source_adapters(lifecycle,first_commit,preliminary,runtime,frame_pool=frame_pool)
    first_recovery=build_recovery(lifecycle,first_commit,policy,first_source)
    first_source=build_source_adapters(lifecycle,first_commit,preliminary,runtime,first_recovery,
                                      frame_pool=frame_pool)
    # Replacing the placeholder pump address can change a Thumb immediate
    # encoding, shifting ns_commit_begin. Bind recovery to the linked source.
    first_recovery=build_recovery(lifecycle,first_commit,policy,first_source)
    publication=build_publication(collector_return=first_source.entries['ns_collector_return'],
                                  post_return=first_source.entries.get('ns_post_return'),
                                  frame_pool=frame_pool)
    commit=build_commit(lifecycle,policy,publication,frame_pool=frame_pool,
                        sd260_profile21=sd260_profile21)
    recovery=build_recovery(lifecycle,commit,policy,first_source)
    source=build_source_adapters(lifecycle,commit,publication,runtime,recovery,frame_pool=frame_pool)
    if (source!=first_source or recovery!=first_recovery
            or source.bindings['NQ_PUMP']!=recovery.entries['nq_pump']):
        raise ValueError('Source/publication callback entries did not stabilize')
    timer=None
    if frame_pool is not None:
        from dataclasses import replace
        from .cp_workers_timer import build_timer
        timer=build_timer(lifecycle)
        source=replace(source,timer=timer)
    return SimpleNamespace(lifecycle=lifecycle,runtime=runtime,policy=policy,
                           publication=publication,commit=commit,source=source,recovery=recovery,timer=timer)

"""Bind the bounded real-queue recovery coordinator inside its audited gap.

These fragments do not emit firmware or authorize installation. In particular,
shared expanded-LUT ownership and all-reader exclusion remain separate gates.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

CODE_VA=0x124D70
CODE_LIMIT=0x125000

@dataclass(frozen=True)
class RecoveryImage:
    base:int
    code:bytes
    entries:dict[str,int]
    source_sha256:str
    bindings:dict[str,int]

def build_recovery(lifecycle,commit,policy,source_adapter):
    from elftools.elf.elffile import ELFFile
    if not lifecycle.source_guard:
        raise ValueError('Recovery requires source ownership')
    if policy.base!=0x124C00 or policy.base+len(policy.code)>CODE_VA:
        raise ValueError('Policy overlaps the reserved recovery gap')
    definitions={
        'NC_READY':commit.entries['nc_generation_ready'],
        'NC_DISCARD':commit.entries['nc_discard'],
        'NL_REARM':lifecycle.entries['nl_source_rearm'],
        'NL_DISPATCH_END':lifecycle.entries['nl_dispatch_end'],
        'NS_QUIESCENT':source_adapter.entries['ns_recovery_quiescent'],
        'NS_COMMIT_BEGIN':source_adapter.entries['ns_commit_begin'],
    }
    if (commit.base!=0x127000 or
        any(not commit.base<=v<commit.base+len(commit.code)<=0x128000
            for k,v in definitions.items() if k.startswith('NC_'))):
        raise ValueError('Recovery commit callback allocation differs')
    if any(not 0x126100<=v<0x127000 for k,v in definitions.items() if k.startswith('NL_')):
        raise ValueError('Recovery lifecycle callback allocation differs')
    if any(not 0x1248D0<=v<0x124C00 for k,v in definitions.items() if k.startswith('NS_')):
        raise ValueError('Recovery source callback allocation differs')
    source=Path(__file__).with_suffix('.c')
    zig=[sys.executable,'-m','ziglang']
    if subprocess.check_output(zig+['version'],text=True).strip()!='0.13.0':
        raise ValueError('Recovery coordinator require Zig 0.13.0')
    with tempfile.TemporaryDirectory() as temporary:
        output=Path(temporary)/'recovery.elf';linker=Path(temporary)/'recovery.ld'
        linker.write_text(f'SECTIONS {{ . = {CODE_VA}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9',
            '-mthumb','-mfloat-abi=soft','-mfpu=none','-fno-vectorize','-fno-slp-vectorize',
            '-Oz','-g','-fno-lto','-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
            '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
            '-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none','-Wl,--entry=nq_pump',
            '-Wl,--script='+str(linker),*[f'-D{k}={v}u' for k,v in definitions.items()],
            str(source),'-o',str(output)],check=True)
        with output.open('rb') as stream:
            elf=ELFFile(stream);section=elf.get_section_by_name('.code');code=section.data()
            entries={s.name:s['st_value']&~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                     if s.name.startswith('nq_') and s['st_info']['type']=='STT_FUNC'}
            if elf.header['e_machine']!='EM_ARM' or section['sh_addr']!=CODE_VA or CODE_VA+len(code)>CODE_LIMIT:
                raise ValueError(f'Recovery coordinator exceed the reserved gap: {len(code)} bytes')
            if any(s['sh_flags']&2 and s['sh_size'] and s.name!='.code' for s in elf.iter_sections()):
                raise ValueError('Recovery coordinator have unowned runtime storage')
            if any(s['sh_type'] in ('SHT_REL','SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Recovery coordinator have unresolved relocations')
    return RecoveryImage(CODE_VA,code,entries,hashlib.sha256(source.read_bytes()).hexdigest(),definitions)

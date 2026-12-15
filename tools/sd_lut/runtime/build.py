"""Build the bounded memory core and the position-relative AArch64 worker."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
from elftools.elf.elffile import ELFFile

SOURCE = Path(__file__).resolve().parent
ENTRY = 0x3e96000
END = 0x3e9e000
STARTUP_STATE = 0x98a1f00
STARTUP_STATE_SIZE = 256

def build(output):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    zig = [sys.executable, '-m', 'ziglang']
    version = subprocess.check_output(zig+['version'], text=True).strip()
    if version != '0.13.0':
        raise ValueError('This release pins Zig 0.13.0')
    elf = output/'sync-worker.elf'
    subprocess.run(zig+['cc', '-target', 'aarch64-linux-gnu', '-Oz', '-g', '-fno-lto',
        '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-mno-outline-atomics',
        '-fno-unwind-tables', '-fno-asynchronous-unwind-tables', '-nostdlib', '-static',
        '-Wl,--script='+str(SOURCE/'link.ld'), '-Wl,--entry=a7cr_sync_entry',
        '-Wl,--no-undefined', '-Wl,--build-id=none', '-o', str(elf), str(SOURCE/'sync_worker.c'),
        str(SOURCE/'sync_factory.c'), str(SOURCE/'languages.c')], check=True)
    with elf.open('rb') as stream:
        e = ELFFile(stream)
        section = e.get_section_by_name('.code')
        code = section.data()
        assert e.header['e_machine'] == 'EM_AARCH64' and e.header['e_entry'] == ENTRY
        assert section['sh_addr'] == ENTRY and 0 < len(code) <= END-ENTRY
        assert all(s.name == '.code' or not s['sh_flags'] & 2 or not s['sh_size'] for s in e.iter_sections())
        assert all(s['sh_type'] not in ('SHT_RELA', 'SHT_REL') or not s['sh_size'] for s in e.iter_sections())
        symbols={s.name:hex(s['st_value']) for s in e.get_section_by_name('.symtab').iter_symbols()
                 if s.name in ['a7cr_sync_entry','a7cr_sync_start','a7cr_languages','a7cr_once','a7cr_startup_state']}
        assert len(symbols)==5 and int(symbols['a7cr_languages'],16)+68*42<=END
        assert int(symbols['a7cr_once'],16)==int(symbols['a7cr_startup_state'],16)==STARTUP_STATE
    (output/'sync-worker.bin').write_bytes(code)
    suffix = '.dll' if sys.platform == 'win32' else '.dylib' if sys.platform == 'darwin' else '.so'
    library = output/('sync-core'+suffix)
    subprocess.run(zig+['cc', '-O2', '-shared', '-fPIC', '-ffreestanding', '-fno-builtin',
        '-o', str(library), str(SOURCE/'sync_core.c')], check=True)
    report = {'compiler':'zig '+version, 'host':platform.system(), 'machine':platform.machine(),
        'entry':hex(ENTRY), 'cave_end':hex(END), 'code_bytes':len(code),
        'code_sha256':hashlib.sha256(code).hexdigest(), 'symbols':symbols, 'camera_io':False,
        'native_transaction':{'journal_version':3,'targets':71,'cp_snapshot_offset':0x8000,
                              'cp_snapshot_bytes':0x13280,'pack_offset':0xa000,'pack_bytes':0x11280,
                              'capability_offset':0x1b300,'capability_bytes':64,
                              'native_contracts':[1,2,3],
                              'accepted_v8_revisions_by_capability':{'1':[1], '2':[2], '3':[2,3]},
                              'capability_package_contract_must_match':False,
                              'exact_match_exceptions':[{'capability':3,'package':2}],
                              'absolute_capability_legacy_input_clears_entire_pack':True,
                              'requires_independent_complete_consumer_installation':True,
                              'consumer_installation_proven_by_this_build':False,
                              'diagnostic_schema':3,'runtime_activation_verified':False},
        'startup_state':{'address':hex(STARTUP_STATE),'bytes':STARTUP_STATE_SIZE,
                         'allocation':'2.52 explicit RW PT_LOAD zero-filled extension'},
        'sources':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
                   [SOURCE/name for name in ['sync_core.c','sync_native.c','sync_native_pack.c','sync_worker.c','sync_factory.c','languages.c','link.ld']]}}
    (output/'build.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    return elf, library, report

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.output)[2], indent=2))

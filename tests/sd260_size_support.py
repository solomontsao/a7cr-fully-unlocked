"""Build the complete colour application in one bounded offline ELF.

No firmware is produced. Absolute laboratory bindings are explicit and
separate from the existing worker platform services. All application text
and constant data must be in .code; no additional allocated section is
accepted. The old flat-language oracle page is inaccessible to the CPU.
"""
import json
import subprocess
import sys

from elftools.elf.elffile import ELFFile
import pytest

from sd260_compact_support import (Compact, BoundTransport, paths, NAMES, PROBE,
                                   LINK_STORAGE, CELL, ACQUIRE, CAPTURE, BUFFER)
from sd260_session import sha
from tools.sd_lut.runtime.build import SOURCE, ENTRY, END, STARTUP_STATE
from tools.sd_lut.runtime.emulate import elf_code
from tools.sd_lut.runtime import sd260_compact, sd260_size
from tools.native_recipe.colour_transport_compact import transport_source


ENTRIES = ('a7cr_sync_entry','a7cr_sync_start','guard_worker','guarded_callback',
           'sd260_guard_cancel','sd260_guard_claim','ho_run','ho_publish',
           'sd260_compact_path','ct_init','ct_tick','ct_stop','ct_bind','ct_out','ct_in')


def build(folder, *, optimized=True, lto=False):
    """Return (ELF path, report) for all 15 retained application entries.

    optimized=False compiles the prior compact worker and transport, under
    otherwise identical flags and layout, for the size and behavior oracle.
    """
    if type(optimized) is not bool or type(lto) is not bool:
        raise TypeError('optimized and lto must be booleans')
    folder.mkdir(parents=True, exist_ok=True)
    stem=('size' if optimized else 'baseline')+('-lto' if lto else '-plain')
    worker, transport = folder/(stem+'.c'), folder/(stem+'-transport.c')
    worker.write_text(sd260_size.worker_source() if optimized else sd260_compact.worker_source())
    native=SOURCE.parents[1]/'native_recipe'
    transport.write_text(transport_source() if optimized else (native/'colour_transport.c').read_text())
    script=folder/(stem+'.ld')
    script.write_text((SOURCE/'link.ld').read_text()+
        f'\nsd260_guard_cell = {CELL};\nlab_acquire = {ACQUIRE};\nlab_capture = {CAPTURE};\n'
        f'a7cr_languages = {NAMES};\n')
    elf=folder/(stem+'.elf')
    zig=[sys.executable,'-m','ziglang']
    assert subprocess.check_output(zig+['version'],text=True).strip()=='0.13.0'
    inputs=[worker,SOURCE/'sync_factory.c',native/'colour_handoff.c',transport]
    flags=['-DA7CR_SD260=1','-DCOLOUR_EMULATION=1','-DHANDOFF_AP','-DCT_AP',
        '-target','aarch64-linux-gnu','-Oz','-g','-flto' if lto else '-fno-lto',
        '-fno-vectorize','-fno-slp-vectorize','-fstack-size-section',
        '-I',str(SOURCE),'-I',str(native),'-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
        '-fno-stack-protector','-mno-outline-atomics','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
        '-ffunction-sections','-fdata-sections','-Wl,--gc-sections',
        *['-Wl,-u,'+name for name in ENTRIES],'-nostdlib','-static',
        '-Wl,--script='+str(script),'-Wl,--entry=a7cr_sync_entry','-Wl,--no-undefined',
        '-Wl,--build-id=none']
    subprocess.run(zig+['cc',*flags,'-o',str(elf),*[str(p) for p in inputs]],check=True)
    with elf.open('rb') as stream:
        e=ELFFile(stream)
        assert e.header['e_machine']=='EM_AARCH64' and e.little_endian
        sections=[dict(name=s.name,address=s['sh_addr'],bytes=s['sh_size'],
                       flags=s['sh_flags'],kind=s['sh_type']) for s in e.iter_sections()]
        assert all(s['name']=='.code' or not (s['flags']&2 and s['bytes']) for s in sections)
        assert all(s['kind'] not in ('SHT_RELA','SHT_REL') or not s['bytes'] for s in sections)
        symbols=list(e.get_section_by_name('.symtab').iter_symbols())
        assert all(s['st_shndx']!='SHN_UNDEF' or not s.name for s in symbols)
        objects={s.name:s['st_size'] for s in symbols if s['st_info']['type']=='STT_OBJECT' and s['st_size']}
        absolute={s.name:hex(s['st_value']) for s in symbols
                  if s['st_shndx']=='SHN_ABS' and s['st_info']['type']!='STT_FILE'}
        segments=[dict(kind=s['p_type'],address=s['p_vaddr'],file_bytes=s['p_filesz'],
                       memory_bytes=s['p_memsz'],flags=s['p_flags']) for s in e.iter_segments()]
        types={}
        for unit in e.get_dwarf_info().iter_CUs():
            for die in unit.iter_DIEs():
                name=die.attributes.get('DW_AT_name')
                size=die.attributes.get('DW_AT_byte_size')
                if die.tag=='DW_TAG_structure_type' and name and size and name.value in (b'Context',b'CompactContext'):
                    types[name.value.decode()]=size.value
        frames=[]
        names={s['st_value']:s.name for s in symbols if s['st_info']['type']=='STT_FUNC'}
        for s in e.iter_sections():
            if s.name!='.stack_sizes':
                continue
            data=s.data();at=0
            while at<len(data):
                address=int.from_bytes(data[at:at+8],'little');at+=8
                size=shift=0
                while True:
                    part=data[at];at+=1;size|=(part&127)<<shift;shift+=7
                    if part<128:
                        break
                frames.append(dict(function=names.get(address,hex(address)),bytes=size))
    entry,at,code,symbols=elf_code(elf)
    assert entry==at==ENTRY and all(at<=symbols[n]<at+len(code) for n in ENTRIES)
    assert symbols['a7cr_startup_state']==symbols['a7cr_once']==STARTUP_STATE
    assert symbols['a7cr_languages']==NAMES
    dependencies=[SOURCE/n for n in ('sync_worker.c','sync_core.c','sync_native.c','sync_native_pack.c',
        'sync_factory.c','sd260_guard.c','sd260_guard.h','sd260_guard.py','sd260_compact.c',
        'sd260_compact.py','languages.c','link.ld')]
    dependencies += [native/n for n in ('colour_handoff.c','colour_handoff.h','colour_transport.c','colour_transport.h')]
    dependencies += [SOURCE/'sd260_size.py',native/'colour_transport_compact.py']
    report_flags=[flag.replace(str(script),'${BUILD}/'+script.name)
                     .replace(str(SOURCE.parents[2]),'${REPO}') for flag in flags]
    report=dict(code_bytes=len(code),margin=END-ENTRY-len(code),sha256=sha(code),
        compiler='zig 0.13.0',optimized=optimized,lto=lto,flags=report_flags,retained_entries=list(ENTRIES),
        generated_worker_sha256=sha(worker.read_bytes()),generated_transport_sha256=sha(transport.read_bytes()),
        sources={str(p.relative_to(SOURCE.parents[2])):sha(p.read_bytes()) for p in dependencies},
        allocated_sections=[s for s in sections if s['flags']&2 and s['bytes']],
        elf_segments=segments,elf_is_offline_container=True,runtime_payload_section='.code',
        static_objects=objects,absolute_symbols=absolute,static_stack_frames=frames,
        dwarf_struct_bytes=types,
        extra_allocated_bytes=0,bss_bytes=0,external_guard_bytes=32,external_context_bytes=8448,
        external_transport_state_bytes=2724,external_startup_state_bytes=256,
        configured_worker_stack_bytes=0x40000,platform_service_stack_bound=None,
        application_workspace=dict(max_file_bytes=33554432,context_bytes=types.get('Context'),
            mmap_request_bytes=33554432+types['Context'] if 'Context' in types else None,
            mmap_page_bytes=(33554432+types['Context']+4095)&~4095 if 'Context' in types else None),
        transport_caller_buffers=dict(identity_bytes=12,data_frame_bytes=256,ack_bytes=32,
            immutable_offer_bytes=2688,offer_reuses_publisher_context=True,
            input_output_reuse_requires_serialized_lifetime=True,
            platform_queue_bytes=None,platform_alignment_overhead=None),
        laboratory_mapped_storage=dict(guard_page_bytes=4096,context_pages_bytes=12288,
            transport_arena_bytes=65536,transport_frame_bytes=256,transport_key_bytes=12,
            alternate_offer_fixture_bytes=2688,service_stub_page_bytes=4096,
            language_oracle_accessible=False,these_are_not_camera_allocations=True),
        platform_services=dict(acquire='laboratory only',capture='laboratory only',
            guard_lifetime='host-owned',transport_io='caller supplied; no camera binding',
            transport_clock='caller supplied; no camera binding',
            existing_worker_sd_and_syscalls='emulated at inherited addresses',
            pthreads_and_dlsym='emulated; callback and factory execute target instructions'),
        camera_bindings_verified=False,installable=False)
    (folder/(stem+'.json')).write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    return elf,report


@pytest.fixture(scope='module')
def size_pair(tmp_path_factory):
    folder=tmp_path_factory.mktemp('size-complete')
    return build(folder),build(folder,optimized=False)

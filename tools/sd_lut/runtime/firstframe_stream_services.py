"""Read-only evidence about three conventional file/media service libraries.

The optional extractor examines only the supplied AArch64 application ELF,
the named shared-library files and exported file service entry points.
No code from those inputs is loaded or executed. The portable public check
uses the pinned result without optional dependencies or source images.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import sys

ROOT=Path(__file__).resolve().parents[3]
ARCHIVE=ROOT/'docs/validation/sd260-firstframe/stream-services.json'
LIB={
    'libInfraFsys.so':'33451a884b65f946ac8aca44b620cd3cec677d05752c52f2ff0e212a01824bfa',
    'libInfraInterchipDatatrans.so':'f110314281585f5be5d6315c0905e7d8adb878652433c84b6ca33bae7dda3367',
    'libInfraMediaMount.so':'90571d016f5f80b4c8cb4d9ff80c7600d19e0199a1ab7cfa6e9ee5d79587f612',
}
SERVICE='libInfraFsys.so'
AP='appFw.so'
CANCEL=('Fsys_SetCancelFlag','Fsys_ClearCancelFlag')
CANDIDATES=('Fsys_Close','Fsys_GetDeviceInfo','Fsys_GetDriveInfo','Fsys_GetDriveLetter',
            'Fsys_Open','Fsys_Read','Fsys_ReadAsync',*CANCEL)
SOURCE=('studio-211','archive-253','archive-270')
PIN='ffafc0114350bdfb4ff1665c956d847e642464d95273b963d07cc8300cc3a2a8'


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':')).encode('ascii')


def digest(x):
    return sha256(x).hexdigest()


def read_services(path):
    """Read /lib files only. No mounting, external command or linked module."""
    paths={'/lib/'+n:n for n in (*LIB,AP)}
    if path.is_dir():
        out={}
        for name in paths.values():
            f=path/name
            require(f.is_file() and not f.is_symlink(),'Missing shared library')
            out[name]=f.read_bytes()
        return out
    import stat
    sys.path.insert(0,str(ROOT/'engine/vendor'))
    try:
        from fwtool.archive.ext2 import readExt2
    finally:
        del sys.path[0]
    out={}
    with path.open('rb') as fp:
        for item in readExt2(fp):
            if item.path in paths:
                name=paths[item.path]
                require(name not in out and stat.S_ISREG(item.mode) and
                        0 < item.size < 128*1024*1024,'Unexpected archive entry')
                out[name]=b''.join(iter(lambda:item.contents.read(65536),b''))
                require(len(out[name])==item.size,'File length mismatch')
    require(set(out)==set(paths.values()),'Missing file-service evidence')
    return out


def dynamic(blob):
    from elftools.elf.elffile import ELFFile
    elf=ELFFile(BytesIO(blob))
    require(elf.little_endian and elf['e_machine']=='EM_AARCH64','AArch64 expected')
    symbols=elf.get_section_by_name('.dynsym')
    require(symbols is not None,'Missing dynamic symbols')
    return elf,symbols


def survey(raw):
    """A bounded two-path check, specialized to the exact pinned library."""
    from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
    require(digest(raw)==LIB[SERVICE],'Unrecognized service build')
    elf,syms=dynamic(raw)
    exports={s.name:s for s in syms.iter_symbols() if s['st_shndx']!='SHN_UNDEF'
             and s['st_info']['type']=='STT_FUNC' and s['st_info']['bind']=='STB_GLOBAL'
             and s['st_other']['visibility']=='STV_DEFAULT'}
    des=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
    text=elf.get_section_by_name('.text')
    data=text.data()
    first=text['sh_addr']
    calls=elf.get_section_by_name('.rela.plt')
    imports=elf.get_section(calls['sh_link'])
    plt=elf.get_section_by_name('.plt')
    names={plt['sh_addr']+32+i*16:imports.get_symbol(item['r_info_sym']).name
           for i,item in enumerate(calls.iter_relocations())}

    def code(start,n):
        require(start%4==0 and n%4==0 and 0< n<=1024 and
                0<=start-first<=len(data)-n,'Incomplete routine')
        rows=list(des.disasm(data[start-first:start-first+n],start))
        require(len(rows)*4==n,'Disassembly incomplete')
        return rows

    def target(ins):
        return int(ins.op_str.split('#')[-1],0)

    def exported(name):
        sym=exports[name]
        return code(sym['st_value'],sym['st_size'])

    def service_calls(name):
        return [names[target(i)] for i in exported(name)
                if i.mnemonic in ('b','bl') and target(i) in names]

    entries={}
    for name in CANCEL:
        rows=exported(name)
        require([i.mnemonic for i in rows]==['adrp','mov','add','b'] and
                [i.op_str.split(',')[0] for i in rows[:3]]==['x0','w1','x0'],
                'Changed cancellation wrapper')
        entries[name]=target(rows[-1])
    require(len(set(entries.values()))==1,'Different service routines')

    def follow(start,bit):
        pc=start
        writes=[]
        trace=[]
        choices=0
        result=None
        # Only two normal return paths in this fixed build. Assume each
        # logging helper returns to its caller, never assume its return value.
        for _ in range(96):
            ins=code(pc,4)[0]
            op=ins.mnemonic
            pc+=4
            if op=='ret':
                require(choices==1 and result is not None,'Undefined result')
                return dict(branch_bit=bit,return_u32=f'0x{result:08x}',
                            services=trace,nonstack_stores=writes)
            if op=='bl':
                site=names.get(target(ins))
                require(site in ('fsysDepTrace_Printf','fsysDepLog_FuncIn','fsysDepLog_FuncOut'),
                        'Non-logging call')
                trace.append(site)
                result=None
            elif op=='tbnz':
                require(ins.op_str.startswith('w0, #0,'),'Unexpected condition')
                choices+=1
                if bit: pc=target(ins)
            elif op=='b':
                pc=target(ins)
            elif op.startswith('st'):
                if '[sp,' not in ins.op_str:
                    writes.append(op)
            elif op=='mov' and ins.op_str.startswith('w0, #'):
                result=target(ins)
            elif op=='movk' and ins.op_str.startswith('w0,'):
                require(result is not None and ins.op_str=='w0, #0x8000, lsl #16',
                        'Unexpected return construction')
                result=(result & 65535) | 0x80000000
            else:
                require(op in ('mov','adrp','add','cmp','uxth','csinc','ldr','ldrh','ldp','movk'),
                        'Unexpected instruction')
                if ins.op_str.split(',')[0] in ('x0','w0') and op!='cmp':
                    result=None
        raise ValueError('Missing normal return')

    read=service_calls('Fsys_Read')
    lock=service_calls('fsysDep_LockDevice')
    async_queue=service_calls('fsysDepAsync_DriveQueueRequest')
    # Static call sites only. No assumption about the selected backend,
    # branch frequency, mutex contention or close duration.
    indirect={name:sum(ins.mnemonic=='blr' for ins in exported(name))
              for name in ('Fsys_Open','Fsys_Read','Fsys_Close','Fsys_ReadAsync')}
    return dict(exported=sorted(set(exports)&set(CANDIDATES)),
                indirect_call_sites=indirect,async_queue_has_mutex='pthread_mutex_lock' in async_queue,
                async_queue_allocates='mcmn_mem_malloc' in async_queue,
                synchronous_read_calls_trylock='fsysDep_TryLockDevice' in read,
                shared_flag_body=True,wrapped_args_replaced=True,
                flag_paths=[follow(entries[CANCEL[0]],bit) for bit in (0,1)],
                synchronous_read_has_device_lock='fsysDep_LockDevice' in read,
                device_lock_calls_mutex='pthread_mutex_lock' in lock,
                asynchronous_read_has_drive_queue='fsysDepAsync_DriveQueueRequest'
                    in service_calls('Fsys_ReadAsync'))


def extract(paths):
    results={}
    reference=None
    for source,path in zip(SOURCE,paths,strict=True):
        blobs=read_services(path)
        services={k:blobs[k] for k in LIB}
        hashes={k:digest(data) for k,data in services.items()}
        require(hashes==LIB,'Different service provider')
        if reference is None:
            reference=services
        require(reference==services,'Unequal provider bytes')
        _,syms=dynamic(blobs[AP])
        dependencies=sorted({s.name for s in syms.iter_symbols()
                             if s['st_shndx']=='SHN_UNDEF' and s.name in CANDIDATES})
        results[source]=dict(ap_sha256=digest(blobs[AP]),imports=dependencies,services=hashes)
    return dict(schema='sd260-firstframe-services-1',images=results,provider=survey(reference[SERVICE]),
                compared_bytes=True,normal_log_return_assumed=True,per_handle_cancel_proven=False,
                close_duration_bounded=False,device_calls=False,physical_acceptance=False)


def validate(report):
    require(digest(canonical(report))==PIN,'Unexpected service evidence')
    return dict(application_builds=len(report['images']),shared_library_matches=len(LIB),
                exported_flags=list(CANCEL),returns=[p['return_u32'] for p in report['provider']['flag_paths']],
                cancellation_receipt=False,close_bound=False)


if __name__=='__main__':
    saved=json.loads(ARCHIVE.read_bytes())
    if len(sys.argv)>1:
        if len(sys.argv)!=4:
            raise SystemExit('Supply the Studio lib directory, 2.53 n15 and 2.70 n15')
        require(canonical(extract([Path(p) for p in sys.argv[1:]]))==canonical(saved),
                'Replayed evidence differs')
    print(json.dumps(validate(saved),sort_keys=True,indent=2))

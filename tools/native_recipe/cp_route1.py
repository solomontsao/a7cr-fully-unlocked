"""Source-pinned route-one experiment; no firmware or capability is exported.

Frozen builders remain byte-for-byte reproducible. This module composes their
exact source with a few audited changes, then adds the original alternate
collector coordination in unused parts of the existing reserved RX windows.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import types

from .cp_pack import CP_BASE, CP_SHA256

ROOT = Path(__file__).parent
PINS = {
    'cp_commit.c': '277be41a91b67a1d862e0ce87ffa46320997bd5d3f6df0b91ce40445ec25146a',
    'cp_commit.py': '5f58c89f627443cf29fe432a625a2a90f809a78340d99d7bc80ca55bd06b6e0a',
    'cp_bundle.py': '35b5e32b8d4ad77bf8eca9875f2a3f3233f92fea320c81275790d4cc7c30c99f',
    'cp_workers_schedule.py': 'a67ae891028fb1c709e907521f674b3a2a1622633c8bdb66144a9b7e978c00f1',
    'cp_publication.py': 'beaa41f4e1e492f7fc8cd744377b818df98c16146b497c4cf3fe11ef68c6e2ae',
    'cp_publication.c': '754b8e4829fcfd4c1ccf4cfca682796630527493fc70cb6367940eecd29c49c6',
    'cp_workers_recovery.py': 'f68d5637a881e4d73a1709cd43b659fdf061abfebb318ef5800214f40e01c309',
    'cp_workers_recovery.c': '45ec721f8607ed86a21cbc06e8b8781d36270475e40982bca21e5f55215977ed',
}
C_BASE, C_LIMIT = 0xC2FCF0, 0xC2FF00
ASM_BASE, ASM_LIMIT = 0x125D20, 0x125F00
# Stable assembly entry slots make the commit build independent of C layout.
MAIN_ENTER, ALT_END, MAIN_END = ASM_BASE, ASM_BASE+8, ASM_BASE+16
ALT_ENTER, RECOVERY_COLLECT = ASM_BASE+24, ASM_BASE+0x30
ALT_BUSY, MASK, ALT_STORE = ASM_BASE+0x20, ASM_BASE+0x60, ASM_BASE+0x90
GAMMA_BUILDER = ASM_BASE+0x150
PREPARE_BASE, PREPARE_LIMIT = ASM_BASE+0x100, GAMMA_BUILDER
UPLOAD_BASE = PREPARE_BASE+0x30
REUSE_BASE, REUSE_LIMIT = 0x125FB0, 0x126000
STAGE_BASE, STAGE_LIMIT = 0x10D4A0, 0x10D500
MAIN_BASE, MAIN_LIMIT = 0x124B70, 0x124C00
ENTRY_BASE, ENTRY_LIMIT = 0x12478E, 0x124800
PENDING_BASE, PENDING_LIMIT = 0x124CA4, 0x124D70
TAIL_BASE, TAIL_LIMIT = 0x1260D0, 0x126100


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _source(name):
    raw = (ROOT/name).read_bytes()
    if _sha(raw) != PINS[name]:
        raise ValueError('Frozen route-one source differs: '+name)
    return raw.decode()


def _replace(text, before, after):
    if text.count(before) != 1:
        raise ValueError('Route-one composition anchor differs')
    return text.replace(before, after)


def _module(name, path, source):
    # No global monkeypatch: all function globals belong to a private module.
    module = types.ModuleType('tools.native_recipe._route1_'+name)
    module.__file__, module.__package__ = str(path), 'tools.native_recipe'
    sys.modules[module.__name__] = module
    exec(compile(source, str(path), 'exec'), module.__dict__)
    return module


def build_commit(lifecycle, policy, publication=None, *, frame_pool=None,
                 sd260_profile21=False):
    if publication is None or frame_pool is None or not sd260_profile21 or not policy.sd260:
        raise ValueError('Route-one candidate requires strict R2 frame-linked components')
    c = _replace(_source('cp_commit.c'),
        '        /* The actual main collector skips its Gamma getter when this\n'
        '         * original native predicate returns 1. Preserve that route. */\n'
        '        && ((u32 (*)(void))0xa96c03u)()!=1',
        '        /* Bind the route to this epoch. Route 1 additionally requires\n'
        '         * real alternate returns at finish; all other routes retain\n'
        '         * the original main collector behavior. */\n'
        '        && ((u32 (*)(void))0xa96c03u)()==STATE->reserved[6]')
    c = _replace(c,
        '    STATE->reserved[0]=STATE->reserved[1]=0; /* writer ticket, actual apply returns */',
        '    for (u32 i=0;i<8;++i) STATE->reserved[i]=0;\n'
        '    STATE->reserved[6]=((u32 (*)(void))0xa96c03u)();\n'
        '    STATE->reserved[7]=epoch;')
    c = _replace(c,
        '    if (STATE->reserved[1]!=3 || !owns_publication()) return 0;',
        '    if (STATE->reserved[1]!=3 || !owns_publication()\n'
        '        || STATE->reserved[7]!=epoch\n'
        '        || ((u32 (*)(void))0xa96c03u)()!=STATE->reserved[6]\n'
        '        || (STATE->reserved[6]==1 && (STATE->reserved[4]!=epoch\n'
        '            || STATE->reserved[3]!=15 || STATE->reserved[2]!=epoch || !STATE->reserved[5]))) return 0;')
    c = _replace(c,'u32 nc_collector_mask(u32 busy) {','u32 nc_claim(u32 busy) {')
    c = _replace(c,'/* Checked before the native debug override can bypass the busy merge gate. */',
        f'u32 nc_collector_mask(u32 busy) {{ return ((u32 (*)(u32,u32)){MAIN_BASE|1}u)(busy,0); }}\n\n'
        '/* Checked before the native debug override can bypass the busy merge gate. */')
    py = _source('cp_commit.py')
    py = _replace(py,
        "        'push {r1-r3, r12, lr}', 'mrs r1, apsr', 'push {r1}',\n"
        "        *call('nc_collector_mask'), 'pop {r1}', 'msr APSR_nzcvq, r1',\n"
        "        'pop {r1-r3, r12, lr}', 'str.w r0, [r11, r1]', f'b.w {MASK_STORE+4}',",
        f"        'b.w {MASK}',")
    py = _replace(py,
        "            'push {r0-r3, r12, lr}', 'mrs r3, apsr', 'push {r3, r4}',\n"
        "            'mov r0, r2', *call('nc_alternate_busy'), 'str r0, [sp, #16]',\n"
        "            'ldr r1, [sp, #12]', 'orr.w r1, r1, r0, lsl #2', 'str r1, [sp, #12]',\n"
        "            'pop {r3, r4}', 'msr APSR_nzcvq, r3', 'pop {r0-r3, r12, lr}',\n"
        "            'str r1, [r6, r0]', 'movs r0, #4', f'b.w {ALTERNATE_STORE+4}',",
        f"            'b.w {ALT_STORE}',")
    py = _replace(py,
        "        'push {r0-r8, lr}', 'mov r2, r0', 'mov r0, r1', 'mov r1, r2',\n"
        "        *call('nc_gamma_enter'), 'mov r6, sp', 'ldmia r6, {r0-r3}',\n"
        "        *call('nc_original_gamma'), 'mov r8, r0',\n"
        "        'ldr r0, [sp, #4]', 'ldr r1, [sp]', 'ldr r2, [sp, #8]', 'ldr r3, [sp, #12]',\n"
        "        *call('nc_gamma_return'), 'str r8, [sp]', 'pop {r0-r8, pc}',",
        f"        'b.w {GAMMA_BUILDER}',")
    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary)/'cp_commit.py'
        path.with_suffix('.c').write_text(c)
        built = _module('commit', path, py).build_commit(
            lifecycle, policy, publication, frame_pool=frame_pool,
            sd260_profile21=sd260_profile21)
    from .cp_commit import CommitImage
    return CommitImage(**vars(built))


# commit_patches validates the original sites and uses the composed entries.
from .cp_commit import commit_patches
from .cp_workers_schedule import source_adapter_patches


def build_schedule_images(**options):
    text = _replace(_source('cp_workers_schedule.py'),
                    '    from .cp_commit import build_commit',
                    '    from .cp_route1 import build_commit')
    text = _replace(text,'    from .cp_publication import build_publication',
                    '    from .cp_route1 import build_publication')
    text = _replace(text,'    from .cp_workers_recovery import build_recovery',
                    '    from .cp_route1 import build_recovery')
    return _module('schedule', ROOT/'cp_workers_schedule.py', text).build_schedule_images(**options)


def build_publication(**options):
    c = _replace(_source('cp_publication.c'),'u32 np_collector_end(void) {',
                 'u32 np_collector_end(u32 mode) { /* 0 main, 1 alternate, 2 rejected body */')
    c = _replace(c,'            g[56]==STATE->writer_ticket) {',
                 '            g[56]==STATE->writer_ticket && mode!=2\n'
                 '            && !(mode==1 && g[60]==epoch && g[59]==15 && !g[58] && !g[61] && !g[5])) {')
    c = _replace(c,'            if (!g[5]) g[5]=41;',
                 '            u32 first=0;\n'
                 '            __atomic_compare_exchange_n(g+5,&first,41,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);')
    py = _source('cp_publication.py')
    py = _replace(py,'        entries[name]=at;assembly[name]=text;code.extend(asm(text,at))',
        '        entries[name]=at;assembly[name]=text\n'
        f'        moved={{"np_prepare_no_tail":{PREPARE_BASE},"np_upload_return":{UPLOAD_BASE},"np_residual_reuse_branch":{REUSE_BASE}}}\n'
        '        code.extend(asm(f"b.w {moved[name]}" if name in moved else text,at))')
    py = _replace(py,"        if frame_pool is not None and name=='main':",
        "        before=lines.index('add r12,sp,#8')\n"
        "        if name=='main':\n"
        f"            lines[before:before]=['ldr r0,[sp,#8]','add r1,sp,#32','bl {MAIN_ENTER}',\n"
        "                'cmp r0,#0','beq route_held']\n"
        "        else:\n"
        "            lines[before:before]=['movw r2,#7800','movt r2,#17','ldr r2,[r2]',\n"
        "                'cmp r2,#1','bne route_native','ldr r2,[sp,#8]','add r1,sp,#32',\n"
        f"                'movs r0,#0','bl {ALT_ENTER}','cmp r0,#0','bne route_held','route_native:']\n"
        "        after=lines.index('mov r4,r0')\n"
        "        lines[after:after]=['movs r1,#1','b route_returned','route_held:',\n"
        "            'movs r0,#0','movs r1,#0','route_returned:','str r1,[sp,#16]']\n"
        "        after=lines.index('mov r4,r0')+1\n"
        f"        lines[after:after]=['add r0,sp,#32',f'bl {{{ALT_END} if name==\"alternate\" else {MAIN_END}}}']\n"
        "        end=lines.index(f'bl {entries[\"np_collector_end\"]}')\n"
        "        lines[end:end]=['ldr r0,[sp,#16]','cmp r0,#0','ite eq','moveq r0,#2',\n"
        "            f'movne r0,#{1 if name==\"alternate\" else 0}']\n"
        "        if frame_pool is not None and name=='main':")
    py = _replace(py,"            lines.append(f'bl {collector_return}')",
        "            lines+=['ldr r0,[sp,#16]','cbz r0,unregistered',f'bl {collector_return}']")
    with tempfile.TemporaryDirectory() as temporary:
        path=Path(temporary)/'cp_publication.py';path.with_suffix('.c').write_text(c)
        built=_module('publication',path,py).build_publication(**options)
    from .cp_publication import PublicationImage
    return PublicationImage(**vars(built))


def build_recovery(lifecycle,commit,policy,source_adapter):
    c = _replace(_source('cp_workers_recovery.c'),
        'static u32 quiescent(u32 epoch) { return CALL1(NS_QUIESCENT,epoch); }',
        f'static u32 pending(u32 epoch) {{ return CALL1({PENDING_BASE}u,epoch); }}\n'
        'static __attribute__((noinline)) u32 quiescent(u32 epoch) { return CALL1(NS_QUIESCENT,epoch) || pending(epoch); }')
    c = _replace(c,
        '    if (load(LIFE+28)==epoch && quiescent(epoch) && ready(epoch))\n'
        '        CALL1(0x4dce08u,load(LIFE+23));',
        '    if (load(LIFE+28)==epoch && quiescent(epoch) && ready(epoch))\n'
        f'        CALL1({RECOVERY_COLLECT}u,load(LIFE+23));')
    c = _replace(c,'static u32 ready(u32 epoch) { return CALL2(NC_READY,epoch,0); }',
        'static __attribute__((noinline)) u32 ready(u32 epoch) { return pending(epoch) || CALL2(NC_READY,epoch,0); }')
    with tempfile.TemporaryDirectory() as temporary:
        path=Path(temporary)/'cp_workers_recovery.py';path.with_suffix('.c').write_text(c)
        built=_module('recovery',path,_source('cp_workers_recovery.py')).build_recovery(
            lifecycle,commit,policy,source_adapter)
    from .cp_workers_recovery import RecoveryImage
    return RecoveryImage(**vars(built))


@dataclass(frozen=True)
class RouteImage:
    base: int
    code: bytes
    entries: dict[str, int]
    source_sha256: str
    alignment: int = 2


def _adapters(cp, commit, lifecycle, publication):
    from elftools.elf.elffile import ELFFile
    from tools.video_lut.clang_thumb import asm
    defs = dict(NC_ALLOWED=commit.entries['nc_prepared_allowed'],
                NC_ALT_BUSY=commit.entries['nc_alternate_busy'],
                NC_CLAIM=commit.entries['nc_claim'],NC_READY=commit.entries['nc_generation_ready'],
                NL_ENTER=lifecycle.entries['nl_timer_enter'],NL_LEAVE=lifecycle.entries['nl_timer_leave'])
    source = ROOT/'cp_route1.c'
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output(zig+['version'], text=True).strip() != '0.13.0':
        raise ValueError('Route-one compiler must be Zig 0.13.0')
    with tempfile.TemporaryDirectory() as temporary:
        out, linker = Path(temporary)/'route.elf', Path(temporary)/'route.ld'
        linker.write_text(f'SECTIONS {{ . = {STAGE_BASE}; .stage : {{ KEEP(*(.route_stage)) }} '
                          f'. = {ENTRY_BASE}; .entry : {{ KEEP(*(.route_entry)) }} '
                          f'. = {MAIN_BASE}; .main : {{ KEEP(*(.route_main)) }} '
                          f'. = {PENDING_BASE}; .pending : {{ KEEP(*(.route_pending)) }} '
                          f'. = {TAIL_BASE}; .pending_tail : {{ KEEP(*(.route_pending_tail)) }} '
                          f'. = {C_BASE}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9',
            '-mthumb', '-mfloat-abi=soft', '-mfpu=none', '-fno-vectorize', '-fno-slp-vectorize',
            '-Oz', '-g', '-fno-lto', '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin',
            '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
            '-nostdlib', '-Wl,--no-undefined', '-Wl,--build-id=none', '-Wl,--entry=n1_alternate_busy',
            '-Wl,--script='+str(linker), *[f'-D{k}={v}u' for k,v in defs.items()],
            str(source), '-o', str(out)], check=True)
        with out.open('rb') as stream:
            elf = ELFFile(stream); section = elf.get_section_by_name('.code')
            code = section.data();code_alignment=section['sh_addralign']
            entries = {s.name: s['st_value'] & ~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                       if s.name.startswith('n1_') and s['st_info']['type']=='STT_FUNC'}
            if elf.header['e_machine']!='EM_ARM' or section['sh_addr']!=C_BASE or C_BASE+len(code)>C_LIMIT:
                raise ValueError(f'Route-one C exceeds existing RX gap: {len(code)}')
            extra=[]
            for name,lo,hi in (('main',MAIN_BASE,MAIN_LIMIT),('entry',ENTRY_BASE,ENTRY_LIMIT),
                               ('pending',PENDING_BASE,PENDING_LIMIT),('stage',STAGE_BASE,STAGE_LIMIT),
                               ('pending_tail',TAIL_BASE,TAIL_LIMIT)):
                section=elf.get_section_by_name('.'+name)
                if section is None or section['sh_addr']!=lo or lo+section['sh_size']>hi:
                    raise ValueError(f'Route-one {name} exceeds existing RX gap: {None if section is None else section["sh_size"]}')
                extra.append(RouteImage(lo,section.data(),
                    {name:at for name,at in entries.items() if lo<=at<lo+section['sh_size']},
                    _sha(source.read_bytes()),section['sh_addralign']))
            if entries['n1_main_busy']!=MAIN_BASE or entries['n1_pending']!=PENDING_BASE:
                raise ValueError('Route-one fixed C entry shifted')
            if any(s['sh_flags']&2 and s['sh_size'] and s.name not in ('.code','.stage','.main','.entry','.pending','.pending_tail') for s in elf.iter_sections()):
                raise ValueError('Route-one C has unowned runtime storage')
            if any(s['sh_type'] in ('SHT_REL','SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Route-one C has unresolved relocations')
    cimage = RouteImage(C_BASE, code, entries, _sha(source.read_bytes()),code_alignment)
    code, entries, fragments = bytearray(), {}, {}
    def append(name, lines, at=None):
        if at is not None:
            if len(code)>at-ASM_BASE:
                raise ValueError('Route-one fixed entry overflow')
            code.extend(b'\x00\xbf'*((at-ASM_BASE-len(code))//2))
        address = ASM_BASE+len(code)
        entries[name]=address
        code.extend(asm('\n'.join(lines), address))
    append('n1_main_enter_slot', [f'b.w {cimage.entries["n1_main_enter"]}'], MAIN_ENTER)
    append('n1_alternate_end_slot', [f'b.w {cimage.entries["n1_alternate_end"]}'], ALT_END)
    append('n1_main_end_slot', [f'b.w {cimage.entries["n1_main_end"]}'], MAIN_END)
    append('n1_alternate_enter_slot', [f'b.w {cimage.entries["n1_alternate_busy"]}'], ALT_ENTER)
    append('n1_alternate_slot', ['add r1,sp,#112','mov r2,r8',
        f'b.w {cimage.entries["n1_alternate_busy"]}'], ALT_BUSY)
    # This is reached only after the actual receiver checked quiescence and
    # ready/pending. A waiting alternate has already returned; call it once
    # only for a new ready route-one generation, then the real main callback.
    append('n1_recovery_collect', ['push {r4,lr}','mov r4,r0','bl 0xa96c02',
        'cmp r0,#1','bne main','movw r0,#7568','movt r0,#17','ldr r0,[r0]',
        'cmp r0,#2','beq main','mov r0,r4','bl 0x4ddb24','main:',
        'mov r0,r4','pop {r4,lr}','b.w 0x4dce08'],RECOVERY_COLLECT)
    # Original alternate wrapper uses 32 bytes, original body 48. The local
    # hold wrapper adds 32 and the return observers add 8. Only this exact
    # synchronous entry SP grants access; a concurrent task has another SP.
    # The collector's returned hold is local publication eligibility. Restore
    # the input R0 deliberately: the shared native saved word describes only
    # actual work. The two main getters below independently enforce the claim;
    # prepared/apply gates remain in the frozen commit component as well.
    append('n1_mask', ['push {r0-r3,r12,lr}','mrs r1,apsr','push {r1,r2}',
        'add r1,sp,#128',f'bl {MAIN_BASE}',
        'pop {r1,r2}','msr APSR_nzcvq,r1','pop {r0-r3,r12,lr}',
        'str.w r0,[r11,r1]','b.w 0x4dd020'],MASK)
    append('n1_alt_store', ['push {r0-r3,r12,lr}','mrs r3,apsr','push {r3,r4}',
        'mov r0,r2',f'bl {ALT_BUSY}','str r0,[sp,#16]',
        'pop {r3,r4}','msr APSR_nzcvq,r3','pop {r0-r3,r12,lr}',
        'str r1,[r6,r0]','movs r0,#4','b.w 0x4ddc3e'],ALT_STORE)
    for name, site, native, held in (
            ('n1_main_gamma', 0x4DD082, 0x8C9A5A, 0x4DD0A2),
            ('n1_main_colour', 0x4DD0D4, 0x74C408, 0x4DD0FA)):
        append(name, ['push {r0-r3,r12,lr}', 'mov r0,r5',
            f'bl {defs["NC_ALLOWED"]}', 'cmp r0,#0', 'beq held',
            'pop {r0-r3,r12,lr}', f'b.w {native}',
            'held:', 'pop {r0-r3,r12,lr}', f'b.w {held}'])
        if cp[site-CP_BASE:site-CP_BASE+4]!=asm(f'bl {native}',site):
            raise ValueError('Route-one main getter site differs')
        fragments[site-CP_BASE]=asm(f'bl {entries[name]}',site)
    append('n1_prepare_no_tail',publication.assembly['np_prepare_no_tail'].splitlines(),PREPARE_BASE)
    append('n1_upload_return',publication.assembly['np_upload_return'].splitlines(),UPLOAD_BASE)
    if ASM_BASE+len(code)>PREPARE_LIMIT:
        raise ValueError('Original prepare adapter exceeds existing RX gap')
    reused=asm(publication.assembly['np_residual_reuse_branch'],REUSE_BASE)
    if REUSE_BASE+len(reused)>REUSE_LIMIT:
        raise ValueError('Original residual adapter exceeds existing RX gap')
    extra.append(RouteImage(REUSE_BASE,reused,{},_sha(Path(__file__).read_bytes())))
    append('n1_gamma_builder', [
        'push {r0-r8, lr}', 'mov r2, r0', 'mov r0, r1', 'mov r1, r2',
        f'bl {commit.entries["nc_gamma_enter"]}', 'mov r6, sp', 'ldmia r6, {r0-r3}',
        f'bl {commit.entries["nc_original_gamma"]}', 'mov r8, r0',
        'ldr r0, [sp, #4]', 'ldr r1, [sp]', 'ldr r2, [sp, #8]', 'ldr r3, [sp, #12]',
        f'bl {commit.entries["nc_gamma_return"]}', 'str r8, [sp]', 'pop {r0-r8, pc}',
    ],GAMMA_BUILDER)
    for component,site,native in ((1,0x4DDC44,0x8C9A5A),(2,0x4DDC8C,0x8C9A6A),
                                   (4,0x4DDC98,0x8C9A6E),(8,0x4DDCF6,0x8C9A72)):
        name=f'n1_return_{component}'
        if component==1:
            append(name, ['push {r4,lr}', f'bl {native}', 'mov r4,r0', 'mov r1,r0',
                f'movs r0,#{component}', 'add r2,sp,#88',
                f'bl {cimage.entries["n1_return"]}', 'mov r0,r4', 'pop {r4,pc}'])
        else:
            append(name, ['add r3,sp,#80','mov r2,r1','mov r1,r0',
                f'movs r0,#{component}',f'b.w {cimage.entries["n1_stage"]}'])
        if cp[site-CP_BASE:site-CP_BASE+4]!=asm(f'bl {native}',site):
            raise ValueError('Route-one alternate receipt site differs')
        fragments[site-CP_BASE]=asm(f'bl {entries[name]}',site)
    if ASM_BASE+len(code)>ASM_LIMIT:
        raise ValueError(f'Route-one adapters exceed existing RX gap: {len(code)}')
    return cimage, RouteImage(ASM_BASE,bytes(code),entries,_sha(Path(__file__).read_bytes())), extra, fragments


def build_route1_bundle(cp):
    if type(cp) is not bytes or _sha(cp)!=CP_SHA256:
        raise ValueError('Pinned original CP required')
    _source('cp_publication.py')  # fixed alternate wrapper stack identity
    text = _replace(_source('cp_bundle.py'),
                    'from .cp_commit import build_commit, commit_patches',
                    'from .cp_route1 import build_commit, commit_patches')
    text = _replace(text,
                    '        from .cp_workers_schedule import build_schedule_images, source_adapter_patches',
                    '        from .cp_route1 import build_schedule_images, source_adapter_patches')
    b = _module('bundle',ROOT/'cp_bundle.py',text).build_bundle(
        cp,frames=True,sd260=True,sd260_profile21=True)
    c, adapters, extra, hooks = _adapters(cp,b.images['commit'],b.images['lifecycle'],b.images['publication'])
    new_images=[('route1',c),('route1_adapters',adapters),
                *zip(('route1_main','route1_entry','route1_pending','route1_stage','route1_tail','route1_reuse'),extra)]
    for name,image in new_images:
        lo,hi=image.base-CP_BASE,image.base-CP_BASE+len(image.code)
        if any(cp[lo:hi]) or any(lo<off+len(raw) and hi>off for off,raw in b.fragments.items()):
            raise ValueError('Route-one gap is not vacant within existing allocation')
        b.images[name]=image
        hooks[lo]=image.code
        b.report['code'].append(dict(name=name,va=hex(image.base),end=hex(image.base+len(image.code)),
                                    bytes=len(image.code),sha256=_sha(image.code)))
    for off,raw in hooks.items():
        if any(off<at+len(data) and off+len(raw)>at for at,data in b.fragments.items()):
            raise ValueError('Route-one fragment overlaps a frozen fragment')
        b.fragments[off]=raw
        b.report['fragments'].append(dict(component='route1',file=hex(off),va=hex(CP_BASE+off),
            bytes=len(raw),before_sha256=_sha(cp[off:off+len(raw)]),after_sha256=_sha(raw)))
    b.report['fragments'].sort(key=lambda x:int(x['file'],16))
    b.report['code'].sort(key=lambda x:int(x['va'],16))
    b.report['total_component_code_bytes']+=sum(len(image.code) for _,image in new_images)
    limits=dict(route1=C_LIMIT,route1_adapters=ASM_LIMIT,route1_main=MAIN_LIMIT,
        route1_entry=ENTRY_LIMIT,route1_pending=PENDING_LIMIT,route1_stage=STAGE_LIMIT,
        route1_tail=TAIL_LIMIT,route1_reuse=REUSE_LIMIT)
    for name,entry in c.entries.items():
        if not any(image.base<=entry<image.base+len(image.code) for _,image in new_images):
            raise ValueError('Route-one callback is outside all owned RX fragments: '+name)
    b.report['route1']=dict(schema=1,frozen_source_sha256=PINS,
        candidate_source_sha256={p.name:_sha(p.read_bytes()) for p in (ROOT/'cp_route1.c',Path(__file__))},
        composed_commit_source_sha256=b.images['commit'].source_sha256,
        composed_publication_source_sha256=b.images['publication'].source_sha256,
        composed_recovery_source_sha256=b.images['recovery'].source_sha256,
        code_ranges=[dict(name=name,start=hex(image.base),end=hex(image.base+len(image.code)),
            limit=hex(limits[name]),bytes_including_padding=len(image.code),
            alignment=image.alignment,entries={key:hex(at) for key,at in image.entries.items()})
            for name,image in new_images],
        moved_original_adapters={key:hex(at) for key,at in (
            ('np_prepare_no_tail',PREPARE_BASE),('np_upload_return',UPLOAD_BASE),
            ('np_residual_reuse_branch',REUSE_BASE))},
        native_route_overridden=False,stages_or_worker_busy_authored=False,
        state_words={58:'active collector epoch',59:'actual Gamma get/process/merge/relay return bits',
                     60:'completed alternate epoch',61:'current original collector entry SP',
                     62:'epoch native route',63:'route bound epoch'},
        native_body='one original alternate then one original main, under one epoch writer',
        installable=False,hardware_completion=False)
    return b

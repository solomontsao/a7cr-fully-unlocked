"""Independent local layout/relocation review. Does not write a CP image."""
import argparse
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, default=HERE / 'review-route1-layout.json')
parser.add_argument('--mmu-output', type=Path, default=HERE / 'review-route1-mmu.json')
args = parser.parse_args()
if not __debug__:
    raise RuntimeError('Assertions must be enabled')
sys.path.insert(0, str(REPO))
os.environ['A7CR_THUMB_ASSEMBLER'] = 'zig'
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN
from elftools.elf.elffile import ELFFile
from tools.native_recipe import cp_route1 as route
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_pack import CP_BASE, CP_SHA256
from tools.native_recipe.cp_memory import replay_main_mmu, mapping_patch
from tools.video_lut.clang_thumb import asm

EXPECTED = {
    'cp_route1.py': 'bd8459b5cdb34edd4833b322ca5fd10023c62ec72e5357ce9e7f5f92be4d3331',
    'cp_route1.c': 'af74d5fbb8e0066f2bce4135102ecb9f30ea189c00c92d2d0c70876eb3ad6e01',
}
FROZEN_CONTEXT = {
    'tests/sd260_route1_support.py': '78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16',
    'tests/sd260_route1_profile.py': '308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2',
    'tests/sd260_route1_oracle.py': 'a51ed5ffb7e059d61b58c5ca490b443485933e9fa3d11c175f79decbd1667e6d',
    'tests/test_sd260_route1.py': '08bda853f2beeb1d47c31225a28b273fb9442d455ee4e324df376ca92e1d14af',
    'tests/test_sd260_route1_link.py': 'b90b5638704451cd67d89ba0bc8398e5355a44de696c4505e955c9ca36233950',
}
sha = lambda raw: hashlib.sha256(raw).hexdigest()
sources = sorted((*route.ROOT.glob('*.py'), *route.ROOT.glob('*.c'),
                  REPO / 'tools/video_lut/clang_thumb.py',
                  *(REPO / name for name in FROZEN_CONTEXT)))
before = {str(p.relative_to(REPO)): sha(p.read_bytes()) for p in sources}
assert {n: sha((route.ROOT / n).read_bytes()) for n in EXPECTED} == EXPECTED
assert all(before[name] == digest for name, digest in FROZEN_CONTEXT.items())
cp = Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
assert sha(cp) == CP_SHA256
capture = {}
real_run = subprocess.run

def observe_run(command, *args, **kwargs):
    result = real_run(command, *args, **kwargs)
    if str(route.ROOT / 'cp_route1.c') in command and '-o' in command:
        file = Path(command[command.index('-o') + 1])
        capture['elf'] = file.read_bytes()
        capture['command'] = [str(s).replace(str(REPO), '${REPO}')
                              .replace(str(file.parent), '${BUILD}')
                              .replace(sys.executable, '${PYTHON}') for s in command]
    return result

subprocess.run = observe_run
try:
    baseline = build_bundle(cp, frames=True, sd260=True, sd260_profile21=True)
    candidate = route.build_route1_bundle(cp)
finally:
    subprocess.run = real_run
assert capture
elf = ELFFile(io.BytesIO(capture['elf']))
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
md.detail = True

def code_at(address, size):
    matches = [image for image in candidate.images.values()
               if image.base <= address and address + size <= image.base + len(image.code)]
    assert len(matches) == 1, (hex(address), size, len(matches))
    image = matches[0]
    return image.code[address - image.base:address - image.base + size]

def branch_to(address, target):
    instructions = list(md.disasm(code_at(address, 4), address))
    assert len(instructions) == 1 and instructions[0].mnemonic == 'b.w'
    assert instructions[0].operands[0].imm == target, (hex(address), hex(target))

def entries(image):
    values = dict(getattr(image, 'entries', {}))
    for name in ('entry', 'inner_entry'):
        value = getattr(image, name, None)
        if isinstance(value, int):
            values[name] = value
    return values

retained = {}
for name, image in baseline.images.items():
    assert name in candidate.images
    old, new = entries(image), entries(candidate.images[name])
    assert old.keys() <= new.keys(), (name, old.keys() - new.keys())
    for entry, address in new.items():
        assert address & 1 == 0, (name, entry)
        code_at(address, 2)
    retained[name] = {'baseline_entries': len(old), 'candidate_entries': len(new),
                      'missing': []}
assert sum(item['baseline_entries'] for item in retained.values()) == 172

spans = sorted((at, at + len(raw)) for at, raw in candidate.fragments.items())
assert all(0 <= lo < hi <= len(cp) for lo, hi in spans)
assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
images = sorted((x.base, x.base + len(x.code), name)
                for name, x in candidate.images.items())
assert all(a[1] <= b[0] for a, b in zip(images, images[1:]))
for name, image in candidate.images.items():
    assert candidate.fragments[image.base - CP_BASE] == image.code
assert sum(len(x.code) for x in candidate.images.values()) == candidate.report['total_component_code_bytes']
assert candidate.report['reserved_code_bytes'] == baseline.report['reserved_code_bytes']
assert candidate.report['reserved_code_bytes'] == 26752
assert candidate.report['total_component_code_bytes'] <= 26752
assert len(candidate.fragments) == 143

mmu_path = args.mmu_output
mmu = replay_main_mmu(cp, executable_code=True, immutable=True, frames=True)
mmu['input_cp_sha256'] = mmu.pop('source_sha256')
mmu['source_sha256'] = {name: before[name] for name in
    ('tools/native_recipe/cp_memory.py', 'tools/native_recipe/cp_pack.py')}
mmu['mapping_fragments'] = {hex(at): sha(raw) for at, raw in
    mapping_patch(cp, immutable=True, frames=True).items()}
mmu['independent_review'] = True
mmu['review_script_sha256'] = sha(Path(__file__).read_bytes())
mmu['frozen_context_sha256'] = FROZEN_CONTEXT
mmu['frozen_context_consumed_by_mmu'] = False
mmu_path.write_text(json.dumps(mmu, ensure_ascii=False, sort_keys=True, indent=2) + '\n')
for name, digest in mmu['source_sha256'].items():
    assert sha((REPO / name).read_bytes()) == digest
for at, digest in mmu['mapping_fragments'].items():
    assert sha(candidate.fragments[int(at, 16)]) == digest
rx = {p['va'] for p in mmu['pages'] if p['ap'] == 7 and not p['xn']}
for name in ('timer_code_page', 'frame_code_page', 'auxiliary_text_page'):
    p = mmu[name]
    assert p['ap'] == 7 and not p['xn']
    rx.add(p['va'])
# Fixed original RX gaps are review-owned constants, independent of the
# candidate's own report and limit declarations.
fixed_ranges = {
    'route1': (0xC2FCF0, 0xC2FF00, 4),
    'route1_adapters': (0x125D20, 0x125F00, 2),
    'route1_main': (0x124B70, 0x124C00, 2),
    'route1_entry': (0x12478E, 0x124800, 2),
    'route1_pending': (0x124CA4, 0x124D70, 2),
    'route1_stage': (0x10D4A0, 0x10D500, 2),
    'route1_tail': (0x1260D0, 0x126100, 2),
    'route1_reuse': (0x125FB0, 0x126000, 2),
}
assert {x['name'] for x in candidate.report['route1']['code_ranges']} == fixed_ranges.keys()
ranges = []
for item in candidate.report['route1']['code_ranges']:
    name = item['name']
    image = candidate.images[name]
    lo, hi = image.base, image.base + len(image.code)
    fixed_lo, fixed_hi, fixed_align = fixed_ranges[name]
    assert (lo, int(item['limit'], 16), item['alignment']) == (fixed_lo, fixed_hi, fixed_align)
    assert image.alignment == fixed_align
    assert not any(cp[fixed_lo - CP_BASE:fixed_hi - CP_BASE])
    assert lo % item['alignment'] == 0
    assert hi <= int(item['limit'], 16)
    assert not any(cp[lo - CP_BASE:hi - CP_BASE])
    for page in range(lo & ~0xfff, ((hi - 1) & ~0xfff) + 1, 4096):
        assert page in rx, (name, hex(page))
    ranges.append(dict(item, sha256=sha(image.code),
                       remaining=int(item['limit'], 16) - hi,
                       original_bytes_zero=True, entire_fixed_gap_originally_zero=True,
                       fixed_gap_review_owned=True, mapping_ap=7, mapping_xn=False))

section_images = {'.stage': 'route1_stage', '.entry': 'route1_entry',
                  '.main': 'route1_main', '.pending': 'route1_pending',
                  '.pending_tail': 'route1_tail', '.code': 'route1'}
sections = []
for section in elf.iter_sections():
    assert not (section['sh_type'] in ('SHT_REL', 'SHT_RELA') and section['sh_size'])
    if not (section['sh_flags'] & 2 and section['sh_size']):
        continue
    assert section.name in section_images
    image = candidate.images[section_images[section.name]]
    assert section['sh_addr'] == image.base
    assert section['sh_addralign'] == image.alignment
    assert section.data() == image.code
    assert section['sh_flags'] == 6  # allocated, executable, not writable
    sections.append({'name': section.name, 'address': hex(section['sh_addr']),
                     'bytes_including_padding': section['sh_size'],
                     'alignment': section['sh_addralign'],
                     'sha256': sha(section.data())})
functions = []
for symbol in elf.get_section_by_name('.symtab').iter_symbols():
    if symbol['st_info']['type'] != 'STT_FUNC':
        continue
    assert symbol['st_shndx'] != 'SHN_UNDEF'
    address, size = symbol['st_value'] & ~1, symbol['st_size']
    assert symbol['st_value'] & 1
    section = elf.get_section(symbol['st_shndx'])
    assert section['sh_addr'] <= address < address + size <= section['sh_addr'] + section['sh_size']
    assert code_at(address, size) == section.data()[address - section['sh_addr']:address - section['sh_addr'] + size]
    functions.append(dict(name=symbol.name, address=hex(address), bytes=size, section=section.name))

def original_append(path, name, scope):
    tree = ast.parse(path.read_text())
    matches = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
               and isinstance(n.func, ast.Name) and n.func.id == 'append'
               and len(n.args) == 2 and isinstance(n.args[0], ast.Constant)
               and n.args[0].value == name]
    assert len(matches) == 1
    expression = ast.Expression(matches[0].args[1])
    return '\n'.join(eval(compile(expression, str(path), 'eval'), {'__builtins__': {}}, scope))

publication = candidate.images['publication']
commit = candidate.images['commit']
migrations = []
for name, new_address in (('np_prepare_no_tail', route.PREPARE_BASE),
                          ('np_upload_return', route.UPLOAD_BASE),
                          ('np_residual_reuse_branch', route.REUSE_BASE)):
    source = original_append(route.ROOT / 'cp_publication.py', name,
                             {'entries': publication.entries})
    assert source == publication.assembly[name]
    expected = asm(source, new_address)
    assert code_at(new_address, len(expected)) == expected
    branch_to(publication.entries[name], new_address)
    branches = [dict(address=hex(i.address), instruction=i.mnemonic,
                     target=hex(i.operands[-1].imm))
                for i in md.disasm(expected, new_address)
                if i.mnemonic.startswith(('b', 'cb')) and i.operands
                and i.operands[-1].type == 2]
    migrations.append(dict(name=name, old_entry=hex(publication.entries[name]),
                            new_entry=hex(new_address), bytes=len(expected),
                            original_assembly_preserved=True,
                            reassembled_at_destination=True,
                            sha256=sha(expected), direct_branches=branches))
gamma_source = original_append(route.ROOT / 'cp_commit.py', 'nc_gamma_builder',
                               {'call': lambda n: (f'bl {commit.entries[n]}',)})
gamma = asm(gamma_source, route.GAMMA_BUILDER)
assert code_at(route.GAMMA_BUILDER, len(gamma)) == gamma
branch_to(commit.entries['nc_gamma_builder'], route.GAMMA_BUILDER)
migrations.append(dict(name='nc_gamma_builder', old_entry=hex(commit.entries['nc_gamma_builder']),
                        new_entry=hex(route.GAMMA_BUILDER), bytes=len(gamma), sha256=sha(gamma),
                        original_assembly_preserved=True, reassembled_at_destination=True))

wrapper_assembly = {name: publication.assembly[name]
                    for name in ('np_main_collector', 'np_alternate_collector')}
for name, text in wrapper_assembly.items():
    expected = asm(text, publication.entries[name])
    assert code_at(publication.entries[name], len(expected)) == expected
    assert text.count('push {r0-r4,lr}') == 1
    assert text.count('push {r0,r1}') == 1
    assert text.count('add r1,sp,#32') == 1
    assert text.count('str r1,[sp,#16]') == 1
    assert text.count('ldr r0,[sp,#16]') == 2
    assert 'cbz r0,unregistered' in text

def matches(address, lines, original=False):
    raw = asm('\n'.join(lines), address)
    actual = cp[address - CP_BASE:address - CP_BASE + len(raw)] if original else code_at(address, len(raw))
    assert actual == raw
    return dict(address=hex(address), bytes=len(raw), sha256=sha(raw), instructions=lines)

# Entry-SP ownership is independently recomputed from the exact original
# prologues and the real wrapper instructions, including local observer saves.
stack_evidence = {
    'original_alternate_prologue': matches(0x4DDB24, [
        'push {r4-r7,lr}', 'add r7,sp,#12', 'push.w {r8-r11}', 'sub sp,#12'], True),
    'original_main_prologue': matches(0x4DCE08, [
        'push {r4-r7,lr}', 'add r7,sp,#12', 'push.w {r8-r11}', 'sub sp,#28'], True),
    'alternate_busy_bridge': matches(0x125D40, [
        'add r1,sp,#112', 'mov r2,r8', f'b.w {candidate.images["route1"].entries["n1_alternate_busy"]}']),
    'main_busy_bridge': matches(0x125D80, [
        'push {r0-r3,r12,lr}', 'mrs r1,apsr', 'push {r1,r2}',
        'add r1,sp,#128', 'bl 0x124b70', 'pop {r1,r2}', 'msr APSR_nzcvq,r1',
        'pop {r0-r3,r12,lr}', 'str.w r0,[r11,r1]', 'b.w 0x4dd020']),
}
adapters = candidate.images['route1_adapters']
for component, native in ((1,0x8C9A5A), (2,0x8C9A6A), (4,0x8C9A6E), (8,0x8C9A72)):
    address = adapters.entries[f'n1_return_{component}']
    if component == 1:
        lines = ['push {r4,lr}', f'bl {native}', 'mov r4,r0', 'mov r1,r0',
            'movs r0,#1', 'add r2,sp,#88',
            f'bl {candidate.images["route1"].entries["n1_return"]}', 'mov r0,r4', 'pop {r4,pc}']
    else:
        lines = ['add r3,sp,#80', 'mov r2,r1', 'mov r1,r0', f'movs r0,#{component}',
            f'b.w {candidate.images["route1"].entries["n1_stage"]}']
    stack_evidence[f'alternate_observer_{component}'] = matches(address, lines)
stack_evidence['accounting'] = dict(publication_wrapper_bytes=32,
    original_alternate_bytes=48, original_main_bytes=64, local_busy_save_bytes=32,
    gamma_return_observer_save_bytes=8, alternate_busy_entry_sp_delta=112,
    gamma_return_observer_entry_sp_delta=88, alternate_stage_entry_sp_delta=80,
    main_busy_entry_sp_delta=128, same_epoch_request_alone_is_not_call_identity=True,
    dynamic_cross_task_acceptance=False)

after = {str(p.relative_to(REPO)): sha(p.read_bytes()) for p in sources}
assert after == before, 'Source changed during independent review; result is invalid'
report = dict(schema='sd260-route1-independent-layout-review/1',
              static_review_passed=True, dynamic_acceptance=False, camera_io=False,
              firmware_image_written=False, installable=False,
              candidate_source_sha256=EXPECTED, input_cp_sha256=CP_SHA256,
              frozen_context_sha256=FROZEN_CONTEXT,
              source_sha256=before, review_script_sha256=sha(Path(__file__).read_bytes()),
              source_unchanged_during_execution=True, compiler_command=capture['command'],
              compiler_elf_sha256=sha(capture['elf']), elf_sections=sections,
              elf_functions=functions, route_ranges=ranges,
              component_code_bytes=candidate.report['total_component_code_bytes'],
              baseline_component_code_bytes=baseline.report['total_component_code_bytes'],
              reserved_code_bytes=candidate.report['reserved_code_bytes'],
              fragment_count=len(candidate.fragments), fragments_nonoverlapping=True,
              all_image_bytes_accounted=True, previous_entry_names_retained=retained,
              mapping_replay_sha256=sha(mmu_path.read_bytes()), mapping_fragments_match=True,
              actual_hardware_mmu=False, post_init_lifetime_accepted=False,
              migrations=migrations, wrappers=wrapper_assembly, entry_sp_accounting=stack_evidence,
              code=[dict(name=name, address=hex(image.base), bytes=len(image.code), sha256=sha(image.code))
                    for name, image in sorted(candidate.images.items())])
args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({k: report[k] for k in ('static_review_passed', 'dynamic_acceptance',
                                      'component_code_bytes', 'baseline_component_code_bytes',
                                      'reserved_code_bytes', 'fragment_count', 'elf_sections')}, indent=2))

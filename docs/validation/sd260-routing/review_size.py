"""Independent local review of generated R2 application ELFs.

Only synthetic framing vectors run, in private Unicorn RAM. No firmware,
camera, USB, network or platform service is invoked. This is not a pytest
case and does not add to the application functional-suite test count.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
from zlib import crc32

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM
from unicorn.arm64_const import (
    UC_ARM64_REG_X0, UC_ARM64_REG_X30, UC_ARM64_REG_PC, UC_ARM64_REG_SP,
)

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO), str(REPO / 'tests')]
ENTRIES = (
    'a7cr_sync_entry', 'a7cr_sync_start', 'guard_worker', 'guarded_callback',
    'sd260_guard_cancel', 'sd260_guard_claim', 'ho_run', 'ho_publish',
    'sd260_compact_path', 'ct_init', 'ct_tick', 'ct_stop', 'ct_bind', 'ct_out', 'ct_in',
)
KEY_WORDS = (0x01020304, 0x10203040, 0x90A0B0C0)
STATE_BYTES = 2724
RAM = 0x67000000
STATE, KEY, OFFER = RAM, RAM + 0x2000, RAM + 0x3000
FINISH, STACK = RAM + 0x18000, RAM + 0x1FFF0


def source_review():
    from tools.sd_lut.runtime import sd260_size, sd260_compact
    from tools.native_recipe.colour_transport_compact import transport_source

    original = sd260_compact.worker_source()
    generated = sd260_size.worker_source()
    guard = (REPO / 'tools/sd_lut/runtime/sd260_guard.c').read_text()
    normalized = generated.replace(
        'static __attribute__((noinline)) int guard_reading(', 'static int guard_reading(',
    ).replace(
        'static __attribute__((noinline)) void compact_append(', 'static void compact_append(',
    )
    assert normalized.count(guard) == 1
    assert normalized.replace(guard, '#include "sd260_guard.c"') == original
    before = (REPO / 'tools/native_recipe/colour_transport.c').read_text()
    after = transport_source()
    stores = '''    p[0]=(unsigned char)x;
    p[1]=(unsigned char)(x>>8);
    p[2]=(unsigned char)(x>>16);
    p[3]=(unsigned char)(x>>24);'''
    loop = '    for (Word i=0;i<4;i++) p[i]=(unsigned char)(x>>(8*i));'
    assert after.count(stores) == 1 and after.replace(stores, loop) == before
    return dict(worker_only_two_noinline_attributes=True,
                transport_only_four_equivalent_byte_assignments=True,
                generated_worker_sha256=sha256(generated.encode()).hexdigest(),
                generated_transport_sha256=sha256(after.encode()).hexdigest())


def inspect(path):
    with path.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf.header['e_machine'] == 'EM_AARCH64' and elf.little_endian
        code = elf.get_section_by_name('.code')
        data, address = code.data(), code['sh_addr']
        symbols = list(elf.get_section_by_name('.symtab').iter_symbols())
        funcs = {s.name: s['st_value'] for s in symbols if s['st_info']['type'] == 'STT_FUNC'}
        assert set(ENTRIES) <= funcs.keys()
        assert all(address <= funcs[n] < address + len(data) for n in ENTRIES)
        assert not [s.name for s in symbols if s.name and s['st_shndx'] == 'SHN_UNDEF']
        allocated = [dict(name=s.name, address=s['sh_addr'], bytes=s['sh_size'])
                     for s in elf.iter_sections() if s['sh_flags'] & 2 and s['sh_size']]
        assert allocated == [dict(name='.code', address=address, bytes=len(data))]
        assert not [s.name for s in elf.iter_sections()
                    if s['sh_type'] in ('SHT_REL', 'SHT_RELA') and s['sh_size']]
        segments = [dict(kind=s['p_type'], address=s['p_vaddr'],
                         file_bytes=s['p_filesz'], memory_bytes=s['p_memsz'], flags=s['p_flags'])
                    for s in elf.iter_segments()]
        structures = {}
        for cu in elf.get_dwarf_info().iter_CUs():
            for die in cu.iter_DIEs():
                if (die.tag == 'DW_TAG_structure_type' and 'DW_AT_name' in die.attributes
                        and 'DW_AT_byte_size' in die.attributes):
                    name = die.attributes['DW_AT_name'].value.decode()
                    if name in ('Context', 'CompactContext'):
                        structures[name] = die.attributes['DW_AT_byte_size'].value
        assert structures == dict(Context=258480, CompactContext=8448)
        stack_frames = []
        for section in elf.iter_sections():
            if section.name != '.stack_sizes':
                continue
            raw, at = section.data(), 0
            while at < len(raw):
                pc = int.from_bytes(raw[at:at+8], 'little')
                at += 8
                size = shift = 0
                while True:
                    byte = raw[at]
                    at += 1
                    size |= (byte & 127) << shift
                    shift += 7
                    if byte < 128:
                        break
                stack_frames.append((pc, size))
    return data, funcs, dict(
        file=path.name, code_bytes=len(data), code_sha256=sha256(data).hexdigest(),
        code_address=address, margin=32768-len(data), retained_entries=list(ENTRIES),
        allocated_sections=allocated, program_headers=segments, structure_bytes=structures,
        static_stack_records=len(stack_frames),
        max_single_static_stack_frame=max((n for _, n in stack_frames), default=None),
        sum_static_frames_not_call_chain=sum(n for _, n in stack_frames) if stack_frames else None,
    )


def framing_vector():
    # Synthetic transport-format vector only; never a published file manifest.
    vector = bytearray((17*i+37) & 255 for i in range(2688))
    struct.pack_into('<6I', vector, 0, 0x324F4843, 2688, *KEY_WORDS, 71)
    header = [0x52433741, 0x36, 8, 6, 1215, 191452] + [0]*10
    header[12] = 2
    struct.pack_into('<16I', vector, 24, *header)
    struct.pack_into('<I', vector, 2684, crc32(vector[:2684]))
    return bytes(vector)


def replay(code, functions, address, offset, crossing):
    cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    cpu.mem_map(address, (len(code)+4095) & ~4095)
    cpu.mem_write(address, code)
    cpu.mem_map(RAM, 0x20000)
    cpu.mem_write(KEY, struct.pack('<3I', *KEY_WORDS))
    offer = framing_vector()
    cpu.mem_write(OFFER, offer)
    guard = b'unchanged-link-boundary'
    cpu.mem_write(STATE+STATE_BYTES, guard)
    frame = RAM + (0x7000-16 if crossing else 0x6100) + offset
    ack = RAM + (0xA000-16 if crossing else 0x9100) + offset
    calls, frames = set(), []

    def call(name, *args):
        calls.add(name)
        for index, word in enumerate((STATE, *args)):
            cpu.reg_write(UC_ARM64_REG_X0+index, word)
        cpu.reg_write(UC_ARM64_REG_X30, FINISH)
        cpu.reg_write(UC_ARM64_REG_SP, STACK)
        cpu.emu_start(functions['ct_'+name], FINISH, count=2_000_000)
        assert cpu.reg_read(UC_ARM64_REG_PC) == FINISH
        assert cpu.reg_read(UC_ARM64_REG_SP) == STACK
        assert cpu.mem_read(STATE+STATE_BYTES, len(guard)) == guard
        return cpu.reg_read(UC_ARM64_REG_X0)

    assert call('init', KEY, 100, 1000) == 1
    assert call('bind', OFFER, 2688, 100) == 2
    assert call('tick', 100) == 2
    whole_crc = struct.unpack_from('<I', offer, 2684)[0]
    for part in range(12):
        now = 101+part
        cpu.mem_write(frame-16, b'\xA5'*288)
        assert call('out', frame, 256, now) == 3
        actual = bytes(cpu.mem_read(frame, 256))
        prefix = struct.pack('<7I', 0x32445443, *KEY_WORDS, part, 0xC00E0, whole_crc)
        payload = offer[part*224:(part+1)*224]
        expected = prefix + struct.pack('<I', crc32(prefix+payload)) + payload
        assert actual == expected
        assert cpu.mem_read(frame-16, 16) == b'\xA5'*16
        assert cpu.mem_read(frame+256, 16) == b'\xA5'*16
        frames.append(actual)
        prefix = struct.pack('<7I', 0x32415443, *KEY_WORDS, part, 0xC00E0, whole_crc)
        response = prefix + struct.pack('<I', crc32(prefix))
        surrounding = b'\x5A'*16 + response + b'\x5A'*16
        cpu.mem_write(ack-16, surrounding)
        assert call('in', ack, 32, now) == (5 if part == 11 else 2)
        assert cpu.mem_read(ack-16, len(surrounding)) == surrounding
    assert struct.unpack('<2I', cpu.mem_read(STATE+24, 8)) == (5, 12)
    assert call('tick', 114) == call('stop') == 10
    assert call('init', KEY, 115, 1000) == 10
    assert calls == {'init', 'tick', 'stop', 'bind', 'out', 'in'}
    assert cpu.mem_read(OFFER, len(offer)) == offer
    return sha256(b''.join(frames)).hexdigest()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--rebuild', action='store_true')
    args = parser.parse_args()
    args.build_dir = args.build_dir.resolve()
    if args.rebuild:
        from sd260_size_support import build
        for lto in (False, True):
            for optimized in (False, True):
                build(args.build_dir, optimized=optimized, lto=lto)
    source = source_review()
    rows, vectors = [], set()
    for name in ('baseline-plain', 'size-plain', 'baseline-lto', 'size-lto'):
        code, funcs, row = inspect(args.build_dir/(name+'.elf'))
        if name.startswith('size'):
            assert row['margin'] >= 0
        for crossing in (False, True):
            for offset in range(16):
                vectors.add(replay(code, funcs, row['code_address'], offset, crossing))
        row.update(datagram_offsets=list(range(16)), placements=32,
                   crossing_4k_boundary=True, frames=384, acknowledgements=384,
                   typed_state_and_offer_aligned=True, canaries_bytes_each_side=16)
        rows.append(row)
    assert len(vectors) == 1
    native = REPO/'tools/native_recipe'
    big_endian = subprocess.run(
        [sys.executable, '-m', 'ziglang', 'cc', '-target', 'aarch64_be-freestanding-none',
         '-DCT_AP', '-ffreestanding', '-fsyntax-only', '-I', str(native),
         str(args.build_dir/'size-plain-transport.c')], text=True, capture_output=True,
    )
    assert big_endian.returncode != 0 and 'Expected little-endian R2 records' in big_endian.stderr
    report = dict(
        source_review=source, builds=rows, datagram_vector_sha256=vectors.pop(),
        synthetic_format_vector=True, big_endian_target_rejected=True,
        total_placements=128, total_frames=1536, total_acknowledgements=1536,
        worker_dynamic_context_bytes=258480, worker_file_buffer_bytes=32*1024*1024,
        worker_mmap_requested_bytes=33812912, worker_mapping_4k_rounded_bytes=33816576,
        configured_worker_stack_bytes=262144, platform_service_stack_bound=None,
        hardware_alignment_configuration_verified=False, camera_io=False,
        platform_ipc=False, hardware_ack=False, installable=False,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2)+'\n')
    print(json.dumps(dict(output=str(args.output), placements=128, frames=1536,
                          all_differential_vectors_equal=True, big_endian_rejected=True)))


if __name__ == '__main__':
    main()

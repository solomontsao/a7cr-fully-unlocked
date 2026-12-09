"""Independent exact 2.51/2.52 AP layout and real Sony wrapper audit.

Only bounded local regular files and emulated instructions are used. This does
not import the production AP patcher, execute the Fsys provider, or access a
camera, physical SD card, signing key, mount or network service.
"""
from pathlib import Path
import argparse
import hashlib
import io
import json
import os
import stat
import struct

import numpy as np
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import *

BASE_SHA = '69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b'
TARGET_SHA = '6594310363c5f5c9131075b713e1a5bf5e25943cfe0a7bbaefad3666c94ed93a'
CODE_SHA = 'd51e166e26644167ba27bce1877a1f0f45a1d2a72ad6fe2889c72db489742485'
BASE_CODE_SHA = '05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902'
START, END = 0x3e96000, 0x3e9e000
CALLS = (0x3e958b8, 0x3e959cc)
ALLOWED = ((0xa0, 0xa8), (0x3e902f8, 0x3e90308),
           (CALLS[0], CALLS[0] + 4), (CALLS[1], CALLS[1] + 4), (START, END))
WRAPPERS = {'open': (0x367f67c, 0x367f69c, 0x165e4d0, 'Fsys_Open'),
            'close': (0x367f69c, 0x367f6b0, 0x165fb00, 'Fsys_Close'),
            'read': (0x367f6b0, 0x367f6ec, 0x165dda0, 'Fsys_Read'),
            'write': (0x367f6ec, 0x367f724, 0x165dc00, 'Fsys_Write')}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def regular_read(path, maximum):
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > maximum:
            raise ValueError('Expected a bounded local regular file')
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError('Input grew beyond bound')
    return data


def branch(data, address):
    word = struct.unpack_from('<I', data, address)[0]
    assert word & 0x7c000000 == 0x14000000
    relative = word & 0x3ffffff
    if relative & (1 << 25):
        relative -= 1 << 26
    return address + relative * 4


def external_calls(data):
    result = []
    for segment in ELFFile(io.BytesIO(data)).iter_segments():
        if segment['p_type'] != 'PT_LOAD' or not segment['p_flags'] & 1:
            continue
        words = np.frombuffer(segment.data()[:segment['p_filesz'] // 4 * 4], '<u4')
        indices = np.flatnonzero((words & 0x7c000000) == 0x14000000)
        addresses = segment['p_vaddr'] + indices.astype(np.int64) * 4
        immediate = (words[indices] & 0x3ffffff).astype(np.int64)
        immediate = np.where(immediate & (1 << 25), immediate - (1 << 26), immediate)
        target = addresses + immediate * 4
        hit = (target >= START) & (target < END) & ((addresses < START) | (addresses >= END))
        result.extend((int(a), int(b)) for a, b in zip(addresses[hit], target[hit]))
    return sorted(result)


def wrapper_cases(data):
    rows = []
    handle, buffer, got = 0x1122334455667788, 0x10000000, 0x10001020
    cases = [
        ('open_read', 'open', 0, [buffer, 1, 0x10001000], 0),
        ('open_create_truncate', 'open', 0, [buffer, 14, 0x10001000], 0),
        ('open_create_append', 'open', 0, [buffer, 22, 0x10001000], 0),
        ('open_error_81', 'open', 0x80000081, [buffer, 14, 0x10001000], 6),
        ('read_full', 'read', 256, [handle, buffer, 256, got], 0),
        ('read_short', 'read', 128, [handle, buffer, 256, got], 0),
        ('read_eof', 'read', 0, [handle, buffer, 256, got], 0),
        ('read_error_82', 'read', 0x80000082, [handle, buffer, 256, got], 5),
        ('write_full', 'write', 256, [handle, buffer, 256], 0),
        ('write_short', 'write', 128, [handle, buffer, 256], 1),
        ('write_zero', 'write', 0, [handle, buffer, 256], 1),
        ('write_error_82', 'write', 0x80000082, [handle, buffer, 256], 5),
        ('close_full', 'close', 0, [handle], 0),
        ('close_error_51', 'close', 0x80000051, [handle], 4),
    ]
    for slide in (0, 0x40000000):
        for name, kind, raw, args, expected in cases:
            entry, _, plt, _ = WRAPPERS[kind]
            uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            for page in {0x367f000, plt & ~4095}:
                uc.mem_map(page + slide, 4096)
                uc.mem_write(page + slide, data[page:page + 4096])
            uc.mem_map(buffer, 0x20000)
            uc.mem_map(0x30000000, 4096)
            uc.mem_write(buffer, b'A:/A7CRSYN.LOG\0' + bytes(256))
            uc.mem_write(got, struct.pack('<Q', 0xfeedfeedfeedfeed))
            sp = 0x1001fff0
            uc.reg_write(UC_ARM64_REG_SP, sp)
            uc.reg_write(UC_ARM64_REG_X30, 0x30000000)
            preserved = {globals()['UC_ARM64_REG_X' + str(k)]: 0x71f0000000000000 + k for k in range(19, 30)}
            for reg, value in preserved.items():
                uc.reg_write(reg, value)
            for k, value in enumerate(args):
                uc.reg_write(globals()['UC_ARM64_REG_X' + str(k)], value)
            calls = []

            def imported_call(machine, pc, size, user):
                registers = [machine.reg_read(globals()['UC_ARM64_REG_X' + str(k)]) for k in range(4)]
                calls.append(registers)
                if kind == 'open' and raw == 0:
                    machine.mem_write(registers[1], struct.pack('<Q', handle))
                machine.reg_write(UC_ARM64_REG_X0, raw)
                machine.reg_write(UC_ARM64_REG_PC, machine.reg_read(UC_ARM64_REG_X30))

            uc.hook_add(UC_HOOK_CODE, imported_call, begin=plt + slide, end=plt + slide)
            uc.emu_start(entry + slide, 0x30000000, count=100)
            assert uc.reg_read(UC_ARM64_REG_PC) == 0x30000000 and uc.reg_read(UC_ARM64_REG_SP) == sp
            assert len(calls) == 1 and uc.reg_read(UC_ARM64_REG_W0) == expected
            assert all(uc.reg_read(reg) == value for reg, value in preserved.items())
            forwarded = [args[0], args[2], args[1]] if kind == 'open' else args[:3] if kind == 'read' else args
            assert calls[0][:len(forwarded)] == forwarded
            read_count = None
            if kind == 'read':
                read_count = struct.unpack('<Q', uc.mem_read(got, 8))[0]
                assert read_count == (raw if expected == 0 else 0xfeedfeedfeedfeed)
            rows.append({'ok': True, 'case': name, 'wrapper': kind, 'ASLR_slide': hex(slide),
                         'underlying_result_u32': raw, 'wrapper_result': expected,
                         'arguments_verified': True, 'callee_saved_and_stack_preserved': True,
                         'read_count_out': read_count})
    assert len(rows) == 28
    return rows


def verify(base_path, ap_path, worker_path, output):
    base, target = regular_read(base_path, 99960744), regular_read(ap_path, 99960744)
    assert digest(base) == BASE_SHA and digest(target) == TARGET_SHA
    assert len(base) == len(target) == 99960744
    raw_elf = regular_read(worker_path, 2 * 1024 * 1024)
    worker = ELFFile(io.BytesIO(raw_elf)); section = worker.get_section_by_name('.code'); code = section.data()
    symbols = {s.name: s['st_value'] for s in worker.get_section_by_name('.symtab').iter_symbols()}
    assert worker['e_machine'] == 'EM_AARCH64' and worker['e_entry'] == section['sh_addr'] == START
    assert len(code) == 25133 and digest(code) == CODE_SHA and target[START:START + len(code)] == code
    assert symbols['a7cr_sync_start'] == 0x3e9719c and symbols['a7cr_once'] == symbols['a7cr_startup_state'] == 0x98a1f00
    assert digest(base[START:START + 23644]) == BASE_CODE_SHA
    padded = code + bytes(-len(code) % 4)
    padded += bytes.fromhex('1f2003d5') * ((END - START - len(padded)) // 4)
    assert target[START:END] == padded
    previous = 0
    for a, b in ALLOWED:
        assert base[previous:a] == target[previous:a]
        previous = b
    assert base[previous:] == target[previous:]
    changed = int(np.count_nonzero(np.frombuffer(base, 'u1') != np.frombuffer(target, 'u1')))
    assert base[0x3e902f8:0x3e90308] == b'A7C2H001A7CRIC05'
    assert target[0x3e902f8:0x3e90308] == b'A7C2H001A7CRIC06'
    old_elf, new_elf = ELFFile(io.BytesIO(base)), ELFFile(io.BytesIO(target))
    old_segments, new_segments = list(old_elf.iter_segments()), list(new_elf.iter_segments())
    assert len(old_segments) == len(new_segments) == 6
    for index, (a, b) in enumerate(zip(old_segments, new_segments)):
        left, right = dict(a.header), dict(b.header)
        if index == 1:
            assert left.pop('p_memsz') == 0x46ea7b8 and right.pop('p_memsz') == 0x46ea8e8
        assert left == right
    rw = new_segments[1]
    assert rw['p_type'] == 'PT_LOAD' and rw['p_flags'] == 6 and rw['p_vaddr'] == 0x51b7718
    assert rw['p_offset'] == 0x51a7718 and rw['p_filesz'] == 0xdac8a0
    assert old_elf['e_phoff'] + old_elf['e_phentsize'] + 40 == 0xa0
    old_end, new_end, state = 0x98a1ed0, 0x98a2000, 0x98a1f00
    assert rw['p_vaddr'] + rw['p_memsz'] == new_end and new_end - old_end == 304
    assert (old_end + 4095) // 4096 == new_end // 4096 and new_end - state == 256 and state - old_end == 48
    assert all(not s['sh_flags'] & 2 or not s['sh_size'] or s['sh_addr'] + s['sh_size'] <= old_end for s in new_elf.iter_sections())
    assert all(i == 1 or s['p_type'] != 'PT_LOAD' or s['p_vaddr'] + s['p_memsz'] <= state or s['p_vaddr'] >= new_end for i, s in enumerate(new_segments))
    assert any(s['p_type'] == 'PT_LOAD' and s['p_flags'] == 5 and s['p_vaddr'] <= START and END <= s['p_vaddr'] + s['p_filesz'] for s in new_segments)
    assert external_calls(base) == [(a, 0x3e96fc0) for a in CALLS]
    assert external_calls(target) == [(a, 0x3e9719c) for a in CALLS]
    for native, stub in ((0x337b04c, 0x3e95834), (0x34a93f0, 0x3e95948)):
        assert branch(base, native) == branch(target, native) == stub
    for a in CALLS:
        assert branch(base, a) == 0x3e96fc0 and branch(target, a) == 0x3e9719c
    relocations = {}
    for s in new_elf.iter_sections():
        if s['sh_type'] == 'SHT_RELA':
            table = new_elf.get_section(s['sh_link'])
            for relocation in s.iter_relocations():
                if relocation['r_info_sym']:
                    relocations[relocation['r_offset']] = table.get_symbol(relocation['r_info_sym']).name
    wrapper_bytes = []
    for name, (start, end, plt, imported) in WRAPPERS.items():
        assert base[start:end] == target[start:end]
        adrp, ldr = struct.unpack_from('<II', target, plt)
        assert adrp & 0x9f00001f == 0x90000010 and ldr & 0xffc003ff == 0xf9400211
        immediate = (((adrp >> 5) & 0x7ffff) << 2) | ((adrp >> 29) & 3)
        if immediate & (1 << 20): immediate -= 1 << 21
        got = (plt & ~4095) + immediate * 4096 + ((ldr >> 10) & 4095) * 8
        assert relocations[got] == imported and base[plt:plt + 16] == target[plt:plt + 16]
        wrapper_bytes.append({'name': name, 'range': [hex(start), hex(end)], 'bytes': end - start,
                              'sha256': digest(target[start:end]), 'unchanged_from_251': True,
                              'plt': hex(plt), 'got': hex(got), 'dynamic_import': imported})
    assert base[0x367f000:0x3680000] == target[0x367f000:0x3680000]
    rows = wrapper_cases(target)
    common = {'ok': True, 'base_appFw_sha256': BASE_SHA, 'target_appFw_sha256': TARGET_SHA,
              'worker_code_sha256': CODE_SHA, 'camera_io': False, 'hardware_acceptance': 'pending'}
    abi = dict(common, schema='a7cr-sd-wrapper-execution-v252', case_count=len(rows), cases=rows,
               scope='Actual final AP wrappers and error mapper; only imported Fsys calls modeled.',
               provider_implementation_executed=False,
               timing_and_persistence='SDK timing, thread scheduling, actual media readiness and power-loss persistence are not established.')
    report = dict(common, schema='a7cr-sd-ap-space-sdk-abi-v252', wrapper_case_count=len(rows),
                  appFw_bytes=len(target), changed_bytes=changed,
                  allowed_changed_ranges=[[hex(a), hex(b)] for a, b in ALLOWED], only_allowed_ranges_changed=True,
                  reused_worker_region={'range': [hex(START), hex(END)], 'bytes': END - START,
                     'base_contains_published_251_worker': True, 'base_is_zero_cave': False,
                     'base_code_sha256': BASE_CODE_SHA, 'target_code_bytes': len(code),
                     'target_code_exact_elf_match': True, 'mapped_rx': True, 'constrained_padding': True},
                  startup_memory={'address': hex(state), 'bytes': 256, 'alignment_gap_bytes': 48,
                     'additional_p_memsz_bytes': 304, 'p_memsz_file_offset': '0xa0',
                     'p_memsz_before': '0x46ea7b8', 'p_memsz_after': '0x46ea8e8',
                     'original_end': hex(old_end), 'extended_end': hex(new_end),
                     'outside_all_original_allocated_sections': True, 'same_final_4k_page': True,
                     'p_filesz_and_other_program_headers_unchanged': True,
                     'zero_initialization_basis': 'ELF PT_LOAD p_memsz exceeds p_filesz; actual Sony loader acceptance remains hardware-pending.'},
                  hooks={'original_native_sites_unchanged': ['0x337b04c', '0x34a93f0'],
                     'factory_before': '0x3e96fc0', 'factory_after': '0x3e9719c',
                     'external_direct_branches_into_worker': [[hex(a), hex(b)] for a, b in external_calls(target)],
                     'legacy_250_worker_unchanged': base[0x3e90310:0x3e95834] == target[0x3e90310:0x3e95834]},
                  wrappers=wrapper_bytes, wrapper_and_error_mapper_page_sha256=digest(target[0x367f000:0x3680000]),
                  worker_elf_sha256=digest(raw_elf), verifier_sha256=digest(Path(__file__).read_bytes()),
                  limitations=['The 2.52 region replaces an already published 2.51 worker; it is not a new zero-filled cave.',
                    'Direct branch scans do not rule out arbitrarily computed pointers or separately loaded modules.',
                    'Wrapper execution models Fsys return values; no provider, SD media, driver, cache, latency or durability was tested.',
                    'Open flags are forwarded exactly; provider-level Create|Truncate semantics rely on the separately archived 2.51 Fsys analysis.'])
    output.mkdir(parents=True, exist_ok=False)
    for name, content in [('ap-space-sd-abi.json', report), ('sony-sd-wrapper-execution.json', abi)]:
        (output / name).write_text(json.dumps(content, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-ap', type=Path, required=True)
    parser.add_argument('--ap', type=Path, required=True)
    parser.add_argument('--worker-elf', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='New output directory; existing directories are refused')
    args = parser.parse_args()
    report = verify(args.base_ap, args.ap, args.worker_elf, args.output)
    print(json.dumps({'ok': report['ok'], 'changed_bytes': report['changed_bytes'],
                      'wrapper_cases': report['wrapper_case_count'], 'camera_io': False}))

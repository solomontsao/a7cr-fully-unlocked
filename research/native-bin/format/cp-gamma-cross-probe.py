"""Independent ABI/write-coverage instrumentation; original Gamma instructions run."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from unittest.mock import patch

if not __debug__:
    raise SystemExit('Run without -O; instruction assertions are required')
p = argparse.ArgumentParser()
p.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
p.add_argument('--cp', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
if a.output.exists():
    p.error('Use a new output path')
sys.path.insert(0, str(a.repo))
from tools.native_recipe.cp_gamma import NATIVE_GAMMA_BUILDER, NATIVE_GAMMA_SELECTOR, SELECTOR_CALL, build_gamma, prototype_patches
from tools.native_recipe.cp_gamma_probe import probe_gamma
from tools.native_recipe.cp_pack import CP_SHA256, CP_BASE
from tools.native_recipe.cp_audit import GAMMA_REFERENCE_SITES, GAMMA_BOUND_SITES
from unicorn import Uc, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_SP)

cp = a.cp.read_bytes()
assert hashlib.sha256(cp).hexdigest() == CP_SHA256
regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
        UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
        UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)
rows = []
def observed(*args, **kw):
    u = Uc(*args, **kw)
    row = {'running_builder': False, 'wrapper': None, 'selector': None,
           'callback': None, 'after': None, 'output_extent': 0, 'aux_extent': 0,
           'writes_outside_synthetic_RAM': []}
    rows.append(row)
    def snap():
        sp = u.reg_read(UC_ARM_REG_SP)
        return {'r': [u.reg_read(x) for x in regs], 'sp': sp,
                'stack_arg5': struct.unpack('<I', u.mem_read(sp, 4))[0]}
    def code(cpu, address, size, unused):
        if address == NATIVE_GAMMA_BUILDER: row['running_builder'] = True
        if not row['running_builder']: return
        if address == 0x125000: row['wrapper'] = snap()
        if address == NATIVE_GAMMA_SELECTOR: row['selector'] = snap()
        if address == 0x125100: row['callback'] = snap()
        if address == SELECTOR_CALL+4: row['after'] = snap()
    def write(cpu, access, address, size, value, unused):
        if not row['running_builder']: return
        if 0x30008000 <= address < 0x3000A000:
            row['output_extent'] = max(row['output_extent'], address + size - 0x30008000)
        elif 0x3000A000 <= address < 0x3001B000:
            row['aux_extent'] = max(row['aux_extent'], address + size - 0x3000A000)
        elif not 0x30000000 <= address < 0x30020000:
            row['writes_outside_synthetic_RAM'].append((address, size, value))
    # Restrict observations to the five ABI boundaries. A global code hook
    # would also instrument the controller's entire pack CRC during prepare.
    for address in (NATIVE_GAMMA_BUILDER, 0x125000, NATIVE_GAMMA_SELECTOR, 0x125100, SELECTOR_CALL+4):
        u.hook_add(UC_HOOK_CODE, code, begin=address, end=address)
    u.hook_add(UC_HOOK_MEM_WRITE, write)
    return u

with patch('unicorn.Uc', observed): report = probe_gamma(cp)
checks = []
for index, row in enumerate(rows):
    assert row['output_extent'] <= 0x1000 and row['aux_extent'] <= 0x1000
    if row['wrapper'] is None: continue
    before, native, callback, after = (row[k] for k in ('wrapper', 'selector', 'callback', 'after'))
    assert native is not None and callback is not None and after is not None
    assert native['r'][:4] == before['r'][:4]
    assert native['stack_arg5'] == before['stack_arg5']
    assert native['sp'] == before['sp'] - 48
    assert native['sp'] % 8 == callback['sp'] % 8 == before['sp'] % 8 == 0
    assert callback['r'][:4] == before['r'][:3] + [4]
    assert after['sp'] == before['sp']
    assert after['r'][4:] == before['r'][4:]
    checks.append({'execution_index': index, 'native_args_preserved': True,
                   'fifth_output_pointer_preserved': True, 'frame_bytes': 48,
                   'calls_8_byte_aligned': True, 'callback_args_exact': True,
                   'callee_saved_r4_r11_exact': True, 'stack_restored': True})
assert len(rows) == 94 and len(checks) == 41
# Pair every custom route with the original-instruction data oracle, and every
# rejected route with the untouched native path, including native global flags.
for index in range(0, 36, 3):
    assert rows[index]['writes_outside_synthetic_RAM'] == rows[index+1]['writes_outside_synthetic_RAM']
for index in range(36, 94, 2):
    assert rows[index]['writes_outside_synthetic_RAM'] == rows[index+1]['writes_outside_synthetic_RAM']
image = build_gamma(0x125000, 0x125100)
patches = prototype_patches(cp, image)
expected = {0x125000 - CP_BASE, SELECTOR_CALL - CP_BASE}
expected |= {x for low, high, reg in GAMMA_REFERENCE_SITES for x in (low, high)}
expected |= set(GAMMA_BOUND_SITES)
assert set(patches) == expected
result = {'schema': 'a7cr-gamma-independent-ABI-cross-review/1', 'ok': True,
          'source_sha256': CP_SHA256, 'camera_io': False,
          'gamma_wrapper_bytes': len(image.code), 'wrapper_sha256': hashlib.sha256(image.code).hexdigest(),
          'original_gamma_callees_stubbed': False, 'total_builder_executions': len(rows),
          'instrumented_wrapper_calls': len(checks), 'abi_checks': checks,
          'compared_output_bytes': 4096, 'compared_aux_bytes': 4096,
          'observed_max_output_extent': max(x['output_extent'] for x in rows),
          'observed_max_aux_extent': max(x['aux_extent'] for x in rows),
          'outside_RAM_write_sequences': sorted({tuple(x['writes_outside_synthetic_RAM']) for x in rows}),
          'native_global_write_sequences_match_oracle_and_fallback': True,
          'patch_fragment_count': len(patches),
          'patch_offsets_and_bytes': {hex(k): len(v) for k, v in sorted(patches.items())},
          'probe': report, 'joint_producer_activation_accepted': False,
          'capability_descriptor_release_allowed': False,
          'source_files': {name: hashlib.sha256((a.repo / name).read_bytes()).hexdigest()
                           for name in ('tools/native_recipe/cp_gamma.py', 'tools/native_recipe/cp_gamma_probe.py', 'tests/test_native_cp_gamma.py')}}
a.output.write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps({k: result[k] for k in ('ok', 'total_builder_executions', 'instrumented_wrapper_calls',
                                        'observed_max_output_extent', 'observed_max_aux_extent', 'patch_fragment_count')}))

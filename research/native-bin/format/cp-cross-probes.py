"""Independent negative-boundary observations of candidate CP primitives.

All RAM mutations deliberately violate still-unproven production lifetime
preconditions. This distinguishes primitive checks from producer acceptance.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
from unittest.mock import patch
import zlib

parser = argparse.ArgumentParser()
parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[3])
parser.add_argument('--cp', type=Path, default=os.environ.get('A7CR_NATIVE_CP_SOURCE'))
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
if args.cp is None:
    parser.error('Provide --cp or A7CR_NATIVE_CP_SOURCE')
if args.output.exists() or args.output.with_name('cp-cross-consumers.json').exists():
    parser.error('Use a new output report and consumer-report path')

sys.path.insert(0, str(args.repo))
from tools.native_recipe.cp_memory import replay_main_mmu
from tools.native_recipe.cp_runtime import build_runtime, TOKEN_BYTES
from tools.native_recipe.cp_runtime_probe import RuntimeMachine
from tools.native_recipe.cp_pack import CP_SHA256, PROPOSED_VA, RECORDS_OFFSET
from tools.native_recipe.schema import neutral_recipe
from unicorn import Uc, UcError

fragments = json.loads((args.repo/'tests/fixtures/native-source.json').read_text())
templates = tuple(bytes.fromhex(x['raw_hex']) for x in fragments['templates'])
routes = bytes.fromhex(fragments['table_routes']['raw_hex'])
image = build_runtime()

def machine():
    m = RuntimeMachine(image, templates, routes)
    m.configure_basis(neutral_recipe())
    m.set_request()
    m.load_recipes([neutral_recipe()]*6)
    assert m.prepare() == 1
    return m

rows = []
m = machine()
before = bytes(m.u.mem_read(m.token, TOKEN_BYTES))
m.set_request(epoch=2)
rejected = m.components()
cleared = bytes(m.u.mem_read(m.token, TOKEN_BYTES)) == bytes(TOKEN_BYTES)
m.set_request(epoch=1)
reused = m.components()
m.call('nr_end', m.token)
ended = m.components()
assert rejected == reused == ended == [0]*4 and cleared
rows.append(dict(case='component_mismatch_permanently_revokes_token', rejected=rejected,
    token_cleared=cleared, restoring_old_request_components=reused,
    explicit_end_disables_all=ended))

for kind in ('bank', 'basis', 'override', 'pack_payload'):
    m = machine()
    if kind == 'bank':
        m.u.mem_write(0x1794e60+0x196, b'\x01')
    elif kind == 'basis':
        m.u.mem_write(0x1794e60+0x1e0, b'\xff\x7f')
    elif kind == 'override':
        m.configure_basis(neutral_recipe(), override=True)
    else:
        m.u.mem_write(PROPOSED_VA+RECORDS_OFFSET+912+4, b'\xff\xff\xff\xff')
    components = m.components()
    fresh = m.prepare()
    assert fresh == 0 and m.components() == [0]*4
    assert all(components) if kind == 'pack_payload' else components == [0]*4
    rows.append(dict(case=f'{kind}_changes_after_prepare', components=components,
        use_time_revocation=components == [0]*4,
        new_prepare_rejects=fresh == 0,
        required_precondition='Serialized producer update and immutable pack/basis until every consumer ends'))

m = machine()
m.u.mem_write(0x110000, b'BAD!'+bytes([0x5a])*7318)
validated, prepared = m.call('nr_validate_pack'), m.prepare()
assert validated == prepared == 1 and all(m.components())
rows.append(dict(case='legacy_A7L6_not_bound_by_controller', validate=validated,
    prepare=prepared, required_integration='Replace every residual consumer with token-bound pack grid or add coherent legacy binding'))

m = machine()
m.load_recipes([None]*6, grids=[bytes([3])*1215]*6)
valid_reset = m.call('nr_validate_pack')
reset_status = m.prepare()
assert valid_reset == 1 and reset_status == 0 and m.components() == [0]*4
m.u.mem_write(PROPOSED_VA, b'BADMAGIC')
invalid = m.call('nr_validate_pack')
invalid_status = m.prepare()
assert invalid == 0 and invalid_status == 0
rows.append(dict(case='reset_and_invalid_share_prepare_zero', valid_reset_pack=valid_reset,
    invalid_pack=invalid, prepare_reset=reset_status, prepare_invalid=invalid_status,
    required_integration='Explicitly distinguish legal legacy residual mode from invalid native all-stage fallback'))

m = machine()
raw = bytearray(m.u.mem_read(PROPOSED_VA, 0x11280))
raw[68] ^= 1
struct.pack_into('<I', raw, 64, 0)
struct.pack_into('<I', raw, 64, zlib.crc32(raw))
m.u.mem_write(PROPOSED_VA, bytes(raw))
accepted = m.call('nr_validate_pack')
assert accepted == 0
rows.append(dict(case='native_table_crc_header_field_checked', accepted=bool(accepted),
    note='Both the native table bytes and its declared CRC are checked'))

m = machine()
m.set_request(context=0x4000)
try:
    m.prepare()
    unmapped_fault = False
except UcError as exc:
    unmapped_fault = True
    fault_text = str(exc)
assert unmapped_fault
rows.append(dict(case='context_requires_trusted_mapped_producer_pointer', exception=fault_text,
    required_integration='The actual owner hook must supply a proven live context; nonzero alignment alone is not provenance'))

cp = args.cp.read_bytes()
assert hashlib.sha256(cp).hexdigest() == CP_SHA256
instances = []
def ObservedUc(*a, **kw):
    instance = Uc(*a, **kw)
    instances.append(instance)
    return instance

with patch('unicorn.Uc', ObservedUc):
    baseline = replay_main_mmu(cp, executable_code=False)
    candidate = replay_main_mmu(cp, executable_code=True)
u0, u1 = instances
assert baseline['page_table_bases'] == candidate['page_table_bases']
l1 = baseline['page_table_bases'][0]
l1a = bytes(u0.mem_read(l1, 16384))
l1b = bytes(u1.mem_read(l1, 16384))
assert l1a == l1b
differences = []
tables = set()
for index in range(4096):
    entry = struct.unpack_from('<I', l1a, 4*index)[0]
    if entry & 3 != 1:
        continue
    base = entry & ~1023
    tables.add(base)
    a, b = bytes(u0.mem_read(base, 1024)), bytes(u1.mem_read(base, 1024))
    for page in range(256):
        old, new = struct.unpack_from('<I', a, page*4)[0], struct.unpack_from('<I', b, page*4)[0]
        if old != new:
            differences.append(dict(va=(index << 20) | (page << 12), old=old, new=new))
assert [r['va'] for r in differences] == [0x124000, 0x125000, 0x126000, 0x127000]
rows.append(dict(case='all_reachable_page_tables_compared', l1_bytes=16384,
    l1_byte_identical=True, l2_tables_compared=len(tables), changed_entries=differences,
    actual_hardware_mmu=False, post_init_lifetime_accepted=False))

# Reuse the actual three-wrapper/CP replay, retaining only its final emulator.
# This is still a fixed-RAM harness adapter, never a producer/scheduler hook.
from tools.native_recipe.cp_probe import probe_consumers
from tools.native_recipe.cp_consumers import (build_consumers, NATIVE_MATRIX,
                                             NATIVE_PRIMARY_CC1)
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
    UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
holder = []
def RetainedUc(*a, **kw):
    instance = Uc(*a, **kw)
    holder[:] = [instance]
    return instance
with patch('unicorn.Uc', RetainedUc):
    consumer_report = probe_consumers(cp, joint_controller=True)
args.output.with_name('cp-cross-consumers.json').write_text(json.dumps(consumer_report, indent=2)+'\n')
u = holder[0]
wrappers = build_consumers(0x125000, 0x125200)
ctx, root, token = 0x30000000, 0x30001000, 0x30005000
matrix_out, cc1_out = 0x30007000, 0x30007100
stack, stop = 0x3001f000, 0x3001e000
def call_original_or_wrapper(address, values, output):
    for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), values):
        u.reg_write(register, value)
    u.reg_write(UC_ARM_REG_SP, stack)
    u.reg_write(UC_ARM_REG_LR, stop | 1)
    u.mem_write(output, b'\xa5'*64)
    u.emu_start(address | 1, stop, count=120000)
    assert u.reg_read(UC_ARM_REG_PC) == stop and u.reg_read(UC_ARM_REG_SP) == stack
    return bytes(u.mem_read(output, 64))
matrix_args = (matrix_out, 1, ctx, 0)
matrix_native = call_original_or_wrapper(NATIVE_MATRIX, matrix_args, matrix_out)
matrix_custom = call_original_or_wrapper(wrappers.entries['matrix'], matrix_args, matrix_out)
assert matrix_custom != matrix_native
u.mem_write(root+3, b'\x01')
u.mem_write(root+0x1e0, struct.pack('<I', 1))
u.mem_write(root+0x6b, b'\x02')
u.mem_write(0x1794961, b'\x01')
cc1_args = (cc1_out, 0, ctx, 0)
cc1_native = call_original_or_wrapper(NATIVE_PRIMARY_CC1, cc1_args, cc1_out)
cc1_after_revocation = call_original_or_wrapper(wrappers.entries['primary_cc1'], cc1_args, cc1_out)
assert cc1_after_revocation == cc1_native
assert bytes(u.mem_read(token, TOKEN_BYTES)) == bytes(TOKEN_BYTES)
assert bytes(u.mem_read(matrix_out, 64)) == matrix_custom
rows.append(dict(case='later_native_fallback_cannot_undo_earlier_matrix_output',
    matrix_custom_bytes_generated=True, later_override_revokes_token=True,
    cc1_native_fallback_exact=True, earlier_matrix_buffer_unchanged=True,
    mixed_producer_buffers_observed=True, actual_ISP_upload_executed=False,
    required_integration='One prechecked producer transaction with joint commit or discarded/restored outputs'))

report = dict(schema='a7cr-native-independent-cross-probes/1', camera_io=False,
    cp_sha256=CP_SHA256, controller_bytes=len(image.code),
    controller_sha256=hashlib.sha256(image.code).hexdigest(), controller_source_sha256=image.source_sha256,
    observations=rows, production_producer_hooks_executed=False,
    complete_pipeline_accepted=False, capability_descriptor_release_allowed=False)
args.output.write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps({'observations':len(rows), 'controller_bytes':len(image.code),
    'changed_pages':len(differences), 'complete_pipeline_accepted':False, 'camera_io':False}))

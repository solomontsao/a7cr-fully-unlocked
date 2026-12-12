# HISTORICAL: this script captures the pre-fix controller behavior.
# It is expected to fail its former-behavior assertions on the repaired source.
"""Independent negative-boundary observations of candidate CP primitives.

All RAM mutations deliberately violate still-unproven production lifetime
preconditions. This distinguishes primitive checks from producer acceptance.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from unittest.mock import patch
import zlib

parser = argparse.ArgumentParser()
parser.add_argument('--repo', type=Path, required=True)
parser.add_argument('--cp', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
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
unchanged = bytes(m.u.mem_read(m.token, TOKEN_BYTES)) == before
m.set_request(epoch=1)
reused = m.components()
m.call('nr_end', m.token)
ended = m.components()
assert rejected == [0]*4 and unchanged and all(reused) and ended == [0]*4
rows.append(dict(case='component_mismatch_does_not_erase_token', rejected=rejected,
    token_unchanged=unchanged, restoring_old_request_reuses_token=reused,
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
    assert all(components) and fresh == 0 and m.components() == [0]*4
    rows.append(dict(case=f'{kind}_changes_after_prepare', old_components_returned=components,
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
rows.append(dict(case='native_table_crc_header_field_is_not_checked', accepted=bool(accepted),
    note='Native table bytes are independently compared; this is canonical-metadata drift, not arbitrary table acceptance'))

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

report = dict(schema='a7cr-native-independent-cross-probes/1', camera_io=False,
    cp_sha256=CP_SHA256, controller_bytes=len(image.code),
    controller_sha256=hashlib.sha256(image.code).hexdigest(), controller_source_sha256=image.source_sha256,
    observations=rows, production_producer_hooks_executed=False,
    complete_pipeline_accepted=False, capability_descriptor_release_allowed=False)
args.output.write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps({'observations':len(rows), 'controller_bytes':len(image.code),
    'changed_pages':len(differences), 'complete_pipeline_accepted':False, 'camera_io':False}))

"""Exact 2.52 -> 2.53 AP diagnostic identity update; no loader behavior change.

Zig reorders two 8-byte constant-pool entries when the worker's version changes.
The two corresponding LDR immediates follow that reorder. A separate MOV writes
the startup version. All other worker bytes, ELF headers, memory ownership,
thread hooks, resource geometry, and transaction/recovery code remain identical.
"""
from __future__ import annotations

import hashlib

from .build import ENTRY, END
from .patch_ap_252 import memory_layout, MARKER_RANGE

BASE_SHA = '6594310363c5f5c9131075b713e1a5bf5e25943cfe0a7bbaefad3666c94ed93a'
BASE_CODE_SHA = 'd51e166e26644167ba27bce1877a1f0f45a1d2a72ad6fe2889c72db489742485'
CODE_SHA = '9e43754279f774418b9dd1e94d4e32423d3e892001452c7433e85a43e82047a2'
CODE_SIZE = 25133
SYMBOLS = {'a7cr_sync_entry': '0x3e96000', 'a7cr_sync_start': '0x3e9719c',
           'a7cr_languages': '0x3e9b705', 'a7cr_startup_state': '0x98a1f00',
           'a7cr_once': '0x98a1f00'}
# Exact file offsets, old bytes, new bytes. No arbitrary new worker is accepted.
WINDOWS = (
    (0x3e96080, '017941fd', '017d41fd'),
    (0x3e989e0, '037d41fd', '037941fd'),
    (0x3e9b1ac, '4d4a8052', '6d4a8052'),
    (0x3e9b2f0, '0400000060ffffff5202000000000000',
                 '53020000000000000400000060ffffff'),
)
PATCH_RANGES = sorted([MARKER_RANGE] + [(a, a + len(bytes.fromhex(old))) for a, old, _ in WINDOWS])


def patch(ap, code, build):
    assert hashlib.sha256(ap).hexdigest() == BASE_SHA, 'Wrong 2.52 AP base'
    assert len(code) == CODE_SIZE and hashlib.sha256(code).hexdigest() == CODE_SHA
    assert build['code_sha256'] == CODE_SHA and build['code_bytes'] == CODE_SIZE
    assert build['entry'] == hex(ENTRY) and build['cave_end'] == hex(END)
    assert build['symbols'] == SYMBOLS
    assert hashlib.sha256(ap[ENTRY:ENTRY + CODE_SIZE]).hexdigest() == BASE_CODE_SHA
    layout = memory_layout(ap, patched=True)
    out = bytearray(ap)
    for at, before, after in WINDOWS:
        before, after = bytes.fromhex(before), bytes.fromhex(after)
        assert len(before) == len(after) and ap[at:at + len(before)] == before
        out[at:at + len(after)] = after
    # This also proves every unlisted code byte equals the reproducible build.
    assert out[ENTRY:ENTRY + CODE_SIZE] == code
    a, b = MARKER_RANGE
    assert ap[a:b] == b'A7C2H001A7CRIC06'
    out[a:b] = b'A7C2H001A7CRIC07'
    assert memory_layout(out, patched=True) == layout
    previous = 0
    for a, b in PATCH_RANGES:
        assert out[previous:a] == ap[previous:a]
        previous = b
    assert out[previous:] == ap[previous:] and len(out) == len(ap)
    assert sum(a != b for a, b in zip(ap, out)) == 16
    # Allocation-failure vector unchanged; worker version is the only changed
    # value loaded from the reordered pool. Startup MOV changes 0x252 to 0x253.
    assert ap[0x3e9b2f0:0x3e9b2f8] == out[0x3e9b2f8:0x3e9b300]
    assert ap[0x3e9b2f8:0x3e9b300] == bytes.fromhex('5202000000000000')
    assert out[0x3e9b2f0:0x3e9b2f8] == bytes.fromhex('5302000000000000')
    return bytes(out), {
        'base_appFw_sha256': BASE_SHA, 'appFw_sha256': hashlib.sha256(out).hexdigest(),
        'patched_ap_ranges': [[hex(a), hex(b)] for a, b in PATCH_RANGES],
        'actual_changed_bytes': 16, 'startup_memory': layout,
        'worker_behavior_unchanged_except_diagnostic_version': True,
        'elf_headers_unchanged': True, 'thread_hooks_unchanged': True,
        'camera_io': False,
    }

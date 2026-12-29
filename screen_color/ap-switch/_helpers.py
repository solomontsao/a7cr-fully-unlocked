"""Shared helpers for the V4-A S-A AP-switch test-suite (unittest, no pytest).

The Unicorn memory layout mirrors ``deliveries/A7CR-屏幕校准工具-20261221/
port/live-ap/tests/_helpers.py`` but is adapted for the S-A helper: the on/off
getter ``0x27795ac`` reads ``0x07e73038`` and the three restored clamp sites
live at ``0x2578868`` / ``0x2b2c5f0`` (mapped here as well).
"""
from __future__ import annotations

import hashlib
import struct
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import ap_switch as sw  # noqa: E402


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@lru_cache(maxsize=None)
def rprime() -> bytes:
    return sw.load_rprime()


@lru_cache(maxsize=None)
def stock() -> bytes:
    return sw.load_stock()


@lru_cache(maxsize=None)
def v3_appfw() -> bytes:
    return sw.load_v3_appfw()


@lru_cache(maxsize=None)
def switch_candidate() -> bytes:
    b = sw.apply_switch(rprime())
    assert sha256(b) == sw.SA_CANDIDATE_SHA256
    return b


# ---- AArch64 Unicorn memory layout for the AP helper tests -----------------
A64_PAGES = (
    (0x017B0000, 0x2000),   # speech gate + cave (0x17b07fc..0x17b096c)
    (0x01C11000, 0x2000),   # 0x7d1/0x7d2/0x7d3 notify tails + clamp A
    (0x024D3000, 0x1000),   # AP_QUEUE_EVF_TEMP_FN 0x24d3208 (stub)
    (0x02507000, 0x2000),   # AP_NOTIFY_FN 0x25071b4 (stub)
    (0x02578000, 0x1000),   # clamp B 0x2578868
    (0x02779000, 0x2000),   # getters 0x27795ac / 0x2779600 / 0x277963c (real code)
    (0x02B2C000, 0x1000),   # clamp C 0x2b2c5f0
    (0x034C6000, 0x1000),   # Sony sequence step body 0x34c6600..
    (0x034E3000, 0x2000),   # post-send helper 0x34e3984 (stub)
    (0x034E5000, 0x1000),   # AP_BB_SEND_FN 0x34e5a14 (stub)
    (0x034E9000, 0x2000),   # AP_EVF_TEMP_SEND_FN 0x34e9068 (real code)
    (0x03683000, 0x1000),   # trace begin/end 0x368380c / 0x36838cc (stubs)
    (0x04C67000, 0x1000),   # rodata jump table of the EVF send (0x4c671b0)
    (0x07E73000, 0x1000),   # Sony setting cells 0x07e73038/60/88
    (0x10000000, 0x10000),  # stack + record scratch
)
REAL_REGIONS = (
    (0x017B0000, 0x2000), (0x01C11000, 0x2000), (0x02578000, 0x1000),
    (0x02779000, 0x2000), (0x02B2C000, 0x1000), (0x034C6000, 0x1000),
    (0x034E9000, 0x2000), (0x04C67000, 0x1000),
)

QUEUE_FN = sw.AP_QUEUE_EVF_TEMP_FN
NOTIFY_FN = sw.AP_NOTIFY_FN
SEND_FN = sw.AP_BB_SEND_FN
EVF_SEND_FN = sw.AP_EVF_TEMP_SEND_FN
POST_FN = 0x034E3984            # called after the BB send inside EVF send
TRACE_BEGIN = 0x0368380C        # Sony trace hooks used by the sequence step
TRACE_END = 0x036838CC
ONOFF_CELL = 0x07E73038         # read by AP_GET_ONOFF_FN (0 = On, 1 = Off)
TEMP_CELL = 0x07E73060          # read by AP_GET_TEMP_FN
PROFILE_CELL = 0x07E73088       # read by AP_GET_PROFILE_FN
STACK_TOP = 0x10008000
SENTINEL = 0x1000FFF0
RECORD = 0x10009100
VALUE_PTR = 0x10009000
RET_OPCODE = struct.pack('<I', 0xD65F03C0)


def build_a64(image: bytes, *, stub_evf_send: bool = False):
    """Map candidate appFw regions + scratch; return a Unicorn AArch64 Uc.

    Stubs (single ``ret``) overwrite QUEUE, NOTIFY, BB_SEND, POST and the two
    trace hooks.  The Sony getters, the sequence step body and the EVF send
    are real code unless ``stub_evf_send`` is set.
    """
    from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM

    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    for start, size in A64_PAGES:
        uc.mem_map(start, size)
    for start, size in REAL_REGIONS:
        uc.mem_write(start, image[start:start + size])
    for stub in (QUEUE_FN, NOTIFY_FN, SEND_FN, POST_FN, TRACE_BEGIN, TRACE_END):
        uc.mem_write(stub, RET_OPCODE)
    if stub_evf_send:
        uc.mem_write(EVF_SEND_FN, RET_OPCODE)
    return uc

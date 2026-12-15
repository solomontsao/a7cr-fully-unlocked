"""Strict AP/CP capability decoding; deliberately no installation or emitter.

A valid descriptor describes a promise made by a separately accepted firmware
installation. Parsing it cannot establish lifecycle or joint-commit acceptance.
An all-zero descriptor alone is not proof of a legacy CP: the AP also checks
that the entire prospective native pack window is zero.
"""
from __future__ import annotations

from dataclasses import dataclass
import struct

from .schema import CONTRACTS
from .cp_pack import PACK_BYTES, PROPOSED_FILE_OFFSET

FILE_OFFSET = 0x1B300
BYTES = 64
SNAPSHOT_OFFSET = 0x8000
SNAPSHOT_BYTES = PROPOSED_FILE_OFFSET + PACK_BYTES - SNAPSHOT_OFFSET


@dataclass(frozen=True)
class NativeCapability:
    contract: int
    abi_sha256: str


def decode_capability(raw):
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != BYTES:
        raise ValueError('native capability must contain exactly 64 bytes')
    if not any(raw):
        return None
    magic, version, offset, size, pack_offset, pack_size, flags, abi = struct.unpack('<8s6I32s', raw)
    if (version not in CONTRACTS or magic != f'A7NRAP0{version}'.encode('ascii')
            or (offset, size, pack_offset, pack_size, flags) !=
            (SNAPSHOT_OFFSET, SNAPSHOT_BYTES, PROPOSED_FILE_OFFSET, PACK_BYTES, 1)
            or abi.hex() != CONTRACTS[version][2]):
        raise ValueError('unsupported or inconsistent native capability contract')
    return NativeCapability(version, abi.hex())


def require_package_contract(raw_descriptor, raw_package):
    """Read-only compatibility check. Never authorize a firmware installation."""
    from tools.sd_lut.native_bin import NativeBIN, parse_package
    from tools.sd_lut.native_bin_v9 import NativeBIN9, MAGIC as V9_MAGIC
    capability = decode_capability(raw_descriptor)
    package = NativeBIN9.parse(raw_package) if raw_package[:8] == V9_MAGIC else parse_package(raw_package)
    if isinstance(package, NativeBIN9) or (capability is not None and capability.contract == 4):
        if not isinstance(package, NativeBIN9) or capability is None or capability.contract != 4:
            raise ValueError('2.70 requires exactly the v9/revision-4 package and consumer capability')
        return capability
    if isinstance(package, NativeBIN) and (
            capability is None or (package.native_contract != capability.contract
                                   and (capability.contract, package.native_contract) != (3, 2))):
        raise ValueError('BIN native contract differs from target capability; explicit migration is required')
    return capability

"""Assemble the exact 2.70 CP candidate used by AP/CP offline verification.

The capability is emitted only together with the strict linked consumers and
their cold state. This is a CP image, not a DAT, updater or hardware acceptance
certificate. The report binds every byte to the pinned source and package.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct

from .capability import (BYTES as CAPABILITY_BYTES, FILE_OFFSET as CAPABILITY_FILE,
                         SNAPSHOT_BYTES, SNAPSHOT_OFFSET, decode_capability)
from .cp_bundle import ComponentBundle, build_bundle
from .cp_memory import STATE_FILE, STATE_BYTES
from .cp_pack import CP_BASE, CP_SHA256, PACK_BYTES, PROPOSED_FILE_OFFSET, compile_pack
from .schema import SD270_ABI_SHA256


@dataclass(frozen=True)
class CPImage270:
    raw: bytes
    report: dict


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _assemble(cp, package, bundle):
    from tools.sd_lut.a7cr6 import fnv1a32
    from tools.sd_lut.native_bin_v9 import NativeBIN9

    if _sha(cp) != CP_SHA256:
        raise ValueError('2.70 image requires the exact pinned A7CR CP source')
    expected = dict(target='2.70', format=9, native_contract=4, accepts_legacy=False,
                    parameter21=True, residual_only=False, modes=['NATIVE', 'RESET'])
    if not isinstance(bundle, ComponentBundle) or bundle.report.get('sd_input') != expected:
        raise ValueError('2.70 image requires the complete strict revision-4 bundle')
    if (bundle.report.get('cp_sha256') != CP_SHA256
            or not all(bundle.report.get(key) is True for key in (
                'frame_storage_linked', 'startup_guard_linked', 'source_adapters_linked',
                'publication_component_linked', 'upload_receipt_linked'))):
        raise ValueError('2.70 image is missing a required linked consumer')
    # A report flag cannot stand in for the actual linked code bytes.
    rows = {row['name']: row for row in bundle.report['code']}
    if set(rows) != set(bundle.images) or len(rows) != 16:
        raise ValueError('2.70 component set differs from the complete runtime')
    for name, image in bundle.images.items():
        if (bundle.fragments.get(image.base - CP_BASE) != image.code
                or rows[name]['sha256'] != _sha(image.code)
                or rows[name]['bytes'] != len(image.code)):
            raise ValueError('2.70 linked component bytes differ from their build report')
    # Code presence is insufficient: every original caller redirect and
    # prescribed state fragment must still be part of the same linked build.
    manifest = bundle.report.get('fragments', [])
    spans = {int(row['file'], 16): row for row in manifest}
    if len(spans) != len(manifest) or set(spans) != set(bundle.fragments):
        raise ValueError('2.70 linked hook/state fragment set differs from its build report')
    for offset, data in bundle.fragments.items():
        row = spans[offset]
        if (row['bytes'] != len(data) or row['after_sha256'] != _sha(data)
                or row['before_sha256'] != _sha(cp[offset:offset+len(data)])):
            raise ValueError('2.70 linked hook/state fragment bytes differ from their build report')
    doc = NativeBIN9.parse(package)
    pack, pack_report = compile_pack(cp, doc.native_recipes, doc.residuals, contract=4)
    mirror = (b'A7L6' + struct.pack('<7I', 0x10006, *[fnv1a32(g) for g in doc.residuals])
              + b''.join(doc.residuals))
    assert len(mirror) == 7322
    capability = struct.pack('<8s6I32s', b'A7NRAP04', 4, SNAPSHOT_OFFSET, SNAPSHOT_BYTES,
                             PROPOSED_FILE_OFFSET, PACK_BYTES, 1,
                             bytes.fromhex(SD270_ABI_SHA256))
    assert decode_capability(capability).contract == 4
    pieces = [(offset, data, 'runtime') for offset, data in bundle.fragments.items()]
    pieces += [(SNAPSHOT_OFFSET, mirror, 'residual_mirror'),
               (PROPOSED_FILE_OFFSET, pack, 'complete_native_pack'),
               (CAPABILITY_FILE, capability, 'paired_capability')]
    pieces.sort()
    result = bytearray(cp)
    previous = 0
    for offset, data, kind in pieces:
        if not data or not previous <= offset < offset + len(data) <= len(cp):
            raise ValueError('2.70 image has overlapping or invalid installation spans')
        previous = offset + len(data)
        result[offset:previous] = data
    # Cold metadata contains only the prescribed magic/list-head constants.
    # No successful producer, publication, validation or startup receipt is
    # authored by this assembly step.
    state = bytes(result[STATE_FILE:STATE_FILE + STATE_BYTES])
    for relative, size in ((4, 124), (0x80, 256), (0x184, 76), (0x1D0, 0xC0),
                           (0x2AC, 0x54)):
        if any(state[relative:relative + size]):
            raise ValueError('2.70 image contains non-cold transaction state')
    return bytes(result), doc, pack_report, pieces, state


def build_image(cp: bytes, package: bytes, *, bundle=None) -> CPImage270:
    """Link code, complete v9 data and cold state into one reviewable image.

    ``bundle`` may reuse the same build used for instruction verification. It
    never accepts a legacy, generic revision-3 or component-only target.
    """
    bundle = build_bundle(cp, frames=True, sd270=True) if bundle is None else bundle
    raw, doc, pack, pieces, state = _assemble(cp, package, bundle)
    report = dict(schema='a7cr-cp-image-270/1', firmware='2.70', candidate=True,
        source_cp_sha256=CP_SHA256, cp_sha256=_sha(raw), bytes=len(raw),
        image_builder_sha256=_sha(Path(__file__).read_bytes()),
        package_sha256=_sha(package), native_contract=4, transport_version=9,
        native_abi_sha256=SD270_ABI_SHA256, slot_modes=list(doc.modes),
        pack_sha256=pack['sha256'], capability=dict(file=CAPABILITY_FILE,
            bytes=CAPABILITY_BYTES, sha256=_sha(raw[CAPABILITY_FILE:CAPABILITY_FILE+CAPABILITY_BYTES]),
            paired_with_complete_runtime=True),
        cold_state=dict(file=STATE_FILE, bytes=STATE_BYTES, sha256=_sha(state),
                        successful_stage_receipts=0, published_epoch=0, startup_claims=0),
        component_code=bundle.report['code'], component_sources=bundle.report['source_sha256'],
        changed_spans=[dict(file=at, bytes=len(data), kind=kind,
                            before_sha256=_sha(cp[at:at+len(data)]), after_sha256=_sha(data))
                       for at, data, kind in pieces],
        software_verification='assembled; instruction and transaction evidence reported separately',
        device_io=False, hardware_latch_confirmed=False, hardware_acceptance=False,
        dat_created=False, updater_modified=False)
    return CPImage270(raw, report)


def verify_image(cp, bundle, package, candidate):
    """Reconstruct all bytes, including untouched source, before replay/use."""
    if not isinstance(candidate, CPImage270):
        raise ValueError('Expected a 2.70 CP image and its exact build report')
    expected = build_image(cp, package, bundle=bundle)
    if candidate.raw != expected.raw or candidate.report != expected.report:
        raise ValueError('2.70 CP image or provenance differs from the exact linked build')
    return candidate.report

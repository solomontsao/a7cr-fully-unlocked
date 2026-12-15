"""Materialize the existing 70 UI files from one strict 2.70/v9 package.

The source is the exact independently extracted 2.53 UI set. Only its already
allocated six string fields and 24 icon payloads change. This pure operation
returns files and permitted in-file ranges; it does not edit a filesystem,
allocate storage, access a camera, or attest to CP/hardware activation.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import json
import struct

from tools.sd_lut.native_bin_v9 import NativeBIN9

SOURCE_UI_SHA256 = '3c4910667b78b7e33609067e13860aab6c87f9a954ae41964cc351ae5020575d'
IMAGE_PATHS = tuple(f'/usr/share/app/image_{bank:02}_32_IPSX.uxc' for bank in range(2))


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def ui_digest(files):
    """Bind membership, complete file sizes and every source/target byte."""
    rows = sorted((path, len(raw), _sha(raw)) for path, raw in files.items())
    return _sha(json.dumps(rows, separators=(',', ':')).encode('ascii'))


@dataclass(frozen=True)
class MaterializedUI270:
    files: dict[str, bytes]
    ranges: dict[str, tuple[tuple[int, int], ...]]
    report: dict


def materialize_ui_270(original: Mapping[str, bytes], package: bytes) -> MaterializedUI270:
    """Return 70 same-length files, fixed write ranges, and v9 provenance.

    ``ranges`` contains the permitted half-open byte intervals within each
    existing file, including unchanged bytes inside a replaced fixed field.
    Image ranges are the existing payload areas, never UXC indexes or tails.
    Source membership/hash cannot be bypassed with a caller-supplied flag.
    """
    if (not isinstance(original, Mapping) or len(original) != 70
            or any(type(path) is not str or type(raw) is not bytes
                   for path, raw in original.items())
            or ui_digest(original) != SOURCE_UI_SHA256):
        raise ValueError('2.70 UI requires the complete exact pinned 2.53 resource set')
    doc = NativeBIN9.parse(package)
    output, ranges, rows = {}, {}, []
    language_count = 0
    for path, source in sorted(original.items()):
        data = bytearray(source)
        if path in IMAGE_PATHS:
            bank = IMAGE_PATHS.index(path)
            if data[-16:-8] != b'A7CBANK2':
                raise ValueError('Pinned image resource has no fixed bank footer')
            start, actual_bank = struct.unpack_from('<2I', data, len(data) - 8)
            chunks = [icon['payload'] for i, icon in enumerate(doc.icons)
                      if (i % 4 == 3) == bool(bank)]
            body = b''.join(chunks)
            if actual_bank != bank or start + len(body) + 16 != len(data):
                raise ValueError('2.70 icons must fit the exact existing resource bank')
            spans = ((start, start + len(body)),)
            data[start:-16] = body
        else:
            if (not path.startswith('/usr/share/app/string_')
                    or not path.endswith(('_horizontal.uxc', '_vertical.uxc'))
                    or data[-16:-8] != b'A7CNAME2'):
                raise ValueError('Unexpected 2.70 language resource')
            start, count = struct.unpack_from('<2I', data, len(data) - 8)
            if count != 6 or start + count * 36 + 16 != len(data):
                raise ValueError('Language fields must use the existing six-slot allocation')
            spans = tuple((start + slot * 36 + 4, start + slot * 36 + 36)
                          for slot in range(6))
            for slot, (begin, end) in enumerate(spans):
                if struct.unpack_from('<I', data, begin - 4)[0] != 0x1E00AB2C + slot:
                    raise ValueError('Language resource slot identity differs')
                data[begin:end] = doc.long_names[slot].encode('ascii').ljust(32, b'\0')
            language_count += 1
        result = bytes(data)
        if len(source) != len(result):
            raise ValueError('2.70 UI materialization changed an existing file length')
        cursor = 0
        for begin, end in spans:
            if not cursor <= begin < end <= len(source) or source[cursor:begin] != result[cursor:begin]:
                raise ValueError('2.70 UI materialization escaped its fixed fields')
            cursor = end
        if source[cursor:] != result[cursor:]:
            raise ValueError('2.70 UI materialization changed resource metadata')
        output[path], ranges[path] = result, spans
        rows.append(dict(path=path, bytes=len(result), source_sha256=_sha(source),
                         sha256=_sha(result), changed=source != result,
                         permitted_ranges=[dict(start=a, end=b) for a, b in spans]))
    if language_count != 68 or not all(path in output for path in IMAGE_PATHS):
        raise ValueError('2.70 UI requires 68 languages and both fixed image banks')
    report = dict(schema='a7cr-ui-270/1', firmware='2.70', transport_version=9,
        native_contract=4, source_ui_sha256=SOURCE_UI_SHA256,
        ui_sha256=ui_digest(output), package_sha256=_sha(doc.raw),
        files=70, language_files=68, replaced_string_fields=408, icons=24,
        source_bytes=sum(map(len, original.values())), target_bytes=sum(map(len, output.values())),
        same_file_lengths=True, allocation_changed=False,
        changed_files=sum(row['changed'] for row in rows), resources=rows,
        slots=[dict(slot=slot + 1, name=doc.long_names[slot], code=doc.short_codes[slot],
                    mode=doc.modes[slot], views=[dict(view=icon['view'],
                        payload_sha256=_sha(icon['payload']), raster_sha256=_sha(icon['raw']))
                        for icon in doc.icons[slot * 4:slot * 4 + 4]])
               for slot in range(6)],
        device_io=False, filesystem_written=False, hardware_acceptance=False)
    return MaterializedUI270(output, ranges, report)

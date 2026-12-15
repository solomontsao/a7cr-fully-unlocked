"""Offline A7CR6.BIN inspection, asset export/render and explicit asset packing."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from tools.sd_lut.a7cr6 import (A7CR6, FormatError, VIEWS, VIEW_KEYS,
                               build, fnv1a32)
from tools.sd_lut.native_bin import NativeBIN, MAX_BIN_SIZE, parse_package, build as build_native, migrate_native_contract, enable_profile21

RELEASE_SHA256 = '731a2abbb051ef4cfda484183799b22a2347c4ae3ae6102a6abb5870b50245f7'
RELEASE_SHA256_V7 = '56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3'
RELEASE_HASHES = {6: RELEASE_SHA256, 7: RELEASE_SHA256_V7}
MANIFEST_SCHEMA = 'a7cr-sd-lut-assets/1'
MANIFEST_SCHEMA_V8 = 'a7cr-sd-lut-assets/2'
MANIFEST_SCHEMA_ABSOLUTE = 'a7cr-sd-lut-assets/3'
MANIFEST_SCHEMA_PROFILE = 'a7cr-sd-lut-assets/4'


def _load_package(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_BIN_SIZE + 1)
    return parse_package(raw)


def _assets(package):
    return package.legacy if isinstance(package, NativeBIN) else package


def inspect(path, *, require_release=False):
    package = _load_package(path)
    doc = _assets(package)
    digest = hashlib.sha256(package.raw).hexdigest()
    if require_release and digest != RELEASE_HASHES.get(package.format_version):
        raise FormatError('File has no matching pinned published v%d companion' % package.format_version)
    slots = []
    for k in range(6):
        table = doc.tables[k][0]
        icons = []
        for icon in doc.icons:
            if icon['slot'] != k + 1:
                continue
            icons.append({'id': '0x%08x' % icon['index'],
                          **{key: icon[key] for key in ('selected', 'view', 'image_bank', 'code',
                                                        'width', 'height', 'stride', 'payload_offset')},
                          'payload_bytes': len(icon['payload']),
                          'payload_sha256': hashlib.sha256(icon['payload']).hexdigest(),
                          'decoded_sha256': hashlib.sha256(icon['raw']).hexdigest()})
        slots.append({'slot': k + 1, 'name': doc.long_names[k], 'code': doc.short_codes[k],
                      'table_bytes': len(table), 'table_sha256': hashlib.sha256(table).hexdigest(),
                      'cp_fnv1a32': '%08x' % fnv1a32(table), 'icons': icons})
    if isinstance(package, NativeBIN):
        for slot, recipe in zip(slots, package.native_recipes):
            slot['native_active'] = recipe is not None
            slot['native_basis_sha256'] = recipe['basis']['sha256'] if recipe is not None else None
            for icon in slot['icons']:
                icon['payload_offset'] += 128
    reencoded = build(doc.to_slots(), format_version=doc.format_version)
    if isinstance(package, NativeBIN):
        reencoded = build_native(reencoded, package.native_recipes, native_contract=package.native_contract)
    return {'schema': 'a7cr-sd-lut-inspection/2', 'ok': True, 'bytes': len(package.raw),
            'format_version': package.format_version, 'physical_icon_count': len(doc.icons),
            'native_contract': package.native_contract if isinstance(package, NativeBIN) else None,
            'sha256': digest, 'matches_published_247_companion': digest == RELEASE_SHA256,
            'matches_published_249_companion': digest == RELEASE_SHA256_V7,
            'literal_reencoding_identical': reencoded == package.raw,
            'checks': ['fixed_layout_and_eof', 'header_crc32', 'signed_7_bit_coefficients', 'names_crc32',
                       'name_and_code_constraints', 'icon_directory_id_bank_variant_size',
                       'icon_crc32', 'icon_f0_decode', 'icon_code_matches_slot'],
            'table_payload_has_stored_checksum': isinstance(package, NativeBIN), 'slots': slots,
            'native_integrity': 'whole-package SHA-256 and strict native ABI' if isinstance(package, NativeBIN) else None,
            'semantic_image_ocr_performed': False,
            'camera_io': False, 'hardware_acceptance': 'pending'}


def _pillow():
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise FormatError('PNG/render commands require Pillow; install requirements-sd-lut.txt') from exc
    return Image, ImageDraw


def _new_file(path, data):
    path = Path(path)
    with path.open('xb') as stream:
        stream.write(data)


def _image(icon):
    Image, _ = _pillow()
    pixels = []
    for y in range(icon['height']):
        for x in range(icon['width']):
            v = struct.unpack_from('<H', icon['raw'], 2 * (y * icon['stride'] + x))[0]
            pixels.append(((v >> 12) * 17, ((v >> 8) & 15) * 17, ((v >> 4) & 15) * 17, (v & 15) * 17))
    image = Image.new('RGBA', (icon['width'], icon['height']))
    image.putdata(pixels)
    return image


def export_assets(path, output, *, png=False):
    package = _load_package(path)
    doc = _assets(package)
    if png:
        _pillow()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    slots = []
    for k in range(6):
        table_name = 'slot%d-lut.bin' % (k + 1)
        _new_file(output / table_name, doc.tables[k][0])
        icons, derived = {}, []
        for view in VIEWS:
            icon = doc.icon_for(k + 1, view)
            filename = 'slot%d-%s.rgba4444le' % (k + 1, view)
            _new_file(output / filename, icon['raw'])
            icons[view] = filename
            if icon['derived']:
                derived.append(view)
            if png:
                with (output / ('slot%d-%s.png' % (k + 1, view))).open('xb') as stream:
                    _image(icon).save(stream, format='PNG')
        slots.append({'slot': k + 1, 'name': doc.long_names[k], 'code': doc.short_codes[k],
                      'table': table_name, 'icons': icons, 'derived_on_export': derived})
        if isinstance(package, NativeBIN):
            recipe = package.native_recipes[k]
            recipe_name = 'slot%d-native.json' % (k + 1) if recipe is not None else None
            if recipe_name is not None:
                _new_file(output / recipe_name, (json.dumps(recipe, sort_keys=True, indent=2) + '\n').encode())
            slots[-1]['native_recipe'] = recipe_name
    manifest = {'schema': MANIFEST_SCHEMA_V8 if isinstance(package, NativeBIN) else MANIFEST_SCHEMA, 'format_version': package.format_version,
                'source_sha256': hashlib.sha256(package.raw).hexdigest(), 'slots': slots,
                'asset_encoding': 'RAW: RGBA4444 little-endian u16; large 70x35 stride80; small 58x30 stride64. PNG: exact visible dimensions.',
                'note': 'Names/codes and the pixels drawn in each asset are the author responsibility. No OCR or LUT brand verification. Exported v6 small views are deterministic derivatives.'}
    if isinstance(package, NativeBIN) and package.native_contract == 2:
        manifest.update(schema=MANIFEST_SCHEMA_ABSOLUTE, native_contract=2)
    if isinstance(package, NativeBIN) and package.native_contract == 3:
        manifest.update(schema=MANIFEST_SCHEMA_PROFILE, native_contract=3)
    manifest_path = output / 'manifest.json'
    _new_file(manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    return {'ok': True, 'manifest': str(manifest_path), 'format_version': package.format_version,
            'camera_io': False, 'raw_asset_count': 24, 'png_exported': png}


def _asset_path(base, name):
    if not isinstance(name, str) or not name:
        raise FormatError('asset paths must be nonempty strings relative to the manifest')
    path = (base / name).resolve()
    if not path.is_relative_to(base.resolve()):
        raise FormatError('asset paths must stay within the manifest directory')
    return path


def _read_limited(path, size):
    with path.open('rb') as stream:
        data = stream.read(size + 1)
    if len(data) != size:
        raise FormatError('%s must contain exactly %d bytes' % (path.name, size))
    return data


def _asset_raw(path, view, *, quantize=False):
    small = view in ('compact', 'portrait')
    width, height, stride = (58, 30, 64) if small else (70, 35, 80)
    if path.suffix.lower() != '.png':
        return _read_limited(path, height * stride * 2)
    Image, _ = _pillow()
    with Image.open(path) as opened:
        if opened.format != 'PNG' or opened.size != (width, height):
            raise FormatError('%s must be a %dx%d PNG' % (view, width, height))
        pixels = opened.convert('RGBA')
        out = bytearray(height * stride * 2)
        for y in range(height):
            for x in range(width):
                rgba = pixels.getpixel((x, y))
                if not quantize and any(v % 17 for v in rgba):
                    raise FormatError('PNG channels must be multiples of 17 for exact RGBA4444; use --quantize to permit rounding')
                r, g, b, a = [(v + 8) // 17 for v in rgba]
                struct.pack_into('<H', out, 2 * (y * stride + x), r << 12 | g << 8 | b << 4 | a)
        return bytes(out)


def build_manifest(manifest_path, output, *, format_version=None, quantize=False):
    manifest_path, output = Path(manifest_path), Path(output)
    if output.exists():
        raise FormatError('output must be a new file')
    with manifest_path.open('r', encoding='utf-8') as stream:
        manifest = json.load(stream)
    if not isinstance(manifest, dict) or manifest.get('schema') not in (MANIFEST_SCHEMA, MANIFEST_SCHEMA_V8, MANIFEST_SCHEMA_ABSOLUTE, MANIFEST_SCHEMA_PROFILE):
        raise FormatError('unsupported asset manifest schema')
    version = manifest.get('format_version') if format_version is None else format_version
    if type(version) is not int or version not in (6, 7, 8):
        raise FormatError('manifest format_version must be 6, 7 or 8')
    native_manifest = manifest['schema'] in (MANIFEST_SCHEMA_V8, MANIFEST_SCHEMA_ABSOLUTE, MANIFEST_SCHEMA_PROFILE)
    contract = {MANIFEST_SCHEMA_ABSOLUTE: 2, MANIFEST_SCHEMA_PROFILE: 3}.get(manifest['schema'], 1)
    if (contract >= 2 and (type(manifest.get('native_contract')) is not int or manifest['native_contract'] != contract)
            or contract == 1 and 'native_contract' in manifest):
        raise FormatError('asset manifest native contract differs')
    if native_manifest != (version == 8):
        raise FormatError('Native manifests require v8; export/reset legacy assets explicitly before downgrading')
    entries = manifest.get('slots')
    if not isinstance(entries, list) or len(entries) != 6:
        raise FormatError('manifest must contain exactly six ordered slots')
    slots, recipes = [], []
    base = manifest_path.parent
    for k, entry in enumerate(entries):
        if not isinstance(entry, dict) or entry.get('slot') != k + 1:
            raise FormatError('manifest slots must be ordered 1..6')
        if native_manifest:
            if 'native_recipe' not in entry:
                raise FormatError('v8 manifest requires an explicit native recipe or null reset for each slot')
            name = entry['native_recipe']
            if name is None:
                recipes.append(None)
            else:
                with _asset_path(base, name).open('rb') as stream:
                    encoded = stream.read(131073)
                if len(encoded) > 131072:
                    raise FormatError('native recipe JSON exceeds its bounded size')
                recipes.append(json.loads(encoded))
        elif 'native_recipe' in entry or 'base_native_recipe' in entry:
            raise FormatError('Legacy manifest must not silently discard native recipe fields')
        slot = {'name': entry['name'], 'code': entry['code'],
                'table': _read_limited(_asset_path(base, entry['table']), 1215)}
        for view, key in zip(VIEWS[:2 if version == 6 else 4], VIEW_KEYS):
            slot[key] = _asset_raw(_asset_path(base, entry['icons'][view]), view, quantize=quantize)
        slots.append(slot)
    raw = build(slots, format_version=7 if version == 8 else version)
    if native_manifest:
        raw = build_native(raw, recipes, native_contract=contract)
    parse_package(raw)
    _new_file(output, raw)
    return {'ok': True, 'output': str(output), 'format_version': version,
            'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
            'png_quantization_permitted': quantize, 'semantic_image_ocr_performed': False,
            'camera_io': False}


def render_contact(path, output, *, scale=4):
    if not 1 <= scale <= 8:
        raise FormatError('render scale must be 1..8')
    package = _load_package(path)
    doc = _assets(package)
    Image, ImageDraw = _pillow()
    cell_w, cell_h = 70 * scale + 20, 35 * scale + 40
    result = Image.new('RGB', (4 * cell_w, 6 * cell_h), (210, 210, 210))
    draw = ImageDraw.Draw(result)
    for k in range(6):
        for v, view in enumerate(VIEWS):
            icon = doc.icon_for(k + 1, view)
            im = _image(icon).resize((icon['width'] * scale, icon['height'] * scale), Image.Resampling.NEAREST)
            bg = Image.new('RGBA', im.size, (24, 24, 24, 255))
            bg.alpha_composite(im)
            x, y = v * cell_w + 8, k * cell_h
            draw.text((x, y + 4), '%d %s %s%s' % (k + 1, icon['code'], view, ' derived' if icon['derived'] else ''), fill=(0, 0, 0))
            result.paste(bg.convert('RGB'), (x, y + 24))
    with Path(output).open('xb') as stream:
        result.save(stream, format='PNG')
    return {'ok': True, 'output': str(output), 'rendered_logical_views': 24,
            'format_version': package.format_version, 'camera_io': False,
            'note': 'Offline preview only; no OCR or camera display acceptance.'}


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    commands = ('inspect', 'validate', 'export', 'build', 'render', 'migrate-native', 'enable-profile21')
    # Preserve the historical `inspect_sd_lut.py FILE --release` invocation.
    if args and args[0] not in commands and args[0] not in ('-h', '--help'):
        args.insert(0, 'inspect')
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    for command in ('inspect', 'validate'):
        sub = subs.add_parser(command, help='Strict structure/CRC/F0 checks; no image-text OCR')
        sub.add_argument('file', type=Path)
        sub.add_argument('--release', action='store_true', help='Require the exact published companion hash for this BIN format')
    sub = subs.add_parser('export', help='Export six LUTs and four views per slot to a new directory')
    sub.add_argument('file', type=Path); sub.add_argument('output', type=Path)
    sub.add_argument('--png', action='store_true', help='Also export visible RGBA PNGs (Pillow required)')
    sub = subs.add_parser('build', help='Pack author-supplied assets from an exported JSON manifest')
    sub.add_argument('manifest', type=Path); sub.add_argument('output', type=Path)
    sub.add_argument('--format-version', type=int, choices=(6, 7, 8))
    sub.add_argument('--quantize', action='store_true', help='Allow PNG channel rounding to RGBA4444 instead of requiring exact multiples of 17')
    sub = subs.add_parser('migrate-native', help='Explicit v8 revision-1 to absolute revision-2 migration; preserves numbers/assets but changes activation semantics')
    sub.add_argument('file', type=Path); sub.add_argument('output', type=Path)
    sub = subs.add_parser('enable-profile21', help='Explicit v8 revision-2 to revision-3 conversion for offline parameter 21 testing')
    sub.add_argument('file', type=Path)
    sub.add_argument('output', type=Path)
    sub = subs.add_parser('render', help='Render all 24 logical views to a new PNG (Pillow required)')
    sub.add_argument('file', type=Path); sub.add_argument('output', type=Path)
    sub.add_argument('--scale', type=int, default=4)
    options = parser.parse_args(args)
    try:
        if options.command in ('inspect', 'validate'):
            result = inspect(options.file, require_release=options.release)
        elif options.command == 'export':
            result = export_assets(options.file, options.output, png=options.png)
        elif options.command == 'build':
            result = build_manifest(options.manifest, options.output, format_version=options.format_version, quantize=options.quantize)
        elif options.command in ('migrate-native', 'enable-profile21'):
            convert = enable_profile21 if options.command == 'enable-profile21' else migrate_native_contract
            raw, result = convert(_load_package(options.file).raw)
            _new_file(options.output, raw)
            result.update(ok=True, output=str(options.output))
        else:
            result = render_contact(options.file, options.output, scale=options.scale)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({'ok': False, 'message': str(exc), 'camera_io': False}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

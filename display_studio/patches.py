"""Independent sRGB reference patches for local preview and measurement planning.

These ordinary PNG/JPEG files are not Sony DCF files. Camera playback and actual
panel rendering are unverified; the manifest records decoded JPEG values too.
"""
from __future__ import annotations

import ctypes
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile

from PIL import Image, ImageCms

from .project import read_bytes, sha256, strict_json_loads

PATCH_SCHEMA = 'a7cr-display-reference-patches/1'


def _reference_profile():
    """Create an sRGB profile with reproducible creation metadata.

    ICC.1:2022 sections 7.2.8 and 7.2.18 define the timestamp and profile ID.
    The fixed date identifies this reference-profile recipe, not a measurement.
    Different LittleCMS or image-codec versions can still produce different
    bytes; callers verify actual file hashes and decoded content independently.
    """
    raw = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes())
    if len(raw) < 128 or raw[36:40] != b'acsp' or int.from_bytes(raw[:4], 'big') != len(raw):
        raise ValueError('Generated reference profile has an invalid ICC header')
    raw[24:36] = struct.pack('>6H', 2026, 12, 15, 0, 0, 0)
    identifier_input = bytearray(raw)
    for start, end in ((44, 48), (64, 68), (84, 100)):
        identifier_input[start:end] = bytes(end - start)
    raw[84:100] = hashlib.md5(identifier_input, usedforsecurity=False).digest()
    return bytes(raw)


def patch_set(preset='standard30'):
    gray = [{'id': f'gray-{i:02d}', 'rgb': [round(i * 255 / 16)] * 3} for i in range(17)]
    primaries = [{'id': name, 'rgb': rgb} for name, rgb in (
        ('red', [255, 0, 0]), ('green', [0, 255, 0]), ('blue', [0, 0, 255]),
        ('yellow', [255, 255, 0]), ('cyan', [0, 255, 255]), ('magenta', [255, 0, 255]))]
    middle = [{'id': name, 'rgb': rgb} for name, rgb in (
        ('mid-red', [128, 0, 0]), ('mid-green', [0, 128, 0]), ('mid-blue', [0, 0, 128]),
        ('warm-light', [224, 176, 144]), ('cool-light', [144, 176, 224]),
        ('green-light', [144, 224, 176]), ('purple-light', [208, 144, 224]))]
    choices = {'gray17': gray, 'primaries6': primaries, 'standard30': gray + primaries + middle}
    if type(preset) is not str or preset not in choices:
        raise ValueError('Unknown reference patch preset')
    return choices[preset]


def _patches(values):
    if type(values) not in (list, tuple) or not 1 <= len(values) <= 256:
        raise ValueError('A patch list must contain 1–256 entries')
    result, seen = [], set()
    for row in values:
        if type(row) is not dict or set(row) != {'id', 'rgb'}:
            raise ValueError('Each patch requires exactly id and rgb')
        identity, rgb = row['id'], row['rgb']
        if type(identity) is not str or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', identity) is None or identity.casefold() in seen:
            raise ValueError('Patch IDs must be unique safe filenames, including case-insensitive filesystems')
        if identity.casefold() in {'manifest', 'reference-srgb', 'con', 'prn', 'aux', 'nul'} or re.fullmatch(r'(?i)(com|lpt)[1-9]', identity):
            raise ValueError('Reserved patch filename')
        if type(rgb) not in (list, tuple) or len(rgb) != 3 or any(type(c) is not int or not 0 <= c <= 255 for c in rgb):
            raise ValueError('Patch RGB must contain three integers in [0, 255]')
        seen.add(identity.casefold())
        result.append({'id': identity, 'rgb': list(rgb)})
    return result


def _commit_directory(source, target):
    """Atomic rename without replacement on the supported desktop platforms."""
    if os.name == 'nt':
        os.rename(source, target)  # Windows refuses an existing target.
        return
    library = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin' and hasattr(library, 'renamex_np'):
        function = library.renamex_np
        function.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        function.restype = ctypes.c_int
        result = function(os.fsencode(source), os.fsencode(target), 4)  # RENAME_EXCL
    elif sys.platform.startswith('linux') and hasattr(library, 'renameat2'):
        function = library.renameat2
        function.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        function.restype = ctypes.c_int
        result = function(-100, os.fsencode(source), -100, os.fsencode(target), 1)  # AT_FDCWD, RENAME_NOREPLACE
    else:
        raise OSError(errno.ENOTSUP, 'Atomic no-replacement directory publishing is unavailable')
    if result:
        number = ctypes.get_errno()
        if number in (errno.EEXIST, errno.ENOTEMPTY):
            raise FileExistsError(target)
        raise OSError(number, os.strerror(number), str(target))


def generate_patches(output_dir, *, preset='standard30', patches=None, size=(640, 480), formats=('png', 'jpeg')):
    rows = _patches(patch_set(preset) if patches is None else patches)
    if type(size) not in (tuple, list) or len(size) != 2 or any(type(n) is not int or not 16 <= n <= 4096 for n in size):
        raise ValueError('Patch size must contain two integers in [16, 4096]')
    if type(formats) not in (tuple, list) or not formats or any(type(f) is not str or f not in ('png', 'jpeg') for f in formats) or len(set(formats)) != len(formats):
        raise ValueError('Formats must be a unique list containing png and/or jpeg')
    destination = Path(output_dir)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if not destination.parent.is_dir():
        raise ValueError('Output parent directory must exist')
    staging = Path(tempfile.mkdtemp(prefix='.' + destination.name + '.', dir=destination.parent))
    try:
        profile = _reference_profile()
        (staging / 'reference-srgb.icc').write_bytes(profile)
        manifest = {'schema': PATCH_SCHEMA, 'preset': preset if patches is None else 'custom',
                    'reference_space': 'sRGB', 'rgb_encoding': '8-bit sRGB', 'size': list(size),
                    'camera_playback_verified': False, 'display_calibration_verified': False,
                    'manifest_excluded_from_files': True,
                    'icc_profile': {'file': 'reference-srgb.icc', 'sha256': sha256(profile)},
                    'patches': [], 'files': {'reference-srgb.icc': {'kind': 'icc', 'bytes': len(profile), 'sha256': sha256(profile)}}}
        for row in rows:
            recorded = dict(row, files=[])
            for format_name in formats:
                extension = 'jpg' if format_name == 'jpeg' else 'png'
                name = row['id'] + '.' + extension
                path = staging / name
                with Image.new('RGB', tuple(size), tuple(row['rgb'])) as image:
                    options = {'icc_profile': profile}
                    if format_name == 'jpeg':
                        options.update(quality=100, subsampling=0)
                    image.save(path, format=format_name.upper(), **options)
                raw = path.read_bytes()
                with Image.open(io.BytesIO(raw)) as decoded:
                    decoded.load()
                    center = list(decoded.getpixel((size[0] // 2, size[1] // 2)))
                manifest['files'][name] = {'kind': 'image', 'bytes': len(raw), 'sha256': sha256(raw),
                                           'format': format_name.upper(), 'mode': 'RGB', 'size': list(size),
                                           'requested_rgb': list(row['rgb']), 'decoded_center_rgb': center,
                                           'icc_profile_sha256': sha256(profile)}
                recorded['files'].append(name)
            manifest['patches'].append(recorded)
        (staging / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf-8')
        verify_patch_manifest(staging)
        _commit_directory(staging, destination)
        staging = None
        return manifest
    finally:
        if staging is not None:
            shutil.rmtree(staging)


def verify_patch_manifest(directory):
    """Verify exact file membership, bytes, embedded profile and decoded colours."""
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('Expected a regular patch directory')
    manifest = strict_json_loads(read_bytes(directory / 'manifest.json'))
    if type(manifest) is not dict or manifest.get('schema') != PATCH_SCHEMA or manifest.get('reference_space') != 'sRGB':
        raise ValueError('Unknown patch manifest')
    if manifest.get('camera_playback_verified') is not False or manifest.get('display_calibration_verified') is not False:
        raise ValueError('Reference patches do not attest camera playback or calibration')
    files = manifest.get('files')
    if type(files) is not dict or not files or set(p.name for p in directory.iterdir()) != set(files) | {'manifest.json'}:
        raise ValueError('Patch bundle file membership differs')
    for name, record in files.items():
        if type(name) is not str or Path(name).name != name or '/' in name or '\\' in name or name in ('.', '..'):
            raise ValueError('Unsafe manifest filename')
        raw = read_bytes(directory / name, limit=64 * 1024 * 1024)
        if type(record) is not dict or len(raw) != record.get('bytes') or sha256(raw) != record.get('sha256'):
            raise ValueError('Patch file digest or size differs')
        if record.get('kind') == 'image':
            with Image.open(io.BytesIO(raw)) as image:
                image.load()
                if image.format != record['format'] or image.mode != 'RGB' or list(image.size) != record['size']:
                    raise ValueError('Decoded image format differs')
                if sha256(image.info.get('icc_profile', b'')) != manifest['icc_profile']['sha256']:
                    raise ValueError('Embedded image colour profile differs')
                center = list(image.getpixel((image.width // 2, image.height // 2)))
                if center != record['decoded_center_rgb']:
                    raise ValueError('Decoded patch sample differs')
                requested = record['requested_rgb']
                tolerance = 0 if image.format == 'PNG' else 3
                if any(abs(center[i] - requested[i]) > tolerance for i in range(3)):
                    raise ValueError('Encoded patch does not represent its requested RGB')
                if any(hi - lo > 1 or abs(lo - center[i]) > 1 for i, (lo, hi) in enumerate(image.getextrema())):
                    raise ValueError('Patch image is not spatially uniform')
        elif record.get('kind') != 'icc' or name != 'reference-srgb.icc':
            raise ValueError('Unknown patch file kind')
    profile_file = manifest['icc_profile']['file']
    if profile_file != 'reference-srgb.icc' or files[profile_file]['sha256'] != manifest['icc_profile']['sha256']:
        raise ValueError('Profile manifest differs')
    profile = ImageCms.ImageCmsProfile(str(directory / profile_file))
    if 'sRGB' not in ImageCms.getProfileName(profile):
        raise ValueError('Expected an sRGB reference profile')
    expected = _patches([{'id': p['id'], 'rgb': p['rgb']} for p in manifest['patches']])
    named_images = []
    for patch, checked in zip(manifest['patches'], expected):
        if not patch['files']:
            raise ValueError('Patch lacks an image')
        for name in patch['files']:
            if name not in files or files[name].get('kind') != 'image' or files[name]['requested_rgb'] != checked['rgb']:
                raise ValueError('Patch RGB and image manifest disagree')
            named_images.append(name)
    if len(named_images) != len(set(named_images)) or set(named_images) != {n for n, r in files.items() if r['kind'] == 'image'}:
        raise ValueError('Image references are incomplete or duplicated')
    return manifest

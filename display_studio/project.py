"""Strict offline project files and guarded atomic local writes.

No project grants device access or asserts that a display was calibrated.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from .color import normalize_parameters

PROJECT_SCHEMA = 'a7cr-display-project/1'
MAX_JSON_BYTES = 4 * 1024 * 1024
TARGET = {'model': 'ILCE-7CR', 'surface': 'rear-lcd'}
VERIFICATION = {'scope': 'offline-mathematics', 'hardware_verified': False,
                'display_calibration_verified': False, 'camera_io': False}


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical_bytes(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                          allow_nan=False).encode('utf-8')
    except (TypeError, ValueError, UnicodeError, OverflowError, RecursionError) as exc:
        raise ValueError('Value is not finite, supported JSON data') from exc


def strict_json_loads(raw):
    if type(raw) not in (bytes, str) or len(raw) > MAX_JSON_BYTES:
        raise ValueError('JSON input is invalid or too large')

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate JSON key: ' + key)
            result[key] = value
        return result

    def constant(value):
        raise ValueError('Non-finite JSON constant: ' + value)

    try:
        text = raw.decode('utf-8-sig') if type(raw) is bytes else raw
        value = json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
        canonical_bytes(value)  # Also rejects overflowing numeric exponents.
        return value
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('Invalid UTF-8 JSON') from exc


def read_bytes(path, *, limit=MAX_JSON_BYTES):
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Symbolic-link input is not accepted')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
            raise ValueError('Expected a bounded regular input file')
        raw = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        if len(raw) > limit or (before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
            raise ValueError('Input file changed during reading')
    return raw


def atomic_write(path, raw, *, overwrite=False, expected_sha256=None):
    """Commit a complete file locally, refusing accidental or stale overwrite.

    A per-target exclusive lock coordinates this application's writers. A
    no-overwrite save uses an atomic hard-link creation; explicit replacement
    checks the expected target digest again immediately before os.replace.
    """
    path = Path(path)
    if type(raw) is not bytes or type(overwrite) is not bool:
        raise ValueError('Write requires bytes and an explicit boolean policy')
    if not path.parent.is_dir() or path.is_symlink():
        raise ValueError('Target parent must exist and target cannot be a symlink')
    if overwrite and (type(expected_sha256) is not str or re.fullmatch(r'[0-9a-f]{64}', expected_sha256) is None):
        raise ValueError('Overwriting requires the expected current file SHA-256')
    if not overwrite and expected_sha256 is not None:
        raise ValueError('An expected digest requires explicit overwrite')
    lock = path.parent / ('.' + path.name + '.display-lock')
    lock_fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    temporary = None
    try:
        os.close(lock_fd)
        if path.exists():
            if not overwrite:
                raise FileExistsError(path)
            if sha256(read_bytes(path, limit=max(MAX_JSON_BYTES, len(raw)))) != expected_sha256:
                raise ValueError('Existing file differs from the expected SHA-256')
        elif overwrite:
            raise FileNotFoundError(path)
        fd, name = tempfile.mkstemp(prefix='.' + path.name + '.', suffix='.tmp', dir=path.parent)
        temporary = Path(name)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            if sha256(read_bytes(path, limit=max(MAX_JSON_BYTES, len(raw)))) != expected_sha256:
                raise ValueError('Existing file changed before replacement')
            os.replace(temporary, path)
            temporary = None
        else:
            os.link(temporary, path)  # Atomic refusal if another target appeared.
            temporary.unlink()
            temporary = None
        if read_bytes(path, limit=max(MAX_JSON_BYTES, len(raw))) != raw:
            raise OSError('Saved file did not read back exactly')
        return sha256(raw)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)


def _text(value, name, maximum, *, empty=False):
    if type(value) is not str or len(value) > maximum or (not empty and not value.strip()):
        raise ValueError(f'{name} is empty or too long')
    if any(ord(ch) < 32 and (name != 'notes' or ch not in '\n\t\r') for ch in value):
        raise ValueError(f'{name} contains control characters')
    return value


class Project:
    def __init__(self, *, title='A7CR 后屏相对调色', parameters=None, notes=''):
        self._title = _text(title, 'title', 128)
        self._parameters = normalize_parameters(parameters)
        self.notes = _text(notes, 'notes', 4096, empty=True)
        self.path = None
        self.file_sha256 = None
        self._saved_payload = None

    @classmethod
    def new(cls, title='A7CR 后屏相对调色'):
        return cls(title=title)

    @property
    def title(self):
        return self._title

    @title.setter
    def title(self, value):
        self.set_title(value)

    def set_title(self, title):
        self._title = _text(title, 'title', 128)

    @property
    def parameters(self):
        return copy.deepcopy(self._parameters)

    @property
    def is_dirty(self):
        return self._saved_payload != self.to_dict()['payload_sha256']

    def set_parameters(self, mapping):
        if type(mapping) is not dict:
            raise ValueError('Parameter update must be an object')
        candidate = self.parameters
        candidate.update(mapping)
        self._parameters = normalize_parameters(candidate)

    def reset_parameters(self):
        self._parameters = normalize_parameters()

    def to_dict(self):
        payload = {'title': _text(self.title, 'title', 128),
                   'notes': _text(self.notes, 'notes', 4096, empty=True),
                   'target': copy.deepcopy(TARGET),
                   'parameters': normalize_parameters(self._parameters),
                   'verification': copy.deepcopy(VERIFICATION)}
        return {'schema': PROJECT_SCHEMA, 'payload_sha256': sha256(canonical_bytes(payload)), 'payload': payload}

    @classmethod
    def from_dict(cls, document):
        if type(document) is not dict or set(document) != {'schema', 'payload_sha256', 'payload'} or document['schema'] != PROJECT_SCHEMA:
            raise ValueError('Unknown or incomplete display project schema')
        payload = document['payload']
        if type(payload) is not dict or set(payload) != {'title', 'notes', 'target', 'parameters', 'verification'}:
            raise ValueError('Unknown or incomplete project payload')
        if canonical_bytes(payload['target']) != canonical_bytes(TARGET) or canonical_bytes(payload['verification']) != canonical_bytes(VERIFICATION):
            raise ValueError('Project target or offline verification boundary differs')
        if type(document['payload_sha256']) is not str or sha256(canonical_bytes(payload)) != document['payload_sha256']:
            raise ValueError('Project payload digest mismatch')
        if type(payload['parameters']) is not dict or set(payload['parameters']) != set(normalize_parameters()):
            raise ValueError('Project requires every relative parameter')
        return cls(title=payload['title'], notes=payload['notes'], parameters=payload['parameters'])

    @classmethod
    def load(cls, path):
        raw = read_bytes(path)
        result = cls.from_dict(strict_json_loads(raw))
        result.path = Path(path)
        result.file_sha256 = sha256(raw)
        result._saved_payload = result.to_dict()['payload_sha256']
        return result

    def save(self, path, *, overwrite=False, expected_sha256=None):
        document = self.to_dict()
        raw = (json.dumps(document, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')
        digest = atomic_write(path, raw, overwrite=overwrite, expected_sha256=expected_sha256)
        self.path, self.file_sha256 = Path(path), digest
        self._saved_payload = document['payload_sha256']
        return digest

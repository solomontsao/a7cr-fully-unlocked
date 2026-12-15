"""Bounded data files and explicit, verified local writes."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from bin_studio.project import _read_regular, _write_checked, _no_duplicate_keys


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_json(path, limit):
    raw = _read_regular(path, limit)
    data = json.loads(raw, object_pairs_hook=_no_duplicate_keys,
        parse_constant=lambda unused: (_ for _ in ()).throw(ValueError('JSON 不可包含 NaN 或 Infinity')))
    return data, raw


def read_bytes(path, limit):
    return _read_regular(path, limit)


def write_bytes(path, raw, *, overwrite=False):
    _write_checked(Path(path), bytes(raw), overwrite=overwrite)
    return {'file': Path(path).name, 'bytes': len(raw), 'sha256': sha(raw)}


def write_json(path, data, *, overwrite=False):
    return write_bytes(path, canonical(data)+b'\n', overwrite=overwrite)


def envelope(schema, payload):
    return {'schema': schema, 'payload': payload, 'sha256': sha(canonical(payload))}


def unwrap(data, schema):
    if (type(data) is not dict or set(data) != {'schema', 'payload', 'sha256'}
            or data['schema'] != schema or data['sha256'] != sha(canonical(data['payload']))):
        raise ValueError('文件格式、目标版本或内容摘要不匹配；旧 BIN／旧工程不可直接使用')
    return data['payload']

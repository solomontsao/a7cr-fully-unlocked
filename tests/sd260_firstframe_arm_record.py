"""Pure standard-library checks for the public two-CPU test record."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import json
import re

from tests import sd260_firstframe_relay as relay

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "validation" / "sd260-firstframe" / "arm.json"
VERSIONS = {"ziglang": "0.13.0", "pyelftools": "0.32", "unicorn": "2.1.4"}
MODES = ("plain", "lto")
SCHEMA = "a7cr-r2-arm-application-1"
BUILDS_SHA256 = "44439bf787a28c652f0a8178d5ab8c6cf5aa544a6f06d59a4b296f55da216539"
FENCES = dict(camera_io=False, hardware_completed=False, platform_ipc=False, installable=False,
              real_sdk=False, physical_reset=False)
# The guard rejections happen before the bad input reaches that C entry.
REFUSALS = {
    "ready": "ap:c:1", "offer": "cp:c:4", "loaded": "cp:c:4",
    "raw": "cp:guard:BIN binding", "selector": "cp:guard:selection",
    "prep": "cp:c:13", "gamma": "cp:c:10", "timeout": "cp:c:13",
    "missing-aux": "cp:c:13", "old": "ap:c:2", "replayed": "ap:c:2",
    "mismatch": "cp:c:10",
}


def fingerprints():
    src = ROOT / "tools" / "native_recipe"
    names = ("firstframe_batch", "firstframe_defer", "firstframe_post", "colour_handoff",
             "continuity_isp", "firstframe_colour", "firstframe_budget")
    files = [src / (n + suffix) for n in names for suffix in (".c", ".h")]
    files.extend(src / n for n in ("colour_receipt.h", "firstframe_isolate.py",
                                   "firstframe_planes.py", "firstframe_colour.py"))
    files.extend(ROOT / "tests" / ("sd260_firstframe_" + n) for n in
                 ("relay.c", "relay.py", "arm.py", "arm_build.py", "arm_record.py"))
    files.append(relay.DOC)
    return {f.relative_to(ROOT).as_posix(): sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for f in files}


def expected_ok(style, case, slot):
    raw = relay.inputs(case)
    mode, data = relay.planes.independent(raw, slot)
    custom = case == "activate"
    assert mode == (1 if custom else 2) and len(data) == (9524 if custom else 0)
    pair = data + data[-1620:] if custom else bytes(9524)
    return dict(style=style, case=case, slot=slot, reads=2, epoch=1,
                authored_bytes=len(data), input_sha256=sha256(raw).hexdigest(),
                authored_sha256=sha256(data).hexdigest() if custom else None,
                both_outputs_sha256=sha256(pair * 2).hexdigest(),
                extra_cpu_table_bytes=3240 if custom else 0,
                messages=[40, 2688, 12, 40], framed_bytes_per_side=2844)


def expected_bad(style, case):
    return [dict(style=style, case=case, slot=5, fault=f, refused_by=where)
            for f, where in REFUSALS.items() if f != "mismatch" or case == "activate"]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")


def _unique(pairs):
    out = dict(pairs)
    if len(pairs) != len(out):
        raise ValueError("duplicate field")
    return out


def read(data):
    return json.loads(data, object_pairs_hook=_unique)


def verify(doc):
    if not __debug__:
        raise RuntimeError("assertions required")
    assert set(doc) == {"schema", "versions", "scope", "source_sha256", "builds", "passed", "refused"}
    assert doc["schema"] == SCHEMA and doc["versions"] == VERSIONS
    assert set(doc["scope"]) == set(FENCES) and all(v is False for v in doc["scope"].values())
    assert doc["source_sha256"] == fingerprints()
    assert set(doc["builds"]) == {"ap", "cp", "ap-lto", "cp-lto"}
    assert sha256(canonical(doc["builds"])).hexdigest() == BUILDS_SHA256, "build differs from reference"
    for tag, build in doc["builds"].items():
        assert set(build) == {"sizes", "queue", "harness"}
        assert build["sizes"] == dict(queue=10416, job=112, batch=744, **{"pass": 92},
                                      budget=4096 if tag.startswith("ap") else 3944,
                                      ap=40, receiver=2740)
        for name in ("queue", "harness"):
            item = build[name]
            assert set(item) == {"entries", "ro_bytes", "static_bytes", "ro_sha256"}
            assert type(item["ro_bytes"]) is int and item["ro_bytes"] > 0
            assert type(item["static_bytes"]) is int
            assert re.fullmatch(r"[0-9a-f]{64}", item["ro_sha256"])
            if name == "queue":
                assert item["entries"] == 10 and item["static_bytes"] == 0
            else:
                assert item["entries"] == 1 and item["static_bytes"] >= build["sizes"]["queue"]
    ok = [expected_ok(s, c, n) for s in MODES for c in relay.TAGS for n in range(1, 7)]
    bad = [r for s in MODES for c in relay.TAGS for r in expected_bad(s, c)]
    assert canonical(doc["passed"]) == canonical(ok)
    assert canonical(doc["refused"]) == canonical(bad)
    return len(doc["passed"]), len(doc["refused"])

"""Link and audit the firmware component experiment, without producing a DAT.

All callbacks use the same assigned addresses. The result is for instruction
probes only: parent admission, full worker recovery and reader exclusion have
not been accepted. No capability descriptor or installable CP file is emitted.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from .cp_pack import CP_BASE, CP_SHA256, PROPOSED_FILE_OFFSET, PACK_BYTES
from .cp_memory import (audit_layout, mapping_patch, CAPABILITY_FILE, CAPABILITY_BYTES,
                        CODE_FILE, CODE_BYTES, STATE_FILE, STATE_BYTES)
from .cp_runtime import build_runtime
from .cp_policy import build_policy
from .cp_absolute import build_absolute, caller_patches
from .cp_gamma import build_gamma, prototype_patches as gamma_patches
from .cp_lifecycle import build_lifecycle, prototype_patches as lifecycle_patches
from .cp_commit import build_commit, commit_patches
from .cp_residual import build_residual, residual_patches


@dataclass(frozen=True)
class ComponentBundle:
    fragments: dict[int, bytes]
    report: dict
    images: dict


def build_bundle(cp: bytes) -> ComponentBundle:
    layout = audit_layout(cp)
    runtime = build_runtime()
    policy = build_policy(runtime.entries['nr_validate_pack'])
    lifecycle = build_lifecycle()
    commit = build_commit(lifecycle, policy)
    absolute = build_absolute(cp, commit.entries['nc_absolute_acquire'])
    gamma = build_gamma(0x126000, commit.entries['nc_gamma_acquire'])
    residual = build_residual(0x127D00, commit.entries['nc_residual_acquire'],
                              commit.entries['nc_residual_completed'])
    images = dict(runtime=runtime, policy=policy, absolute=absolute, gamma=gamma,
                  lifecycle=lifecycle, commit=commit, residual=residual)
    groups = {
        'memory': mapping_patch(cp, immutable=True),
        'runtime': {runtime.base-CP_BASE: runtime.code},
        'policy': {policy.base-CP_BASE: policy.code},
        'absolute': {absolute.base-CP_BASE:absolute.code, **caller_patches(cp, absolute)},
        'gamma': gamma_patches(cp, gamma),
        'lifecycle': lifecycle_patches(cp, lifecycle),
        'commit': commit_patches(cp, commit),
        'residual': residual_patches(cp, residual),
    }
    spans = sorted((at, at+len(data), name, data)
                   for name, pieces in groups.items() for at, data in pieces.items())
    for previous, current in zip(spans, spans[1:]):
        if previous[1] > current[0]:
            raise ValueError(f'Component overlap: {previous[2]} and {current[2]}')
    for low, high, name, data in spans:
        if not data or not 0 <= low < high <= len(cp):
            raise ValueError(f'Invalid component span: {name}')
        for start, end in ((PROPOSED_FILE_OFFSET, PROPOSED_FILE_OFFSET+PACK_BYTES),
                           (CAPABILITY_FILE, CAPABILITY_FILE+CAPABILITY_BYTES),
                           (0x8000, 0x8000+7322)):
            if low < end and high > start:
                raise ValueError(f'Component modifies payload or capability: {name}')
    code = sorted((image.base, image.base+len(image.code), name) for name, image in images.items())
    for low, high, name in code:
        if not CP_BASE+CODE_FILE <= low < high <= CP_BASE+CODE_FILE+CODE_BYTES:
            raise ValueError(f'Component is outside the common code reservation: {name}')
        if groups[name].get(low-CP_BASE) != images[name].code:
            raise ValueError(f'Linked image is absent from its component fragments: {name}')
    for previous, current in zip(code, code[1:]):
        if previous[1] > current[0]:
            raise ValueError(f'Linked code overlap: {previous[2]} and {current[2]}')
    source_paths = {Path(__file__)}
    for module in ('cp_absolute', 'cp_commit', 'cp_gamma', 'cp_lifecycle', 'cp_memory',
                   'cp_policy', 'cp_runtime', 'cp_residual'):
        for suffix in ('.py', '.c'):
            path = Path(__file__).with_name(module+suffix)
            if path.is_file(): source_paths.add(path)
    report = dict(schema='a7cr-native-component-layout/1', passed=True,
        cp_sha256=CP_SHA256, layout=layout, source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                                                       for p in sorted(source_paths)},
        code=[dict(name=name, va=hex(low), end=hex(high), bytes=high-low,
                   sha256=hashlib.sha256(images[name].code).hexdigest()) for low, high, name in code],
        total_component_code_bytes=sum(high-low for low, high, name in code),
        reserved_code_bytes=CODE_BYTES,
        state=dict(file=hex(STATE_FILE), bytes=STATE_BYTES,
                   lifecycle_va=hex(lifecycle.state), commit_va=hex(0x111D80)),
        fragments=[dict(component=name, file=hex(low), va=hex(CP_BASE+low), bytes=high-low,
                        before_sha256=hashlib.sha256(cp[low:high]).hexdigest(),
                        after_sha256=hashlib.sha256(data).hexdigest()) for low, high, name, data in spans],
        callback_bindings=dict(classify=hex(policy.entry),
            absolute_acquire=hex(commit.entries['nc_absolute_acquire']),
            gamma_acquire=hex(commit.entries['nc_gamma_acquire']),
            residual_acquire=hex(commit.entries['nc_residual_acquire']),
            residual_completed=hex(commit.entries['nc_residual_completed'])),
        camera_io=False, cp_file_written=False, capability_descriptor_issued=False,
        joint_runtime_accepted=False, installable=False,
        unresolved=['real parent admission and forced native recovery scheduling',
                    'complete native worker execution and cache reuse',
                    'cross-queue collector and all reader exclusion'])
    return ComponentBundle({low:data for low, high, name, data in spans}, report, images)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--json', type=Path, required=True)
    args = parser.parse_args()
    result = build_bundle(args.cp.read_bytes()).report
    with args.json.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2)
        handle.write('\n')
    print(json.dumps({k:result[k] for k in ('passed', 'total_component_code_bytes', 'installable')}))


if __name__ == '__main__':
    main()

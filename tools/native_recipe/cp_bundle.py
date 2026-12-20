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
                        CODE_FILE, CODE_BYTES, STATE_FILE, STATE_BYTES,
                        AUX_CODE_VA, AUX_CODE_LIMIT, FRAME_CODE_VA, FRAME_CODE_BYTES,
                        TIMER_CODE_VA, TIMER_CODE_BYTES)
from .cp_runtime import build_runtime
from .cp_policy import build_policy
from .cp_absolute import build_absolute, caller_patches
from .cp_gamma import build_gamma, prototype_patches as gamma_patches
from .cp_lifecycle import build_lifecycle, prototype_patches as lifecycle_patches
from .cp_commit import build_commit, commit_patches
from .cp_residual import build_residual, residual_patches
from .cp_publication import build_publication, publication_patches


@dataclass(frozen=True)
class ComponentBundle:
    fragments: dict[int, bytes]
    report: dict
    images: dict


def build_bundle(cp: bytes, *, publication=False, schedule=False, frames=False,
                 sd260=False, sd260_profile21=False) -> ComponentBundle:
    if type(sd260) is not bool or (sd260 and frames is not True):
        raise ValueError('2.60 requires --frames and the immutable controller')
    if type(sd260_profile21) is not bool or (sd260_profile21 and sd260 is not True):
        raise ValueError('--sd260-profile21 requires --sd260 and --frames')
    layout = audit_layout(cp)
    source = recovery = frame_pool = None
    if frames:
        from .cp_frame_pool import build_frame_pool, probe_patches
        frame_pool = build_frame_pool(sd260=sd260)
        schedule = True
    if schedule:
        from .cp_workers_schedule import build_schedule_images, source_adapter_patches
        linked = build_schedule_images(frame_pool=frame_pool, sd260=sd260,
                                       sd260_profile21=sd260_profile21)
        runtime, policy, lifecycle = linked.runtime, linked.policy, linked.lifecycle
        commit, pub, source = linked.commit, linked.publication, linked.source
        recovery = linked.recovery
        publication = True
    else:
        runtime = build_runtime()
        policy = build_policy(runtime.entries['nr_validate_pack'])
        lifecycle = build_lifecycle()
        pub = build_publication() if publication else None
        commit = build_commit(lifecycle, policy, pub)
    if commit.sd260_profile21 is not sd260_profile21:
        raise ValueError('Consumer policy differs from the selected runtime')
    absolute = build_absolute(cp, commit.entries['nc_absolute_acquire'],
                              frame_commit=commit if frames else None)
    dirty = None
    if schedule:
        from .cp_gamma_dirty import build_gamma_dirty
        dirty = build_gamma_dirty()
    gamma = build_gamma(0x126000, commit.entries['nc_gamma_acquire'],
                        dirty_callback=dirty.entry if dirty else None,
                        inner_dirty_callback=dirty.inner_entry if dirty else None)
    residual = build_residual(0x124800 if frames else commit.allocation_limit, commit.entries['nc_residual_acquire'],
                              commit.entries['nc_residual_completed'])
    images = dict(runtime=runtime, policy=policy, absolute=absolute, gamma=gamma,
                  lifecycle=lifecycle, commit=commit, residual=residual)
    groups = {
        'memory': mapping_patch(cp, immutable=True, frames=frames),
        'runtime': {runtime.base-CP_BASE: runtime.code},
        'policy': {policy.base-CP_BASE: policy.code},
        'absolute': {absolute.base-CP_BASE:absolute.code, **caller_patches(cp, absolute)},
        'gamma': gamma_patches(cp, gamma),
        'lifecycle': lifecycle_patches(cp, lifecycle),
        'commit': commit_patches(cp, commit),
        'residual': residual_patches(cp, residual),
    }
    if pub is not None:
        images['publication'] = pub
        groups['publication'] = publication_patches(cp, pub, collector_guard=schedule)
        if getattr(pub, 'extra', None) is not None:
            if not frames:
                raise ValueError('Shared workspace protection requires frame integration')
            images['workspace'] = pub.extra
            address = pub.extra.base-CP_BASE
            groups['workspace'] = {address:groups['publication'].pop(address)}
        if getattr(pub, 'ack', None) is not None:
            if not frames:
                raise ValueError('Upload receipts require frame integration')
            images['ack'] = pub.ack
            address = pub.ack.base-CP_BASE
            groups['ack'] = {address:groups['publication'].pop(address)}
    if source is not None:
        images['source'] = source
        groups['source'] = source_adapter_patches(cp, source)
        if getattr(linked,'timer',None) is not None:
            if not frames:
                raise ValueError('Timer integration requires frame scheduling')
            images['timer'] = linked.timer
            address = linked.timer.base-CP_BASE
            groups['timer'] = {address:groups['source'].pop(address)}
    if recovery is not None:
        images['recovery'] = recovery
        groups['recovery'] = {recovery.base-CP_BASE: recovery.code}
    if dirty is not None:
        images['gamma_dirty'] = dirty
        groups['gamma_dirty'] = {dirty.base-CP_BASE: dirty.code}
    if frame_pool is not None:
        if commit.expanded_stage != frame_pool.entries['nf_expanded_stage']:
            raise ValueError('Missing expanded snapshot callback in common commit')
        images['frame_pool'] = frame_pool
        groups['frame_pool'] = probe_patches(cp, frame_pool)
        from .cp_hot_start import build_hot_start, startup_patches
        images['startup'] = build_hot_start(lifecycle)
        groups['startup'] = startup_patches(cp, images['startup'])
    spans = sorted((at, at+len(data), name, data)
                   for name, pieces in groups.items() for at, data in pieces.items())
    for previous, current in zip(spans, spans[1:]):
        if previous[1] > current[0]:
            raise ValueError(f'Component overlap: {previous[2]} and {current[2]}')
    for low, high, name, data in spans:
        if not data or not 0 <= low < high <= len(cp):
            raise ValueError(f'Invalid component span: {name}')
        for start, end in ((PROPOSED_FILE_OFFSET, PROPOSED_FILE_OFFSET+PACK_BYTES),
                           (0x7000, 0x8000),
                           (0x9F80, 0x9F88),
                           (CAPABILITY_FILE, CAPABILITY_FILE+CAPABILITY_BYTES),
                           (0x8000, 0x8000+7322)):
            if low < end and high > start:
                raise ValueError(f'Component modifies payload or capability: {name}')
    code = sorted((image.base, image.base+len(image.code), name) for name, image in images.items())
    for low, high, name in code:
        if name == 'workspace':
            if not AUX_CODE_VA == low < high <= AUX_CODE_LIMIT:
                raise ValueError('Workspace guard exceeds the original RX allocation')
        elif name == 'startup':
            from .cp_hot_start import CODE_VA as start, LIMIT as stop
            if not frames or not start == low < high <= stop:
                raise ValueError('Startup component exceeds its allocation')
        elif name == 'ack':
            if not frames or not 0x125900 == low < high <= 0x125E80:
                raise ValueError('Upload receipt component exceeds its allocation')
        elif name == 'frame_pool':
            if not FRAME_CODE_VA == low < high <= FRAME_CODE_VA+FRAME_CODE_BYTES:
                raise ValueError('Frame component exceeds the dedicated code page')
        elif name == 'publication' and frames:
            from .cp_publication import FRAME_CODE_VA as pub_start, FRAME_LIMIT
            if not pub_start == low < high <= FRAME_LIMIT:
                raise ValueError('Publication component exceeds the shared scheduler code page')
        elif name == 'timer':
            if not TIMER_CODE_VA == low < high <= TIMER_CODE_VA+TIMER_CODE_BYTES:
                raise ValueError('Timer component exceeds the dedicated code page')
        elif not CP_BASE+CODE_FILE <= low < high <= CP_BASE+CODE_FILE+CODE_BYTES:
            raise ValueError(f'Component is outside the common code reservation: {name}')
        if groups[name].get(low-CP_BASE) != images[name].code:
            raise ValueError(f'Linked image is absent from its component fragments: {name}')
    for previous, current in zip(code, code[1:]):
        if previous[1] > current[0]:
            raise ValueError(f'Linked code overlap: {previous[2]} and {current[2]}')
    source_paths = {Path(__file__)}
    for module in ('cp_absolute', 'cp_commit', 'cp_gamma', 'cp_lifecycle', 'cp_memory',
                   'cp_policy', 'cp_runtime', 'cp_residual', 'cp_publication',
                   'cp_workers_schedule', 'cp_workers_recovery', 'cp_gamma_dirty', 'cp_frame_pool',
                   'cp_workers_timer', 'cp_publication_mutex', 'cp_publication_ack', 'cp_hot_start'):
        for suffix in ('.py', '.c'):
            path = Path(__file__).with_name(module+suffix)
            if path.is_file(): source_paths.add(path)
    report = dict(schema='a7cr-native-component-layout/1', passed=True,
        cp_sha256=CP_SHA256, layout=layout, source_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                                                       for p in sorted(source_paths)},
        code=[dict(name=name, va=hex(low), end=hex(high), bytes=high-low,
                   sha256=hashlib.sha256(images[name].code).hexdigest()) for low, high, name in code],
        total_component_code_bytes=sum(high-low for low, high, name in code),
        reserved_code_bytes=(CODE_BYTES+(FRAME_CODE_BYTES+TIMER_CODE_BYTES if frames else 0)
                             +(AUX_CODE_LIMIT-AUX_CODE_VA if 'workspace' in images else 0)),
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
        publication_component_linked=publication,
        source_adapters_linked=schedule,
        frame_storage_linked=frames,
        startup_guard_linked=frames,
        upload_receipt_linked=frames,
        hardware_latch_confirmed=False,
        all_reader_entries_covered=False,
        unresolved=['exhaustive concurrent parent, companion, timer and restart schedules',
                    'unresolved indirect readers, frame modes, external ISP reset and hardware acknowledgements',
                    'hardware resource ownership, progress and complete recovery'])
    if sd260:
        report['upload_policy'] = dict(
            refresh='each_eligible_receiver', cpu_receipt_reuse=False,
            cpu_completion_recorded=True, hardware_ack_source=None,
            hardware_timing_validated=False, autonomous_reset_detection=False)
        report['sd_input'] = dict(target='2.60', format=8, native_contract=2,
                                  accepts_legacy=False, parameter21=False)
    if sd260_profile21:
        # sd_input.parameter21 describes the declaration in the wire ABI.
        # The firmware's opt-in route is separate from the authored recipe.
        report['runtime_policy'] = dict(
            target='2.60', selected_by='--sd260-profile21', native_contract=2,
            authored_parameter=0, eligible_parameters=[0, 21], profile21=dict(
                gamma_domain=1, matrix_bank=1, cc1_bank=1,
                matrix_fnv1a32='21b5b9c0', cc1_fnv1a32='0c6a4792',
                recheck_at_joint_barrier=True, require_active_slot=True),
            mixed_parameter_generation=False, file_migration=False,
            verified_camera_mode_mapping=False)
    return ComponentBundle({low:data for low, high, name, data in spans}, report, images)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--json', type=Path, required=True)
    parser.add_argument('--publication', action='store_true',
                        help='link the partial reader/writer protocol; still non-installable')
    parser.add_argument('--schedule', action='store_true',
                        help='also link source/parent/collector adapters; still non-installable')
    parser.add_argument('--frames', action='store_true',
                        help='link scheduler and bounded frame storage for offline instruction tests')
    parser.add_argument('--sd260', action='store_true',
                        help='constrain the frame-linked consumer to v8 revision 2')
    parser.add_argument('--sd260-profile21', action='store_true',
                        help='explicitly apply R2 targets on the verified native 21 route in 2.60')
    args = parser.parse_args()
    result = build_bundle(args.cp.read_bytes(), publication=args.publication,
                          schedule=args.schedule, frames=args.frames, sd260=args.sd260,
                          sd260_profile21=args.sd260_profile21).report
    with args.json.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2)
        handle.write('\n')
    print(json.dumps({k:result[k] for k in ('passed', 'total_component_code_bytes', 'installable')}))


if __name__ == '__main__':
    main()

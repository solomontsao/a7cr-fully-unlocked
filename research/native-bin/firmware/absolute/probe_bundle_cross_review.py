"""Independent linkage and fail-closed span checks; no device or CP output."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from tools.native_recipe import cp_bundle
from tools.native_recipe.cp_pack import CP_BASE, CP_SHA256, PROPOSED_FILE_OFFSET
from tools.native_recipe.cp_memory import CAPABILITY_FILE


def review(cp):
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    from capstone.arm import ARM_OP_IMM, ARM_OP_REG

    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP is required')
    bundle = cp_bundle.build_bundle(cp)
    images = bundle.images
    code = sorted((image.base, image.base+len(image.code), name) for name, image in images.items())
    assert len(images) == 7
    for begin, end, name in code:
        assert 0x124000 <= begin < end <= 0x128000
        assert bundle.fragments[begin-CP_BASE] == images[name].code
    assert all(a[1] <= b[0] for a, b in zip(code, code[1:]))
    assert not {0x4D76A0-CP_BASE, CAPABILITY_FILE} & bundle.fragments.keys()
    assert bundle.report['installable'] is bundle.report['joint_runtime_accepted'] is False

    # Resolve immediate loads immediately preceding BLX from the emitted bytes,
    # independently of the builders' assembly strings and callback report.
    def immediate_calls(image):
        decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        decoder.detail = True
        instructions = list(decoder.disasm(image.code, image.base))
        calls = []
        for i, instruction in enumerate(instructions):
            if instruction.mnemonic != 'blx' or i < 2:
                continue
            low, high = instructions[i-2:i]
            if low.mnemonic != 'movw' or high.mnemonic != 'movt':
                continue
            if (len(low.operands) != 2 or len(high.operands) != 2 or len(instruction.operands) != 1
                or low.operands[0].type != ARM_OP_REG or high.operands[0].type != ARM_OP_REG
                or instruction.operands[0].type != ARM_OP_REG
                or low.operands[1].type != ARM_OP_IMM or high.operands[1].type != ARM_OP_IMM):
                continue
            if low.operands[0].reg == high.operands[0].reg == instruction.operands[0].reg:
                calls.append((instruction.address, low.operands[1].imm | (high.operands[1].imm << 16)))
        return calls

    expected = (
        ('policy', images['runtime'].entries['nr_validate_pack'], 1),
        ('absolute', images['commit'].entries['nc_absolute_acquire'], 3),
        ('gamma', images['commit'].entries['nc_gamma_acquire'], 1),
        ('residual', images['commit'].entries['nc_residual_acquire'], 1),
        ('residual', images['commit'].entries['nc_residual_completed'], 1),
    )
    decoded = []
    for name, target, count in expected:
        sites = [site for site, address in immediate_calls(images[name]) if address == target | 1]
        assert len(sites) == count, (name, hex(target), sites)
        decoded.append(dict(component=name, target=hex(target), sites=[hex(site) for site in sites]))
    assert images['commit'].policy_entry == images['policy'].entry
    assert images['commit'].lifecycle_entries == {name: images['lifecycle'].entries[name]
        for name in ('nl_pair_returned', 'nl_publish_banks')}

    # The compact same-window BL replacements must name the exact current
    # entries. BL does not write APSR; the mask hook retains its explicit
    # save/restore, and actual ABI/flags execution is covered by component tests.
    commit = images['commit']
    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    decoder.detail = True
    direct = []
    for source, destinations in (
        ('nc_mask_hook', ('nc_collector_mask',)),
        ('nc_prepared_hook', ('nc_prepared_allowed',)),
        ('nc_gamma_builder', ('nc_gamma_enter', 'nc_original_gamma', 'nc_gamma_return')),
    ):
        begin = commit.entries[source]
        end = min((entry for entry in commit.entries.values() if entry > begin),
                  default=commit.base+len(commit.code))
        instructions = list(decoder.disasm(commit.code[begin-commit.base:end-commit.base], begin))
        calls = [row for row in instructions if row.mnemonic in ('bl', 'blx')]
        assert all(row.mnemonic == 'bl' and len(row.operands) == 1
                   and row.operands[0].type == ARM_OP_IMM and row.size == 4 for row in calls)
        assert [row.operands[0].imm for row in calls] == [commit.entries[name] for name in destinations]
        direct.append(dict(source=source, targets=list(destinations),
                           sites=[hex(row.address) for row in calls],
                           addresses=[hex(row.operands[0].imm) for row in calls]))

    # Reuse the once-built real component bytes for mutation controls. Only
    # fragment producers are replaced to inject malformed layout metadata;
    # these controls make no worker execution or completion claim.
    groups = {}
    for row in bundle.report['fragments']:
        offset = int(row['file'], 16)
        groups.setdefault(row['component'], {})[offset] = bundle.fragments[offset]
    builders = {'runtime': 'build_runtime', 'policy': 'build_policy', 'absolute': 'build_absolute',
                'gamma': 'build_gamma', 'lifecycle': 'build_lifecycle', 'commit': 'build_commit',
                'residual': 'build_residual'}
    producers = {'memory': 'mapping_patch', 'gamma': 'gamma_patches', 'lifecycle': 'lifecycle_patches',
                 'commit': 'commit_patches', 'residual': 'residual_patches'}
    controls = []
    def reject(name, *, group=None, replacement=None, source=None, image_name=None, image=None):
        with ExitStack() as stack:
            for key, function in builders.items():
                value = image if key == image_name else images[key]
                stack.enter_context(patch.object(cp_bundle, function, return_value=value))
            for key, function in producers.items():
                value = replacement if key == group else groups[key]
                stack.enter_context(patch.object(cp_bundle, function, return_value=value))
            absolute_calls = {at: value for at, value in groups['absolute'].items()
                              if at != images['absolute'].base-CP_BASE}
            stack.enter_context(patch.object(cp_bundle, 'caller_patches', return_value=absolute_calls))
            try:
                cp_bundle.build_bundle(cp if source is None else source)
            except ValueError as error:
                controls.append(dict(name=name, rejected=True, reason=str(error)))
            else:
                raise AssertionError('Layout mutation was not rejected: '+name)

    damaged = bytearray(cp)
    damaged[0] ^= 1
    reject('wrong_whole_cp_sha', source=bytes(damaged))
    missing = dict(groups['gamma'])
    del missing[images['gamma'].base-CP_BASE]
    reject('missing_linked_Gamma_code', group='gamma', replacement=missing)
    for name, offset in (('capability_write', CAPABILITY_FILE),
                         ('native_pack_write', PROPOSED_FILE_OFFSET), ('legacy_grid_write', 0x8000),
                         ('component_overlap', images['runtime'].base-CP_BASE),
                         ('past_cp_end', len(cp))):
        reject(name, group='memory', replacement={**groups['memory'], offset: b'\x01'})
    reject('component_code_outside_window', image_name='policy',
           image=replace(images['policy'], base=0x128000))
    source_files = ('tools/native_recipe/cp_bundle.py', 'tests/test_native_cp_bundle.py',
                    'tools/native_recipe/cp_commit.c', 'tools/native_recipe/cp_commit.py',
                    'tools/native_recipe/cp_lifecycle.c', 'tools/native_recipe/cp_lifecycle.py',
                    'tools/video_lut/clang_thumb.py')
    return dict(schema='a7cr-bundle-cross-probe/1', passed=True,
        source_cp_sha256=CP_SHA256,
        reviewed_source_sha256={name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
                               for name in source_files},
        images=7, fragments=len(bundle.fragments), code_bytes=bundle.report['total_component_code_bytes'],
        all_image_code_present_in_fragments=True, no_code_overlap=True,
        machine_code_callback_edges=decoded, malformed_layout_controls=controls,
        compact_direct_commit_calls=direct,
        parent_entry_guard_absent=True, capability_descriptor_issued=False, cp_file_written=False,
        joint_runtime_accepted=False, camera_io=False)


def main():
    if not __debug__:
        raise SystemExit('Run without -O')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--json', type=Path, required=True)
    args = parser.parse_args()
    report = review(args.cp.read_bytes())
    with args.json.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2)
        output.write('\n')
    print(json.dumps({name: report[name] for name in ('passed', 'images', 'fragments', 'code_bytes')}))


if __name__ == '__main__':
    main()

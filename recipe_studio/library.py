"""Offline A7CR catalogue and six-slot composition. No camera or media I/O."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys

from bin_studio.icons import generate_icons
from tools.native_recipe.schema import encode_recipe
from tools.sd_lut.a7cr6 import VIEW_KEYS
from tools.sd_lut.native_bin_v9 import FILE_SIZE, NativeBIN9

from . import FIRMWARE_TARGET
from .project import Project, MAX_PROJECT_BYTES
from .storage import canonical, read_bytes, read_json, sha, write_json

SCHEMA = 'a7cr-offline-catalog/1'
MAX_CATALOG = 64 * 1024
LIMITS = dict(camera_io=False, hardware_acceptance='pending', firmware_released=False,
              actual_camera_accuracy_verified=False)


@dataclass
class Snapshot:
    path: Path
    project: Project
    catalog: dict

    @property
    def sidecar(self):
        return self.path.with_name(self.path.name + '.json')


def _rows(project, parsed):
    for i, slot in enumerate(project.slots):
        recipe, residual = parsed.native_recipes[i], parsed.residuals[i]
        views = {key: sha(slot[key]) for key in VIEW_KEYS}
        expected = generate_icons(slot['code'], i+1)
        # Slot position, labels and strength metadata are separate from effective values.
        native = encode_recipe(recipe)
        baseline = encode_recipe(slot['base_recipe']) + slot['base_residual']
        stages = {k: sha(canonical(recipe[k])) if recipe is not None else None
                  for k in ('gamma', 'cc1', 'matrix')}
        yield dict(slot=i+1, code=slot['code'], name=slot['name'],
                   mode='RESET' if recipe is None else 'NATIVE',
                   strength=slot['strength'],
                   retained_baseline=slot['base_recipe'] is not None,
                   experimental_fit=slot['fit_report'].get('export_class') == 'experimental-recipe',
                   color_sha256=sha(native + residual), native_sha256=sha(native),
                   baseline_sha256=sha(baseline) if slot['base_recipe'] is not None else None,
                   gamma_sha256=stages['gamma'], matrix_sha256=stages['matrix'], cc1_sha256=stages['cc1'],
                   residual_sha256=sha(residual), nonzero_residual=any(residual),
                   views_sha256=views,
                   standard_labels=all(slot[k] == expected[k] for k in VIEW_KEYS))


def snapshot(path):
    """Read exactly once, using the same bytes for the digest and validation."""
    path = Path(path)
    kind = path.suffix.lower()
    if kind == '.a7crrecipe':
        doc, raw = read_json(path, MAX_PROJECT_BYTES)
        project = Project.from_document(doc)
    elif kind == '.bin':
        raw = read_bytes(path, FILE_SIZE)
        project = Project.from_bin_bytes(raw, path.name)
    else:
        raise ValueError('只接受 .a7crrecipe 工程或 A7CR v9 .bin 的电脑副本')
    parsed = NativeBIN9.parse(project.to_bin())
    catalog = dict(schema=SCHEMA, **LIMITS, firmware_target=FIRMWARE_TARGET,
                   transport_version=9, native_contract=4, file=path.name,
                   source_sha256=sha(raw), source_bytes=len(raw), effective_sha256=sha(parsed.raw),
                   source_kind='project' if kind == '.a7crrecipe' else 'effective-bin',
                   slots=list(_rows(project, parsed)))
    return Snapshot(path, project, catalog)


def checked(path, *, create=False, pin=None):
    snap = snapshot(path)
    if pin is not None and snap.catalog['source_sha256'] != pin:
        raise ValueError(f'{snap.path.name} 在选中后已改变，请重新选择')
    if create and not snap.sidecar.exists():
        write_json(snap.sidecar, snap.catalog)
    saved, _ = read_json(snap.sidecar, MAX_CATALOG)
    # Compare canonical bytes. Python value equality would accept true for 1.
    if canonical(saved) != canonical(snap.catalog):
        raise ValueError(f'{snap.path.name} 与目录清单不一致，保留旧清单，请核对来源')
    return snap


def changes(before, after):
    keys = ('name', 'code', 'mode', 'strength', 'native_sha256', 'residual_sha256',
            'baseline_sha256', 'gamma_sha256', 'matrix_sha256', 'cc1_sha256',
            'retained_baseline', 'experimental_fit', 'views_sha256', 'standard_labels')
    return [{'slot': i, 'changed': [k for k in keys if a[k] != b[k]]}
            for i, (a, b) in enumerate(zip(before['slots'], after['slots'], strict=True), 1)
            if a != b]


def compose(base, picks, *, pins=None):
    """picks contains (destination, source, path), both slots one-based."""
    seen = set()
    plan = []
    for dest, src, path in picks:
        if any(type(n) is not int or not 1 <= n <= 6 for n in (dest, src)):
            raise ValueError('来源和目标均须为 1–6 的整数')
        if dest in seen:
            raise ValueError(f'目标槽 {dest} 被重复指定')
        seen.add(dest)
        plan.append((dest-1, src-1, Path(path)))
    if not plan:
        raise ValueError('请至少选择一个来源槽')
    base = Path(base)
    paths = dict.fromkeys([base] + [p for _, _, p in plan])
    if pins is not None and any(type(pins.get(p)) is not str for p in paths):
        raise ValueError('有来源尚未核对')
    inputs = {p: checked(p, pin=pins[p] if pins is not None else None) for p in paths}
    original = inputs[base]
    slots = original.project.slots
    expected = [row['color_sha256'] for row in original.catalog['slots']]
    provenance = []
    for dest, src, path in plan:
        source = inputs[path]
        row = source.catalog['slots'][src]
        slot = source.project.slots[src]
        if dest != src:
            if not row['standard_labels']:
                raise ValueError(f'{path.name} 的槽 {src+1} 使用自定义图片，拒绝自动更改编号')
            slot.update(generate_icons(slot['code'], dest+1))
        slots[dest] = slot
        expected[dest] = row['color_sha256']
        provenance.append(dict(destination=dest+1, source=src+1, code=slot['code'],
                               source_sha256=source.catalog['source_sha256']))
    project = Project(slots, title=original.project.title)
    rows = list(_rows(project, NativeBIN9.parse(project.to_bin())))
    if [row['color_sha256'] for row in rows] != expected:
        raise ValueError('换槽后有效原生配方与残差不一致')
    return project, provenance


def save_mix(base, picks, output, *, pins=None):
    output = Path(output)
    if output.suffix.lower() != '.a7crrecipe':
        raise ValueError('只允许另存为 .a7crrecipe 离线工程')
    sidecar = output.with_name(output.name + '.json')
    if sidecar.exists() or sidecar.is_symlink():
        raise FileExistsError('此输出名称已有清单，请另选名称')
    project, provenance = compose(base, picks, pins=pins)
    saved = project.save(output)
    return dict(output=saved, selections=provenance, **LIMITS)


def main(argv=None):
    parser = argparse.ArgumentParser(description='A7CR 2.80 离线研究工具 · 只处理电脑副本 · 2.70 停止安装')
    commands = parser.add_subparsers(dest='action', required=True)
    for key, desc in [('index', '建立同名 .json 清单'), ('verify', '重读并逐槽核对')]:
        commands.add_parser(key, help=desc).add_argument('file', type=Path)
    diff = commands.add_parser('diff', help='比较两个已建清单的输入')
    diff.add_argument('before', type=Path)
    diff.add_argument('after', type=Path)
    mix = commands.add_parser('mix', help='从一个或多个来源选槽并另存工程')
    mix.add_argument('--base', required=True, type=Path)
    mix.add_argument('--take', required=True, nargs=2, action='append', metavar=('目标:来源', '来源文件'))
    mix.add_argument('-o', '--output', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == 'mix':
            picks = []
            for pair, path in args.take:
                if len(pair) != 3 or pair[1] != ':' or pair[0] not in '123456' or pair[2] not in '123456':
                    raise ValueError('用 目标槽:来源槽 指定映射，例如 2:5')
                picks.append((int(pair[0]), int(pair[2]), path))
            result = save_mix(args.base, picks, args.output)
        elif args.action == 'diff':
            a, b = checked(args.before).catalog, checked(args.after).catalog
            result = dict(same_source=a['source_sha256'] == b['source_sha256'],
                          same_effective=a['effective_sha256'] == b['effective_sha256'],
                          slots=changes(a, b))
        else:
            src = checked(args.file, create=args.action == 'index')
            result = dict(catalog=src.sidecar.name, sha256=src.catalog['source_sha256'],
                          slots=[{k: row[k] for k in ('slot', 'code', 'mode', 'standard_labels')}
                                 for row in src.catalog['slots']])
        print(json.dumps({'ok': True, **LIMITS, **result}, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, OverflowError, RecursionError) as exc:
        print(json.dumps(dict(ok=False, error=str(exc), **LIMITS), ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

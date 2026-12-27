"""Prepare or recheck a self-contained six-slot v8 revision 2 desktop folder."""
from __future__ import annotations

import argparse
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bin_studio.native import MAX_NATIVE_FILE_BYTES, SLOT_SCHEMA, read_native_file, write_native_file
from bin_studio.project import Project, _read_regular, _write_checked, MAX_PROJECT_BYTES
from scripts.check_sd_260 import inspect_bin
from tools.native_recipe.continuity_review import review
from tools.native_recipe.schema import ABSOLUTE_SCHEMA, neutral_recipe
from tools.sd_lut.a7cr6 import VIEW_KEYS
from tools.sd_lut.native_bin import FILE_SIZE

PROJECT = 'Project.a7crproject'
BIN = 'A7CR6.BIN'
RECORD = 'verification.json'
SLOTS = 'Slots'
FILES = tuple(f'slot-{i:02d}.json' for i in range(1, 7))
METADATA = {'.DS_Store', 'Thumbs.db', 'desktop.ini'}


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _desktop(path, *, new=False):
    """Use regular local paths only. Never follow a link into a different volume."""
    text = os.fspath(path)
    if not text or '://' in text or text.startswith(('//', '\\\\')) or '..' in Path(text).parts:
        raise ValueError('仅支持本机路径，不能使用网址、共享目录或 ..')
    p = Path(text).absolute()
    if os.name == 'nt':
        import ctypes
        if (not re.fullmatch(r'[A-Za-z]:', p.drive) or
                any(':' in t or t.endswith(('.', ' ')) for t in p.parts[1:]) or
                ctypes.windll.kernel32.GetDriveTypeW(p.anchor) != 3):
            raise ValueError('仅支持 Windows 本机固定磁盘上的常规路径')
    else:
        if p.parts[1:2] and p.parts[1].lower() in {
                'volumes', 'media', 'mnt', 'net', 'network', 'run', 'dev', 'proc', 'sys'}:
            raise ValueError('不支持卡、挂载目录、设备或网络路径')
        # macOS spells its own local temporary directories with these aliases.
        if sys.platform == 'darwin' and p.parts[1:2] in (('var',), ('tmp',)):
            p = Path('/private').joinpath(*p.parts[1:])
    parent = p.parent if new else p
    current = Path(p.anchor)
    volume = current.stat().st_dev
    for name in parent.parts[1:]:
        current = current / name
        info = current.lstat()
        if (stat.S_ISLNK(info.st_mode) or info.st_dev != volume or
                getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f'不允许链接、重解析点或跨卷路径 {current}')
    if new:
        if not parent.is_dir() or os.path.lexists(p):
            raise FileExistsError(f'请在现有目录下选择全新的输出目录 {p}')
    return p


def _load(path):
    # RC3 also understands earlier projects. Never migrate those implicitly.
    project = Project.load(_desktop(path))
    if project.format_version != 8 or project.native_contract != 2:
        raise ValueError('只接受完整的 v8 revision 2 工程')
    if any(s['base_native_recipe'] is None for s in project.slots):
        raise ValueError('六槽都须保留 revision 2 原生基底和完整残差')
    return project


def _slot(path):
    path = _desktop(path)
    data = _read_regular(path, MAX_NATIVE_FILE_BYTES)
    obj = json.loads(data)
    if not isinstance(obj, dict) or obj.get('schema') != SLOT_SCHEMA:
        raise ValueError('必须使用 Studio 原生槽封装，裸配方 JSON 没有完整的残差与强度')
    item = read_native_file(path)  # Enforces strict keys, duplicate checks, digest and table_decode.
    if item['source']['sha256'] != _sha(data) or item['recipe']['schema'] != ABSOLUTE_SCHEMA:
        raise ValueError('原生槽在读取期间变化或内层配方不是 a7cr-native-recipe/2')
    return item


def _pairs(values, *, percent=False):
    result = {}
    for pair in values:
        slot, sep, value = pair.partition('=')
        if not sep or not re.fullmatch('[1-6]', slot) or not value or int(slot) in result:
            raise ValueError('每次操作请按 1=值 到 6=值 指定，不能重复槽号')
        if percent:
            if not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,6})?', value) or Decimal(value) > 100:
                raise ValueError('强度应为 0 到 100 之间的百分数，最多六位小数')
            value = float(Decimal(value) / 100)
        result[int(slot)] = value
    return result


def _labels(slots):
    return [tuple(s[k] for k in ('name', 'code', 'icon_origin', *VIEW_KEYS)) for s in slots]


def _edit(project, imports, strengths):
    # Project.slots is a detached copy. RC3 apply_conversion would redraw four views.
    slots = project.slots
    for n, path in imports.items():
        item = _slot(path)
        slots[n-1].update(
            base_native_recipe=item['recipe'], native_recipe=item['recipe'],
            base_table=item['residual_table'], table=item['residual_table'], strength=1.0,
            source={k: item['source'][k] for k in ('kind', 'sha256', 'bytes')},
            report={'kind': 'native-slot-r2', 'native_joint_fit': False,
                    'actual_camera_accuracy_verified': False})
        strengths.setdefault(n, item['strength'])
    result = Project(slots, format_version=8, native_contract=2, title=project.title)
    for n, strength in strengths.items():
        result.set_strength(n-1, strength)
    if _labels(result.slots) != _labels(project.slots):
        raise ValueError('名称、短码或标签图意外改变')
    return result


def _has_delta(recipe):
    return recipe is not None and recipe != neutral_recipe(recipe['basis'], contract=2)


def _audit(project, raw):
    if project.to_bin() != raw:
        raise ValueError('项目重新生成的 BIN 与文件不一致')
    scan = inspect_bin(raw)
    detail = review(raw)
    if (any(detail[k] != v for k, v in scan.items() if k != 'slots') or
            any(detail['slots'][i][k] != v for i, row in enumerate(scan['slots'])
                for k, v in row.items()) or detail['views'] != 24):
        raise ValueError('BIN 与四视图复核结果不一致')
    empty, rounded, native_only, changed = [], [], [], []
    for row, slot in zip(detail['slots'], project.slots, strict=True):
        n = row['slot']
        delta = _has_delta(slot['native_recipe'])
        if delta or row['nonzero_residual']:
            changed.append(n)
        elif row['native']:
            empty.append(n)
            if _has_delta(slot['base_native_recipe']) or any(slot['base_table']):
                rounded.append(n)
        if row['mode'] == 'native-only':
            native_only.append(n)
        row.update(strength=slot['strength'], native_delta_vs_basis=delta)
    if not changed and not scan['full_reset']:
        raise ValueError('六槽均无相对声明基准的原生差值且残差全零。请增大强度或使用 --reset-all')
    warnings = []
    if empty:
        warnings.append(f'槽位 {empty} 仍有原生记录，但相对声明基准无原生差值且残差全零。')
    if rounded:
        warnings.append(f'槽位 {rounded} 的非零基础输入在当前强度量化后已归零。')
    if native_only:
        warnings.append(f'槽位 {native_only} 仅有原生记录，没有非零残差。')
    return dict(detail, schema='a7cr-sd260-r2-preparation/1', target='2.60',
                bin_regenerated=True, install_authorized=False, native_joint_fit=False,
                empty_authored_slots=empty, rounded_to_zero_slots=rounded,
                native_only_slots=native_only, changed_from_basis_slots=changed, warnings=warnings)


def _listing(root, expected, ignored=None, prefix=''):
    entries = {p.name for p in root.iterdir()}
    if ignored is not None:
        for name in sorted(entries & METADATA):
            path = _desktop(root / name)
            if not stat.S_ISREG(path.lstat().st_mode):
                raise ValueError(f'系统元数据须为普通文件 {prefix}{name}')
            ignored.append(prefix + name)
            entries.remove(name)
    if entries != set(expected):
        raise ValueError(f'目录清单不符，缺少 {sorted(set(expected)-entries)}，多出 {sorted(entries-set(expected))}')
    for name in expected:
        _desktop(root / name)


def _record(root, expected=None, ignored=None):
    names = [PROJECT, BIN, SLOTS]
    _listing(root, names if expected is not None else [*names, RECORD], ignored)
    _listing(root / SLOTS, FILES, ignored, SLOTS + '/')
    restored = _load(root / PROJECT)
    if expected is not None and (expected.slots != restored.slots or expected.title != restored.title):
        raise ValueError('工程回读与制作数据不一致')
    report = _audit(restored, _read_regular(root / BIN, FILE_SIZE))
    report['project_sha256'] = _sha(_read_regular(root / PROJECT, MAX_PROJECT_BYTES))
    report['slot_files'] = {}
    for name, s in zip(FILES, restored.slots, strict=True):
        item = _slot(root / SLOTS / name)
        if (item['recipe'], item['residual_table'], item['strength']) != (
                s['base_native_recipe'], s['base_table'], s['strength']):
            raise ValueError(f'{name} 与工程基底或强度不一致')
        report['slot_files'][name] = item['source']['sha256']
    return report


def _encoded(report):
    return (json.dumps(report, sort_keys=True, ensure_ascii=False, allow_nan=False,
                       indent=2) + '\n').encode('utf-8')


def _check_record(root, report):
    if _read_regular(_desktop(root / RECORD), 512 * 1024) != _encoded(report):
        raise ValueError('verification.json 与工程、槽封装或 BIN 不一致')
    return report


def verify(directory):
    """Independently rebuild the record. No source paths are consulted."""
    root = _desktop(directory)
    ignored = []
    report = _check_record(root, _record(root, ignored=ignored))
    if ignored:
        report['unverified_metadata'] = ignored
        report['warnings'].append('列在 unverified_metadata 的系统元数据未纳入核验。')
    return report


def prepare(project, output, *, slots=(), strengths=(), reset_all=False, full_strength=False):
    if (reset_all and full_strength) or ((reset_all or full_strength) and (slots or strengths)):
        raise ValueError('整套操作不能与单槽操作或另一整套操作混用')
    root = _desktop(output, new=True)
    requested = _pairs(strengths, percent=True)
    if reset_all or full_strength:
        requested = dict.fromkeys(range(1, 7), 0.0 if reset_all else 1.0)
    edited = _edit(_load(project), _pairs(slots), requested)
    scan = _audit(edited, edited.to_bin())
    if reset_all and not scan['full_reset']:
        raise ValueError('恢复文件仍含原生记录或非零残差')
    # Exclusive creation. Publish the completion record last, after a disk readback.
    root.mkdir(mode=0o700)
    _desktop(root)
    (root / SLOTS).mkdir(mode=0o700)
    edited.save(root / PROJECT)
    edited.export_bin(root / BIN)
    for name, s in zip(FILES, edited.slots, strict=True):
        write_native_file(root / SLOTS / name, s['base_native_recipe'], s['base_table'], s['strength'])
    report = _record(root, edited)
    _write_checked(root / RECORD, _encoded(report))
    return _check_record(root, report)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--project', action='append', help='完整 v8 revision 2 工程')
    source.add_argument('--verify', action='append', help='只读复核整个成品目录')
    parser.add_argument('--output', action='append', help='尚不存在的本机目录')
    parser.add_argument('--slot', action='append', default=[], metavar='N=FILE', help='导入 Studio 原生槽封装')
    parser.add_argument('--strength', action='append', default=[], metavar='N=PERCENT', help='按基底调整强度，范围 0–100')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--reset-all', action='store_true', help='六槽归零并保留可恢复基底')
    action.add_argument('--full-strength', action='store_true', help='六槽恢复到 100% 基底')
    args = parser.parse_args(argv)
    if args.verify:
        if (len(args.verify) != 1 or args.output or args.slot or args.strength
                or args.reset_all or args.full_strength):
            parser.error('--verify 仅允许指定一个成品目录')
    elif len(args.project) != 1 or not args.output or len(args.output) != 1:
        parser.error('制作时请各指定一次 --project 和 --output')
    try:
        if args.verify:
            report = verify(args.verify[0])
        else:
            report = prepare(args.project[0], args.output[0], slots=args.slot,
                             strengths=args.strength, reset_all=args.reset_all,
                             full_strength=args.full_strength)
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        print(f'复核未通过。{exc}', file=sys.stderr)
        return 1
    summary = {k: report[k] for k in (
        'target', 'format_version', 'native_contract', 'sha256', 'active_mask', 'full_reset',
        'views', 'empty_authored_slots', 'rounded_to_zero_slots', 'changed_from_basis_slots',
        'native_only_slots', 'warnings', 'camera_io', 'install_authorized')}
    if 'unverified_metadata' in report:
        summary['unverified_metadata'] = report['unverified_metadata']
    # Redirected Windows output can use a legacy console encoding.
    ascii_only = (getattr(sys.stdout, 'encoding', None) or '').lower() != 'utf-8'
    print(json.dumps(dict(summary, checks_passed=True), ensure_ascii=ascii_only, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

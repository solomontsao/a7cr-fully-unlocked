"""Explicit local-file commands; no USB or camera transport is imported."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import APP_NAME, __version__


def parser():
    result = argparse.ArgumentParser(description=f'{APP_NAME} — 后屏相对预览与测量评估')
    result.add_argument('--version', action='version', version=f'{APP_NAME} {__version__}')
    result.add_argument('--self-test', action='store_true', help='运行真实 GUI 离线验收，不访问相机')
    result.add_argument('--self-test-native', action='store_true', help='使用明确提供的 CP/AP 运行独立原生候选导出与本地还原 GUI 验收')
    result.add_argument('--cp', type=Path, help='原生候选 GUI 验收所用的固定本地 CP 映像')
    result.add_argument('--ap', type=Path, help='原生候选 GUI 验收所用的同版本地 AP 映像')
    result.add_argument('--output', type=Path, help='--self-test 的新输出文件夹；拒绝已存在的目标')
    commands = result.add_subparsers(dest='command')
    create = commands.add_parser('new', help='新建中性工程')
    create.add_argument('--title', default='A7CR 后屏研究')
    create.add_argument('--output', dest='file_output', type=Path, required=True)
    inspect = commands.add_parser('inspect', help='检查本地工程')
    inspect.add_argument('path', type=Path)
    patches = commands.add_parser('patches', help='生成标准 sRGB 色卡和清单')
    patches.add_argument('--preset', choices=('standard30', 'gray17', 'primaries6'), default='standard30')
    patches.add_argument('--output', dest='file_output', type=Path, required=True)
    for name in ('evaluate', 'compare'):
        command = commands.add_parser(name, help='评估或比较导入的测量 CSV')
        command.add_argument('before', type=Path)
        if name == 'compare':
            command.add_argument('after', type=Path)
        command.add_argument('--source-kind', choices=('measured', 'synthetic'), required=True)
        command.add_argument('--instrument', default='')
        command.add_argument('--output', dest='file_output', type=Path, required=True)
    return result


def execute(args):
    if args.command in ('new', 'inspect'):
        from .project import Project
        if args.command == 'new':
            project = Project.new(title=args.title)
            project.save(args.file_output)
            return {'project': project.to_dict()}
        return {'project': Project.load(args.path).to_dict()}
    if args.command == 'patches':
        from .patches import generate_patches
        return {'manifest': generate_patches(args.file_output, preset=args.preset,
            size=(640, 480), formats=('png', 'jpeg'))}
    from .measurements import compare_measurements, evaluate_measurements, load_csv, save_report
    before = load_csv(args.before, source_kind=args.source_kind, instrument=args.instrument)
    if args.command == 'compare':
        after = load_csv(args.after, source_kind=args.source_kind, instrument=args.instrument)
        report = compare_measurements(before, after)
    else:
        report = evaluate_measurements(before)
    save_report(report, args.file_output)
    return {'report': report}


def main(argv=None):
    argument_parser = parser()
    args = argument_parser.parse_args(argv)
    if args.self_test and args.self_test_native:
        argument_parser.error('Select only one self-test workflow')
    if args.self_test_native:
        if args.command or args.output is None or args.cp is None or args.ap is None:
            argument_parser.error('--self-test-native requires --cp, --ap, --output and no other command')
        from .selftest import self_test_native
        return self_test_native(args.output, args.cp, args.ap)
    if args.cp is not None or args.ap is not None:
        argument_parser.error('--cp/--ap are only valid with --self-test-native')
    if args.self_test:
        if args.command or args.output is None:
            argument_parser.error('--self-test requires --output and no other command')
        from .selftest import self_test
        return self_test(args.output)
    if args.output is not None:
        argument_parser.error('--output at top level is only valid with a self-test workflow')
    if args.command is None:
        from .app import run
        return run()
    try:
        result = execute(args)
        print(json.dumps({'ok': True, 'app_version': __version__, 'camera_io': False,
            'actual_camera_accuracy_verified': False, 'hardware_acceptance': 'pending',
            **result}, ensure_ascii=False, allow_nan=False))
        return 0
    except Exception as error:
        print(json.dumps({'ok': False, 'app_version': __version__, 'camera_io': False,
            'error_type': type(error).__name__, 'error': str(error)}, ensure_ascii=False))
        return 1

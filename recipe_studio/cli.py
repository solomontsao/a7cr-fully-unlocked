"""Explicit local authoring commands for the new 2.70-only project."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import __version__, FIRMWARE_TARGET
from .project import Project


def _slot(value):
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError('slot must be 1..6') from error
    if not 1 <= number <= 6:
        raise argparse.ArgumentTypeError('slot must be 1..6')
    return number-1


def parser():
    result = argparse.ArgumentParser(description='A7CR 2.70 原生配方 + 残差制作工具')
    commands = result.add_subparsers(dest='command', required=True)
    def output(command):
        command.add_argument('--output', type=Path, required=True)
        command.add_argument('--force', action='store_true', help='明确允许覆盖此输出文件')
    create = commands.add_parser('new'); output(create)
    inspect = commands.add_parser('inspect'); inspect.add_argument('path', type=Path)
    imported = commands.add_parser('import-bin'); imported.add_argument('bin', type=Path); output(imported)
    model = commands.add_parser('model-info'); model.add_argument('model', type=Path)
    example = commands.add_parser('example-model', help='生成数学测试模型，未包含机身测量'); output(example)
    commands.add_parser('model-status')
    for name in ('export', 'import-slot', 'export-slot', 'strength', 'copy', 'swap', 'fit-experimental'):
        command = commands.add_parser(name)
        command.add_argument('project', type=Path)
        output(command)
        if name in ('import-slot', 'export-slot', 'strength', 'fit-experimental'):
            command.add_argument('--slot', type=_slot, required=True)
        if name == 'import-slot':
            command.add_argument('slot_file', type=Path)
        elif name == 'strength':
            command.add_argument('--percent', required=True, help='十进制百分数，范围 0–100')
        elif name in ('copy', 'swap'):
            command.add_argument('--source-slot', type=_slot, required=True)
            command.add_argument('--destination-slot', type=_slot, required=True)
        elif name == 'fit-experimental':
            command.add_argument('--source', type=Path, required=True, help='DCP 或 CUBE 文件')
            command.add_argument('--model', type=Path, required=True, help='未验证机身色彩的纯数据实验模型 JSON')
            command.add_argument('--input-space', default='srgb')
            command.add_argument('--output-space', default='srgb')
            command.add_argument('--max-candidates', type=int, default=2000)
    return result


def execute(args):
    if args.command == 'example-model':
        from .examples import synthetic_response_document
        from .storage import write_json
        return {**write_json(args.output, synthetic_response_document(), overwrite=args.force),
                'provenance': 'synthetic-fixture', 'actual_camera_accuracy_verified': False,
                'message': '此模型只用于流程测试，不是 A7CR 标定或推荐滤镜。'}
    if args.command == 'model-status':
        from tools.native_recipe.schema import SD270_ABI_SHA256
        return {'firmware_target': FIRMWARE_TARGET, 'abi_sha256': SD270_ABI_SHA256,
                'validated_native_joint_fit_available': False,
                'experimental_data_model_fit_available': True,
                'actual_camera_accuracy_verified': False,
                'message': '已验证 A7CR 像素模型尚缺；实验入口需显式提供纯数据响应模型，结果仅作研究。'}
    if args.command == 'model-info':
        from .model import ExperimentalResponseModel
        return ExperimentalResponseModel.load(args.model).describe()
    if args.command == 'new':
        return Project.new().save(args.output, overwrite=args.force)
    if args.command == 'inspect':
        project = Project.from_bin(args.path) if args.path.suffix.lower() == '.bin' else Project.load(args.path)
        return project.inspect()
    if args.command == 'import-bin':
        return Project.from_bin(args.bin).save(args.output, overwrite=args.force)
    project = Project.load(args.project)
    if args.command == 'export':
        return project.export_bin(args.output, overwrite=args.force)
    if args.command == 'export-slot':
        return project.export_slot(args.slot, args.output, overwrite=args.force)
    if args.command == 'import-slot':
        project.import_slot(args.slot, args.slot_file)
    elif args.command == 'strength':
        project.set_strength_percent(args.slot, args.percent)
    elif args.command == 'copy':
        project.copy_slot(args.source_slot, args.destination_slot)
    elif args.command == 'swap':
        project.swap_slots(args.source_slot, args.destination_slot)
    elif args.command == 'fit-experimental':
        from .model import fit_experimental
        slot = project.slots[args.slot]
        if slot['base_recipe'] is None:
            raise ValueError('请先导入完整原生配方；复位 BIN 不包含可恢复的基底')
        result = fit_experimental(args.source, args.model, slot['base_recipe'], slot['base_residual'],
            input_space=args.input_space, output_space=args.output_space, max_candidates=args.max_candidates)
        project.apply_experimental_fit(args.slot, result)
    saved = project.save(args.output, overwrite=args.force)
    result = {'project_file': saved, 'state': project.inspect()}
    if args.command == 'fit-experimental':
        result['fit_report'] = project.slots[args.slot]['fit_report']
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = execute(args)
        print(json.dumps({'ok': True, 'app_version': __version__, 'camera_io': False, **result}, ensure_ascii=False))
        return 0
    except Exception as error:
        print(json.dumps({'ok': False, 'app_version': __version__, 'camera_io': False,
                          'error': str(error), 'error_type': type(error).__name__}, ensure_ascii=False))
        return 1

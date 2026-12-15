"""Headless project/native authoring. All writes are explicit local outputs."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

COMMANDS = frozenset(("new", "inspect", "export", "native-import", "native-export",
                      "clear-native", "strength", "copy", "swap", "convert", "model-check", "migrate-native", "enable-profile21"))


def _slot(value):
    try: number = int(value)
    except ValueError as exc: raise argparse.ArgumentTypeError("slot must be1..6") from exc
    if not 1 <= number <= 6: raise argparse.ArgumentTypeError("slot must be1..6")
    return number - 1


def _parser():
    parser = argparse.ArgumentParser(description="A7CR BIN Studio 本机工程与原生配方命令行")
    commands = parser.add_subparsers(dest="command", required=True)
    def output(command):
        command.add_argument("--output", type=Path, required=True)
        command.add_argument("--force", action="store_true", help="明确允许覆盖指定输出")
    new = commands.add_parser("new"); output(new)
    new.add_argument("--neutral", action="store_true")
    new.add_argument("--format", type=int, choices=(6, 7, 8), default=7)
    inspect = commands.add_parser("inspect"); inspect.add_argument("path", type=Path)
    export = commands.add_parser("export"); export.add_argument("project", type=Path); output(export)
    export.add_argument("--format", type=int, choices=(6, 7, 8))
    migrate = commands.add_parser('migrate-native', help='显式将旧 v8 工程迁移到绝对配方契约；保留数值与残差，改变生效条件')
    migrate.add_argument('project', type=Path); output(migrate)
    profile = commands.add_parser('enable-profile21', help='将 v8 revision 2 工程迁移到 revision 3，仅用于参数 21 离线验证')
    profile.add_argument('project', type=Path)
    output(profile)
    for name in ("native-import", "native-export", "clear-native", "strength", "convert"):
        command = commands.add_parser(name)
        command.add_argument("project", type=Path)
        command.add_argument("--slot", type=_slot, required=True)
        output(command)
        if name == "native-import": command.add_argument("recipe", type=Path)
        elif name == "strength": command.add_argument("--percent", type=float, required=True)
        elif name == "convert":
            command.add_argument("source", type=Path)
            command.add_argument("--input-space", default="srgb")
            command.add_argument("--output-space", default="srgb")
            command.add_argument("--native", action="store_true", help="请求原生联合拟合；缺少已验证模型时明确失败")
            command.add_argument("--calibration-input", type=Path)
    for name in ("copy", "swap"):
        command = commands.add_parser(name); command.add_argument("project", type=Path); output(command)
        command.add_argument("--source-slot", type=_slot, required=True)
        command.add_argument("--destination-slot", type=_slot, required=True)
    model = commands.add_parser("model-check")
    model.add_argument("manifest", type=Path, nargs="?")
    return parser


def execute(args):
    from .project import Project
    if args.command == "model-check":
        from .conversion.native_model import native_model_status, inspect_calibration_input
        return inspect_calibration_input(args.manifest) if args.manifest else native_model_status()
    if args.command == "new":
        project = Project.new_neutral() if args.neutral else Project.new_default()
        project.format_version = args.format
        return project.save(args.output, overwrite=args.force)
    if args.command == "inspect":
        project = Project.from_bin(args.path) if args.path.suffix.lower() == ".bin" else Project.load(args.path)
        return {"ok": True, "format_version": project.format_version,
                "native_contract": project.native_contract if project.format_version == 8 else None,
                "native_slots": [i+1 for i, s in enumerate(project.slots) if s["base_native_recipe"] is not None],
                "slots": [{"slot": i+1, "name": s["name"], "code": s["code"], "strength": s["strength"],
                           "table_sha256": hashlib.sha256(s["table"]).hexdigest(),
                           "native_active": s["native_recipe"] is not None} for i, s in enumerate(project.slots)],
                "camera_io": False}
    project = Project.load(args.project)
    if args.command in ('migrate-native', 'enable-profile21'):
        migration = project.migrate_native_contract(profile21=args.command == 'enable-profile21')
        return {**project.save(args.output, overwrite=args.force), 'migration': migration}
    if args.command == "export":
        return project.export_bin(args.output, format_version=args.format, overwrite=args.force)
    if args.command == "native-import":
        from .native import read_native_file
        project.apply_native_recipe(args.slot, **read_native_file(args.recipe))
    elif args.command == "native-export":
        from .native import write_native_file
        slot = project.slots[args.slot]
        return write_native_file(args.output, slot["base_native_recipe"], slot["base_table"], slot["strength"], overwrite=args.force)
    elif args.command == "clear-native": project.clear_native_recipe(args.slot)
    elif args.command == "strength": project.set_strength(args.slot, args.percent / 100)
    elif args.command == "copy": project.copy_slot(args.source_slot, args.destination_slot)
    elif args.command == "swap": project.swap_slots(args.source_slot, args.destination_slot)
    elif args.command == "convert":
        from .conversion import convert_file
        result = convert_file(args.source, input_space=args.input_space, output_space=args.output_space,
                              mode="native" if args.native else "residual", calibration_input=args.calibration_input)
        project.apply_conversion(args.slot, result)
    return project.save(args.output, overwrite=args.force)


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        result = execute(args)
        code = 0
    except Exception as exc:
        result = {"ok": False, "error": str(exc), "error_type": type(exc).__name__, "camera_io": False}
        if hasattr(exc, "diagnostic"): result["diagnostic"] = exc.diagnostic
        code = 2
    if sys.stdout is not None: print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())

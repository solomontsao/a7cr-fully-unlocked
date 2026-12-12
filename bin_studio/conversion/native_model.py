"""Explicit calibration intake and a closed gate for unverified native fitting.

The known CP record codecs do not define an RGB pixel renderer. A manifest
whose files pass integrity checks is still not a validated renderer. No user
boolean, foreign model, or presence of a recipe enables native fitting.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import stat

INPUT_SCHEMA = "a7cr-native-calibration-input/1"
ARTIFACT_KINDS = ("native_context", "stage_replay", "paired_samples", "holdout_samples")
MAX_MANIFEST_BYTES = 64 * 1024
MAX_ARTIFACT_BYTES = 128 * 1024 * 1024


class NativeModelUnavailable(ValueError):
    def __init__(self, diagnostic):
        self.diagnostic = diagnostic
        super().__init__(diagnostic["message"])


def native_model_status():
    """Describe product capability, not an optimistic future implementation."""
    from tools.native_recipe.schema import ABI_SHA256
    return {
        "schema": "a7cr-native-model-status/1", "camera_model": "ILCE-7CR",
        "abi_sha256": ABI_SHA256, "available": False,
        "native_joint_fit_available": False, "native_preview_available": False,
        "joint_optimizer_implemented": True,
        "optimizer": "bounded-integer-coordinate-joint/1; model-bound native recipe and signed-7 residual search",
        "optimizer_validation": "synthetic mathematical fixtures; no approved A7CR renderer",
        "optimizer_contract": {"native_record_bytes": 9216, "residual_table_bytes": 1215,
                               "serialized_integer_evaluation": True, "fixed_model_context": True,
                               "model_declared_native_and_residual_bounds": True,
                               "holdout_used_for_selection": False, "synthetic_results_exportable": False},
        "code": "A7CR_NATIVE_RENDERER_NOT_VALIDATED",
        "message": "原生联合拟合与预览尚不可用：缺少经过验证的 A7CR 全阶段像素模型及对应测量上下文。原生配方导入/编辑不受此限制。",
        "requirements": [
            {"kind": "native_context", "purpose": "绑定机型、固件 ABI、parameter/domain、Gamma 列、动态行和及用户调节的真实上下文"},
            {"kind": "stage_replay", "purpose": "验证矩阵、Gamma、CC1 与相邻阶段的执行顺序、整数范围、归一尺度和像素输出"},
            {"kind": "paired_samples", "purpose": "A7CR 同条件原生基底/单参数扰动及残差响应样本，带曝光、白平衡、ISO与拍摄模式"},
            {"kind": "holdout_samples", "purpose": "未参与建模的独立场景/光源，分别评估模型误差和目标拟合误差"},
        ],
        "input_contract": {"schema": INPUT_SCHEMA, "artifact_kinds": list(ARTIFACT_KINDS),
                           "hash": "sha256", "max_artifact_bytes": MAX_ARTIFACT_BYTES,
                           "integrity_is_not_color_validation": True},
        "existing_residual_model": "A7C II historical proxy; grid-only; not A7CR native calibration",
        "actual_camera_accuracy_verified": False, "camera_io": False,
    }


def inspect_calibration_input(path):
    """Verify bounded local files, without treating them as accepted modelling.

    Intake deliberately never loads executable plugins, pickle data or URLs.
    Semantic/model acceptance is a separate reviewed implementation step.
    """
    from bin_studio.project import _no_duplicate_keys, _read_regular
    from tools.native_recipe.schema import ABI_SHA256
    path = Path(path)
    obj = json.loads(_read_regular(path, MAX_MANIFEST_BYTES), object_pairs_hook=_no_duplicate_keys,
                     parse_constant=lambda _: (_ for _ in ()).throw(ValueError("校准输入不可含 NaN/Infinity")))
    if type(obj) is not dict or set(obj) != {"schema", "camera_model", "abi_sha256", "context", "artifacts"}:
        raise ValueError("校准输入字段不符")
    if obj["schema"] != INPUT_SCHEMA or obj["camera_model"] != "ILCE-7CR" or obj["abi_sha256"] != ABI_SHA256:
        raise ValueError("校准输入机型、ABI 或格式不匹配；不能使用 A7C2/R5 数据冒充 A7CR")
    ctx = obj["context"]
    if type(ctx) is not dict or set(ctx) != {"parameter", "domains"} or type(ctx["parameter"]) is not int or ctx["parameter"] != 0:
        raise ValueError("未知校准参数上下文")
    if type(ctx["domains"]) is not list or ctx["domains"] != [0, 1] or any(type(v) is not int for v in ctx["domains"]):
        raise ValueError("未知校准域")
    entries = obj["artifacts"]
    if type(entries) is not list or len(entries) != len(ARTIFACT_KINDS):
        raise ValueError("校准输入必须分别列出上下文、阶段回放、配对样本和独立验证样本")
    root = path.resolve().parent
    kinds, paths, verified = set(), set(), []
    for item in entries:
        if type(item) is not dict or set(item) != {"kind", "file", "bytes", "sha256"}:
            raise ValueError("校准工件字段不符")
        kind, filename = item["kind"], item["file"]
        if kind not in ARTIFACT_KINDS or kind in kinds or type(filename) is not str:
            raise ValueError("校准工件类别或文件名不符")
        relative = Path(filename)
        if relative.is_absolute() or not relative.parts or any(part in ("..", ".") for part in relative.parts):
            raise ValueError("校准工件必须使用包内相对路径")
        source = root / relative
        if source.is_symlink() or not source.resolve().is_relative_to(root) or str(source.resolve()) in paths:
            raise ValueError("校准工件路径重复或超出包目录")
        if type(item["bytes"]) is not int or not 0 < item["bytes"] <= MAX_ARTIFACT_BYTES:
            raise ValueError("校准工件大小越界")
        if type(item["sha256"]) is not str or re.fullmatch("[0-9a-f]{64}", item["sha256"]) is None:
            raise ValueError("校准工件摘要格式错误")
        info = source.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size != item["bytes"]:
            raise ValueError("校准工件缺失或大小不符")
        content = _read_regular(source, MAX_ARTIFACT_BYTES)
        if len(content) != item["bytes"] or hashlib.sha256(content).hexdigest() != item["sha256"]:
            raise ValueError("校准工件摘要不符")
        kinds.add(kind); paths.add(str(source.resolve())); verified.append(dict(item))
    status = native_model_status()
    status.update(input_integrity_verified=True, verified_artifacts=verified,
                  semantic_model_validation="pending", renderer_registered=False)
    return status


def require_native_model(calibration_input=None):
    diagnostic = inspect_calibration_input(calibration_input) if calibration_input is not None else native_model_status()
    raise NativeModelUnavailable(diagnostic)

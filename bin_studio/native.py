"""Native recipe authoring boundaries, without an unverified pixel renderer."""
from __future__ import annotations

import base64
import copy
import hashlib
import json

MAX_NATIVE_FILE_BYTES = 512 * 1024
SLOT_SCHEMA = "a7cr-bin-studio-native-slot/1"
PREVIEW_SCOPE = "原生配方预览待标定：当前没有经过验证的 A7CR 全阶段像素模型。"
STRENGTH_SCOPE = (
    "原生配方和残差共同调整：0% 恢复原生阶段并清零残差，100% 保留导入整数；"
    "中间值按声明基底逐参数插值并取最近偶数整数，不代表颜色线性混合。"
)


def normalize_native_recipe(recipe):
    if recipe is None:
        return None
    from tools.native_recipe.schema import normalize_recipe
    return normalize_recipe(copy.deepcopy(recipe))


def scale_native_recipe(recipe, strength):
    if recipe is None:
        return None
    from tools.native_recipe.schema import scale_recipe
    return scale_recipe(normalize_native_recipe(recipe), strength)


def read_native_file(path):
    """Read either the common recipe JSON or a self-contained Studio slot."""
    from .project import _json, _no_duplicate_keys, _read_regular, _strength
    from tools.sd_lut.a7cr6 import TABLE_BYTES, table_decode
    raw = _read_regular(path, MAX_NATIVE_FILE_BYTES)
    obj = json.loads(raw, object_pairs_hook=_no_duplicate_keys,
                     parse_constant=lambda _: (_ for _ in ()).throw(ValueError("原生配方不可包含 NaN/Infinity")))
    if not isinstance(obj, dict):
        raise ValueError("原生配方必须为 JSON 对象")
    if obj.get("schema") == SLOT_SCHEMA:
        if set(obj) != {"schema", "payload", "sha256"}:
            raise ValueError("原生槽位文件字段不符")
        payload = obj["payload"]
        if not isinstance(payload, dict) or set(payload) != {"native_recipe", "residual_table_base64", "strength"}:
            raise ValueError("原生槽位载荷字段不符")
        if hashlib.sha256(_json(payload)).hexdigest() != obj["sha256"]:
            raise ValueError("原生槽位文件摘要不符")
        encoded = payload["residual_table_base64"]
        if not isinstance(encoded, str) or len(encoded) != 4 * ((TABLE_BYTES + 2) // 3):
            raise ValueError("残差色表长度不符")
        table = base64.b64decode(encoded, validate=True)
        table_decode(table)
        recipe = normalize_native_recipe(payload["native_recipe"])
        strength = _strength(payload["strength"])
    else:
        recipe = normalize_native_recipe(obj)
        table = bytes(TABLE_BYTES)
        strength = 1.0
    if recipe is None:
        raise ValueError("原生导入文件缺少配方")
    from pathlib import Path
    return {"recipe": recipe, "residual_table": table, "strength": strength,
            "source": {"kind": "native-recipe", "filename": Path(path).name,
                       "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}}


def write_native_file(path, recipe, residual_table, strength=1.0, *, overwrite=False):
    from .project import _json, _strength, _write_checked
    from tools.sd_lut.a7cr6 import table_decode
    recipe = normalize_native_recipe(recipe)
    if recipe is None:
        raise ValueError("当前槽位没有可导出的原生配方")
    table_decode(residual_table)
    payload = {"native_recipe": recipe,
               "residual_table_base64": base64.b64encode(residual_table).decode("ascii"),
               "strength": _strength(strength)}
    data = _json({"schema": SLOT_SCHEMA, "payload": payload,
                  "sha256": hashlib.sha256(_json(payload)).hexdigest()}) + b"\n"
    _write_checked(path, data, overwrite=overwrite)
    return {"schema": SLOT_SCHEMA, "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data), "camera_io": False}

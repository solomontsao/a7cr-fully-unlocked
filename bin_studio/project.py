"""Bounded, self-contained six-slot projects and checked BIN export."""
from __future__ import annotations

import base64
import copy
import errno
from fractions import Fraction
import hashlib
from importlib.resources import files
import json
import math
import os
from pathlib import Path
import stat
import struct
import tempfile

from bin_studio import __version__
from bin_studio.icons import generate_icons
from tools.sd_lut.a7cr6 import (
    A7CR6, FILE_SIZES, ICON_RAW, MAX_BIN_SIZE, SMALL_RAW, TABLE_BYTES,
    VIEW_KEYS, build, fnv1a32, table_decode,
)

SCHEMA = "a7cr-bin-studio-project/2"
ABSOLUTE_SCHEMA = "a7cr-bin-studio-project/3"
PROFILE_SCHEMA = "a7cr-bin-studio-project/4"
LEGACY_SCHEMA = "a7cr-bin-studio-project/1"
MAX_PROJECT_BYTES = 4 * 1024 * 1024
MAX_METADATA_BYTES = 128 * 1024
MAX_IMPORT_BIN_BYTES = 4 * 1024 * 1024
DEFAULT_SHA256 = "56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3"


class ProjectError(ValueError):
    """An invalid project or requested edit; the previous state stays intact."""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _json(data):
    try:
        return json.dumps(data, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ProjectError("项目元数据不是有效的有限 JSON 数据") from exc


def _metadata(value):
    if not isinstance(value, dict) or any(not isinstance(k, str) for k in value):
        raise ProjectError("来源和转换报告必须为 JSON 对象")
    def validate(item):
        if isinstance(item, dict):
            if any(not isinstance(k, str) for k in item):
                raise ProjectError("元数据的所有 JSON 对象键必须是文字")
            for child in item.values():
                validate(child)
        elif isinstance(item, list):
            for child in item:
                validate(child)
        elif item is not None and type(item) not in (str, bool, int, float):
            raise ProjectError("元数据只能包含 JSON 类型")
    try:
        validate(value)
    except RecursionError as exc:
        raise ProjectError("元数据嵌套过深") from exc
    if len(_json(value)) > MAX_METADATA_BYTES:
        raise ProjectError("单槽元数据过大")
    return copy.deepcopy(value)


def _read_regular(path, limit):
    path = Path(path)
    if not stat.S_ISREG(path.stat().st_mode):
        raise ProjectError("只接受本机普通文件")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ProjectError("输入不是普通文件或超过大小限制")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ProjectError("输入文件超过大小限制")
    return data


def _write_checked(path, data, *, overwrite=False):
    """Stage/read back first; preserve existing files unless explicitly allowed."""
    path = Path(path)
    if path.is_symlink():
        raise ProjectError("不能覆盖符号链接，请选择普通文件路径")
    if path.exists():
        if not path.is_file():
            raise ProjectError("输出目标不是普通文件")
        if not overwrite:
            raise FileExistsError(str(path))
    if not path.parent.is_dir():
        raise ProjectError("输出目录不存在")
    fd, temporary = tempfile.mkstemp(prefix=".a7cr-bin-", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary)
    fallback_identity = None
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if _read_regular(temporary, len(data)) != data:
            raise OSError("暂存文件回读不一致")
        if overwrite:
            os.replace(temporary, path)
        else:
            try:
                # Atomic no-replace publication on NTFS/APFS and other supported FS.
                os.link(temporary, path)
            except OSError as exc:
                if isinstance(exc, FileExistsError):
                    raise
                if exc.errno not in {errno.EPERM, errno.EXDEV, errno.EOPNOTSUPP, errno.ENOTSUP}:
                    raise
                # exFAT and similar filesystems may not implement hard links.
                # Exclusive creation never overwrites existing output, but is not
                # atomically visible. Clean up our own partial file on failure.
                with path.open("xb") as stream:
                    info = os.fstat(stream.fileno())
                    fallback_identity = (info.st_dev, info.st_ino)
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
        if _read_regular(path, len(data)) != data:
            raise OSError("输出文件回读不一致")
    except BaseException:
        if fallback_identity is not None:
            try:
                current = path.lstat()
                if stat.S_ISREG(current.st_mode) and (current.st_dev, current.st_ino) == fallback_identity:
                    path.unlink()
            except OSError:
                pass  # Preserve the original error if cleanup itself fails.
        raise
    finally:
        temporary.unlink(missing_ok=True)
    return path


def _strength(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ProjectError("强度须在 0–100% 之间")
    return float(value)


def scale_table(raw: bytes, strength: float) -> bytes:
    """Scale the already-fitted signed coefficients, never cumulatively."""
    strength = _strength(strength)
    table_decode(raw)
    ratio = Fraction(str(strength))
    numbers = struct.unpack("<1215b", raw)
    return struct.pack("<1215b", *(round(v * ratio) for v in numbers))


def _index(index):
    if type(index) is not int or not 0 <= index < 6:
        raise ProjectError("槽位索引必须为 0–5")
    return index


def _neutral(index):
    code = "CL%d" % (index + 1)
    return {
        "name": "Custom %d" % (index + 1), "code": code,
        "table": bytes(TABLE_BYTES), "base_table": bytes(TABLE_BYTES),
        **generate_icons(code, index + 1), "icon_origin": "generated",
        "strength": 1.0, "source": {"kind": "neutral"},
        "report": {"kind": "neutral", "note": "零修正网格，不等于关闭机身基础色彩处理"},
        "native_recipe": None, "base_native_recipe": None,
    }


def _slot(value, index):
    if not isinstance(value, dict):
        raise ProjectError("槽位必须为对象")
    try:
        result = {k: value[k] for k in ("name", "code", "table", "base_table", *VIEW_KEYS)}
        if not isinstance(result["name"], str) or not isinstance(result["code"], str):
            raise ProjectError("槽位名称与短码必须为文字")
        if not 1 <= len(result["name"]) <= 31 or any(not 32 <= ord(c) < 127 for c in result["name"]):
            raise ProjectError("机内名称须为 1–31 个可打印 ASCII 字符")
        generated = generate_icons(result["code"], index + 1)
        for key in ("table", "base_table", *VIEW_KEYS):
            if not isinstance(result[key], bytes):
                raise ProjectError("色表和图标必须是字节数据")
        table_decode(result["base_table"])
        table_decode(result["table"])
        for key, length in zip(VIEW_KEYS, (ICON_RAW, ICON_RAW, SMALL_RAW, SMALL_RAW)):
            if len(result[key]) != length:
                raise ProjectError("图标尺寸不符: " + key)
        result["strength"] = _strength(value.get("strength", 1.0))
        if result["table"] != scale_table(result["base_table"], result["strength"]):
            raise ProjectError("当前色表与基础色表/强度不一致")
        from .native import normalize_native_recipe, scale_native_recipe
        result["base_native_recipe"] = normalize_native_recipe(value.get("base_native_recipe"))
        result["native_recipe"] = normalize_native_recipe(value.get("native_recipe"))
        if result["native_recipe"] != scale_native_recipe(result["base_native_recipe"], result["strength"]):
            raise ProjectError("当前原生配方与基础配方/强度不一致")
        result["source"] = _metadata(value.get("source", {}))
        result["report"] = _metadata(value.get("report", {}))
        result["icon_origin"] = value.get("icon_origin", "imported")
        if result["icon_origin"] not in ("imported", "generated"):
            raise ProjectError("未知图标来源")
        if result["icon_origin"] == "generated" and any(result[k] != generated[k] for k in VIEW_KEYS):
            raise ProjectError("生成标签图像与槽位短码不一致")
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, ProjectError):
            raise
        raise ProjectError("槽位数据无效: " + str(exc)) from exc
    return result


def _no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ProjectError("项目 JSON 包含重复字段: " + key)
        obj[key] = value
    return obj


class Project:
    """A complete project remains editable after source LUT files are moved."""

    def __init__(self, slots, *, format_version=7, title="My six looks", native_contract=None):
        if type(format_version) is not int or format_version not in (6, 7, 8):
            raise ProjectError("BIN 格式版本须为 6、7 或 8")
        if not isinstance(title, str) or not 1 <= len(title) <= 128:
            raise ProjectError("项目标题长度须为 1–128 字符")
        if len(slots) != 6:
            raise ProjectError("项目必须包含恰好六个槽位")
        self._slots = [_slot(s, i) for i, s in enumerate(slots)]
        from tools.native_recipe.schema import resolve_contract
        self.native_contract = resolve_contract([s['base_native_recipe'] for s in self._slots], native_contract)
        self.format_version = format_version
        self.title = title
        self.path = None
        self.revision = 0
        self._saved_revision = 0
        self.to_bin()

    @property
    def slots(self):
        return copy.deepcopy(self._slots)

    @property
    def is_dirty(self):
        return self.revision != self._saved_revision

    @classmethod
    def new_neutral(cls):
        return cls([_neutral(i) for i in range(6)])

    @classmethod
    def new_default(cls):
        raw = files("bin_studio").joinpath("assets/default-A7CR6.BIN").read_bytes()
        if _sha(raw) != DEFAULT_SHA256:
            raise ProjectError("内置示例 BIN 摘要不符，请重新安装软件")
        return cls._from_bytes(raw, "default-A7CR6.BIN", "bundled-bin")

    @classmethod
    def _from_bytes(cls, raw, filename, kind="imported-bin"):
        if len(raw) in FILE_SIZES.values():
            parsed = A7CR6.parse(raw)
            recipes = [None] * 6
            version = parsed.format_version
            contract = 1
        else:
            from tools.sd_lut.native_bin import NativeBIN
            native = NativeBIN.parse(raw)
            parsed = native.legacy
            recipes = native.native_recipes
            version = 8
            contract = native.native_contract
        slots = parsed.to_slots()
        for slot, recipe in zip(slots, recipes):
            slot.update(base_table=slot["table"], strength=1.0, icon_origin="imported",
                        native_recipe=recipe, base_native_recipe=recipe,
                        source={"kind": kind, "filename": filename, "sha256": _sha(raw)},
                        report={"kind": kind, "note": "保留原色表与图像；原图片文字未做 OCR 校验"})
        return cls(slots, format_version=version, native_contract=contract)

    @classmethod
    def from_bin(cls, path):
        return cls._from_bytes(_read_regular(path, MAX_IMPORT_BIN_BYTES), Path(path).name)

    def _replace(self, index, value):
        index = _index(index)
        checked = _slot(value, index)
        from tools.native_recipe.schema import resolve_contract
        prospective = self._slots[:]
        prospective[index] = checked
        recipes = [s['base_native_recipe'] for s in prospective]
        # A first recipe may select the revision of an empty project. Replacing
        # the last authored slot (even at zero strength) is not a migration.
        authored = any(s['base_native_recipe'] is not None for s in self._slots)
        first = not authored and checked['base_native_recipe'] is not None
        contract = resolve_contract(recipes, None if first else self.native_contract)
        self._slots[index] = checked
        self.native_contract = contract
        if checked["base_native_recipe"] is not None:
            self.format_version = 8
        self.revision += 1

    def rename_slot(self, index, name, code):
        index = _index(index)
        value = copy.deepcopy(self._slots[index])
        value.update(name=name, code=code, **generate_icons(code, index + 1), icon_origin="generated")
        self._replace(index, value)

    def apply_conversion(self, index, result, strength=1.0, *, name=None, code=None):
        """Commit the converted table and optional pending labels in one edit."""
        index = _index(index)
        raw = result["table"] if isinstance(result, dict) else result.table
        report = result.get("report", {}) if isinstance(result, dict) else result.report
        source = result.get("source", {}) if isinstance(result, dict) else result.source
        recipe = result.get("native_recipe") if isinstance(result, dict) else getattr(result, "native_recipe", None)
        if recipe is not None and (report.get("native_fit_export_eligible") is False
                                   or getattr(result, "native_fit_export_eligible", None) is False):
            raise ProjectError("此原生拟合来自合成测试或未验收模型，不能作为可用滤镜写入工程；请使用经验证的 A7CR 模型")
        from .native import normalize_native_recipe, scale_native_recipe
        recipe = normalize_native_recipe(recipe)
        table_decode(raw)
        value = copy.deepcopy(self._slots[index])
        if name is not None:
            value["name"] = name
        if code is not None:
            value["code"] = code
        value.update(base_table=raw, table=scale_table(raw, strength), strength=_strength(strength),
                     base_native_recipe=recipe, native_recipe=scale_native_recipe(recipe, strength),
                     report=report, source=source,
                     **generate_icons(value["code"], index + 1), icon_origin="generated")
        self._replace(index, value)

    def apply_native_recipe(self, index, recipe, *, residual_table=None, strength=1.0,
                            source=None, report=None):
        """Import a complete native recipe; a missing residual means zero LUT.

        Import never keeps an unrelated old residual implicitly. Source colour
        fitting and numeric recipe import are distinct operations.
        """
        from .native import normalize_native_recipe
        normalized = normalize_native_recipe(recipe)
        if normalized is None:
            raise ProjectError("导入原生配方不可为空；要恢复原生阶段请使用清除操作")
        result = {"table": bytes(TABLE_BYTES) if residual_table is None else residual_table,
                  "native_recipe": normalized,
                  "source": source or {"kind": "native-recipe"},
                  "report": report or {"kind": "native-recipe", "actual_camera_accuracy_verified": False,
                                        "note": "整数配方导入；没有进行 DCP/CUBE 联合拟合或像素预览"}}
        self.apply_conversion(index, result, strength)

    def clear_native_recipe(self, index):
        """Explicitly reset native stages while retaining the current LUT."""
        index = _index(index)
        value = copy.deepcopy(self._slots[index])
        value.update(native_recipe=None, base_native_recipe=None)
        self._replace(index, value)

    def set_strength(self, index, strength):
        index = _index(index)
        value = copy.deepcopy(self._slots[index])
        from .native import scale_native_recipe
        value.update(table=scale_table(value["base_table"], strength), strength=_strength(strength))
        value["native_recipe"] = scale_native_recipe(value["base_native_recipe"], strength)
        self._replace(index, value)

    def reset_slot(self, index):
        self._replace(_index(index), _neutral(index))

    def copy_slot(self, source, destination):
        source, destination = _index(source), _index(destination)
        value = copy.deepcopy(self._slots[source])
        value.update(**generate_icons(value["code"], destination + 1), icon_origin="generated")
        self._replace(destination, value)

    def swap_slots(self, first, second):
        first, second = _index(first), _index(second)
        if first == second:
            return
        new_slots = copy.deepcopy(self._slots)
        new_slots[first], new_slots[second] = new_slots[second], new_slots[first]
        for index in (first, second):
            new_slots[index].update(**generate_icons(new_slots[index]["code"], index + 1), icon_origin="generated")
        self._slots = [_slot(s, i) for i, s in enumerate(new_slots)]
        self.revision += 1

    def to_bin(self, format_version=None):
        version = self.format_version if format_version is None else format_version
        if type(version) is not int or version not in (6, 7, 8):
            raise ProjectError("未知 BIN 版本")
        if version != 8 and any(s["base_native_recipe"] is not None for s in self._slots):
            raise ProjectError("v6/v7 不支持原生配方；请选择 v8，或明确清除所有槽位的原生配方")
        raw = build(self._slots, format_version=7 if version == 8 else version)
        parsed = A7CR6.parse(raw)
        if parsed.to_slots() != [{k: s[k] for k in ("name", "code", "table", *VIEW_KEYS)} for s in self._slots] and version in (7, 8):
            raise ProjectError("BIN 构建回读不一致")
        if version == 8:
            from tools.sd_lut.native_bin import NativeBIN, build as build_native
            recipes = [s["native_recipe"] for s in self._slots]
            raw = build_native(raw, recipes, native_contract=self.native_contract)
            native = NativeBIN.parse(raw)
            if (list(native.native_recipes) != recipes or native.legacy.raw != parsed.raw
                    or native.native_contract != self.native_contract):
                raise ProjectError("原生 BIN 构建回读不一致")
        return raw

    def migrate_native_contract(self, *, profile21=False):
        """Explicit project-wide migration; preserve strength, targets and assets."""
        from tools.native_recipe.schema import migrate_to_absolute, migrate_to_profile
        from tools.sd_lut.native_bin import migrate_native_contract, enable_profile21
        target = 3 if profile21 else 2
        if self.format_version != 8 or self.native_contract != target - 1:
            if profile21:
                raise ProjectError('仅 v8 revision 2 工程可显式启用参数 21')
            raise ProjectError('仅已有 v8 revision 1 工程可以显式迁移到绝对配方契约')
        convert = migrate_to_profile if profile21 else migrate_to_absolute
        unused_binary, report = (enable_profile21 if profile21 else migrate_native_contract)(self.to_bin())
        slots = copy.deepcopy(self._slots)
        for slot in slots:
            for key in ('native_recipe', 'base_native_recipe'):
                slot[key] = convert(slot[key])
        checked = Project(slots, format_version=8, title=self.title, native_contract=target)
        if _sha(checked.to_bin()) != report['target_sha256']:
            raise ProjectError('配方契约迁移回读不一致')
        self._slots = checked._slots
        self.native_contract = target
        self.revision += 1
        return report

    def export_bin(self, path, *, format_version=None, overwrite=False):
        format_version = self.format_version if format_version is None else format_version
        raw = self.to_bin(format_version)
        report = {"schema": "a7cr-bin-studio-export/1", "ok": True,
                  "format_version": format_version, "bytes": len(raw), "sha256": _sha(raw),
                  "native_contract": self.native_contract if format_version == 8 else None,
                  "slots": [{"slot": i + 1, "name": s["name"], "code": s["code"],
                             "table_sha256": _sha(s["table"]), "cp_fnv1a32": "%08x" % fnv1a32(s["table"]),
                             "strength": s["strength"], "icon_origin": s["icon_origin"],
                             "native_active": s["native_recipe"] is not None,
                             "native_recipe_sha256": _sha(_json(s["native_recipe"])) if s["native_recipe"] is not None else None,
                             "strength_scope": "native-parameter-and-residual-interpolation" if s["base_native_recipe"] is not None else "residual-grid-only",
                             "source": s["source"], "conversion_report_at_full_strength": s["report"]}
                            for i, s in enumerate(self._slots)],
                  "camera_io": False, "hardware_acceptance": "pending"}
        _write_checked(path, raw, overwrite=overwrite)
        return report

    def save(self, path, *, overwrite=False):
        packed = []
        for slot in self._slots:
            s = copy.deepcopy(slot)
            for key in ("table", "base_table", *VIEW_KEYS):
                s[key] = base64.b64encode(s[key]).decode("ascii")
            packed.append(s)
        payload = {"title": self.title, "format_version": self.format_version, "slots": packed}
        schema = {1: SCHEMA, 2: ABSOLUTE_SCHEMA, 3: PROFILE_SCHEMA}[self.native_contract]
        if self.native_contract in (2, 3):
            payload['native_contract'] = self.native_contract
        envelope = {"schema": schema, "application_version": __version__,
                    "payload": payload, "sha256": _sha(_json(payload))}
        data = _json(envelope) + b"\n"
        if len(data) > MAX_PROJECT_BYTES:
            raise ProjectError("项目超过大小限制")
        self._from_project_bytes(data)
        _write_checked(path, data, overwrite=overwrite)
        self.path = Path(path)
        self._saved_revision = self.revision
        return {"ok": True, "schema": schema, "bytes": len(data), "sha256": _sha(data)}

    @classmethod
    def _from_project_bytes(cls, data):
        if len(data) > MAX_PROJECT_BYTES:
            raise ProjectError("项目超过大小限制")
        try:
            obj = json.loads(data, object_pairs_hook=_no_duplicate_keys,
                             parse_constant=lambda _: (_ for _ in ()).throw(ProjectError("项目不可包含 NaN/Infinity")))
            if set(obj) != {"schema", "application_version", "payload", "sha256"} or obj["schema"] not in (SCHEMA, LEGACY_SCHEMA, ABSOLUTE_SCHEMA, PROFILE_SCHEMA):
                raise ProjectError("未知项目格式")
            payload = obj["payload"]
            required_payload = {"title", "format_version", "slots"}
            if obj['schema'] in (ABSOLUTE_SCHEMA, PROFILE_SCHEMA):
                contract = 3 if obj['schema'] == PROFILE_SCHEMA else 2
                required_payload.add('native_contract')
                if type(payload.get('native_contract')) is not int or payload['native_contract'] != contract:
                    raise ProjectError('绝对配方工程契约不符')
            if set(payload) != required_payload or _sha(_json(payload)) != obj["sha256"]:
                raise ProjectError("项目摘要或字段不符")
            if not isinstance(payload["slots"], list) or len(payload["slots"]) != 6:
                raise ProjectError("项目必须包含六个槽位")
            slots = []
            for source in payload["slots"]:
                required = {"name", "code", "table", "base_table", *VIEW_KEYS,
                            "strength", "source", "report", "icon_origin"}
                if obj["schema"] in (SCHEMA, ABSOLUTE_SCHEMA, PROFILE_SCHEMA):
                    required |= {"native_recipe", "base_native_recipe"}
                if set(source) != required:
                    raise ProjectError("槽位字段不符")
                slot = dict(source)
                for key in ("table", "base_table", *VIEW_KEYS):
                    size = TABLE_BYTES if key in ("table", "base_table") else ICON_RAW if key in VIEW_KEYS[:2] else SMALL_RAW
                    if not isinstance(slot[key], str) or len(slot[key]) != 4 * ((size + 2) // 3):
                        raise ProjectError("项目二进制字段长度不符")
                    slot[key] = base64.b64decode(slot[key], validate=True)
                    if len(slot[key]) != size:
                        raise ProjectError("项目二进制字段大小不符")
                slots.append(slot)
            return cls(slots, format_version=payload["format_version"], title=payload["title"],
                       native_contract=payload.get('native_contract', 1))
        except (KeyError, TypeError, ValueError, UnicodeError, RecursionError) as exc:
            if isinstance(exc, ProjectError):
                raise
            raise ProjectError("无法读取项目: " + str(exc)) from exc

    @classmethod
    def load(cls, path):
        result = cls._from_project_bytes(_read_regular(path, MAX_PROJECT_BYTES))
        result.path = Path(path)
        return result

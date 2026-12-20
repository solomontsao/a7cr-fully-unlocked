"""A new project contract: six complete native recipes or explicit resets.

The authoring baseline is retained when strength becomes zero. A BIN contains
only effective values; importing a reset BIN cannot recover an absent baseline.
"""
from __future__ import annotations

import base64
import copy
from decimal import Decimal, InvalidOperation
import math
from pathlib import Path

from bin_studio.icons import generate_icons
from bin_studio.project import scale_table
from tools.native_recipe.schema import normalize_recipe, neutral_recipe, scale_recipe, SD270_ABI_SHA256
from tools.sd_lut.a7cr6 import TABLE_BYTES, VIEW_KEYS, table_decode
from tools.sd_lut.native_bin_v9 import NativeBIN9, build

from . import FIRMWARE_TARGET
from .storage import canonical, envelope, read_bytes, read_json, sha, unwrap, write_bytes, write_json

PROJECT_SCHEMA = 'a7cr-recipe-studio-project/1'
SLOT_SCHEMA = 'a7cr-recipe-studio-slot/1'
MAX_PROJECT_BYTES = 4 * 1024 * 1024
MAX_SLOT_BYTES = 1024 * 1024
MAX_METADATA_BYTES = 128 * 1024
_ICON_KEYS = ('icon_unsel', 'icon_sel', 'icon_compact', 'icon_portrait')


def _index(value):
    if type(value) is not int or not 0 <= value < 6:
        raise ValueError('槽位必须为 1–6')
    return value


def _strength(value):
    if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError('整套强度必须在 0%–100% 之间')
    return float(value)


def strength_from_percent(percent):
    """Keep the user's decimal percentage through the nearest-even blend.

    The saved ratio is a JSON float. Both downstream blenders read its
    shortest decimal spelling, so reject input that cannot round-trip.
    """
    if type(percent) not in (str, int, float) or len(str(percent)) > 64 or '_' in str(percent):
        raise ValueError('请输入 0 到 100 之间的百分数')
    try:
        number = Decimal(str(percent))
    except InvalidOperation as error:
        raise ValueError('请输入有效的百分数') from error
    if not number.is_finite() or not 0 <= number <= 100:
        raise ValueError('整套强度必须在 0%–100% 之间')
    if number.is_zero():
        return 0.0
    sign, digits, exponent = number.as_tuple()
    ratio = Decimal((sign, digits, exponent - 2))
    value = float(ratio)
    if Decimal(str(value)) != ratio:
        raise ValueError('工程无法精确保留该百分数，请减少小数位数')
    return value


def _recipe(value):
    result = normalize_recipe(value)
    if result is not None and result['abi_sha256'] != SD270_ABI_SHA256:
        raise ValueError('2.70 项目只接受完整的 native contract 4 配方；不能只改旧配方的版本号')
    return result


def _metadata(value):
    if type(value) is not dict or len(canonical(value)) > MAX_METADATA_BYTES:
        raise ValueError('来源或拟合报告超出数据上限')
    return copy.deepcopy(value)


def _base64(raw):
    return base64.b64encode(raw).decode('ascii')


def _unbase64(value, limit):
    if type(value) is not str or len(value) > 4*((limit+2)//3):
        raise ValueError('二进制数据编码超出上限')
    raw = base64.b64decode(value, validate=True)
    if len(raw) > limit:
        raise ValueError('二进制数据长度超出上限')
    return raw


def _slot(name, code, index, *, recipe=None, table=None):
    return dict(name=name, code=code, base_recipe=recipe,
                base_residual=bytes(TABLE_BYTES) if table is None else bytes(table),
                strength=1.0, source={}, fit_report={}, **generate_icons(code, index+1))


def _normalize_slot(value):
    required = {'name', 'code', 'base_recipe', 'base_residual', 'strength', 'source', 'fit_report', *_ICON_KEYS}
    if type(value) is not dict or set(value) != required:
        raise ValueError('槽位数据有缺失或未知字段')
    result = copy.deepcopy(value)
    if type(result['base_residual']) is not bytes:
        raise ValueError('残差必须为明确的 1,215 字节数据')
    table_decode(result['base_residual'])
    result['base_recipe'] = _recipe(result['base_recipe'])
    result['strength'] = _strength(result['strength'])
    if result['base_recipe'] is None and any(result['base_residual']):
        raise ValueError('2.70 不支持仅残差槽；完整配方与残差必须一起存在或一起复位')
    if result['base_recipe'] is None and result['strength'] != 0:
        raise ValueError('没有配方基底的槽位强度必须为零')
    result['source'] = _metadata(result['source'])
    result['fit_report'] = _metadata(result['fit_report'])
    return result


def _pack_slot(slot):
    result = copy.deepcopy(slot)
    for key in ('base_residual', *_ICON_KEYS):
        result[key] = _base64(result[key])
    return result


def _unpack_slot(value):
    if type(value) is not dict:
        raise ValueError('槽位数据必须为 JSON 对象')
    result = copy.deepcopy(value)
    for key in ('base_residual', *_ICON_KEYS):
        result[key] = _unbase64(result.get(key), 8192)
    return _normalize_slot(result)


class Project:
    def __init__(self, slots, *, title='A7CR 2.70 六槽配方'):
        if type(title) is not str or not 1 <= len(title) <= 128:
            raise ValueError('工程名称须为 1–128 字符')
        if type(slots) not in (list, tuple) or len(slots) != 6:
            raise ValueError('新工程必须完整包含六个槽位')
        self.title = title
        self._slots = [_normalize_slot(s) for s in slots]
        self.path = None
        self.revision = 0
        self._saved_revision = 0
        self.to_bin()

    @classmethod
    def new(cls):
        return cls([_slot(f'Native {i+1}', f'N{i+1}', i, recipe=neutral_recipe(contract=4)) for i in range(6)])

    @property
    def slots(self):
        return copy.deepcopy(self._slots)

    @property
    def is_dirty(self):
        return self.revision != self._saved_revision

    def effective(self, index):
        value = self._slots[_index(index)]
        recipe = scale_recipe(value['base_recipe'], value['strength'])
        table = scale_table(value['base_residual'], value['strength'])
        if recipe is None and any(table):
            raise ValueError('复位状态不允许保留残差')
        return recipe, table

    def to_bin(self):
        slots, recipes = [], []
        for index, value in enumerate(self._slots):
            recipe, table = self.effective(index)
            slots.append(dict(name=value['name'], code=value['code'], table=table,
                              **{key: value[key] for key in _ICON_KEYS}))
            recipes.append(recipe)
        raw = build(slots, recipes)
        checked = NativeBIN9.parse(raw)
        if (checked.long_names != tuple(s['name'] for s in slots)
                or checked.short_codes != tuple(s['code'] for s in slots)):
            raise ValueError('导出后槽位名称或短码不一致')
        if tuple(checked.native_recipes) != tuple(recipes):
            raise ValueError('导出后完整原生配方回读不一致')
        if tuple(checked.residuals) != tuple(s['table'] for s in slots):
            raise ValueError('导出后残差回读不一致')
        return raw

    def _replace(self, slots):
        candidate = Project(slots, title=self.title)
        self._slots = candidate._slots
        self.revision += 1

    def rename(self, index, name, code):
        index = _index(index)
        slots = self.slots
        slots[index].update(name=name, code=code, **generate_icons(code, index+1))
        self._replace(slots)

    def set_strength(self, index, strength):
        index, strength = _index(index), _strength(strength)
        slots = self.slots
        if slots[index]['base_recipe'] is None and strength > 0:
            raise ValueError('此复位 BIN 没有保存原配方；请打开原工程或导入完整槽位')
        slots[index]['strength'] = strength
        self._replace(slots)

    def set_strength_percent(self, index, percent):
        self.set_strength(index, strength_from_percent(percent))

    def copy_slot(self, source, destination):
        source, destination = _index(source), _index(destination)
        slots = self.slots
        slots[destination] = copy.deepcopy(slots[source])
        slots[destination].update(generate_icons(slots[destination]['code'], destination+1))
        self._replace(slots)

    def swap_slots(self, first, second):
        first, second = _index(first), _index(second)
        slots = self.slots
        slots[first], slots[second] = slots[second], slots[first]
        for i in {first, second}:
            slots[i].update(generate_icons(slots[i]['code'], i+1))
        self._replace(slots)

    def import_recipe(self, index, recipe, *, residual=None, source=None):
        index = _index(index)
        recipe = _recipe(recipe)
        if recipe is None:
            raise ValueError('原生配方不可为空；复位请将整套强度设为 0%')
        slots = self.slots
        slots[index].update(base_recipe=recipe,
                            base_residual=bytes(TABLE_BYTES) if residual is None else bytes(residual),
                            strength=1.0, source=_metadata(source or {}), fit_report={})
        self._replace(slots)

    def apply_experimental_fit(self, index, result):
        """Explicit research result admission, never production model approval."""
        index = _index(index)
        if (type(result.report) is not dict or result.report.get('export_class') != 'experimental-recipe'
                or result.report.get('actual_camera_accuracy_verified') is not False
                or result.report.get('native_fit_export_eligible') is not False
                or result.native_fit_export_eligible is not False):
            raise ValueError('实验拟合必须保留未验收模型与机身色彩标记')
        slots = self.slots
        slots[index].update(base_recipe=_recipe(result.native_recipe), base_residual=bytes(result.table),
                            strength=1.0, source=_metadata(result.source), fit_report=_metadata(result.report))
        if slots[index]['base_recipe'] is None:
            raise ValueError('实验拟合没有输出完整原生配方')
        self._replace(slots)

    def export_slot(self, index, path, *, overwrite=False):
        payload = {'firmware_target': FIRMWARE_TARGET, 'native_contract': 4,
                   'slot': _pack_slot(self._slots[_index(index)])}
        return write_json(path, envelope(SLOT_SCHEMA, payload), overwrite=overwrite)

    def import_slot(self, index, path):
        index = _index(index)
        data, raw = read_json(path, MAX_SLOT_BYTES)
        if type(data) is dict and data.get('schema') == SLOT_SCHEMA:
            payload = unwrap(data, SLOT_SCHEMA)
            if (type(payload) is not dict or set(payload) != {'firmware_target', 'native_contract', 'slot'}
                    or payload['firmware_target'] != FIRMWARE_TARGET
                    or type(payload['native_contract']) is not int or payload['native_contract'] != 4):
                raise ValueError('槽位文件目标不是 A7CR 2.70 / contract 4')
            slot = _unpack_slot(payload['slot'])
            slot.update(generate_icons(slot['code'], index+1))
            slots = self.slots
            slots[index] = slot
            self._replace(slots)
        else:
            self.import_recipe(index, data, source={'kind': 'native-recipe', 'file': Path(path).name, 'sha256': sha(raw)})

    def export_bin(self, path, *, overwrite=False):
        raw = self.to_bin()
        return {**write_bytes(path, raw, overwrite=overwrite), **self.inspect(), 'camera_io': False}

    def save(self, path, *, overwrite=False):
        payload = {'firmware_target': FIRMWARE_TARGET, 'transport_version': 9, 'native_contract': 4,
                   'title': self.title, 'slots': [_pack_slot(s) for s in self._slots]}
        result = write_json(path, envelope(PROJECT_SCHEMA, payload), overwrite=overwrite)
        self.path = Path(path)
        self._saved_revision = self.revision
        return result

    @classmethod
    def load(cls, path):
        data, unused = read_json(path, MAX_PROJECT_BYTES)
        project = cls.from_document(data)
        project.path = Path(path)
        return project

    @classmethod
    def from_document(cls, data):
        payload = unwrap(data, PROJECT_SCHEMA)
        if (type(payload) is not dict or set(payload) != {'firmware_target', 'transport_version', 'native_contract', 'title', 'slots'}
                or payload['firmware_target'] != FIRMWARE_TARGET
                or type(payload['transport_version']) is not int or payload['transport_version'] != 9
                or type(payload['native_contract']) is not int or payload['native_contract'] != 4
                or type(payload['slots']) is not list or len(payload['slots']) != 6):
            raise ValueError('工程只接受 A7CR 2.70 / v9 / contract 4')
        return cls([_unpack_slot(s) for s in payload['slots']], title=payload['title'])

    @classmethod
    def from_bin(cls, path):
        return cls.from_bin_bytes(read_bytes(path, MAX_PROJECT_BYTES), Path(path).name)

    @classmethod
    def from_bin_bytes(cls, data, file_name):
        parsed = NativeBIN9.parse(data)
        slots = []
        for i, raw in enumerate(parsed.to_slots()):
            value = _slot(raw['name'], raw['code'], i, recipe=parsed.native_recipes[i], table=raw['table'])
            value.update({key: raw[key] for key in _ICON_KEYS})
            value['source'] = {'kind': 'imported-v9-bin', 'file': file_name, 'sha256': sha(parsed.raw)}
            if value['base_recipe'] is None:
                value['strength'] = 0.0
            slots.append(value)
        project = cls(slots)
        if project.to_bin() != parsed.raw:
            raise ValueError('新 BIN 导入后不能逐字节恢复')
        return project

    def inspect(self):
        raw = self.to_bin()
        parsed = NativeBIN9.parse(raw)
        return {'firmware_target': FIRMWARE_TARGET, 'format_version': 9, 'native_contract': 4,
                'abi_sha256': SD270_ABI_SHA256, 'active_mask': parsed.active_mask,
                'sha256': sha(raw), 'bytes': len(raw), 'camera_io': False,
                'actual_camera_accuracy_verified': False,
                'slots': [{'slot': i+1, 'name': s['name'], 'code': s['code'], 'strength': s['strength'],
                           'mode': 'NATIVE' if parsed.native_recipes[i] is not None else 'RESET',
                           'authoring_baseline_retained': s['base_recipe'] is not None,
                           'residual_sha256': sha(parsed.residuals[i]),
                           'experimental_fit': s['fit_report'].get('export_class') == 'experimental-recipe'}
                          for i, s in enumerate(self._slots)]}

"""Strict data-only experimental response model, never a camera calibration.

The lattice is sampled in R-major/G-middle/B-fastest order. The prediction is
baseline RGB plus each native/residual integer displacement times its supplied
response lattice, followed by an explicit final 0..1 clip. Cross interactions
are not modelled. A user declaration of measurements does not validate them.
"""
from __future__ import annotations

import copy
import itertools
import math
from pathlib import Path

import numpy as np

from bin_studio.conversion.color import rows
from bin_studio.conversion.joint_fit import ModelIdentity, NativeControl, _controls
from tools.native_recipe.schema import SD270_ABI_SHA256, normalize_recipe

from .storage import canonical, read_json, sha

MODEL_SCHEMA = 'a7cr-experimental-response-model/1'
MAX_MODEL_BYTES = 32 * 1024 * 1024
MAX_RESPONSE_SAMPLES = 1_000_000
MODEL_SCOPE = ('用户提供的一阶响应格点模型；未验证 A7CR 实际颜色。'
               '忽略原生参数与残差之间未测量的交互，误差指标不包含模型对机身的预测误差。')


def _keys(value, expected, label):
    if type(value) is not dict or set(value) != set(expected):
        raise ValueError(label+' 有缺失或未知字段')


def _integer(value, lower, upper, label):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(label+' 超出整数范围')
    return value


def _text(value, maximum, label):
    if type(value) is not str or not 1 <= len(value) <= maximum:
        raise ValueError(label+' 文字长度不符')
    return value


def _lattice(value, count, lower, upper):
    if type(value) is not list or len(value) != count:
        raise ValueError('模型格点数量不符')
    if any(type(row) is not list or len(row) != 3 or
           any(type(x) not in (int, float) or not math.isfinite(x) or not lower <= x <= upper for x in row)
           for row in value):
        raise ValueError('模型 RGB 格点必须为有界、有限的三元数值')
    result = np.asarray(value, dtype=np.float64)
    result.flags.writeable = False
    return result


def _get(value, path):
    for part in path:
        value = value[part]
    return value


class ExperimentalResponseModel:
    def __init__(self, document, *, source_sha256):
        _keys(document, {'schema', 'abi_sha256', 'context', 'reference_recipe', 'lattice_size',
                         'lattice_order', 'baseline_rgb', 'native_controls', 'residual_controls', 'provenance'}, '实验模型')
        if (document['schema'] != MODEL_SCHEMA or document['abi_sha256'] != SD270_ABI_SHA256
                or document['lattice_order'] != 'r-major-g-middle-b-fastest'):
            raise ValueError('实验模型不是 2.70 / contract 4 的声明格点格式')
        context = document['context']
        _keys(context, {'id', 'firmware_target', 'parameter', 'domain'}, '模型上下文')
        _text(context['id'], 128, '上下文 ID')
        if (context['firmware_target'] != '2.70' or type(context['parameter']) is not int
                or context['parameter'] not in (0, 21) or type(context['domain']) is not int
                or context['domain'] not in (0, 1) or (context['parameter'] == 21 and context['domain'] != 1)):
            raise ValueError('模型必须声明 2.70 支持的参数／域上下文；不根据视频帧率猜测')
        provenance = document['provenance']
        _keys(provenance, {'kind', 'description'}, '模型来源')
        if provenance['kind'] not in ('synthetic-fixture', 'user-declared-measurements'):
            raise ValueError('实验模型来源声明不受支持')
        _text(provenance['description'], 2048, '来源说明')
        recipe = normalize_recipe(document['reference_recipe'])
        if recipe is None or recipe['abi_sha256'] != SD270_ABI_SHA256:
            raise ValueError('模型必须绑定完整的 contract 4 原生参考配方')
        size = _integer(document['lattice_size'], 2, 17, '格点边长')
        controls, residuals = document['native_controls'], document['residual_controls']
        if (type(controls) is not list or not 1 <= len(controls) <= 64
                or type(residuals) is not list or not 1 <= len(residuals) <= 1215
                or size**3 * (1+len(controls)+len(residuals)) > MAX_RESPONSE_SAMPLES):
            raise ValueError('模型至少需要一个原生变量及残差变量，且响应数据不可超出上限')
        self.reference_recipe = copy.deepcopy(recipe)
        self.context = copy.deepcopy(context)
        self.provenance = copy.deepcopy(provenance)
        self._size = size
        self._baseline = _lattice(document['baseline_rgb'], size**3, 0, 1)
        self._native_response, self._grid_response = [], []
        declared = []
        for entry in controls:
            _keys(entry, {'name', 'path', 'lower', 'upper', 'step', 'units', 'delta_rgb'}, '原生模型变量')
            _text(entry['name'], 128, '变量名')
            if type(entry['path']) is not list:
                raise ValueError('原生变量路径必须为列表')
            declared.append(NativeControl(entry['name'], tuple(entry['path']), entry['lower'], entry['upper'], entry['step']))
            units = _integer(entry['units'], 1, 262143, '响应单位')
            self._native_response.append((tuple(entry['path']), units, _lattice(entry['delta_rgb'], size**3, -4, 4)))
        self.controls = tuple(_controls(declared, recipe))
        self.native_bounds = {c.path: (c.lower, c.upper) for c in self.controls}
        self.grid_bounds = {}
        for entry in residuals:
            _keys(entry, {'index', 'lower', 'upper', 'units', 'delta_rgb'}, '残差模型变量')
            index = _integer(entry['index'], 0, 1214, '残差索引')
            lower = _integer(entry['lower'], -64, 0, '残差下限')
            upper = _integer(entry['upper'], 0, 63, '残差上限')
            if index in self.grid_bounds or lower >= upper:
                raise ValueError('残差变量重复或范围为空')
            units = _integer(entry['units'], 1, 127, '残差响应单位')
            self.grid_bounds[index] = (lower, upper)
            self._grid_response.append((index, units, _lattice(entry['delta_rgb'], size**3, -4, 4)))
        if type(source_sha256) is not str or len(source_sha256) != 64 or any(c not in '0123456789abcdef' for c in source_sha256):
            raise ValueError('模型来源摘要不符')
        self.source_sha256 = source_sha256
        self.identity = ModelIdentity('ILCE-7CR', SD270_ABI_SHA256, recipe['basis']['sha256'],
            context['id'], 'experimental-additive-lattice/1', source_sha256, 'user-experimental')

    @classmethod
    def load(cls, path):
        document, raw = read_json(path, MAX_MODEL_BYTES)
        return cls(document, source_sha256=sha(raw))

    def _sample(self, data, rgb):
        coordinate = rgb * (self._size-1)
        low = np.minimum(np.floor(coordinate).astype(int), self._size-2)
        fraction = coordinate-low
        out = np.zeros_like(rgb)
        for bits in itertools.product((0, 1), repeat=3):
            indices = low+np.asarray(bits)
            weight = np.prod(np.where(np.asarray(bits), fraction, 1-fraction), axis=1)
            flat = (indices[:, 0]*self._size+indices[:, 1])*self._size+indices[:, 2]
            out += weight[:, None]*data[flat]
        return out

    def predict(self, rgb, native_recipe, table):
        rgb = rows(rgb)
        if np.any((rgb < 0) | (rgb > 1)):
            raise ValueError('实验模型只定义归一化 sRGB 输入')
        result = self._sample(self._baseline, rgb)
        for path, units, response in self._native_response:
            displacement = _get(native_recipe, path)-_get(self.reference_recipe, path)
            if displacement:
                result += (displacement/units)*self._sample(response, rgb)
        residual = np.frombuffer(table, dtype=np.int8)
        if len(residual) != 1215:
            raise ValueError('实验模型收到错误的残差长度')
        for index, units, response in self._grid_response:
            if residual[index]:
                result += (int(residual[index])/units)*self._sample(response, rgb)
        if not np.isfinite(result).all():
            raise ValueError('实验模型产生非有限 RGB')
        return np.clip(result, 0, 1)

    def describe(self):
        return {'schema': MODEL_SCHEMA, 'model_sha256': self.source_sha256,
                'abi_sha256': SD270_ABI_SHA256, 'context': copy.deepcopy(self.context),
                'provenance': copy.deepcopy(self.provenance), 'native_controls': len(self.controls),
                'residual_controls': len(self.grid_bounds), 'lattice_size': self._size,
                'scope': MODEL_SCOPE, 'model_validated': False, 'actual_camera_accuracy_verified': False,
                'camera_io': False}


def fit_experimental(source, model_path, initial_recipe, initial_table, *, input_space='srgb',
                     output_space='srgb', max_candidates=2000, progress=None, cancelled=None):
    from bin_studio.conversion import convert_with_native_model
    model = ExperimentalResponseModel.load(model_path)
    result = convert_with_native_model(source, model, initial_recipe, model.controls,
        input_space=input_space, output_space=output_space, initial_table=initial_table,
        max_candidates=max_candidates, max_rounds=8, train_count=128, selection_count=64,
        test_count=128, allow_experimental=True, progress=progress, cancelled=cancelled)
    result.report.update(export_class='experimental-recipe', model_intake=model.describe(),
                         model_scope=MODEL_SCOPE, native_fit_export_eligible=False,
                         actual_camera_accuracy_verified=False)
    result.report['warnings'].append(MODEL_SCOPE)
    result.source.update(model_file=Path(model_path).name, model_sha256=model.source_sha256,
                         authoring_mode='experimental-joint-fit', camera_color_validated=False)
    return result

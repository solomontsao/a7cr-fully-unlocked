"""Model-bound integer joint fitting for native recipes and residual grids.

This is an optimizer, not an A7CR pixel renderer. Every candidate is encoded
to the actual native/grid contracts before a bound forward model sees it.
Production use requires a reviewed renderer registration and measured input
identity. Mathematical test models require an explicit non-exportable path.
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass
import hashlib
import itertools
import json
import math
import re
from typing import Protocol

import numpy as np

from .color import rows
from .fit import check_cancel, decode, encode, metrics
from .native_model import NativeModelUnavailable, native_model_status
from tools.native_recipe.schema import ABI_SHA256, RECORD_SIZE, decode_recipe, encode_recipe, normalize_recipe

# Populate only when a renderer implementation and A7CR capture/replay
# evidence have been independently reviewed. JSON cannot register code.
_VALIDATED_RENDERER_TYPES = {}


@dataclass(frozen=True)
class ModelIdentity:
    camera_model: str
    abi_sha256: str
    basis_sha256: str
    context_id: str
    renderer_id: str
    calibration_manifest_sha256: str
    origin: str
    input_encoding: str = 'srgb-baseline'
    output_encoding: str = 'srgb'


class ForwardModel(Protocol):
    identity: ModelIdentity
    reference_recipe: dict
    native_bounds: dict
    grid_bounds: dict

    def predict(self, rgb: np.ndarray, native_recipe: dict, table: bytes) -> np.ndarray:
        """Return finite normalized RGB for this captured context, N x3."""


@dataclass(frozen=True)
class NativeControl:
    """An integer field and its declared model-valid range/initial search step."""
    name: str
    path: tuple
    lower: int
    upper: int
    step: int


@dataclass(frozen=True)
class JointFitResult:
    table: bytes
    native_recipe: dict
    report: dict
    source: dict
    # A report is editable metadata. Changing one of its booleans must not
    # turn the explicitly synthetic result into a production conversion.
    native_fit_export_eligible: bool = False


def _get(value, path):
    for part in path: value = value[part]
    return value


def _put(value, path, number):
    for part in path[:-1]: value = value[part]
    value[path[-1]] = number


def _canonical(recipe):
    return decode_recipe(encode_recipe(recipe))


def _control_record(control):
    record = asdict(control)
    record['path'] = list(control.path)
    return record


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _sample_digest(value):
    return hashlib.sha256(np.asarray(value, dtype='<f8').tobytes()).hexdigest()


def _bind_model(model, recipe, allow_synthetic, allow_experimental=False):
    identity = getattr(model, 'identity', None)
    if not isinstance(identity, ModelIdentity): raise ValueError('Forward model has no typed identity')
    if identity.camera_model != 'ILCE-7CR' or identity.abi_sha256 != recipe['abi_sha256']:
        raise ValueError('Forward model camera/ABI differs from the A7CR recipe')
    if identity.basis_sha256 != recipe['basis']['sha256']:
        raise ValueError('Forward model native basis differs from the recipe')
    if identity.input_encoding != 'srgb-baseline' or identity.output_encoding != 'srgb':
        raise ValueError('Forward model must explicitly map baseline sRGB to output sRGB')
    if not isinstance(identity.context_id, str) or not 1 <= len(identity.context_id) <= 128:
        raise ValueError('Forward model must bind an explicit captured context')
    if type(identity.renderer_id) is not str or not identity.renderer_id:
        raise ValueError('Forward model renderer identity is missing')
    if type(identity.calibration_manifest_sha256) is not str or re.fullmatch('[0-9a-f]{64}', identity.calibration_manifest_sha256) is None:
        raise ValueError('Forward model capture manifest identity is missing')
    if identity.origin == 'synthetic-fixture':
        if allow_synthetic is not True:
            raise ValueError('Synthetic models require the explicit test-only path')
        return False
    if identity.origin == 'user-experimental':
        # This is a separate, data-only research path. It does not register a
        # production renderer or make the result eligible for the old product.
        from recipe_studio.model import ExperimentalResponseModel
        from tools.native_recipe.schema import SD270_ABI_SHA256
        if (allow_experimental is not True or type(model) is not ExperimentalResponseModel
                or identity.abi_sha256 != SD270_ABI_SHA256):
            raise ValueError('Experimental models require the explicit contract-4 research path')
        return False
    if identity.origin != 'a7cr-measured': raise ValueError('Unknown forward model provenance')
    accepted_type = _VALIDATED_RENDERER_TYPES.get(identity.renderer_id)
    if accepted_type is None or type(model) is not accepted_type:
        status = native_model_status()
        status['abi_sha256'] = recipe['abi_sha256']
        raise NativeModelUnavailable(status)
    return True


def _controls(controls, recipe):
    if type(controls) not in (tuple, list) or not 1 <= len(controls) <= 2104:
        raise ValueError('Declare 1..2104 native controls with model-valid integer bounds')
    names, paths, result = set(), set(), []
    for c in controls:
        if not isinstance(c, NativeControl) or type(c.name) is not str or not c.name or c.name in names:
            raise ValueError('Native control identity is invalid or duplicated')
        path = c.path
        valid = type(path) is tuple and (
            len(path) == 4 and path[0] == 'gamma' and type(path[1]) is int and 0 <= path[1] < 14 and path[2] == 'y' and type(path[3]) is int and 1 <= path[3] < 129
            or len(path) == 4 and path[0] == 'matrix' and all(type(x) is int for x in path[1:]) and 0 <= path[1] < 3 and 0 <= path[2] < 16 and 0 <= path[3] < 6
            or len(path) == 3 and path[0] == 'cc1' and all(type(x) is int for x in path[1:]) and 0 <= path[1] < 3 and 0 <= path[2] < 8)
        if not valid or path in paths: raise ValueError('Native control path is invalid or duplicated')
        if any(type(x) is not int for x in (c.lower, c.upper, c.step)) or c.lower >= c.upper or not 1 <= c.step <= 0x3ffff:
            raise ValueError('Native control range/step is invalid')
        low, high = (0, 0x3ffff) if path[0] == 'gamma' else ((0, 1023) if path[0] == 'cc1' and path[2] >= 4 else (-32768, 32767))
        if not low <= c.lower <= _get(recipe, path) <= c.upper <= high:
            raise ValueError('Native control exceeds encoding or excludes the starting recipe')
        names.add(c.name); paths.add(path); result.append(c)
    return result


def _model_domain(model, recipe, controls, indices, table):
    reference = _canonical(getattr(model, 'reference_recipe', None))
    if reference is None or reference['basis'] != recipe['basis']:
        raise ValueError('Forward model must bind its complete reference recipe')
    bounds = getattr(model, 'native_bounds', None)
    if type(bounds) is not dict or not bounds:
        raise ValueError('Forward model must declare its measured native validity domain')
    declared = []
    for index, (path, interval) in enumerate(bounds.items()):
        if type(interval) is not tuple or len(interval) != 2:
            raise ValueError('Forward model native bounds are invalid')
        declared.append(NativeControl(str(index), path, interval[0], interval[1], 1))
    _controls(declared, reference); _controls(declared, recipe)
    projected = copy.deepcopy(reference)
    for path in bounds: _put(projected, path, _get(recipe, path))
    if projected != recipe:
        raise ValueError('Starting recipe changes a field outside the model validity domain')
    for c in controls:
        if c.path not in bounds or c.lower < bounds[c.path][0] or c.upper > bounds[c.path][1]:
            raise ValueError('Search controls exceed the model validity domain')
    grid_bounds = getattr(model, 'grid_bounds', None)
    if type(grid_bounds) is not dict or not grid_bounds or len(grid_bounds) > 1215:
        raise ValueError('Forward model must declare its residual-grid integer validity bounds')
    for index, interval in grid_bounds.items():
        if (type(index) is not int or not 0 <= index < 1215
                or type(interval) is not tuple or len(interval) != 2
                or any(type(v) is not int for v in interval)
                or not -64 <= interval[0] < interval[1] <= 63):
            raise ValueError('Forward model residual-grid validity bounds are invalid')
    if not set(indices) <= set(grid_bounds):
        raise ValueError('Search grid coordinates exceed the model validity domain')
    numbers = np.frombuffer(table, dtype='i1')
    if any(not interval[0] <= int(numbers[i]) <= interval[1] for i, interval in grid_bounds.items()):
        raise ValueError('Starting residual exceeds the model validity bounds')
    if any(numbers[i] != 0 for i in range(1215) if i not in grid_bounds):
        raise ValueError('Starting residual changes a coefficient outside the model validity domain')
    return reference, declared, copy.deepcopy(grid_bounds)


def fit_native_reference(render, model: ForwardModel, initial_recipe, controls, *,
                         initial_table=None, grid_indices=None, max_candidates=10000,
                         max_rounds=8, train_count=512, selection_count=128,
                         test_count=256, seed=254110, grid_penalty=1e-6,
                         allow_synthetic=False, allow_experimental=False, progress=None, cancelled=None,
                         source=None) -> JointFitResult:
    """Alternate exact integer native/grid updates under one forward objective.

    Coordinate ranges belong to the model's declared validity domain. This
    bounded derivative-free search makes no global-optimum claim. Selection
    samples choose the returned state; holdout data are used only afterwards.
    """
    check_cancel(cancelled)
    recipe = _canonical(normalize_recipe(initial_recipe))
    if recipe is None: raise ValueError('Joint fitting requires an explicit native baseline')
    eligible = _bind_model(model, recipe, allow_synthetic, allow_experimental)
    controls = _controls(controls, recipe)
    for value, low, high, label in ((max_candidates, 1, 1000000, 'candidate budget'),
                                   (max_rounds, 1, 32, 'rounds'), (train_count, 4, 100000, 'training count'),
                                   (selection_count, 4, 100000, 'selection count'), (test_count, 4, 100000, 'holdout count')):
        if type(value) is not int or not low <= value <= high: raise ValueError('Invalid ' + label)
    if type(seed) is not int or not 0 <= seed < 2**32: raise ValueError('Invalid deterministic seed')
    if type(grid_penalty) not in (int, float) or not math.isfinite(grid_penalty) or grid_penalty < 0:
        raise ValueError('Invalid grid penalty')
    indices = list(getattr(model, 'grid_bounds', {})) if grid_indices is None else list(grid_indices)
    if not indices or any(type(i) is not int or not 0 <= i < 1215 for i in indices) or len(set(indices)) != len(indices):
        raise ValueError('Grid coordinates must be distinct signed-7 byte indices')
    table = bytes(1215) if initial_table is None else encode(decode(initial_table))
    model_reference, domain, residual_domain = _model_domain(model, recipe, controls, indices, table)
    identity = model.identity
    native_domain = copy.deepcopy(model.native_bounds)
    def check_binding():
        if (model.identity != identity or model.reference_recipe != model_reference
                or model.native_bounds != native_domain or model.grid_bounds != residual_domain):
            raise ValueError('Forward model identity, context, reference or validity domain changed during fitting')
    start_recipe, start_table = copy.deepcopy(recipe), table
    rng = np.random.default_rng(seed)
    training = rng.uniform(.015, .985, (train_count, 3))
    selection = rng.uniform(.015, .985, (selection_count, 3))
    testing = np.r_[rng.uniform(.015, .985, (test_count, 3)),
                    np.repeat(np.linspace(0, 1, 65)[:, None], 3, axis=1),
                    np.array(list(itertools.product((0., 1.), repeat=3)))]
    clipped_targets = {}
    def reference(rgb, split):
        check_cancel(cancelled)
        target = rows(render(rgb.copy()))
        check_cancel(cancelled)
        if target.shape != rgb.shape: raise ValueError('Target renderer shape differs')
        clipped_targets[split] = int(np.count_nonzero((target < 0) | (target > 1)))
        return np.clip(target, 0, 1)
    target_train, target_select = reference(training, 'train'), reference(selection, 'selection')
    calls = 0
    def forward(rgb, native, residual):
        nonlocal calls
        check_cancel(cancelled); check_binding(); calls += 1
        # The model receives exact decoded serialized integers and no mutable
        # reference into optimizer state.
        result = rows(model.predict(rgb.copy(), copy.deepcopy(native), bytes(residual)))
        check_cancel(cancelled); check_binding()
        if result.shape != rgb.shape or np.any((result < 0) | (result > 1)):
            raise ValueError('Bound forward renderer must return normalized finite RGB with matching shape')
        return result
    def score(rgb, target, native, residual):
        prediction = forward(rgb, native, residual)
        regularizer = grid_penalty * float(np.mean((np.frombuffer(residual, dtype='i1').astype(float) / 64)**2))
        return float(np.mean((prediction-target)**2)) + regularizer
    train_score = score(training, target_train, recipe, table)
    select_score = score(selection, target_select, recipe, table)
    initial_train_score, initial_select_score = train_score, select_score
    best = (select_score, copy.deepcopy(recipe), table, train_score)
    candidates = rejected = accepted_native = accepted_grid = 0
    events, converged, reason = [], False, 'round-limit'
    def consider(native, residual, group):
        nonlocal candidates, rejected, train_score, recipe, table, best, accepted_native, accepted_grid
        if candidates >= max_candidates: return False
        candidates += 1; check_cancel(cancelled)
        try:
            native = _canonical(native)
            residual = encode(decode(residual))
        except ValueError:
            rejected += 1; return False
        value = score(training, target_train, native, residual)
        if value >= train_score - 1e-15: return False
        recipe, table, train_score = native, residual, value
        if group == 'native': accepted_native += 1
        else: accepted_grid += 1
        validation = score(selection, target_select, native, residual)
        if validation < best[0] - 1e-15:
            best = (validation, copy.deepcopy(native), residual, value)
        return True
    for round_index in range(max_rounds):
        changed = 0; grid_step = max(1, 16 >> round_index)
        for control in controls:
            step = max(1, control.step >> round_index)
            for direction in (-1, 1):
                current = _get(recipe, control.path)
                proposed = min(control.upper, max(control.lower, current + direction * step))
                if proposed == current: continue
                candidate = copy.deepcopy(recipe); _put(candidate, control.path, proposed)
                changed += consider(candidate, table, 'native')
                if candidates >= max_candidates: break
            if candidates >= max_candidates: break
        if candidates < max_candidates:
            for index in indices:
                for direction in (-1, 1):
                    numbers = np.frombuffer(table, dtype='i1').copy()
                    low, high = residual_domain[index]
                    current = int(numbers[index]); proposed = min(high, max(low, current + direction * grid_step))
                    if proposed == current: continue
                    numbers[index] = proposed
                    changed += consider(recipe, numbers.tobytes(), 'grid')
                    if candidates >= max_candidates: break
                if candidates >= max_candidates: break
        events.append(dict(round=round_index+1, candidates=candidates, accepted_updates=int(changed),
                           grid_step=grid_step, train_objective=train_score, selected_objective=best[0]))
        if progress: progress(min(.95, candidates/max_candidates), f'原生与残差联合整数搜索，第{round_index+1}轮，{candidates}个候选')
        if candidates >= max_candidates:
            reason = 'candidate-budget'; break
        if grid_step == 1 and all(max(1, c.step >> round_index) == 1 for c in controls) and changed == 0:
            converged = True; reason = 'coordinate-stationary'; break
    recipe, table = best[1:3]
    training_metrics = metrics(forward(training, recipe, table), target_train)
    selection_metrics = metrics(forward(selection, recipe, table), target_select)
    # Holdout is first rendered after all candidate selection is complete.
    target_test = reference(testing, 'holdout')
    prediction = forward(testing, recipe, table)
    initial = forward(testing, start_recipe, start_table)
    split_metrics = {
        'train': training_metrics,
        'selection': selection_metrics,
        'holdout': metrics(prediction, target_test),
    }
    encoded_recipe = encode_recipe(recipe)
    changed_groups = [key for key in ('gamma', 'matrix', 'cc1') if recipe[key] != start_recipe[key]]
    report = {
        'schema': 'a7cr-native-joint-fit/1', 'algorithm': 'bounded-integer-coordinate-joint/1',
        'model_identity': asdict(identity), 'native_fit_export_eligible': eligible,
        'actual_camera_accuracy_verified': False, 'camera_io': False,
        'metrics': metrics(prediction, target_test), 'initial_holdout_metrics': metrics(initial, target_test),
        'metrics_by_split': split_metrics,
        'metrics_scope': 'Serialized integer candidate on independent synthetic target samples; excludes forward-model prediction error',
        'model_scope': ('User-supplied experimental response model; not validated A7CR colour'
                        if identity.origin == 'user-experimental' else
                        'Synthetic mathematical fixture only; not camera calibration' if not eligible else
                        'Bound registered A7CR model; validity limited to its captured context and measured domain'),
        'fit': {'converged': converged, 'stopping_reason': reason, 'candidate_count': candidates,
                'candidate_budget': max_candidates, 'forward_calls': calls, 'invalid_candidates_rejected': rejected,
                'accepted_native_updates': accepted_native, 'accepted_grid_updates': accepted_grid,
                'changed_native_groups': changed_groups, 'changed_grid_bytes': int(np.count_nonzero(np.frombuffer(table, dtype='i1') != np.frombuffer(start_table, dtype='i1'))),
                'native_controls': [_control_record(c) for c in controls[:64]], 'native_control_count': len(controls),
                'native_controls_truncated': len(controls) > 64,
                'native_control_sha256': _digest([_control_record(c) for c in controls]),
                'model_domain_sha256': _digest([_control_record(c) for c in domain]),
                'model_residual_domain_sha256': _digest([[i, *residual_domain[i]] for i in sorted(residual_domain)]),
                'model_reference_sha256': hashlib.sha256(encode_recipe(model_reference)).hexdigest(),
                'editable_grid_indices': indices,
                'seed': seed, 'counts': {'train': train_count, 'selection': selection_count, 'test_random': test_count, 'test_gray': 65, 'test_boundary': 8, 'test_total': len(testing)},
                'samples_sha256': {name: _sample_digest(value) for name, value in (('train', training), ('selection', selection), ('holdout', testing))},
                'holdout_used_for_selection': False,
                'initial_train_objective': initial_train_score, 'initial_selection_objective': initial_select_score,
                'selected_train_objective': best[3], 'selected_selection_objective': best[0],
                'events': events, 'global_optimum_proven': False},
        'native_recipe_sha256': hashlib.sha256(encoded_recipe).hexdigest(),
        'native_recipe_bytes': len(encoded_recipe), 'serialized_candidate_evaluation': len(encoded_recipe) == RECORD_SIZE,
        'table_sha256': hashlib.sha256(table).hexdigest(), 'table_bytes': len(table),
        'quality': {'target_clipped_components': clipped_targets,
                    'holdout_target_components': int(target_test.size),
                    'clipping_scope': 'Final target sRGB only; internal DCP clamps belong to its renderer',
                    'native_controls_at_declared_bounds': sum(_get(recipe, c.path) in (c.lower, c.upper) for c in controls),
                    'grid_coefficients_at_model_bounds': sum(int(np.frombuffer(table, dtype='i1')[i]) in residual_domain[i] for i in indices)},
        'warnings': ['整数坐标搜索只在声明变量范围内优化，不保证全局最优。',
                     '独立目标样本上的拟合误差不包含前向模型对实际 A7CR 的预测误差。'],
    }
    if any(clipped_targets.values()):
        report['warnings'].append('目标参考输出含超出 sRGB 0..1 的分量，搜索与误差评估使用最终裁切后的目标。')
    if report['metrics']['rgb_mae'] > report['initial_holdout_metrics']['rgb_mae'] + 1e-9:
        report['warnings'].append('独立目标样本上的误差高于初始配方；这项结果没有反向用于选择参数。')
    check_cancel(cancelled)
    if progress: progress(1., '联合整数搜索与独立目标样本验证完成；实际相机色彩仍待验收')
    check_cancel(cancelled); check_binding()
    return JointFitResult(table, recipe, report, copy.deepcopy(source or {}), eligible)

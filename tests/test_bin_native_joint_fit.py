"""Independent mathematical renderer proves both serialized stages participate.

This fixture is deliberately not an A7CR pixel model or camera-colour test.
"""
import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from bin_studio.conversion.fit import ConversionCancelled
from bin_studio.conversion.joint_fit import (
    ModelIdentity, NativeControl, fit_native_reference,
)
from bin_studio.conversion.native_model import NativeModelUnavailable
from bin_studio.project import Project, ProjectError
from tools.native_recipe.schema import ABI_SHA256, decode_recipe, encode_recipe, neutral_recipe


class MathematicalFixture:
    def __init__(self):
        self.base = neutral_recipe()
        self.reference_recipe = self.base
        self.native_bounds = {('gamma', 0, 'y', 64): (0, 0x3ffff),
                              ('matrix', 0, 0, 0): (self.base['matrix'][0][0][0]-64, self.base['matrix'][0][0][0]+64),
                              ('cc1', 0, 0): (self.base['cc1'][0][0]-64, self.base['cc1'][0][0]+64)}
        self.grid_bounds = {7: (-64, 63)}
        self.identity = ModelIdentity('ILCE-7CR', ABI_SHA256, self.base['basis']['sha256'],
                                      'synthetic-math-context', 'tests-only-four-stage-fixture',
                                      hashlib.sha256(b'no physical camera data').hexdigest(), 'synthetic-fixture')
        self.seen_native = set(); self.seen_grid = set()

    def predict(self, rgb, native_recipe, table):
        # The renderer asserts actual codec output, not hidden floating knobs.
        encoded = encode_recipe(native_recipe)
        assert len(encoded) == 9216 and decode_recipe(encoded) == native_recipe
        assert len(table) == 1215
        g = (native_recipe['gamma'][0]['y'][64] - self.base['gamma'][0]['y'][64]) / 128
        m = (native_recipe['matrix'][0][0][0] - self.base['matrix'][0][0][0]) / 4
        c = (native_recipe['cc1'][0][0] - self.base['cc1'][0][0]) / 4
        grid = int(np.frombuffer(table, dtype='i1')[7]) / 12
        self.seen_native.add((g, m, c)); self.seen_grid.add(grid)
        out = rgb.copy()
        out[:, 0] += .035*g*(1-rgb[:, 0])
        out[:, 1] += .045*m*rgb[:, 1]*(1-rgb[:, 1])
        out[:, 2] += .025*c*(1-rgb[:, 2]) + .025*grid*np.sin(2*np.pi*rgb[:, 0])
        return np.clip(out, 0, 1)


def setup_fit():
    model = MathematicalFixture(); base = model.base
    desired = copy.deepcopy(base)
    desired['gamma'][0]['y'][64] += 128
    desired['matrix'][0][0][0] += 4
    desired['cc1'][0][0] -= 4
    residual = bytearray(1215); residual[7] = 12
    controls = [NativeControl('gamma point64', ('gamma', 0, 'y', 64), base['gamma'][0]['y'][64]-256, base['gamma'][0]['y'][64]+256, 128),
                NativeControl('matrix red', ('matrix', 0, 0, 0), base['matrix'][0][0][0]-8, base['matrix'][0][0][0]+8, 4),
                NativeControl('CC1 channel0', ('cc1', 0, 0), base['cc1'][0][0]-8, base['cc1'][0][0]+8, 4)]
    return model, desired, bytes(residual), controls


def fit_fixture(**kwargs):
    model, desired, residual, controls = setup_fit()
    render = lambda rgb: model.predict(rgb, desired, residual)
    result = fit_native_reference(render, model, model.base, controls, grid_indices=[7],
                                  max_candidates=300, max_rounds=10, train_count=64, selection_count=32,
                                  test_count=48, allow_synthetic=True, **kwargs)
    return model, result, desired, residual


def test_joint_search_changes_gamma_matrix_cc1_and_residual_together():
    model, result, desired, residual = fit_fixture()
    assert result.native_recipe == desired and result.table == residual
    assert result.report['fit']['changed_native_groups'] == ['gamma', 'matrix', 'cc1']
    assert result.report['fit']['accepted_native_updates'] >= 3
    assert result.report['fit']['accepted_grid_updates'] >= 1
    assert len(model.seen_native) > 5 and len(model.seen_grid) > 2
    assert result.report['metrics']['rgb_mae'] == 0
    assert result.report['initial_holdout_metrics']['rgb_mae'] > .005
    assert result.report['native_fit_export_eligible'] is False
    assert result.report['actual_camera_accuracy_verified'] is False
    assert result.report['fit']['global_optimum_proven'] is False
    with pytest.raises(ProjectError, match='合成测试'):
        Project.new_neutral().apply_conversion(0, result)


def test_joint_result_is_deterministic_and_serialized():
    _, first, _, _ = fit_fixture(); _, second, _, _ = fit_fixture()
    assert first.table == second.table and first.native_recipe == second.native_recipe
    assert first.report == second.report
    assert first.report['native_recipe_sha256'] == hashlib.sha256(encode_recipe(first.native_recipe)).hexdigest()
    assert first.report['native_recipe_bytes'] == 9216 and first.report['table_bytes'] == 1215
    assert first.report['serialized_candidate_evaluation'] is True
    assert first.report['fit']['holdout_used_for_selection'] is False
    assert len(set(first.report['fit']['samples_sha256'].values())) == 3
    # All report metadata can enter the strict project format once a real
    # renderer is approved; tuples must not leak through dataclass.asdict.
    from bin_studio.project import _metadata
    assert _metadata(first.report) == json.loads(json.dumps(first.report))


def test_editing_report_cannot_approve_a_synthetic_conversion():
    _, result, _, _ = fit_fixture()
    result.report['native_fit_export_eligible'] = True
    assert result.native_fit_export_eligible is False
    with pytest.raises(ProjectError, match='合成测试'):
        Project.new_neutral().apply_conversion(0, result)


@pytest.mark.parametrize('change', ['model', 'basis', 'abi', 'context', 'encoding', 'synthetic', 'unregistered'])
def test_model_identity_and_test_scope_cannot_be_bypassed(change):
    model, desired, residual, controls = setup_fit()
    if change == 'model': model.identity = replace(model.identity, camera_model='ILCE-7CM2')
    elif change == 'basis': model.identity = replace(model.identity, basis_sha256='0'*64)
    elif change == 'abi': model.identity = replace(model.identity, abi_sha256='0'*64)
    elif change == 'context': model.identity = replace(model.identity, context_id='')
    elif change == 'encoding': model.identity = replace(model.identity, input_encoding='linear-raw')
    elif change == 'unregistered': model.identity = replace(model.identity, origin='a7cr-measured')
    with pytest.raises((ValueError, NativeModelUnavailable)):
        fit_native_reference(lambda rgb: rgb, model, model.base, controls,
                             grid_indices=[7], allow_synthetic=change != 'synthetic')
    assert not model.seen_native


def test_invalid_monotone_candidate_is_rejected_before_forward_call():
    model, _, _, _ = setup_fit(); base = model.base
    # Adjacent Gamma points put a stricter constraint than the declared0..max.
    c = NativeControl('bounded point', ('gamma', 0, 'y', 64), 0, 0x3ffff, 0x3ffff)
    result = fit_native_reference(lambda rgb: rgb, model, base, [c], grid_indices=[7],
                                  max_candidates=8, max_rounds=1, train_count=8,
                                  selection_count=8, test_count=8, allow_synthetic=True)
    assert result.report['fit']['invalid_candidates_rejected'] == 2
    assert result.native_recipe == base and result.table == bytes(1215)


def test_declared_validity_range_and_candidate_budget_are_enforced():
    model, desired, residual, controls = setup_fit()
    v = model.base['matrix'][0][0][0]
    constrained = [NativeControl('matrix limited', ('matrix', 0, 0, 0), v-1, v+1, 1)]
    result = fit_native_reference(lambda rgb: model.predict(rgb, desired, residual), model, model.base,
                                  constrained, grid_indices=[7], max_candidates=3, train_count=8,
                                  selection_count=8, test_count=8, allow_synthetic=True)
    assert result.report['fit']['candidate_count'] == 3
    assert result.report['fit']['stopping_reason'] == 'candidate-budget'
    assert abs(result.native_recipe['matrix'][0][0][0]-v) <= 1
    assert -64 <= int(np.frombuffer(result.table, dtype='i1')[7]) <= 63


def test_cancellation_returns_no_partial_fitted_result():
    model, _, _, controls = setup_fit()
    with pytest.raises(ConversionCancelled):
        fit_native_reference(lambda rgb: rgb, model, model.base, controls, allow_synthetic=True,
                             grid_indices=[7], cancelled=lambda: True)
    assert not model.seen_native


@pytest.mark.parametrize('control', [NativeControl('forbidden', ('basis', 'matrix_hex'), 0, 1, 1),
                                    NativeControl('zero-point', ('gamma', 0, 'y', 0), 0, 2, 1)])
def test_control_cannot_modify_abi_basis_or_gamma_origin(control):
    model = MathematicalFixture()
    with pytest.raises(ValueError):
        fit_native_reference(lambda rgb: rgb, model, model.base, [control], allow_synthetic=True, grid_indices=[7])


def test_initial_recipe_cannot_change_unmodelled_plane():
    model, _, _, controls = setup_fit()
    initial = copy.deepcopy(model.base); initial['matrix'][2][15][5] += 1
    with pytest.raises(ValueError, match='outside the model validity'):
        fit_native_reference(lambda rgb: rgb, model, initial, controls, allow_synthetic=True, grid_indices=[7])


def test_search_cannot_expand_model_declared_validity():
    model, _, _, controls = setup_fit()
    controls[1] = replace(controls[1], upper=controls[1].upper+100)
    with pytest.raises(ValueError, match='exceed the model validity'):
        fit_native_reference(lambda rgb: rgb, model, model.base, controls, allow_synthetic=True, grid_indices=[7])


@pytest.mark.parametrize('field', ['identity', 'reference', 'native_bounds', 'grid_bounds'])
def test_model_identity_and_domain_stay_fixed_for_every_forward_call(field):
    model, _, _, controls = setup_fit()
    original = model.predict
    def changing(rgb, native, table):
        result = original(rgb, native, table)
        if field == 'identity': model.identity = replace(model.identity, context_id='another-context')
        elif field == 'reference': model.reference_recipe['cc1'][0][0] += 1
        elif field == 'native_bounds': model.native_bounds[('cc1', 0, 0)] = (-100, 100)
        else: model.grid_bounds[7] = (-63, 62)
        return result
    model.predict = changing
    with pytest.raises(ValueError, match='changed during fitting'):
        fit_native_reference(lambda rgb: rgb, model, model.base, controls,
                             allow_synthetic=True, train_count=8, selection_count=8, test_count=8)


@pytest.mark.parametrize('bad', ['nan', 'infinity', 'shape', 'negative', 'over-range'])
def test_forward_rejects_invalid_pixels_instead_of_clipping_or_reporting_them(bad):
    model, _, _, controls = setup_fit()
    def invalid(rgb, native, table):
        if bad == 'shape': return rgb[:-1]
        result = rgb.copy()
        result[0, 0] = {'nan': np.nan, 'infinity': np.inf, 'negative': -.01, 'over-range': 1.01}[bad]
        return result
    model.predict = invalid
    with pytest.raises(ValueError):
        fit_native_reference(lambda rgb: rgb, model, model.base, controls,
                             allow_synthetic=True, train_count=8, selection_count=8, test_count=8)


def test_residual_search_respects_model_integer_bounds_and_default_indices():
    model, desired, residual, controls = setup_fit()
    target_model = MathematicalFixture()
    model.grid_bounds = {7: (-3, 3)}
    result = fit_native_reference(lambda rgb: target_model.predict(rgb, desired, residual),
                                  model, model.base, controls, allow_synthetic=True,
                                  max_candidates=40, train_count=8, selection_count=8, test_count=8)
    assert result.report['fit']['editable_grid_indices'] == [7]
    assert all(-3 <= value*12 <= 3 for value in model.seen_grid)
    assert -3 <= int(np.frombuffer(result.table, dtype='i1')[7]) <= 3
    assert result.report['fit']['candidate_count'] <= 40


@pytest.mark.parametrize('index,value', [(7, 4), (8, 1)])
def test_initial_residual_must_fit_the_same_model_domain(index, value):
    model, _, _, controls = setup_fit()
    model.grid_bounds = {7: (-3, 3)}
    initial = bytearray(1215); initial[index] = value
    with pytest.raises(ValueError, match='Starting residual'):
        fit_native_reference(lambda rgb: rgb, model, model.base, controls,
                             initial_table=initial, allow_synthetic=True)
    assert not model.seen_native


def test_holdout_pixels_are_never_used_for_search_or_selection():
    def run(holdout_identity):
        model, desired, residual, controls = setup_fit()
        target_model = MathematicalFixture()
        target_calls, forward_calls = [], []
        original = model.predict
        def forward(rgb, native, table):
            forward_calls.append(len(rgb))
            return original(rgb, native, table)
        model.predict = forward
        def target(rgb):
            target_calls.append(len(rgb))
            if len(target_calls) == 3 and holdout_identity:
                return rgb
            return target_model.predict(rgb, desired, residual)
        result = fit_native_reference(target, model, model.base, controls, allow_synthetic=True,
                                      max_candidates=100, max_rounds=10,
                                      train_count=8, selection_count=9, test_count=10)
        assert target_calls == [8, 9, 83]
        assert forward_calls[-2:] == [83, 83] and 83 not in forward_calls[:-2]
        return result
    a, b = run(False), run(True)
    assert a.native_recipe == b.native_recipe and a.table == b.table
    assert a.report['fit'] == b.report['fit']
    assert a.report['metrics'] != b.report['metrics']


def test_selection_can_return_the_starting_candidate_after_training_improves():
    model, desired, residual, controls = setup_fit()
    target_model = MathematicalFixture()
    calls = []
    def target(rgb):
        calls.append(len(rgb))
        if len(calls) == 2:
            return target_model.predict(rgb, model.base, bytes(1215))
        return target_model.predict(rgb, desired, residual)
    result = fit_native_reference(target, model, model.base, controls, allow_synthetic=True,
                                  max_candidates=100, max_rounds=10,
                                  train_count=8, selection_count=9, test_count=10)
    assert result.report['fit']['accepted_native_updates'] > 0
    assert result.native_recipe == model.base and result.table == bytes(1215)
    assert result.report['fit']['selected_selection_objective'] == 0
    assert result.report['fit']['selected_train_objective'] == result.report['fit']['initial_train_objective']


def test_mid_search_cancellation_never_evaluates_holdout_or_returns_a_partial_result():
    model, _, _, controls = setup_fit()
    target_calls, cancelled = [], [False]
    def target(rgb):
        target_calls.append(len(rgb)); return rgb
    def progress(fraction, message):
        cancelled[0] = True
    with pytest.raises(ConversionCancelled):
        fit_native_reference(target, model, model.base, controls, allow_synthetic=True,
                             train_count=8, selection_count=9, test_count=10,
                             progress=progress, cancelled=lambda: cancelled[0])
    assert target_calls == [8, 9]


@pytest.mark.parametrize('filename', ['identity.cube', 'appearance-look-tone.dcp'])
def test_dcp_cube_targets_feed_the_same_bound_joint_objective(filename):
    from bin_studio.conversion import convert_with_native_model
    model, _, _, controls = setup_fit()
    source = Path(__file__).parents[1]/'bin_studio/examples'/filename
    result = convert_with_native_model(source, model, model.base, controls,
                                       grid_indices=[7], max_candidates=24, max_rounds=3,
                                       train_count=8, selection_count=8, test_count=8,
                                       allow_synthetic=True)
    assert result.source['kind'] == source.suffix[1:]
    assert result.report['source']['sha256'] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert result.report['fit']['candidate_count'] <= 24
    assert result.report['native_fit_export_eligible'] is False
    assert model.seen_native and model.seen_grid
    assert decode_recipe(encode_recipe(result.native_recipe)) == result.native_recipe

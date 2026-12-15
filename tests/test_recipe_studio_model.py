import copy
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from bin_studio.conversion.fit import ConversionCancelled
from bin_studio.conversion.joint_fit import fit_native_reference
from recipe_studio.examples import synthetic_response_document, identity_cube
from recipe_studio.model import ExperimentalResponseModel, fit_experimental
from recipe_studio.project import Project
from recipe_studio.storage import canonical, sha
from tools.native_recipe.schema import ABI_SHA256, neutral_recipe


def model_from(document=None):
    value = synthetic_response_document() if document is None else document
    return ExperimentalResponseModel(value, source_sha256=sha(canonical(value)))


def test_experimental_joint_search_uses_all_native_groups_and_residual():
    model=model_from();desired=copy.deepcopy(model.reference_recipe)
    desired['gamma'][0]['y'][64]+=128;desired['matrix'][0][0][0]+=4;desired['cc1'][0][0]-=4
    residual=bytearray(1215);residual[7]=12
    result=fit_native_reference(lambda rgb:model.predict(rgb,desired,bytes(residual)),model,
        model.reference_recipe,model.controls,allow_experimental=True,max_candidates=400,
        max_rounds=10,train_count=64,selection_count=32,test_count=48)
    assert result.native_recipe==desired and result.table==bytes(residual)
    assert result.report['fit']['changed_native_groups']==['gamma','matrix','cc1']
    assert result.report['metrics']['rgb_mae']<1e-12
    assert not result.native_fit_export_eligible and not result.report['actual_camera_accuracy_verified']
    assert not result.report['fit']['holdout_used_for_selection']
    with pytest.raises(ValueError):Project.new().apply_experimental_fit(0,result)


def test_experimental_route_requires_explicit_opt_in_and_exact_typed_model():
    model=model_from()
    with pytest.raises(ValueError,match='explicit contract-4'):
        fit_native_reference(lambda rgb:rgb,model,model.reference_recipe,model.controls)
    class Foreign(ExperimentalResponseModel):pass
    document=synthetic_response_document();foreign=Foreign(document,source_sha256=sha(canonical(document)))
    with pytest.raises(ValueError,match='explicit contract-4'):
        fit_native_reference(lambda rgb:rgb,foreign,foreign.reference_recipe,foreign.controls,allow_experimental=True)


@pytest.mark.parametrize('change', ['abi','context','unknown','size','nan','shape','path','bounds','duplicate','provenance'])
def test_untrusted_model_data_rejected(change):
    document=synthetic_response_document()
    if change=='abi':document['abi_sha256']=ABI_SHA256
    elif change=='context':document['context']['parameter']=21
    elif change=='unknown':document['python_code']='print(1)'
    elif change=='size':document['lattice_size']=18
    elif change=='nan':document['baseline_rgb'][0][0]=float('nan')
    elif change=='shape':document['native_controls'][0]['delta_rgb'].pop()
    elif change=='path':document['native_controls'][0]['path']=['basis','matrix_hex']
    elif change=='bounds':document['native_controls'][0]['lower']=10**9
    elif change=='duplicate':document['residual_controls']*=2
    else:document['provenance']['kind']='validated-a7cr'
    with pytest.raises(ValueError):ExperimentalResponseModel(document,source_sha256='a'*64)


def test_model_is_data_only_and_lattice_reproduces_knots():
    document=synthetic_response_document();model=model_from(document)
    points=np.asarray(document['baseline_rgb'])
    np.testing.assert_allclose(model.predict(points,model.reference_recipe,bytes(1215)),points,rtol=0,atol=0)
    with pytest.raises(ValueError):model._baseline[0,0]=.5
    assert model.describe()['model_validated'] is False
    assert model.describe()['provenance']['kind']=='synthetic-fixture'


def test_initial_residual_outside_model_domain_and_cancellation_rejected():
    model=model_from();table=bytearray(1215);table[8]=1
    with pytest.raises(ValueError,match='outside the model'):
        fit_native_reference(lambda rgb:rgb,model,model.reference_recipe,model.controls,
                             initial_table=bytes(table),allow_experimental=True)
    with pytest.raises(ConversionCancelled):
        fit_native_reference(lambda rgb:rgb,model,model.reference_recipe,model.controls,
                             allow_experimental=True,cancelled=lambda:True)


@pytest.mark.parametrize('filename',['identity.cube','appearance-look-tone.dcp'])
def test_real_dcp_cube_adapter_produces_explicit_research_result(tmp_path,filename):
    document=synthetic_response_document();modelpath=tmp_path/'model.json'
    modelpath.write_bytes(canonical(document))
    source=Path(__file__).resolve().parents[1]/'bin_studio/examples'/filename
    result=fit_experimental(source,modelpath,document['reference_recipe'],bytes(1215),max_candidates=40)
    assert result.report['export_class']=='experimental-recipe'
    assert not result.report['native_fit_export_eligible'] and not result.report['actual_camera_accuracy_verified']
    assert result.report['model_intake']['provenance']['kind']=='synthetic-fixture'
    assert result.report['fit']['candidate_count']<=40
    project=Project.new();project.apply_experimental_fit(0,result)
    assert project.inspect()['slots'][0]['experimental_fit']
    path=tmp_path/'fit.a7crrecipe';project.save(path)
    assert Project.load(path).to_bin()==project.to_bin()
    if filename.endswith('.dcp'):
        assert 'not full RAW' in result.report['target_scope']
    result.report['native_fit_export_eligible']=True
    before=project.to_bin()
    with pytest.raises(ValueError):project.apply_experimental_fit(1,result)
    assert project.to_bin()==before

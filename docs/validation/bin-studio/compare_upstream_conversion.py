"""Reproduce the conversion-agent numerical comparison with pinned upstream.

Usage: python compare_upstream_conversion.py --upstream-looks /path/to/src/looks
Run from a checkout with requirements-bin-studio.txt installed. The input
modules must have the exact audited hashes; no camera or removable media I/O.
"""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import itertools
import json
import sys
import types

import numpy as np

PIN='af4228d38fb7aa0577d13b38fd986622dff9f009'
HASHES={
    'looktool/native.py':'e41989f32177c5497615ee469d03b4e436ac7644e333fbd8018891928729d73b',
    'looktool/color.py':'9e10acd650113739a12d93c5e6095aca56f3f4a214005a73169227db221df32d',
    'assets/rendering-model-v1.json':'15aa6b41d942807be5b947edcfd229602341648f0e295cb6bd3157373027a805',
}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream-looks',required=True,type=Path)
    args=parser.parse_args()
    for name,expected in HASHES.items():
        if hashlib.sha256((args.upstream_looks/name).read_bytes()).hexdigest()!=expected:
            parser.error('Pinned upstream file digest mismatch: '+name)
    # Load only the two audited modules, not an upstream package initializer.
    package=types.ModuleType('_audited_upstream');package.__path__=[]
    sys.modules[package.__name__]=package
    for module_name in ('color','native'):
        name=package.__name__+'.'+module_name
        spec=importlib.util.spec_from_file_location(name,args.upstream_looks/'looktool'/(module_name+'.py'))
        module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module)
    upstream=sys.modules['_audited_upstream.native']
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
    from bin_studio.conversion import load_profile_bytes,convert_file,preview_table,apply_source_to_rgb
    from bin_studio.conversion import fit
    rng=np.random.default_rng(73420)
    samples=rng.uniform(0,1,(10000,3));coefficients=rng.integers(-64,64,(405,3))
    assert upstream.encode(coefficients)==fit.encode(coefficients)
    expected=upstream.predict(samples,coefficients,fit.model()[0])
    actual=preview_table(samples,fit.encode(coefficients))
    assert np.array_equal(actual,expected)
    output={'upstream_commit':PIN,'preview_random_samples':10000,'preview_max_abs_difference':float(np.max(np.abs(actual-expected))),'fits':{},'camera_io':False}
    for label,transform in [('affine',lambda x:x+np.array([8,-2,3])@fit.model()[0]/256),('nonlinear',lambda x:np.sqrt(x)),('extreme',lambda x:1-x)]:
        lines=['LUT_3D_SIZE 17']
        for b,g,r in itertools.product(np.linspace(0,1,17),repeat=3):
            lines.append(' '.join(format(float(v),'.16g') for v in transform(np.array([r,g,b]))))
        source=load_profile_bytes(('\n'.join(lines)+'\n').encode(),'cube',label+'.cube')
        result=convert_file(source)
        original,_=upstream.fit_reference(lambda rgb:apply_source_to_rgb(source,rgb),fit.model()[0],seed=251100)
        assert result.table==original,label
        output['fits'][label]={'byte_identical':True,'sha256':hashlib.sha256(original).hexdigest(),'metrics':result.report['metrics'],'saturated_fraction':result.report['quality']['saturated_fraction']}
    print(json.dumps(output,ensure_ascii=False,indent=2,allow_nan=False))


if __name__=='__main__':main()

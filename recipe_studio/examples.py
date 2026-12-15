"""Original mathematical fixtures; no A7CR measurements or recommended looks."""
from __future__ import annotations

import itertools

from tools.native_recipe.schema import neutral_recipe, SD270_ABI_SHA256


def synthetic_response_document():
    recipe = neutral_recipe(contract=4)
    grid = [list(rgb) for rgb in itertools.product((0., .5, 1.), repeat=3)]
    g = recipe['gamma'][0]['y'][64]
    m = recipe['matrix'][0][0][0]
    c = recipe['cc1'][0][0]
    return {
        'schema': 'a7cr-experimental-response-model/1', 'abi_sha256': SD270_ABI_SHA256,
        'context': {'id': 'synthetic-four-stage-example', 'firmware_target': '2.70', 'parameter': 0, 'domain': 0},
        'reference_recipe': recipe, 'lattice_size': 3,
        'lattice_order': 'r-major-g-middle-b-fastest', 'baseline_rgb': grid,
        'native_controls': [
            {'name': 'Gamma sample 64', 'path': ['gamma', 0, 'y', 64], 'lower': g-256, 'upper': g+256, 'step': 128, 'units': 128,
             'delta_rgb': [[.02*(1-r), 0., 0.] for r, green, b in grid]},
            {'name': 'Matrix coefficient', 'path': ['matrix', 0, 0, 0], 'lower': m-8, 'upper': m+8, 'step': 4, 'units': 4,
             'delta_rgb': [[0., .03*green*(1-green), 0.] for r, green, b in grid]},
            {'name': 'CC1 coefficient', 'path': ['cc1', 0, 0], 'lower': c-8, 'upper': c+8, 'step': 4, 'units': 4,
             'delta_rgb': [[0., 0., .03*(1-b)] for r, green, b in grid]},
        ],
        'residual_controls': [{'index': 7, 'lower': -24, 'upper': 24, 'units': 12,
                              'delta_rgb': [[0., 0., .02*(2*r-1)] for r, green, b in grid]}],
        'provenance': {'kind': 'synthetic-fixture',
                       'description': 'Original mathematical example only. No camera, sensor or photographic measurements; not a recommended filter.'},
    }


def identity_cube():
    lines = ['TITLE "Synthetic identity fixture"', 'LUT_3D_SIZE 2']
    for blue, green, red in itertools.product((0., 1.), repeat=3):
        lines.append(f'{red:g} {green:g} {blue:g}')
    return ('\n'.join(lines)+'\n').encode('ascii')

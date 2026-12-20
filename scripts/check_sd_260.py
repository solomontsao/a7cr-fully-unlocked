"""Read-only preflight for the 2.60 SD input. Never authorizes an install."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from tools.sd_lut.native_bin import FILE_SIZE, NativeBIN, parse_package

OLD_DAT = '27b037f52d113d32f23a397dbaf7f063a4fbde7f79c781f73b4582021e22dadd'


def inspect_bin(raw: bytes) -> dict:
    """Validate the complete transport before trusting its version or slot data."""
    doc = parse_package(raw)
    rev = doc.native_contract if isinstance(doc, NativeBIN) else None
    if doc.format_version != 8 or rev != 2:
        raise ValueError(f'Expected v8 revision 2, got v{doc.format_version}'
                         + (f' revision {rev}' if rev is not None else ''))
    slots = []
    for number, (slot, recipe) in enumerate(zip(doc.legacy.to_slots(), doc.native_recipes,
                                                  strict=True), 1):
        native = recipe is not None
        residual = any(slot['table'])
        mode = ('native+residual' if native and residual else 'native-only' if native else
                'residual-only' if residual else 'reset')
        slots.append(dict(slot=number, name=slot['name'], code=slot['code'], mode=mode,
                          native=native, nonzero_residual=residual))
    return dict(format_version=8, native_contract=2, byte_count=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(), active_mask=doc.active_mask, slots=slots,
                all_native=doc.active_mask == 63,
                full_reset=all(row['mode'] == 'reset' for row in slots),
                # R2 carries no independently authored parameter-21 recipe.
                # The live route and camera state are unknowable from a file.
                parameter21_custom=False, parameter21_scope='authored_file',
                runtime_profile21_verified=None,
                native_recipe_slots=[row['slot'] for row in slots if row['native']])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bin', type=Path, help='Exported A7CR6.BIN, not a Studio project')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--require-all-native', action='store_true', help='Require six active native records')
    mode.add_argument('--require-full-reset', action='store_true', help='Require six empty records and zero grids')
    parser.add_argument('--dat', type=Path, help='Also check firmware identity. No R2 DAT is released.')
    args = parser.parse_args(argv)
    out = dict(target='2.60', checks_passed=False, bin_compatible=False,
               dat_released=False, install_authorized=False, camera_io=False)
    try:
        with args.bin.open('rb') as stream:
            raw = stream.read(FILE_SIZE + 1)
        if len(raw) > FILE_SIZE:
            raise ValueError('Oversized file. Select an exported A7CR6.BIN.')
        out.update(inspect_bin(raw))
        out['bin_compatible'] = True
        if args.require_all_native and not out['all_native']:
            raise ValueError('Not all six slots have active native records')
        if args.require_full_reset and not out['full_reset']:
            raise ValueError('Full reset requires all six records and residuals to be clear')
        if args.dat is not None:
            with args.dat.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            out['dat_sha256'] = digest
            if digest == OLD_DAT:
                raise ValueError('Original firmware-v2.53 cannot load v8')
            raise ValueError('Unrecognized DAT. No 2.60 DAT is released.')
        out['checks_passed'] = True
    except (OSError, ValueError) as exc:
        out['error'] = str(exc)
    print(json.dumps(out, indent=2))
    return 0 if out['checks_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

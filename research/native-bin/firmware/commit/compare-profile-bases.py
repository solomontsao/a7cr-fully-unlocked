"""Summarize local historical colour tables. No raw device data is exported."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from tools.native_recipe.schema import neutral_recipe


def compare(cc1, matrix):
    basis = neutral_recipe(contract=2)['basis']
    reference = (bytes.fromhex(basis['cc1_hex']), bytes.fromhex(basis['matrix_hex']))
    results = []
    for parameter in (0, 21, 36):
        record = dict(parameter=parameter)
        for name, raw, start, table, stride, expected in (
            ('cc1', cc1, 0x1200, 0x1250, 64, reference[0]),
            ('matrix', matrix, 0x196, 0x1E0, 768, reference[1]),
        ):
            if start + parameter >= len(raw):
                raise ValueError('Truncated selector table')
            bank = raw[start+parameter]
            offset = table + stride*bank
            block = raw[offset:offset+len(expected)]
            if len(block) != len(expected):
                raise ValueError('Truncated selected bank')
            difference = sum(x != y for x,y in zip(block,expected,strict=True))
            if parameter == 0 and difference:
                raise ValueError('Historical parameter 0 does not match the repository fixture')
            record[name] = dict(bank=bank, compared_bytes=len(expected),
                                bytes_different_from_reference=difference)
        results.append(record)
    return dict(schema='a7cr-historical-basis-control/1', historical_only=True,
                current_device_readback=False, camera_io=False, measured_pixel_error=False,
                reference='repository parameter 0', results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--units', type=Path, required=True, help='Historical tables directory')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = compare((args.units/'unit-02a40001.bin').read_bytes(),
                     (args.units/'unit-02a4000d.bin').read_bytes())
    with args.output.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2)
        handle.write('\n')


if __name__ == '__main__':
    main()

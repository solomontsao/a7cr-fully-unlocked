"""Assemble source, validation, instructions and SHA256SUMS after acceptance."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from common import VERSION
from release_common import archive_source, require_results, write_checksums

PREFIX = f'A7CR-Firmware-Studio-{VERSION}-Windows-x64'


def main(args):
    release = Path(args.release_dir).resolve()
    validation = release / 'validation'
    require_results(validation, ('result.json', 'installer/result.json',
                                 'frozen-entrypoints/result.json', 'windows-permissions/result.json'))
    result = json.loads((validation / 'result.json').read_text(encoding='utf-8'))
    if result.get('version') != VERSION:
        raise ValueError('The actual Windows package version differs')
    evidence = archive_source(ROOT, release / (PREFIX + '-source.zip'), args.commit,
                              platform='Windows-x64', signed=False)
    (validation / 'provenance.json').write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    shutil.make_archive(str(release / (PREFIX + '-validation')), 'zip', validation)
    shutil.copyfile(ROOT / 'docs/WINDOWS.zh-CN.md', release / 'WINDOWS-USAGE.zh-CN.txt')
    print(json.dumps({'ok': True, 'assets': write_checksums(release)}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-dir', required=True)
    parser.add_argument('--commit', required=True)
    main(parser.parse_args())

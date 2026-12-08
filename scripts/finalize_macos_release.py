"""Archive an accepted native macOS build without changing its source tag."""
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


def main(args):
    release = Path(args.release_dir).resolve()
    validation = release / 'validation'
    require_results(validation, ('result.json', 'terminal-protocol/result.json'))
    result = json.loads((validation / 'result.json').read_text(encoding='utf-8'))
    if result.get('version') != VERSION or result.get('dmg_verified') is not True or result.get('dmg_mounted_files_match') is not True:
        raise ValueError('The actual versioned DMG must pass verification and mounted-content checks')
    prefix = f'A7CR-Firmware-Studio-{VERSION}-macOS-arm64'
    if not (release / (prefix + '.dmg')).is_file():
        raise ValueError('Versioned DMG is missing')
    provenance = archive_source(ROOT, release / (prefix + '-source.zip'), args.commit, platform='macOS-arm64', signed='ad-hoc')
    provenance['apple_notarized'] = False
    (validation / 'provenance.json').write_text(json.dumps(provenance, indent=2) + '\n', encoding='utf-8')
    shutil.make_archive(str(release / (prefix + '-validation')), 'zip', validation)
    shutil.copyfile(ROOT / 'docs/USAGE.zh-CN.txt', release / 'MACOS-USAGE.zh-CN.txt')
    print(json.dumps({'ok': True, 'assets': write_checksums(release)}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-dir', required=True)
    parser.add_argument('--commit', required=True)
    main(parser.parse_args())

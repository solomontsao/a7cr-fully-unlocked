"""Replay a Studio-exported BIN through the published 2.51 worker in memory.

Requires the full repository, its runtime test dependencies, and hash-checked
extracted fixture resources. No camera, physical filesystem, or SD card I/O.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.sd_lut.a7cr6 import A7CR6, build
from tools.sd_lut.runtime.emulate import Machine, File, elf_languages, elf_code
from tools.sd_lut.runtime.oracle import check_resources

WORKER_SHA = '05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('bin', 'worker', 'fixtures', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args()
    assert not args.output.exists(), 'Use a new output file'
    raw = args.bin.read_bytes()
    doc = A7CR6.parse(raw)
    assert doc.format_version == 7 and len(doc.icons) == 24
    legacy = build(doc.to_slots(), format_version=6)
    code = elf_code(args.worker)[2]
    assert hashlib.sha256(code).hexdigest() == WORKER_SHA
    manifest = json.loads((args.fixtures / 'files.json').read_text())
    files = {}
    for i, (path, row) in enumerate(manifest.items()):
        data = (args.fixtures / row['local']).read_bytes()
        assert len(data) == row['bytes'] and hashlib.sha256(data).hexdigest() == row['sha256']
        files[path] = File(data, i + 1)
    assert len(files) == 71
    before = {p: f.data for p, f in files.items()}
    runs = []
    for case, data in [('Studio v7', raw), ('identical v7 cold boot', raw),
                       ('same project legacy v6', legacy), ('return to v7', raw)]:
        machine = Machine(args.worker, elf_languages(args.worker), files, data,
                          accelerate_crc=False, free_blocks=40000)
        result = machine.run()
        assert result['status'] == 0 and result['usr_flags'] == 0xc11
        if case.startswith('identical'):
            assert result['changed'] == 0
        after = {p: machine.files[p].data for p in before}
        checks = check_resources(before, after, data)
        assert not any(p.endswith(('.a7s2-back', '.a7s2-new', '.journal', '.prepare'))
                       for p in machine.files)
        runs.append({'case': case, 'result': result, 'checks': checks})
        files = machine.files
    report = {'ok': True, 'bin_sha256': hashlib.sha256(raw).hexdigest(),
              'worker_code_sha256': WORKER_SHA,
              'fixture_manifest_sha256': hashlib.sha256((args.fixtures / 'files.json').read_bytes()).hexdigest(),
              'runs': runs, 'camera_io': False, 'hardware_acceptance': 'pending',
              'scope': 'Published ARM64 code; extracted resources; in-memory OS/SD model. Not physical camera acceptance.'}
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'ok': True, 'runs': len(runs), 'bin_sha256': report['bin_sha256']}))


if __name__ == '__main__':
    main()

"""Build the offline six-slot kit using only reviewed content. No DAT or device access."""
import argparse
import hashlib
import io
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.check_sd_260 import inspect_bin
from bin_studio.project import Project

SRC = ROOT/'docs/examples/sd260'
HTML = ROOT/'docs/tools/A7CR-2.60-check.html'
PREFIX = 'A7CR-2.60-offline-kit/'
EXAMPLE = 'c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3'
RESET = '30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def build():
    project = 'six-slot-r2.a7crproject'
    files = {name: (SRC/name).read_bytes() for name in
             ('README.md', project, 'A7CR6.BIN','six-reset-r2.BIN')}
    files[HTML.name] = HTML.read_bytes()
    files['isp_observation.py'] = (ROOT/'tools/native_recipe/isp_observation.py').read_bytes()
    full, blank = files['A7CR6.BIN'], files['six-reset-r2.BIN']
    p = Project.load(SRC/project)
    if sha(full) != EXAMPLE or not inspect_bin(full)['all_native'] or p.to_bin() != full:
        raise ValueError('Example no longer matches the reviewed export')
    for i in range(6):
        p.set_strength(i, 0)
    if sha(blank) != RESET or not inspect_bin(blank)['full_reset'] or p.to_bin() != blank:
        raise ValueError('Reset sample must match all six zero-strength slots')
    for i in range(6):
        p.set_strength(i, 1)
    if p.to_bin() != full:
        raise ValueError('Cannot restore the original project')
    files['SHA256SUMS.txt'] = ''.join(f'{sha(raw)}  {name}\n'
                                     for name,raw in sorted(files.items())).encode('ascii')
    stream = io.BytesIO()
    with ZipFile(stream, 'w') as z:
        for name, raw in sorted(files.items()):
            item = ZipInfo(PREFIX+name, (2026, 12, 15, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            z.writestr(item, raw, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(stream) as z:
        if len(z.namelist()) != len(files) or any(z.read(PREFIX+k) != v for k,v in files.items()):
            raise ValueError('Archive readback mismatch')
    return stream.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New .zip file, never overwritten')
    dest = parser.parse_args().output
    if dest.suffix.lower() != '.zip':
        parser.error('Choose a .zip output file')
    raw = build()
    with dest.open('xb') as f:
        f.write(raw)
    print(sha(raw), dest)

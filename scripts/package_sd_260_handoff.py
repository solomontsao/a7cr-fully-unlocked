"""Rebuild the offline R2 package. No camera, firmware or image outputs."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT/'docs/examples/sd260'
NAME = 'A7CR-2.60-R2-handoff'
REFERENCE = '6787e9d3af29591761f26abc3d77b9b615dcd977d0de7cb3b4c459dd24b8cb17'
BASE = 'A7CR-2.60-R2-offline'
UNALTERED = ('six-slot-r2.a7crproject','A7CR6.BIN','six-reset-r2.BIN',
             'A7CR-2.60-check.html','isp_observation.py','isp_capture.py')


def sha(raw):
    return sha256(raw).hexdigest()


def contents():
    original = (FOLDER/(BASE+'.zip')).read_bytes()
    if sha(original)!=REFERENCE:
        raise ValueError('Unrecognized reference kit')
    with ZipFile(BytesIO(original)) as z:
        files={n:z.read(BASE+'/'+n) for n in UNALTERED}
    files['README.md']=(FOLDER/'R2-handoff.zh-CN.md').read_bytes()
    files['isp_budget.py']=(ROOT/'tools/native_recipe/isp_budget.py').read_bytes()
    files['SHA256SUMS.txt']=''.join(f'{sha(v)}  {n}\n' for n,v in sorted(files.items())).encode('ascii')
    return files


def build():
    buf=BytesIO()
    with ZipFile(buf,'w') as z:
        for n,data in sorted(contents().items()):
            info=ZipInfo(NAME+'/'+n,(2026,12,20,0,0,0))
            info.create_system=3
            info.external_attr=0o100644<<16
            z.writestr(info,data,compress_type=ZIP_DEFLATED,compresslevel=9)
    return buf.getvalue()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True,help='A new ZIP file')
    target=p.parse_args().output
    if target.suffix.lower()!='.zip':
        p.error('Choose a .zip file')
    data=build()
    with target.open('xb') as archive:
        archive.write(data)
    print(sha(data),target)

"""Build the computer-only R2 kit; no device access."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'docs/examples/sd260'
NAME='A7CR-2.60-R2-platform'
BASE='A7CR-2.60-R2-handoff'
REFERENCE='8f699fe4c8d18f8d36b76f8365e503e7c839da06af55026400f15ae4ad1d1ddb'
UNALTERED=('six-slot-r2.a7crproject','A7CR6.BIN','six-reset-r2.BIN',
           'A7CR-2.60-check.html','isp_observation.py','isp_capture.py','isp_budget.py')

def sha(raw):
    return sha256(raw).hexdigest()

def contents():
    data=(FOLDER/(BASE+'.zip')).read_bytes()
    if sha(data)!=REFERENCE:
        raise ValueError('Unrecognized reference kit')
    with ZipFile(BytesIO(data)) as z:
        files={n:z.read(BASE+'/'+n) for n in UNALTERED}
    files['README.md']=(FOLDER/'R2-platform.zh-CN.md').read_bytes()
    files['receiver_budget.py']=(ROOT/'tools/native_recipe/receiver_budget.py').read_bytes()
    files['SHA256SUMS.txt']=''.join(f'{sha(v)}  {n}\n' for n,v in sorted(files.items())).encode('ascii')
    return files

def build():
    out=BytesIO()
    with ZipFile(out,'w') as z:
        for n,data in sorted(contents().items()):
            info=ZipInfo(NAME+'/'+n,(2026,12,20,0,0,0))
            info.create_system=3
            info.external_attr=0o100644<<16
            z.writestr(info,data,compress_type=ZIP_DEFLATED,compresslevel=9)
    return out.getvalue()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    output=p.parse_args().output
    if output.suffix.lower()!='.zip':p.error('Choose a .zip file')
    data=build()
    with output.open('xb') as f:f.write(data)
    print(sha(data),output)


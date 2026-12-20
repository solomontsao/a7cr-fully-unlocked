"""Build the R2 computer kit from the verified prior kit. No device access."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'docs/examples/sd260'
NAME='A7CR-2.60-R2-routing'
BASE='A7CR-2.60-R2-platform'
REFERENCE='a363fe12f45f03988094154c099de5e70a815dc82e0690865c765c8ee91ecd0c'
UNALTERED=('six-slot-r2.a7crproject','A7CR6.BIN','six-reset-r2.BIN',
           'A7CR-2.60-check.html','isp_observation.py','isp_capture.py',
           'isp_budget.py','receiver_budget.py')

def sha(data):
    return sha256(data).hexdigest()

def contents():
    data=(FOLDER/(BASE+'.zip')).read_bytes()
    if sha(data)!=REFERENCE:
        raise ValueError('Unrecognized reference kit')
    with ZipFile(BytesIO(data)) as z:
        files={n:z.read(BASE+'/'+n) for n in UNALTERED}
    files['README.md']=(FOLDER/'R2-routing.zh-CN.md').read_bytes()
    files['SHA256SUMS.txt']=''.join(f'{sha(v)}  {n}\n' for n,v in sorted(files.items())).encode('ascii')
    return files

def build():
    buf=BytesIO()
    with ZipFile(buf,'w') as z:
        for name,data in sorted(contents().items()):
            item=ZipInfo(NAME+'/'+name,(2026,12,20,0,0,0))
            item.create_system=3
            item.external_attr=0o100644<<16
            z.writestr(item,data,compress_type=ZIP_DEFLATED,compresslevel=9)
    return buf.getvalue()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    target=p.parse_args().output
    if target.suffix.lower()!='.zip':p.error('Choose a .zip file')
    data=build()
    with target.open('xb') as f:f.write(data)
    print(sha(data),target)

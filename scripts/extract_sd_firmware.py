"""Fully validate a pinned 2.47/2.48/2.49/2.50/2.51/2.52 DAT, then save its plaintext for audit.

No camera, mount, SD, signing key or device API is used. Output must be new.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'engine'))
from firmware import inspect_dat,_container,AES,KEY_AES,KEY_K8,BATCH,TAIL,BLOCK,PAYLOAD

PINNED={'2.47':('4b529bc636454ac40784efd0fa2cab792d92b2ecc79750196ef277f3442c1bdf','48adea49be070ea6877c2c3587e44de96213084f6fdd857e71f97013f6e47533'),
        '2.48':('d2e1d455b2cebe46effb789c096b0ccbb73ce275cc857d9a7583badf76ab58f1','d0605be95e52e522e9dbdff77f4b535685b9d222e3a927cb0b17f4005d259da9'),
        '2.49':('1b691a51a09775358ae423b25f3626a92a5ecdf472c83c311315225aca5e0320','a0c448f5da73e3986965a6e1669bf7155f4995d87c3f0f3cb80760af5b3e25ad'),
        '2.50':('0a797c10374813e54d4cf08cc91bc24565d40b291a7c0e448a5cb0ef2b22b676','e87fd0279c606d13f6886892642374b3e55b67dc2f5c2e77a12b9475a26e0047')}
PINNED['2.51']=('c8fe5345a8240c5d071fba9b635c553454ec90fd0a7829b2c80bee938fc8ba0c','f0f1efb7c7ac1b22da343ec4ef8442a89c81adbda38450c8218e022924672385')

# Pinned only after the final 2.52 container and plaintext were fully validated.
PINNED['2.52']=('31c0a730ed50c7f9d0ec5a8fba7b1af2b37c60ca050b7e254f74bf1e2951ec93','a1fbd9914801a982191bb84da365fda5b7721de3b06e1a7403083a86f5595d6e')

def extract(dat,output):
    dat,output=Path(dat),Path(output)
    if output.exists() or output.is_symlink():raise ValueError('Output must be new')
    report=inspect_dat(dat,ROOT/'assets')
    if not report['ok'] or PINNED.get(report['version'])!=(report['sha256'],report['plaintext_sha256']):
        raise ValueError('Not one of the pinned SD firmware artifacts')
    digest=hashlib.sha256();written=0
    with dat.open('rb') as source:
        offset,size=_container(source,dat.stat().st_size)[b'FDAT'];length=size-TAIL
        source.seek(offset+length);cbc=AES.new(KEY_K8,AES.MODE_CBC,source.read(16));ecb=AES.new(KEY_AES,AES.MODE_ECB);source.seek(offset)
        with output.open('xb') as dest:
            try:
                for at in range(0,length,BATCH):
                    take=min(BATCH,length-at);cipher=source.read(take)
                    if len(cipher)!=take:raise ValueError('Input truncated')
                    plain=ecb.decrypt(cipher[:512])+cbc.decrypt(cipher[512:]) if at==0 else cbc.decrypt(cipher)
                    blocks=np.frombuffer(plain,dtype=np.uint8).reshape(-1,BLOCK)
                    payload=blocks[:,4:].tobytes()
                    if at+take==length:
                        size=int(blocks.view('<u2').reshape(-1,BLOCK//2)[-1,1])&0x7fff
                        payload=payload[:(len(blocks)-1)*PAYLOAD+size]
                    digest.update(payload);dest.write(payload);written+=len(payload)
                if digest.hexdigest()!=report['plaintext_sha256'] or written!=report['plaintext_bytes']:
                    raise ValueError('Plaintext differs from completely validated input')
            except BaseException:
                dest.close();output.unlink();raise
    return {'ok':True,'version':report['version'],'dat_sha256':report['sha256'],
            'plaintext_sha256':digest.hexdigest(),'plaintext_bytes':written,'camera_io':False}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dat',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();print(json.dumps(extract(a.dat,a.output),indent=2))

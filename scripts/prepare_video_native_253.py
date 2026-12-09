"""Prepare native-test CP inputs from exact public 2.52 DAT; no device access."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from urllib.request import urlopen
import tarfile

from audit_sd_firmware_253 import BASE_CP, CP_BYTES, files, readFat, require
from extract_sd_firmware import extract
from tools.video_lut.patch_cp import apply


def prepare(output, source_dat=None):
    from publish_firmware_253 import TARGET_CP_SHA
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    downloaded=source_dat is None
    if downloaded:
        source_dat=output/'BODYDATA.DAT'
        url='https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/firmware-v2.52/BODYDATA.DAT'
        with urlopen(url,timeout=120) as response,source_dat.open('xb') as destination:
            shutil.copyfileobj(response,destination,length=1024*1024)
    plain=output/'plaintext.fdat'
    extracted=extract(Path(source_dat),plain)
    require(extracted['version']=='2.52','Native video source DAT is not exact 2.52')
    n8=output/'n8.img'
    with plain.open('rb') as stream:
        stream.seek(1253888)
        with tarfile.open(fileobj=stream,mode='r:') as archive:
            entries=[entry for entry in archive if entry.name=='0700_part_image/dev/nflasha8']
            require(len(entries)==1 and entries[0].isfile(),'Exact source n8 is missing or ambiguous')
            with n8.open('xb') as destination:shutil.copyfileobj(archive.extractfile(entries[0]),destination)
    _,resources,_=files(n8,readFat);cp=resources['/cp/cpapp-b.bin']
    require(len(cp)==CP_BYTES and hashlib.sha256(cp).hexdigest()==BASE_CP,'Source CP identity differs')
    candidate,patch=apply(cp)
    require(hashlib.sha256(candidate).hexdigest()==TARGET_CP_SHA,'Native target CP differs from final DAT')
    (output/'source-cp.bin').write_bytes(cp);(output/'target-cp.bin').write_bytes(candidate)
    report={'schema':'a7cr-native-video-inputs-v253','ok':True,'source_release':'firmware-v2.52',
            'extraction':extracted,'source_cp_sha256':BASE_CP,'target_cp_sha256':TARGET_CP_SHA,
            'CP_bytes':CP_BYTES,'patch':patch,'camera_io':False,'hardware_acceptance':'pending'}
    (output/'inputs.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    plain.unlink();n8.unlink()
    if downloaded:Path(source_dat).unlink()
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--source-dat',type=Path)
    args=parser.parse_args();print(json.dumps(prepare(args.output,args.source_dat),indent=2))

"""Deep release preflight on a CI runner; no camera or signing material."""
import argparse
import importlib
import json
import os
from pathlib import Path
import subprocess
from extract_sd_firmware import extract
from audit_sd_firmware_248 import audit
from verify_sd_runtime_fixtures import verify

def main(output):
    assert os.environ['GITHUB_REPOSITORY']=='solomontsao/a7cr-fully-unlocked'
    commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    assert commit==os.environ['GITHUB_SHA']
    output.mkdir(parents=True,exist_ok=False)
    inputs=output/'inputs';inputs.mkdir()
    subprocess.run(['gh','release','download','firmware-v2.30','--repo',os.environ['GITHUB_REPOSITORY'],
                    '--pattern','BODYDATA.DAT','--dir',str(inputs)],check=True)
    report={'ok':False,'source_commit':commit,'reconstruction':{},'extraction':{},'camera_io':False,'hardware_acceptance':'pending'}
    for version in ['2.47','2.48']:
        module=importlib.import_module('reconstruct_firmware_'+version.replace('.',''))
        folder=output/('firmware-'+version);folder.mkdir()
        report['reconstruction'][version]=module.reconstruct(inputs/'BODYDATA.DAT',folder/'BODYDATA.DAT')
        report['extraction'][version]=extract(folder/'BODYDATA.DAT',folder/'plaintext.fdat')
    audit(output/'firmware-2.47/plaintext.fdat',output/'firmware-2.48/plaintext.fdat',output/'audit')
    verify(output/'audit/runtime-fixtures',output/'runtime')
    report['ok']=True
    (output/'preflight.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    main(p.parse_args().output)

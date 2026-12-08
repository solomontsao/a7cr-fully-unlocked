"""Publish an exact SD firmware artifact after native CI and deep preflight."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
from urllib.parse import urljoin
from pathlib import Path
import shutil
import subprocess
import zipfile
from reconstruct_firmware_247 import digest, ROOT
import importlib
from inspect_sd_lut import inspect

REPO = 'solomontsao/a7cr-fully-unlocked'


def api(path, *args):
    return json.loads(subprocess.check_output(['gh','api',path,*args]))

def find_release(tag):
    # The tags endpoint excludes drafts, including a successfully uploaded draft.
    for page in range(1,101):
        releases=api(f'repos/{REPO}/releases?per_page=100&page={page}')
        matches=[r for r in releases if r['tag_name']==tag]
        assert len(matches)<=1, 'Ambiguous release tag'
        if matches:return matches[0]
        if len(releases)<100:return None
    raise ValueError('Release inventory exceeds bounded lookup')

def asset_inventory(release):
    rows=release['assets']
    assert len({a['name'] for a in rows})==len(rows), 'Duplicate attachment names'
    return {a['name']:(a['size'],a['digest'],a['state']) for a in rows}

def publish_draft(release,expected):
    assert asset_inventory(release)==expected, 'Draft attachments differ from verified payloads'
    if release['draft']:
        api(f"repos/{REPO}/releases/{release['id']}",'--method','PATCH',
            '-F','draft=false','-F','prerelease=true','-f','make_latest=false')
    published=api(f"repos/{REPO}/releases/{release['id']}")
    assert published['draft'] is False and published['prerelease'] is True
    assert published['tag_name']==release['tag_name'] and asset_inventory(published)==expected
    return published

def resume_known_draft(release,manifest,module,output,commit,run_id):
    # Only the recorded draft from this task is resumable; do not overwrite tags/assets.
    assert release['id']==manifest['release_id'] and release['tag_name']==manifest['tag']
    tag=manifest['tag'];source=manifest['source_commit']
    assert api(f'repos/{REPO}/git/ref/tags/{tag}')['object']['sha']==source
    expected={a['name']:(a['bytes'],a['digest'],a['state']) for a in manifest['assets']}
    assert expected['BODYDATA.DAT']==(module.TARGET_SIZE,'sha256:'+module.TARGET_SHA,'uploaded')
    assert expected['A7CR6.BIN']==(83802,'sha256:731a2abbb051ef4cfda484183799b22a2347c4ae3ae6102a6abb5870b50245f7','uploaded')
    published=publish_draft(release,expected)
    result={'source_commit':source,'run_id':manifest['original_run_id'],'resumed_by_commit':commit,
        'resumed_in_run':run_id,'html_url':published['html_url'],
        'assets':[{k:a[k] for k in ('name','size','digest','browser_download_url')} for a in published['assets']]}
    (output/'published-assets.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'ok':True,'resumed':True,'tag':tag,'source_commit':source,'assets':expected},indent=2))

def zip_files(target, entries):
    with zipfile.ZipFile(target, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path, name in sorted(entries, key=lambda item:item[1]):
            info = zipfile.ZipInfo(name, date_time=(2026,12,8,0,0,0))
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())

def main(output,version,preflight):
    TAG = 'firmware-v'+version
    preflight = preflight.resolve()
    preflight_report = json.loads((preflight/'preflight.json').read_text())
    assert preflight_report['ok'] and preflight_report['source_commit'] == os.environ['GITHUB_SHA']
    module = importlib.import_module('reconstruct_firmware_'+version.replace('.',''))
    assert os.environ['GITHUB_REPOSITORY'] == REPO
    commit = os.environ['GITHUB_SHA']; run_id = int(os.environ['GITHUB_RUN_ID'])
    assert subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip() == commit
    output.mkdir(parents=True,exist_ok=False)
    release = output/'release'; release.mkdir()
    evidence = output/'validation'; evidence.mkdir()
    native = {}
    for runner, system in [('macos-15','Darwin'),('windows-2022','Windows')]:
        folder = evidence/runner
        subprocess.run(['gh','run','download',str(run_id),'--repo',REPO,'--name','sd-lut-'+runner,'--dir',str(folder)],check=True)
        result = json.loads((folder/'result.json').read_text(encoding='utf-8'))
        assert result['ok'] and result['os']==system and result['source_commit']==commit
        assert result['tests']['tests']>0 and result['tests']['failures']==result['tests']['errors']==0
        assert result['camera_io'] is False and result['hardware_acceptance']=='pending'
        native[runner] = {k:result[k] for k in ('os','release','architecture','python','source_commit','tests','runtime_build')}
    existing=find_release(TAG)
    if existing:
        manifest_path=ROOT/('research/sd-lut/'+version+'/publication-resume.json')
        assert manifest_path.is_file(), 'Unrecorded existing release; preserve it and stop'
        resume_known_draft(existing,json.loads(manifest_path.read_text()),module,output,commit,run_id)
        return
    source_dat = preflight/('firmware-'+version)/'BODYDATA.DAT'
    assert source_dat.stat().st_size == module.TARGET_SIZE and digest(source_dat) == module.TARGET_SHA
    shutil.copyfile(source_dat,release/'BODYDATA.DAT')
    assert digest(release/'BODYDATA.DAT') == module.TARGET_SHA
    rebuilt = preflight_report['reconstruction'][version]
    research = ROOT/('research/sd-lut/'+version)
    sd = ROOT/'research/sd-lut/2.47/sd/A7CR6.BIN'
    inspect(sd,require_release=True)
    shutil.copyfile(sd,release/'A7CR6.BIN')
    guide = ROOT/('docs/FIRMWARE-'+version+'-SD.zh-CN.md')
    guide_text = guide.read_text(encoding='utf-8')
    portable_guide = re.sub(r'\]\(([^)]+)\)', lambda m: '](' + urljoin(
        'https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/', m[1]) + ')', guide_text)
    (release/'FIRMWARE-USAGE.zh-CN.md').write_text(portable_guide,encoding='utf-8')
    for path in research.glob('*.json'):
        shutil.copyfile(path,evidence/path.name)
    for name,source in [('preflight.json',preflight/'preflight.json'),('ci-content-audit.json',preflight/'audit/content-audit.json'),('ci-runtime-validation.json',preflight/'runtime/runtime-validation.json')]:
        shutil.copyfile(source,evidence/name)
    receipt = {'schema':'a7cr-sd-publication/2','source_commit':commit,'tag':TAG,'build_run_id':run_id,
               'native_checks':native,'reconstruction':rebuilt,'camera_io':False,'hardware_acceptance':'pending'}
    (evidence/'publication.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    zip_files(release/'VALIDATION.zip',[(p,str(p.relative_to(evidence))) for p in evidence.rglob('*') if p.is_file()])
    companion = output/'companion';companion.mkdir()
    shutil.copyfile(release/'A7CR6.BIN',companion/'A7CR6.BIN')
    shutil.copyfile(release/'FIRMWARE-USAGE.zh-CN.md',companion/'README.zh-CN.md')
    (companion/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(companion.iterdir())),encoding='utf-8')
    zip_files(release/('A7CR-'+version+'-SD-companion.zip'),[(p,p.name) for p in companion.iterdir()])
    tracked = subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().split('\0')
    include = ['assets/sony-original-public.pem','assets/updater-research-pub.pem',
               'engine/firmware.py','requirements-sd-lut.txt']
    files = [name for name in tracked if name and (name.startswith(('research/sd-lut/','tools/sd_lut/','docs/','engine/vendor/','licenses/'))
        or name in include or name.startswith('scripts/') and ('sd_' in name or 'firmware_24' in name)
        or name in ['tests/test_sd_lut.py','tests/test_sd_runtime.py','tests/test_sd_publication.py','tests/test_firmware.py'])]
    assert set(include)<=set(files)
    zip_files(release/('A7CR-'+version+'-research.zip'),[(ROOT/name,name) for name in files])
    receipt['assets'] = [{'name':p.name,'bytes':p.stat().st_size,'sha256':digest(p)} for p in sorted(release.iterdir())]
    (release/'PUBLICATION.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    (release/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(release.iterdir())),encoding='utf-8')
    files = sorted(release.iterdir())
    expected = {p.name:(p.stat().st_size,'sha256:'+digest(p),'uploaded') for p in files}
    api(f'repos/{REPO}/git/refs','--method','POST','-f','ref=refs/tags/'+TAG,'-f','sha='+commit)
    assert api(f'repos/{REPO}/git/ref/tags/{TAG}')['object']['sha']==commit
    subprocess.run(['gh','release','create',TAG,*map(str,files),'--repo',REPO,'--verify-tag','--draft','--prerelease','--latest=false',
                    '--title',('A7CR 2.48 — BIN-driven labels, icons and tables' if version=='2.48' else 'A7CR 2.47 — original research archive (known icon mismatch)'),
                    '--notes-file','docs/RELEASE-FIRMWARE-'+version+'.zh-CN.md'],check=True)
    uploaded=find_release(TAG)
    assert uploaded is not None and uploaded['draft'] is True, 'Uploaded draft missing'
    published=publish_draft(uploaded,expected)
    assert api(f'repos/{REPO}/git/ref/tags/{TAG}')['object']['sha']==commit
    (output/'published-assets.json').write_text(json.dumps({'source_commit':commit,'run_id':run_id,
        'html_url':published['html_url'],'assets':[{k:a[k] for k in ('name','size','digest','browser_download_url')} for a in published['assets']]},indent=2)+'\n')
    print(json.dumps({'ok':True,'tag':TAG,'commit':commit,'native_checks':native,'assets':expected},indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--version',choices=['2.47','2.48'],required=True)
    parser.add_argument('--preflight',type=Path,required=True)
    args=parser.parse_args();main(args.output,args.version,args.preflight)

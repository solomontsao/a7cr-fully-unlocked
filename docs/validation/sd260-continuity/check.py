"""Read-only replay for the continuity archive and preceding five manifest bindings."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import sys
import unittest

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT))

from tools.native_recipe import continuity_evidence as audit
from tools.native_recipe.continuity_boot import require
from tools.native_recipe.continuity_joint_audit import match
from scripts.verify_sd_260_continuity import verify

PARENT='99c64e53066a0bb9d58b4a324df769e6e83c81a0'
OLD_INTRO='31c983222b90fbfffdbec54b45b821f9263d9e7409754ab4575e35d8623794bd'
OLD_INDEX='d2c9afed7fca679d6062d83313c25f75d5b8fc9caac31087080ff5446e8b49be'
PREVIOUS=['README.md']+['docs/validation/sd260-'+n+'/manifest.json' for n in
    ('stream','handoff','platform','routing')]+['docs/validation/sd260-routing/route1-manifest.json']


def sha(raw):
    return sha256(raw).hexdigest()


def canonical(d):
    return (json.dumps(d,indent=2,sort_keys=True)+'\n').encode('utf-8')


def verify_priors():
    evidence=audit.read('legacy-binding')
    require(evidence['previous_commit']==PARENT and set(evidence['original'])==set(PREVIOUS),
            'Parent release')
    old=evidence['original']
    require(old[PREVIOUS[0]]==OLD_INTRO and old[PREVIOUS[-1]]==OLD_INDEX,'Unknown parent')
    now=(ROOT/'README.md').read_text(encoding='utf-8')
    prior=now.split('## 2.60 本轮交付\n',1)[0]+now.split(
        '<summary>上一轮路由与通信验证记录</summary>\n\n',1)[1].replace(
        '### 2.60 上一轮进展','### 2.60 当前进展',1).replace(
        '</details>\n\n## 历史项目概览','## 历史项目概览',1)
    require(len(evidence['intro_edits'])==4,'Unexpected navigation edit')
    for before,after in evidence['intro_edits']:
        require(prior.count(after)==1,'Missing historical navigation')
        prior=prior.replace(after,before)
    require(sha(prior.encode('utf-8'))==OLD_INTRO,'Earlier content or advisory has changed')
    earlier=evidence['changed_references']
    require(set(earlier)==set(PREVIOUS[1:]),'Unexpected manifest')
    for i,key in enumerate(PREVIOUS[1:],1):
        require(earlier[key]==PREVIOUS[:i],'Unexpected references')
        meta=json.loads((ROOT/key).read_bytes())
        for p in earlier[key]:
            require(meta['files'][p]==sha((ROOT/p).read_bytes()),'Incorrect binding '+p)
            meta['files'][p]=old[p]
        require(sha(canonical(meta))==old[key],'Other contents changed '+key)
    # Every historical file was indexed by the previous route-one manifest.
    files=json.loads((ROOT/PREVIOUS[-1]).read_bytes())['files']
    require(len(files)==1157,'Incomplete prior tree')
    audit.binding(files)


def check():
    if not __debug__:
        raise RuntimeError('Use the interpreter without -O')
    manifest=audit.read('manifest')
    require(manifest['parent']==PARENT and manifest['schema']=='a7cr-continuity-manifest-1' and
            manifest['firmware_approved'] is False and manifest['installable'] is False,
            'Scope changed')
    files=manifest['files']
    require(manifest['bound_files']==len(files) and set(PREVIOUS).issubset(files),
            'Incomplete bindings')
    for key in files:
        p=PurePosixPath(key)
        require(not p.is_absolute() and '..' not in p.parts and p.suffix.lower() not in
                ('.dat','.dmg','.exe','.elf','.fdat','.so','.dylib'), 'Unexpected artifact')
    audit.binding(files)
    verify_priors()
    result=audit.validate()
    match(result,audit.read('summary'),'Summary differs')
    from runpy import run_path
    second=run_path(str(HERE/'replay.py'))
    paired=second['verify']([HERE/'replay'/('replay-'+k+'.xml.gz') for k in second['GROUPS']])
    match(paired,audit.read('replay/summary'),'Second run pairing')
    package=verify()
    require(package['archive_sha256']==manifest['archive_sha256'],'Computer kit')
    modules=[
        'tests.test_sd260_continuity_'+s for s in ('evidence','video_audit','video_channels','video_queue34','pair')]
    suite=unittest.defaultTestLoader.loadTestsFromNames(modules)
    tests=unittest.TextTestRunner(verbosity=0).run(suite)
    require(tests.wasSuccessful() and tests.testsRun==26 and not tests.skipped,'Portable checks')
    return dict(verified_files=len(files),parent_files=1158,junit_records=result['junit_records'],
                paired=paired['tests'],
                controls=tests.testsRun,trace_projections=result['projection']['projections'],
                desktop=package,hardware_acceptance='pending',camera_io=False,installable=False)


if __name__=='__main__':
    print(json.dumps(check(),indent=2,sort_keys=True))

"""Public data-only offline checks. Run from a complete repository checkout."""
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0,str(ROOT))
from tools.native_recipe import firstframe_validation as report
from tools.native_recipe.firstframe_cold import read, need, exact
from scripts.verify_sd_260_firstframe import audit

PARENT = 'd9486cf33c0357bc30b6b04015391e46e72a92f4'
PRIOR_HEADER = '915804875beebe7b282b052204cc2c3c3ad569b323ac76defe565665bb1c28d6'
PRIOR_LAST = 'ba89865e76322c4d18be27b37e299b57ce31bf4d09ee4436fe822a3b3efacee8'
ZIP = 'docs/examples/sd260/A7CR-2.60-R2-firstframe.zip'
PIN = '2c77cc429c176f7a42ec8b6e76b8c39c82ba010dc22860801b0c34a7d2771e5a'
OLD = ['README.md']+['docs/validation/sd260-'+k+'/manifest.json'
       for k in ('stream','handoff','platform','routing')]+[
       'docs/validation/sd260-routing/route1-manifest.json',
       'docs/validation/sd260-continuity/manifest.json']


def digest(raw):
    return sha256(raw).hexdigest()


def old_bindings():
    identity=read(HERE/'legacy-binding.json')
    old=identity['original']
    exact(sorted(old),sorted(OLD),'legacy index')
    exact([identity['parent'],old[OLD[0]],old[OLD[-1]]],
          [PARENT,PRIOR_HEADER,PRIOR_LAST],'replaced documentation')
    page=(ROOT/'README.md').read_text(encoding='utf-8')
    begin='## 2.60 本轮交付\n'
    end='<details>\n<summary>上一轮路由与通信验证记录</summary>\n\n'
    need(page.count(begin)==page.count(end)==1 and page.index(begin)<page.index(end),
         'navigation markers')
    previous=page[:page.index(begin)]+identity['previous_section']+page[page.index(end):]
    exact(digest(previous.encode('utf-8')),PRIOR_HEADER,'historical alert or links')
    need(PIN in page and ZIP in page and 'A7CR 固件 2.70 停止安装' in page,'advisory')
    for i,path in enumerate(OLD[1:],1):
        data=read(ROOT/path)
        for item in OLD[:i]:
            exact(data['files'][item],digest((ROOT/item).read_bytes()),'current digest '+item)
            data['files'][item]=old[item]
        restored=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode('utf-8')
        exact(digest(restored),old[path],'prior manifest changed '+path)
    previous_check=runpy.run_path(str(HERE.parent/'sd260-continuity/check.py'))['check']
    result=previous_check()
    exact([result['verified_files'],result['controls'],result['installable']],[145,26,False],
          'previous checks')


def check():
    need(__debug__,'Use Python without -O')
    meta=read(HERE/'manifest.json')
    exact([meta['schema'],meta['parent'],meta['firmware_approved'],meta['installable'],
           meta['archive_sha256']],['a7cr-firstframe-manifest-1',PARENT,False,False,PIN],'scope')
    files=meta['files']
    changes=set(meta['changed'])
    exact(sorted(changes),meta['changed'],'changed files')
    need(changes.issubset(files) and set(OLD).issubset(changes),'navigation or file set')
    exact([meta['bound_files'],len(files)-len(changes)+len(OLD)],[len(files),1298],'parent file set')
    for name,expected in files.items():
        rel=PurePosixPath(name)
        need(not rel.is_absolute() and '..' not in rel.parts and '\\' not in name and
             ':' not in name and str(rel)==name and re.fullmatch('[a-f0-9]{64}',expected),
             'invalid manifest path or checksum')
        p=ROOT/rel
        need(not p.is_symlink() and p.resolve().is_relative_to(ROOT) and p.is_file(),name)
        exact(digest(p.read_bytes()),expected,'checksum '+name)
        if name in changes:
            need(rel.suffix.lower() in ('.py','.md','.c','.h','.json','.ps1','.yml','.html','.txt',
                 '.gz','.zip'),'unexpected file '+name)
            if rel.suffix=='.zip':
                exact(name,ZIP,'unexpected package')
            if rel.suffix=='.gz':
                need(name.startswith('docs/validation/sd260-firstframe/') and
                     name.endswith('-tests.xml.gz'),'unexpected result archive')
    old_bindings()
    exact(files[ZIP],PIN,'ZIP')
    members=audit(ROOT/ZIP)
    result=report.verify()
    return dict(schema=result['schema'],files=len(files),changed_including_manifest=len(changes)+1,
                prior_bindings_restored=len(OLD),kit_sha256=PIN,kit_members=len(members),
                format=result['format'],cpu_cases=result['cpu_test_counts'],
                diagnostic_generations=result['cold']['observed_first'],
                controlled_returns=result['controlled']['software_returns'],
                actual_hardware_verified=False,dat_released=False)


if __name__=='__main__':
    print(json.dumps(check(),indent=2,sort_keys=True))

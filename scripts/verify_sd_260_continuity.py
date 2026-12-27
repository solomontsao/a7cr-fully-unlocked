"""Run the exact distributed R2 tool, with isolated Python and Unicode paths."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from scripts.package_sd_260_continuity import FOLDER, NAME, contents, build, digest
from tools.sd_lut import a7cr6, native_bin
from tools.native_recipe.continuity_review import VIEWS
from tools.native_recipe.continuity_boot import ACTIVE, NEUTRAL, require


def modified(doc,kind):
    parts=doc.legacy.to_slots()
    recipes=deepcopy(list(doc.native_recipes))
    if kind=='six':
        recipes[0]['gamma'][0]['y'][1]+=1
        recipes[1]['cc1'][0][0]+=1
        recipes[2]['matrix'][0][0][0]+=1
        b=recipes[3]['basis']
        word=bytearray.fromhex(b['matrix_hex'])
        word[0]^=1
        b['matrix_hex']=word.hex()
        b['sha256']=digest(word+bytes.fromhex(b['cc1_hex']))
        parts[4]['table']=bytes(len(parts[4]['table']))
        parts[5]['icon_compact']=parts[0]['icon_compact']
    else:
        parts[0]['code']='TEST'
        for k in a7cr6.VIEW_KEYS:
            v=bytearray(parts[0][k])
            if kind=='padding':
                v[-1]^=255
            elif kind=='visible':
                v[:2]=b'\x0f\x00' if v[:2]!=b'\x0f\x00' else b'\xff\xff'
            else:
                v[:2]=b'\x00\x00' if kind=='transparent1' else b'\xf0\xff'
            parts[0][k]=bytes(v)
    raw=a7cr6.build(parts,format_version=7)
    return native_bin.build(raw,recipes,native_contract=2)


def verify():
    expected=contents()
    data=(FOLDER/(NAME+'.zip')).read_bytes()
    for payload in (data,build()):
        with ZipFile(BytesIO(payload)) as z:
            require(z.testzip() is None and z.namelist()==[NAME+'/'+k for k in sorted(expected)],
                    'Archive entries')
            for name,raw in expected.items():
                require(z.read(NAME+'/'+name)==raw,'Different archive entry '+name)
    hashes={k:digest(v) for k,v in expected.items() if k!='SHA256SUMS.txt'}
    require(expected['SHA256SUMS.txt'].decode('ascii').splitlines()==
            [hashes[k]+'  '+k for k in sorted(hashes)],'Checksum list')
    require(hashes['A7CR6.BIN']==ACTIVE and hashes['six-reset-r2.BIN']==NEUTRAL,'Reference BINs')
    html=expected['A7CR-2.60-traffic.html'].decode('utf-8')
    require(ACTIVE in html and html.count('<article ')==6 and html.count('<li ')==102
            and html.count('class="write"')==61 and html.count('type="radio"')==6
            and html.count(' checked')==1 and html.count('<tr>')==7
            and not re.search(r'(?i)(<script|https?://|\bsrc=|@[a-z]+@)',html),'Dashboard structure')
    for i in range(6):
        require(f'#s{i}:checked~.c{i}' in html and f'label for="s{i}"' in html and
                f'class="case c{i}"' in html,'Panel wiring')
    with TemporaryDirectory(prefix='r2-') as directory:
        folder=Path(directory)/'验证 空格 02'
        folder.mkdir()
        for k,v in expected.items():
            (folder/k).write_bytes(v)
        command=[sys.executable,'-I','-B','-S','-X','utf8',str(folder/'R2-review.pyz')]
        runs=0
        def call(*args,code=0,as_json=True):
            nonlocal runs
            p=subprocess.run(command+list(args)+(['--json'] if as_json else []),
                cwd=folder,text=True,encoding='utf-8',timeout=30,capture_output=True)
            require(p.returncode==code and not p.stderr,
                    f'Unexpected status {p.returncode} with {args!r} {p.stderr[:300]}')
            runs+=1
            if not as_json:
                require('2.70' in p.stdout,'Stop notice')
                return p.stdout
            result=json.loads(p.stdout)
            require(result['ok'] is (code==0) and result.get('physical_isp_ack') is False
                    and result.get('camera_io',False) is False and result.get('installable',False) is False,
                    'Scope or status')
            return result
        active='A7CR6.BIN'
        reset='six-reset-r2.BIN'
        for sample,ok in ((active,{'valid','pair','native'}),(reset,{'empty','valid'})):
            for rule in ('valid','pair','native','empty'):
                q=call('check',sample,'--expect',rule,code=int(rule not in ok))
                require(q['bin']['views']==24 and not q['bin']['authored_parameter21']
                        and not q['bin']['displayed_text_verified'] and len(q['bin']['slots'])==6,
                        'Unverified content claim')
        require('CLASSIC Neg.' in call('check',active,as_json=False),'Human output')
        require(call('check',active,'--compare',active)['changes']['changed_slots']==[],
                'Baseline comparison')
        require(call('check',reset,'--compare',active)['changes']['changed_slots']==list(range(1,7)),
                'Empty comparison')
        doc=native_bin.NativeBIN.parse(expected[active])
        invalid=[a7cr6.build(doc.legacy.to_slots(),format_version=6),doc.legacy.raw,
                 native_bin.build(doc.legacy.raw,[None]*6,native_contract=1),
                 native_bin.enable_profile21(doc.raw)[0],doc.raw[:-1],doc.raw+b'X',b'',
                 bytes([doc.raw[0]^1])+doc.raw[1:],doc.raw[:-1]+bytes([doc.raw[-1]^1])]
        sample='新 试验.BIN'
        for raw in invalid:
            (folder/sample).write_bytes(raw)
            require('error' in call('check',sample,code=1),'Rejected input')
        for bad in (sample,'不存在.BIN','.'):
            require('error' in call('check',active,'--compare',bad,code=1),'Bad reference')
        for effect in ('padding','visible','six'):
            (folder/sample).write_bytes(modified(doc,effect))
            change=call('check',sample,'--compare',active)['changes']
            row=change['slots'][0]
            if effect=='six':
                require([s['changed'] for s in change['slots']]==[
                    ['gamma'],['cc1'],['matrix'],['basis'],['mode','residual'],['compact']],
                    'Per-field comparison')
            elif effect=='padding':
                require(row['changed']==['code'] and row['nonvisual_only']==list(VIEWS)
                        and row['inspect_unchanged_views']==list(VIEWS),'Padding affects display')
                require('请目视确认' in call('check',sample,'--compare',active,as_json=False),
                        'Human warning')
            else:
                require(row['changed']==['code',*VIEWS] and not row['inspect_unchanged_views'],
                        'Visible changes')
        (folder/'透明 1.BIN').write_bytes(modified(doc,'transparent1'))
        (folder/sample).write_bytes(modified(doc,'transparent2'))
        change=call('check',sample,'--compare','透明 1.BIN')['changes']
        require(not change['changed_slots'] and change['slots'][0]['nonvisual_only']==list(VIEWS),
                'Transparent RGB affects display')
        report=call('traffic')
        require(report['source_bin']==ACTIVE and report['route']==1 and report['parameter']==21 and
                report['authored_parameter21'] is False and report['skip_authorized'] is False and
                [report['cases'][key]['total_bytes'] for key in
                 ('absent','stable','once','reset','every-loss','reset-edge')]==
                 [165240,55680,75504,75504,168552,140280],'Traffic evidence')
        require(ACTIVE in call('traffic',as_json=False),'Missing input identity')
        require(all(digest((folder/k).read_bytes())==digest(v) for k,v in expected.items()),
                'An input changed')
    return dict(revision=2,format=8,archive_sha256=digest(data),members=len(expected),
                commands=runs,invalid=len(invalid),offline=True,camera_io=False,installable=False)


if __name__=='__main__':
    print(json.dumps(verify(),indent=2,sort_keys=True))

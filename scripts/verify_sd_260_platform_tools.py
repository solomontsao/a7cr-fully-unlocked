"""Check the computer-only kit on native macOS and Windows; stdlib only."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.package_sd_260_platform import NAME,FOLDER,contents,build
from tools.native_recipe.receiver_budget import estimate

def run():
    if not __debug__:raise RuntimeError('Assertions must be enabled')
    package=FOLDER/(NAME+'.zip')
    expected=contents()
    with ZipFile(package) as z:
        assert z.namelist()==[NAME+'/'+n for n in sorted(expected)]
        for n,data in expected.items():assert z.read(NAME+'/'+n)==data,n
    from io import BytesIO
    with ZipFile(BytesIO(build())) as z:
        assert all(z.read(NAME+'/'+n)==v for n,v in expected.items())
    lines=expected['SHA256SUMS.txt'].decode('ascii').splitlines()
    assert len(lines)==len(expected)-1==9
    for line in lines:
        digest,n=line.split('  ',1)
        assert digest==sha256(expected[n]).hexdigest()
    checks=0
    with TemporaryDirectory(prefix='a7cr-r2-') as d:
        target=Path(d)/'离线 tools'
        target.mkdir()
        for n,data in expected.items():(target/n).write_bytes(data)
        def call(script,args=(),code=0):
            r=subprocess.run([sys.executable,'-I','-B','-S',str(target/script),*args],
                cwd=target,text=True,encoding='utf-8',capture_output=True,timeout=20)
            assert r.returncode==code,(script,args,r.returncode,r.stdout,r.stderr)
            assert not r.stderr or code
            return r.stdout
        for policy in ('off','observe','reserve','adaptive'):
            for scenario in ('stable','every-loss','once','alternating','cpu-stale'):
                result=json.loads(call('receiver_budget.py',('--policy',policy,'--scenario',scenario)))
                assert result==estimate(policy,scenario)
                assert not any(result[k] for k in ('camera_io','hardware_ack_verified','skip_authorized','device_enabled'))
                assert result['total_bytes']==sum(result[k] for k in
                    ('write_bytes','readback_bytes','query_reply_bytes','completion_bytes'))
                checks+=1
        for args in [('--sessions','0'),('--repeats','-1'),('--policy','invalid')]:
            call('receiver_budget.py',args,code=2)
            checks+=1
        for kind,name in [('manifest','plan.json'),('cpu','cpu.json'),('samples','samples.json')]:
            sample=call('isp_capture.py',('--example',kind))
            json.loads(sample)
            (target/name).write_bytes(sample.replace('\n','\r\n').encode('utf-8'))
            checks+=1
        result=json.loads(call('isp_capture.py',('--manifest','plan.json','--cpu','cpu.json','--samples','samples.json')))
        assert result['consistent'] and not result['hardware_latch_confirmed']
        checks+=1
        old=json.loads(call('isp_budget.py',('--demo',)))
        assert old['modeled_total_bytes']==83064 and not old['skip_authorized']
        checks+=1
    return dict(schema='a7cr-platform-tools-1',ok=True,platform=platform.system(),
        architecture=platform.machine(),python=platform.python_version(),
        package_sha256=sha256(package.read_bytes()).hexdigest(),
        files=len(expected),command_checks=checks,unicode_directory=True,
        crlf_inputs=True,contents_rebuilt=True,camera_io=False,
        dat_built=False,hardware_acceptance=False,skip_authorized=False)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    result=run()
    text=json.dumps(result,sort_keys=True,indent=2)+'\n'
    if args.output:
        with args.output.open('x',encoding='utf-8') as f:f.write(text)
    print(text,end='')


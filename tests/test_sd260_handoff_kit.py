"""Verify the portable R2 kit extracted into a directory containing spaces."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts.package_sd_260_handoff import NAME, FOLDER, UNALTERED, build, contents
from scripts.package_sd_260_stream import contents as previous

KIT=FOLDER/(NAME+'.zip')


def test_archive(record_property):
    expected=contents()
    old=previous()
    assert len(expected)==9 and len(UNALTERED)==6
    assert all(old[k]==expected[k] for k in UNALTERED)
    assert sha256(KIT.read_bytes()).hexdigest()=='8f699fe4c8d18f8d36b76f8365e503e7c839da06af55026400f15ae4ad1d1ddb'
    assert build()==build()
    with ZipFile(KIT) as z:
        assert not z.testzip()
        assert sorted(z.namelist())==sorted(NAME+'/'+k for k in expected)
        assert all(z.read(NAME+'/'+k)==value for k,value in expected.items())
        hashes={k:sha256(v).hexdigest() for k,v in expected.items() if k!='SHA256SUMS.txt'}
        assert expected['SHA256SUMS.txt']==''.join(
            f'{h}  {k}\n' for k,h in sorted(hashes.items())).encode('ascii')
    record_property('handoff_files',json.dumps(hashes,sort_keys=True))


@pytest.mark.parametrize('newline',['LF','CRLF'])
def test_cli(tmp_path,record_property,newline):
    directory=tmp_path/'新版 六槽'
    with ZipFile(KIT) as z:
        assert sorted(z.namelist())==sorted(NAME+'/'+k for k in contents())
        z.extractall(directory)
    work=directory/NAME
    def command(cmd,code=0):
        p=subprocess.run([sys.executable,'-I','-B','-S',*cmd],cwd=work,capture_output=True)
        assert p.returncode==code and not p.stderr
        return p.stdout
    demo=[]
    for lost in (0,25,26):
        row=json.loads(command(['isp_budget.py','--demo','--losses',str(lost)]))
        assert row['saves_bytes']==(lost<=25) and not row['skip_authorized']
        demo.append(row['modeled_total_bytes'])
    assert demo==[83064,164064,167304]
    args=[]
    for role,name in [('manifest','plan.json'),('cpu','cpu.json'),('samples','samples.json')]:
        raw=command(['isp_capture.py','--example',role]).decode('ascii').replace('\r\n','\n')
        (work/name).write_bytes(raw.replace('\n','\r\n' if newline=='CRLF' else '\n').encode())
        args+=['--'+role,name]
    assert json.loads(command(['isp_capture.py',*args]))['consistent']
    row=json.loads(command(['isp_budget.py',*args]))
    assert row['required_uploads']==4 and row['modeled_total_bytes']==13168
    assert not row['saves_bytes'] and not row['skip_authorized']
    path=work/'cpu.json'
    doc=json.loads(path.read_bytes())
    doc['requests'][2]['completed_ticket']-=1
    path.write_text(json.dumps(doc))
    assert not json.loads(command(['isp_budget.py',*args],1))['ok']
    assert not json.loads(command(['isp_budget.py','--demo','--losses','-1'],2))['ok']
    record_property('handoff_cli',json.dumps(dict(newline=newline,demo=demo,
        three_files=row['modeled_total_bytes'],stale_rejected=True),sort_keys=True))

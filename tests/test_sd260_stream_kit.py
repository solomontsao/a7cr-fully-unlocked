"""Check portable contents, examples, status codes and UTF-8 input on disk."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts.check_sd_260 import inspect_bin
from scripts.package_sd_260_stream import build, contents, NAME, FOLDER, ROOT

ZIP = FOLDER/(NAME+'.zip')
PUBLISHED = '6787e9d3af29591761f26abc3d77b9b615dcd977d0de7cb3b4c459dd24b8cb17'


def payloads():
    table = contents()
    table.pop('SHA256SUMS.txt')
    with ZipFile(ZIP) as z:
        assert not z.testzip()
        assert sorted(z.namelist()) == sorted(NAME+'/'+n for n in [*table,'SHA256SUMS.txt'])
        manifest = z.read(NAME+'/SHA256SUMS.txt').decode('ascii').splitlines()
        assert len(manifest)==len(table)==7
        files={}
        for row in manifest:
            digest,name=row.split('  ')
            assert name in table and name not in files
            data=z.read(NAME+'/'+name)
            assert sha256(data).hexdigest()==digest and data==table[name]
            if name=='README.md':
                src=FOLDER/'R2-guide.zh-CN.md'
            elif name.endswith('.py'):
                src=ROOT/'tools/native_recipe'/name
            elif name.endswith('.html'):
                src=ROOT/'docs/tools'/name
            else:
                src=FOLDER/name
            assert data==src.read_bytes()
            files[name]=data
    return files


def test_standalone_archive(tmp_path,record_property):
    assert sha256(ZIP.read_bytes()).hexdigest()==PUBLISHED
    files=payloads()
    assert inspect_bin(files['A7CR6.BIN'])['all_native']
    assert inspect_bin(files['six-reset-r2.BIN'])['full_reset']
    # DEFLATE streams can differ by zlib version. Compare two builds locally.
    a=build()
    assert a==build()
    output=tmp_path/'comparison.zip'
    cmd=[sys.executable,'-I','-B','-S',str(ROOT/'scripts/package_sd_260_stream.py'),
         '--output',str(output)]
    subprocess.run(cmd,check=True,capture_output=True)
    assert output.read_bytes()==a
    assert subprocess.run(cmd,capture_output=True).returncode!=0 and output.read_bytes()==a
    record_property('kit_files',json.dumps({name:sha256(v).hexdigest()
                                           for name,v in files.items()},sort_keys=True))


@pytest.mark.parametrize('style', ['lf','crlf'])
def test_extracted_three_file_example(tmp_path,style,record_property):
    work=tmp_path/'A7CR 六槽'
    work.mkdir()
    program=work/'isp_capture.py'
    program.write_bytes(payloads()[program.name])
    cmd=[sys.executable,'-I','-B','-S',str(program)]
    role_args=[]
    for role,name in [('manifest','plan.json'),('cpu','cpu.json'),('samples','samples.json')]:
        raw=subprocess.run(cmd+['--example',role],check=True,capture_output=True,cwd=work).stdout
        data=raw.decode('ascii').replace('\r\n','\n')
        if style=='crlf':
            data=data.replace('\n','\r\n')
        (work/name).write_bytes(data.encode('ascii'))
        role_args.extend(['--'+role,name])
    def run():
        c=subprocess.run(cmd+role_args,capture_output=True,cwd=work)
        assert not c.stderr
        return c.returncode,json.loads(c.stdout)
    rc,ok=run()
    assert rc==0 and ok['consistent'] and ok['source']=='peripheral_model'
    assert (ok['transfers'],ok['frames'],ok['resets'],ok['channels'])==(4,2,1,[0,2])
    assert ok['bytes_compared']==6480 and not ok['hardware_latch_confirmed']
    record_property('capture_cli',json.dumps(ok,sort_keys=True))
    cpu=work/'cpu.json'
    doc=json.loads(cpu.read_bytes())
    doc['requests'][2]['completed_ticket']-=1
    cpu.write_text(json.dumps(doc),encoding='utf-8')
    rc,bad=run()
    assert rc==1 and not bad['consistent'] and 'stale' in bad['error']
    assert not bad['hardware_acceptance'] and not bad['cpu_receipt_reuse']

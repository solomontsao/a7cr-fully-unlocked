"""Exercise the exact offline kit with isolated Python and temporary local folders."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.package_sd_260_firstframe import contents, NAME, FOLDER
from tools.native_recipe.continuity_review import review


def require(ok, message):
    if not ok:
        raise ValueError(message)


def audit(path):
    expected = contents()
    members = {NAME+'/'+k:v for k,v in expected.items()}
    with ZipFile(BytesIO(path.read_bytes())) as archive:
        require(len(archive.infolist()) == len(members), 'Unexpected or repeated files')
        require(archive.namelist() == sorted(members), 'Unexpected archive entries')
        for info in archive.infolist():
            require(info.file_size == len(members[info.filename]) and
                    info.external_attr >> 16 == 0o100644 and
                    archive.read(info) == members[info.filename], 'Content mismatch '+info.filename)
    sums = expected['SHA256SUMS.txt'].decode('ascii').splitlines()
    files = sorted(set(expected)-{'SHA256SUMS.txt'})
    require(sums == [sha256(expected[k]).hexdigest()+'  '+k for k in files], 'Bad digest inventory')
    return expected


def verify(path):
    package = audit(path)
    with TemporaryDirectory(prefix='R2 local ') as tmp:
        work = Path(tmp)/'六槽 test'
        work.mkdir()
        for member, raw in package.items():
            dest = work / member
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw)
        python = [sys.executable, '-I','-B','-S','-X','utf8']
        def execute(*arguments, fail=False, script='prepare-r2.pyz'):
            proc = subprocess.run([*python,script,*arguments],cwd=work,
                                  capture_output=True,timeout=120)
            if fail:
                require(proc.returncode == 1 and b'Traceback' not in proc.stderr and
                        not proc.stdout, 'Invalid input accepted or unhandled failure')
                return None
            require(proc.returncode == 0,proc.stderr.decode('utf-8','replace')[-500:])
            data = json.loads(proc.stdout)
            require(data['checks_passed'] and data['format_version']==8 and
                    data['native_contract']==2 and data['views']==24 and
                    not data['camera_io'] and not data['install_authorized'], 'Bad readiness status')
            return data
        names = ('set-01','set-02','set-reset','set-restored')
        source = 'input/six-slot-r2.a7crproject'
        cases = [
            (source, []),
            (names[0]+'/Project.a7crproject', ['--slot','5=set-01/Slots/slot-03.json','--strength','5=75']),
            (names[0]+'/Project.a7crproject', ['--reset-all']),
            (names[2]+'/Project.a7crproject', ['--full-strength']),
        ]
        digests = []
        current = []
        for k,(project, options) in zip(names,cases,strict=True):
            written = execute('--project',project,*options,'--output',k)
            require(written == execute('--verify',k),'read-after-write discrepancy')
            raw = (work/k/'A7CR6.BIN').read_bytes()
            overview = review(raw)
            require(overview['sha256'] == written['sha256'] == sha256(raw).hexdigest() and
                    overview['active_mask'] == (0 if k=='set-reset' else 63) and
                    overview['full_reset'] == (k=='set-reset'), 'R2 encoding mismatch')
            current.append(overview)
            digests.append(written['sha256'])
            if k != 'set-02':
                expected = 'input/'+('six-reset-r2.BIN' if k=='set-reset' else 'A7CR6.BIN')
                require(raw == package[expected],'example changed')
        require(digests[1]=='2e61d877841510a21856e12ad9cb864beee3f2bfeda1133e52fdc3e128d2600c',
                'Slot transfer differs')
        for row in current[1:]:
            for x,y in zip(current[0]['slots'],row['slots'],strict=True):
                for field in ('name','code','raster_sha256'):
                    require(x[field]==y[field],'Lost name or icon')
        execute('--project',source,'--output',names[0],fail=True)
        execute('--project',source,'--output','third','--strength','1=101',fail=True)
        require(not (work/'third').exists(),'Invalid import persisted')
        # A valid BIN can still belong to the wrong project.
        body = work/names[0]/'A7CR6.BIN'
        body.write_bytes((work/names[1]/'A7CR6.BIN').read_bytes())
        execute('--verify',names[0],fail=True)
        body.write_bytes(package['input/A7CR6.BIN'])
        require(execute('--verify',names[0])['sha256']==digests[0],'restored file')
        for revision in (0,1,3):
            wrong = bytearray(body.read_bytes())
            wrong[48:52] = revision.to_bytes(4,'little')
            body.write_bytes(wrong)
            execute('--verify',names[0],fail=True)
        return dict(members=len(package), examples=dict(zip(names,digests,strict=True)),
                    rejected=6, photos=24, format=8, revision=2, camera_io=False, installable=False)


if __name__ == '__main__':
    print(json.dumps(verify(FOLDER/(NAME+'.zip')),indent=2))

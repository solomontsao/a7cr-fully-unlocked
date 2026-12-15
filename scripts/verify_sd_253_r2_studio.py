"""Use BIN Studio 1.1.0-rc3's packaged CLI to read and export the R2 examples."""
from contextlib import contextmanager
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.check_sd_253_r2 import inspect_bin

EXAMPLES = ROOT/'docs/examples/sd253-r2'
APP = 'A7CR BIN Studio'
RELEASE = 'https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/bin-studio-v1.1.0-rc3/'
ASSETS = {
    ('Darwin','arm64'): ('A7CR-BIN-Studio-1.1.0-rc3-macOS-arm64.dmg',
                         65568506, 'adfb414c3ebd81b2437c86106e411de1a2166550bd89346ce4d3f8364d5cfe36'),
    ('Windows','amd64'): ('A7CR-BIN-Studio-1.1.0-rc3-Windows-x64-portable.zip',
                          94418706, '818995ae9263200d75342091b96df3e5598962ec3cd34ea4974757a1e5f45980'),
}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(path):
    with path.open('rb') as fd:
        return hashlib.file_digest(fd, 'sha256').hexdigest()


@contextmanager
def executable(package, scratch):
    if sys.platform == 'darwin':
        mount = scratch/'volume'
        subprocess.run(['/usr/bin/hdiutil','verify',package],check=True,timeout=300,
                       stdout=subprocess.DEVNULL)
        subprocess.run(['/usr/bin/hdiutil','attach','-readonly','-nobrowse','-noautoopen',
                        '-mountpoint',mount,package],check=True,timeout=120,stdout=subprocess.DEVNULL)
        try:
            app = mount/(APP+'.app')
            subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',app],
                           check=True,timeout=120)
            yield app/'Contents/MacOS'/APP
        finally:
            subprocess.run(['/usr/bin/hdiutil','detach',mount],check=True,timeout=120)
    else:
        with ZipFile(package) as archive:
            archive.extractall(scratch/'portable')
        yield scratch/'portable'/APP/(APP+'.exe')


def verify(temp, package):
    target = (platform.system(), platform.machine().lower())
    require(target in ASSETS, 'Run on an Apple Silicon Mac or x64 Windows')
    name, length, digest = ASSETS[target]
    if package is None:
        package = temp/name
        with urlopen(RELEASE+name, timeout=180) as response, package.open('xb') as f:
            while data := response.read(1<<20):
                require(f.tell()+len(data)<=length, 'Unexpected asset size')
                f.write(data)
    else:
        package = package.resolve()
    require(package.is_file() and package.stat().st_size==length and sha(package)==digest,
            'Expected the unchanged RC3 DMG or portable ZIP')
    project = EXAMPLES/'six-slot-r2.a7crproject'
    original = sha(project)
    require(original=='78867557a8b62797f0bb206bef1c254072d4e722bcf29c4e2f177cc413a3ec8a',
            'Project differs from the reviewed example')
    results, operations = [], []
    out = temp/'六槽 R2'
    out.mkdir()
    with executable(package, temp) as exe:
        def run(*args):
            operations.append(args[0])
            p = subprocess.run([str(exe), '--cli', *map(str,args)], cwd=out,
                               timeout=120, capture_output=True)
            require(p.returncode==0, f'RC3 {args[0]} exited with {p.returncode}')
        def export(source, label, sample):
            name = out/(label+'.BIN')
            run('export', source, '--format', 8, '--output', name)
            run('inspect', name)
            info = inspect_bin(name.read_bytes())
            require(name.read_bytes()==(EXAMPLES/sample).read_bytes(), 'Packaged export differs')
            results.append(dict(step=label,sha256=info['sha256'], native_contract=info['native_contract'],
                                active_mask=info['active_mask'], full_reset=info['full_reset']))
        run('inspect', project)
        export(project, 'original', 'A7CR6.BIN')
        source = project
        for strength in (0,100):
            for slot in range(1,7):
                dest = out/f'{strength}-{slot}.a7crproject'
                run('strength', source, '--slot',slot,'--percent',strength,'--output',dest)
                source = dest
            export(source, 'restore' if strength else 'reset',
                   'A7CR6.BIN' if strength else 'six-reset-r2.BIN')
    require(sha(project)==original and [x['active_mask'] for x in results]==[63,0,63]
            and results[1]['full_reset'], 'Input or export state differs')
    return dict(schema='a7cr-sd253-r2-packaged-cli/1', passed=True, host=target[0], machine=target[1],
                asset=name, asset_sha256=digest, project_sha256=original, exports=results,
                operations=len(operations), cli=True, gui=False, camera_io=False, dat_built=False,
                installable=False, studio='1.1.0-rc3')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--package', type=Path, help='Local, unmodified RC3 DMG or portable ZIP')
    group.add_argument('--download', action='store_true', help='Download the pinned release from GitHub')
    parser.add_argument('--output', required=True, type=Path, help='New report file')
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error('Choose a new report path')
    with tempfile.TemporaryDirectory() as scratch:
        report = verify(Path(scratch), args.package)
    with args.output.open('x',encoding='utf-8',newline='\n') as f:
        json.dump(report, f, indent=2)
        f.write('\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()

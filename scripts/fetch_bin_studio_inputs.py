"""Fetch only the pinned NSIS build compiler. No firmware, drivers or camera access."""
from pathlib import Path, PurePosixPath
import argparse
import subprocess
import sys
import zipfile
from bin_studio_release import digest, require

NSIS_SHA256 = 'ba63dffc4410ee89193e1cb5a41989991bd77c61068da17e3156d136b7b0b3d8'
URLS = ('https://downloads.sourceforge.net/project/nsis/NSIS%203/3.13/nsis-3.13.zip',
        'https://twds.dl.sourceforge.net/project/nsis/NSIS%203/3.13/nsis-3.13.zip')


def fetch(output):
    require(sys.platform == 'win32', 'NSIS compiler is needed only for the Windows build')
    output = Path(output).resolve(); output.mkdir(parents=True, exist_ok=False)
    archive = output / 'nsis-3.13.zip'
    for url in URLS:
        done = subprocess.run(['curl.exe', '--fail', '--location', '--silent', '--show-error',
                               '--retry', '2', '--connect-timeout', '20', '--max-time', '120',
                               '--output', str(archive), url])
        if done.returncode == 0 and digest(archive) == NSIS_SHA256: break
    else: raise RuntimeError('No official mirror supplied the exact pinned NSIS archive')
    with zipfile.ZipFile(archive) as z:
        require(z.testzip() is None, 'NSIS ZIP CRC failed')
        names = z.namelist(); require(len(names) == len(set(names)), 'Duplicate NSIS archive entry')
        for entry in z.infolist():
            path = PurePosixPath(entry.filename)
            require(not path.is_absolute() and '..' not in path.parts and '\\' not in entry.filename
                    and path.parts[0] == 'nsis-3.13' and not (entry.external_attr >> 16 & 0o170000) == 0o120000,
                    'Invalid NSIS archive entry')
        z.extractall(output)
    require((output/'nsis-3.13/makensis.exe').is_file(), 'NSIS executable missing')
    print('Pinned NSIS 3.13 verified; no firmware or driver was downloaded.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--output',required=True,type=Path)
    fetch(parser.parse_args().output)

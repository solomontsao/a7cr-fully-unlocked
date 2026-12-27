"""Build the computer-only v8 revision 2 kit with no camera inputs or network."""

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import package_sd_260_continuity as previous

NAME = 'A7CR-2.60-R2-firstframe'
PAPER = ROOT / 'docs/validation/sd260-firstframe'
FOLDER = ROOT / 'docs/examples/sd260'
ORIGINAL = 'f3339c1cfb705b4cddc56f505e81eba43d0846db97bc0aef6f2ec17d56858476'
PREPARER = ('bin_studio/__init__.py', 'bin_studio/project.py', 'bin_studio/icons.py',
            'bin_studio/native.py', 'scripts/prepare_sd_260_r2.py')
BOOTSTRAP = b"""from scripts.prepare_sd_260_r2 import main
raise SystemExit(main())
"""


def inherited():
    blob = (FOLDER / (previous.NAME+'.zip')).read_bytes()
    if sha256(blob).hexdigest() != ORIGINAL:
        raise ValueError('Expected the verified continuity ZIP')
    with ZipFile(BytesIO(blob)) as archive:
        return {n:archive.read(previous.NAME+'/'+n)
                for n in (*previous.UNCHANGED,'R2-review.pyz')}


def prep():
    # Reuse the earlier reviewed package's zip-safe resource binder, not
    # an editable working copy of the recipe basis or the project.
    old = inherited()['R2-review.pyz']
    with ZipFile(BytesIO(old)) as z:
        keep = set(previous.SOURCES) | {'tools/__init__.py','scripts/__init__.py'}
        files = {name:z.read(name) for name in keep}
    for name in previous.SOURCES:
        if name != 'tools/native_recipe/schema.py' and files[name] != (ROOT/name).read_bytes():
            raise ValueError('Unexpected core input '+name)
    files.update({name:(ROOT / name).read_bytes() for name in PREPARER})
    files['__main__.py'] = BOOTSTRAP
    return previous.archive(files)


def kit_page(file):
    """The two links live in separate folders in git and beside the guide in the kit."""
    page=(FOLDER/file).read_bytes()
    for link in (b'../../validation/sd260-firstframe/prepare.zh-CN.md',
                 b'../../tools/A7CR-2.60-check.html'):
        if page.count(link)!=1 or not (FOLDER/link.decode('ascii')).is_file():
            raise ValueError('Missing source link in '+file)
        page=page.replace(link,link.rsplit(b'/',1)[1])
    return page


def contents():
    original = inherited()
    result = {'prepare-r2.pyz':prep(), 'README.md':kit_page('R2-firstframe.zh-CN.md'),
              'prepare.zh-CN.md':(PAPER/'prepare.zh-CN.md').read_bytes(),
              'Start-R2.html':kit_page('Start-R2.html'),
              'evidence.html':(FOLDER/'evidence.html').read_bytes()}
    for name, body in original.items():
        result[('input/' if name.endswith(('.a7crproject','.BIN')) else '')+name] = body
    result['SHA256SUMS.txt'] = ''.join(
        sha256(raw).hexdigest()+'  '+file+'\n' for file,raw in sorted(result.items())
    ).encode('ascii')
    return result


def build():
    return previous.archive({NAME+'/'+k:v for k,v in contents().items()}, ZIP_DEFLATED)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--output', type=Path, required=True, help='New local ZIP path')
    args = cli.parse_args()
    blob = build()
    with args.output.open('xb') as fp:
        fp.write(blob)
    print(sha256(blob).hexdigest())


if __name__ == '__main__':
    main()

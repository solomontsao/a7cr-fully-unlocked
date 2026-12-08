"""Portable NSIS manifest contracts; actual install/uninstall runs in Windows CI."""
from collections import Counter
from pathlib import Path, PureWindowsPath
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_windows import write_nsis_manifests


def quoted_value(argument):
    assert argument.startswith('"') and argument.endswith('"'), argument
    # Decode NSIS string escapes independently of the generator.
    return argument[1:-1].replace(r'$\"', '"').replace('$$', '$')


def destination(argument):
    value = quoted_value(argument)
    assert value == '$INSTDIR' or value.startswith('$INSTDIR\\'), value
    relative = PureWindowsPath(value[len('$INSTDIR'):].lstrip('\\'))
    assert not relative.is_absolute() and '..' not in relative.parts
    return Path(*relative.parts)


def statements(path):
    assert path.read_bytes().startswith(b'\xef\xbb\xbf')
    for raw in path.read_text(encoding='utf-8-sig').splitlines():
        line = raw.strip()
        if line and not line.startswith(';'):
            command, argument = line.split(maxsplit=1)
            yield command, argument


def read_install_manifest(path):
    """Read the emitted source→destination contract, not NSIS recursion rules."""
    output = None
    compression = 'auto'
    files, directories = [], []
    for command, argument in statements(path):
        if command == 'CreateDirectory':
            directories.append(destination(argument))
        elif command == 'SetOutPath':
            output = destination(argument)
        elif command == 'SetCompress':
            assert argument in ('off', 'auto')
            compression = argument
        elif command == 'File':
            assert output is not None
            source = Path(quoted_value(argument))
            assert source.is_absolute() and source.is_file()
            files.append((source, output / source.name, compression))
        else:
            pytest.fail('Unexpected installer command: ' + command)
    assert compression == 'auto', 'Compression must be restored after the DAT'
    return files, directories


@pytest.fixture
def package(tmp_path):
    app = tmp_path / 'App source $literal 目录'
    names = [
        'A7CR Firmware Studio.exe', 'PACKAGE-MANIFEST.json',
        'firmware/BODYDATA-2.01.DAT', 'firmware/other.txt',
        'docs/firmware/2.30/validation.json',
        'docs/nested/firmware/BODYDATA-2.01.DAT',
        'docs/BODYDATA-2.01.DAT', 'notes/firmware',
        'docs/说明 $INSTDIR.txt', 'LICENSE',
    ]
    for name in names:
        path = app / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('fixture: ' + name).encode('utf-8'))
    (app / 'docs/empty firmware').mkdir()
    scratch = tmp_path / 'manifests'
    scratch.mkdir()
    return app, scratch


def test_installer_includes_every_file_and_only_root_dat_is_uncompressed(package):
    app, scratch = package
    installation, _ = write_nsis_manifests(app, scratch)
    files, directories = read_install_manifest(installation)
    expected = {path.relative_to(app): path.read_bytes()
                for path in app.rglob('*') if path.is_file()}
    actual = {target: source.read_bytes() for source, target, _ in files}
    assert actual == expected
    assert Counter(target for _, target, _ in files) == Counter(expected.keys())
    assert Path('docs/firmware/2.30/validation.json') in actual
    assert Path('notes/firmware') in actual
    uncompressed = [target for _, target, mode in files if mode == 'off']
    assert uncompressed == [Path('firmware/BODYDATA-2.01.DAT')]
    assert set(directories) == {path.relative_to(app) for path in app.rglob('*') if path.is_dir()}


def test_uninstaller_matches_install_files_and_preserves_added_user_file(package, tmp_path):
    app, scratch = package
    installation, deletion = write_nsis_manifests(app, scratch)
    files, directories = read_install_manifest(installation)
    target = tmp_path / 'Installed application'
    for directory in directories:
        (target / directory).mkdir(parents=True, exist_ok=True)
    for source, relative, _ in files:
        (target / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target / relative)
    user_file = target / 'docs/firmware/user-note.txt'
    user_file.write_text('Keep my note.', encoding='utf-8')
    deleted, removed_dirs = [], []
    for command, argument in statements(deletion):
        relative = destination(argument)
        if command == 'Delete':
            deleted.append(relative)
            (target / relative).unlink()
        elif command == 'RMDir':
            removed_dirs.append(relative)
            try:
                (target / relative).rmdir()
            except OSError:
                pass  # NSIS non-recursive RMDir preserves non-empty directories.
        else:
            pytest.fail('Unexpected uninstaller command: ' + command)
    assert Counter(deleted) == Counter(relative for _, relative, _ in files)
    assert set(removed_dirs) == set(directories)
    for child in removed_dirs:
        for parent in child.parents:
            if parent in removed_dirs:
                assert removed_dirs.index(child) < removed_dirs.index(parent)
    assert user_file.read_text(encoding='utf-8') == 'Keep my note.'
    assert not any((target / relative).exists() for _, relative, _ in files)


def test_nested_dat_cannot_substitute_for_missing_root_official_dat(package):
    app, scratch = package
    (app / 'firmware/BODYDATA-2.01.DAT').unlink()
    assert (app / 'docs/nested/firmware/BODYDATA-2.01.DAT').is_file()
    with pytest.raises(ValueError, match='Official DAT'):
        write_nsis_manifests(app, scratch)
    assert not list(scratch.iterdir())


@pytest.mark.parametrize('directory', [False, True])
def test_installer_rejects_file_and_directory_symlinks(package, directory):
    app, scratch = package
    original = app / ('docs' if directory else 'LICENSE')
    link = app / ('linked-directory' if directory else 'linked-file')
    try:
        link.symlink_to(original, target_is_directory=directory)
    except OSError as error:
        if sys.platform == 'win32' and getattr(error, 'winerror', None) == 1314:
            pytest.skip('Windows account lacks symbolic-link privilege')
        raise
    with pytest.raises(ValueError, match='symlink'):
        write_nsis_manifests(app, scratch)
    assert not list(scratch.iterdir())

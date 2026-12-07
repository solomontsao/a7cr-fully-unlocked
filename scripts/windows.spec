# Build on Windows with x64 CPython. Three entry points share one runtime.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH).parent
paths = [str(root / p) for p in ('engine', 'engine/transport', 'engine/transport/vendor', 'engine/vendor', 'ui')]
usb_data, usb_binaries, usb_hidden = collect_all('libusb_package')
shared = dict(pathex=paths, hookspath=[], runtime_hooks=[], excludes=[], noarchive=False)
engine = Analysis([str(root / 'engine/main.py')],
    binaries=usb_binaries, datas=[(str(root / 'assets'), 'assets')] + usb_data,
    hiddenimports=usb_hidden + ['read_backup', 'p3_updater_write', 'inspect_sources', 'usb.backend.libusb1'], **shared)
gui = Analysis([str(root / 'ui/windows_app.py')], binaries=[],
    datas=[(str(root / 'ui/AppIcon.ico'), '.')], hiddenimports=[], **shared)
runner = Analysis([str(root / 'ui/windows_jobs.py')], binaries=[], datas=[], hiddenimports=[], **shared)
icon = str(root / 'ui/AppIcon.ico') if (root / 'ui/AppIcon.ico').exists() else None
version = str(root / 'scripts/windows-version.txt')
engine_exe = EXE(PYZ(engine.pure), engine.scripts, [], exclude_binaries=True,
    name='A7CR Engine', console=True, debug=False, strip=False, upx=False, icon=icon, version=version)
gui_exe = EXE(PYZ(gui.pure), gui.scripts, [], exclude_binaries=True,
    name='A7CR Firmware Studio', console=False, debug=False, strip=False, upx=False, icon=icon, version=version)
runner_exe = EXE(PYZ(runner.pure), runner.scripts, [], exclude_binaries=True,
    name='A7CR Task Runner', console=True, debug=False, strip=False, upx=False, icon=icon, version=version)
COLLECT(engine_exe, gui_exe, runner_exe, engine.binaries, engine.datas, gui.binaries, gui.datas,
    runner.binaries, runner.datas, strip=False, upx=False, name='A7CR Firmware Studio')

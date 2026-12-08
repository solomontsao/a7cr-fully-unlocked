# A7CR BIN Studio dependency and source notices

The new application code is under `bin_studio/LICENSE.txt` (MIT), within the scope stated there. Colour conversion adaptations
retain their separate upstream MIT notice in `bin_studio/conversion/NOTICE.md` and
`LICENSE-UPSTREAM.txt`. The bundled example BIN is documented in `bin_studio/assets/README.md`.

This distribution dynamically links to the unmodified Qt/PySide wheel libraries.
The LGPLv3 and GPL texts, applicable Qt exception terms, and other upstream license
texts are provided in `Qt6-LICENSES.txt` and `PySide6-LICENSES.txt`; this collection
includes licenses for modules that are not used by this application. It does not
relicense every included component under every listed license.

- PySide6-Essentials and shiboken6 **6.12.1**:
  https://pypi.org/project/PySide6-Essentials/6.12.1/
  https://pypi.org/project/shiboken6/6.12.1/
  https://github.com/pyside/pyside-setup/tree/v6.12.1
- Qt **6.12.1** corresponding sources:
  https://github.com/qt/qtbase/tree/v6.12.1
  https://github.com/qt/qtimageformats/tree/v6.12.1
  https://github.com/qt/qtsvg/tree/v6.12.1
  https://download.qt.io/archive/qt/6.12/6.12.1/
- CPython **3.12.10**, used in the native release CI:
  https://github.com/python/cpython/tree/v3.12.10
  `Python-3.12-LICENSE.txt` is the unchanged license from that release.

`Qt6-SOURCES.json` records the license paths, Git blobs and SHA256s for exact
v6.12.1 upstream license collections. `Qt6-THIRD-PARTY-ATTRIBUTIONS.json` contains
the full QtBase/QtImageFormats attribution inventory, including copyright
statements, component versions and source links. `Qt6-THIRD-PARTY-LICENSES.txt`
contains every referenced LicenseFile text. This is a superset: build-only,
other-platform and optional components may not occur in a particular package.
QtSvg has no additional qt_attribution.json in the corresponding source tag.

The build copies the installed NumPy 2.5.5, SciPy 1.18.1, Pillow 13.0.0 and
PyInstaller 6.22.3 license files from their exact distributions, including bundled
BLAS and other library notices, into `licenses/<distribution>/`. Their versions
and copied notice paths are recorded in `licenses/DEPENDENCIES.json`.
The Windows installer also includes the NSIS 3.13 COPYING notice.
PyInstaller's bootloader exception applies as stated in its included license.

Qt/PySide library files remain dynamically linked. Users retain the applicable
rights to modify, replace, debug and relink the libraries. The corresponding
application source and build instructions are provided in the source ZIP and
`docs/BIN-STUDIO-BUILD.zh-CN.md`. A modified macOS bundle must be signed again
(for example, by rebuilding with the provided ad-hoc-signing recipe); changing
library files invalidates its existing code signature. This app has no mechanism
that prohibits library replacement or reverse engineering for debugging such
modifications. No user profile, DCP/CUBE source file, or photograph is included
in the release apart from explicitly labelled original synthetic examples.

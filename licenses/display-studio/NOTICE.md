# A7CR Display Studio dependency and source notices

The independently implemented application and display research code are covered
by `display_studio/LICENSE.txt` (MIT), within the scope stated there. The shared
build and release helper retains the separate MIT notice from
`bin_studio/LICENSE.txt`. Third-party libraries, existing repository code and
firmware-derived evidence retain their own licenses and provenance. These
application notices do not license Sony firmware, the upstream Android APK or
the new code in a7c2-tools pull request #123; Display Studio does not include code
copied from that pull request.

This distribution dynamically links to unmodified **Qt / PySide / Shiboken
6.10.2** wheel libraries. The LGPLv3, GPL, Qt exception and other upstream license
texts are included in `Qt6-LICENSES.txt` and `PySide6-LICENSES.txt`. The collected
texts provide the upstream terms for the indicated source files; they do not
relicense every component under every listed license. The wheel metadata declares
`LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only` for PySide6-Essentials and shiboken6.

## Corresponding source and release identity

- PySide6-Essentials and shiboken6 **6.10.2**:
  [PySide6-Essentials release](https://pypi.org/project/PySide6-Essentials/6.10.2/),
  [shiboken6 release](https://pypi.org/project/shiboken6/6.10.2/),
  [fixed PySide source](https://github.com/pyside/pyside-setup/tree/057cda38d369d042c59fd48544398cb917540718),
  [official complete source archive](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.2-src/pyside-setup-everywhere-src-6.10.2.tar.xz).
- Qt **6.10.2**:
  [fixed QtBase source](https://github.com/qt/qtbase/tree/000d6c62f7880bb8d3054724e8da0b8ae244130e),
  [fixed QtImageFormats source](https://github.com/qt/qtimageformats/tree/076fb82c55321e42beeae62d9e3ca8c4bb71439c),
  [fixed QtSvg source](https://github.com/qt/qtsvg/tree/b925029db51aff0b17a48f5939cb83c27932d0cb),
  [official source archives](https://download.qt.io/official_releases/qt/6.10/6.10.2/submodules/).
- CPython **3.12.10**, pinned in the native release workflow:
  [corresponding source](https://github.com/python/cpython/tree/v3.12.10).
  `Python-3.12-LICENSE.txt` is the unchanged license from that release. Other
  source builds must retain the license and provenance of their actual runtime.

`Qt6-SOURCES.json` records the four v6.10.2 tag objects, exact commits, official
source archive checksums and all 196 included source file identities. Their
contents were compared with the Git blobs from the corresponding fixed commits.
Each concatenated license payload has a byte offset, length and SHA-256 so it can
be checked independently. The official source archives were also checked against
their published SHA-256 files.

`PySide6-THIRD-PARTY-ATTRIBUTIONS.json` and
`Qt6-THIRD-PARTY-ATTRIBUTIONS.json` preserve the original upstream attribution
text, copyright statements, versions and source links. The accompanying
`*-THIRD-PARTY-LICENSES.txt` collections contain referenced license texts that are
not already in the generic license collections. The inventory covers two PySide
runtime attribution files and 78 QtBase / QtImageFormats / QtSvg attribution
files, including QtSvg's separate attribution. It is a source-level superset:
optional, build-only and other-platform components may not be present in a
particular installed package. Three PySide example attribution files are
explicitly excluded; this application does not ship those examples. Five upstream
attribution files contain literal control characters inside JSON strings; their
exact original text is retained and the parsing exception is recorded per file.

Shiboken contains Python 3.7-derived buffer and signature support. Its two runtime
attributions, referenced source/license texts and the separate
`COPYING.libshiboken` are preserved here. Those notices concern embedded source
fragments, and do not change the application's CPython 3.12 runtime version.

`WHEEL-PROVENANCE.json` binds the actual inspected macOS wheels to the PyPI
release checksums and records verification of every hashed wheel RECORD entry.
Those two wheels contain no separate license-named files; the corresponding
source notices above are therefore supplied explicitly. Windows wheel entries
in that file are published PyPI references, clearly marked as not locally
inspected at the time this source notice was prepared. Final platform package
validation records the actual installed distributions. A wheel filename or tag
is not evidence of a binary's minimum macOS version; this product targets
macOS 15 or later based on inspection of its actual native libraries.

## Other bundled dependencies and library replacement

The build copies the installed NumPy **2.5.5**, SciPy **1.18.1**, Pillow **13.0.0**
and PyInstaller **6.22.3** license files from their exact distributions, including
bundled BLAS and other library notices, into `licenses/<distribution>/`. Versions
and copied notice paths are recorded in `licenses/DEPENDENCIES.json`. The Windows
installer also includes the NSIS **3.13** COPYING notice. PyInstaller's bootloader
exception applies as stated in its included license. Build-only dependencies
remain listed in the locked requirements and retain their upstream terms.

Qt/PySide library files remain dynamically linked. Users retain the applicable
rights to modify, replace, debug and relink those libraries. Corresponding
application source and build instructions are provided in the source ZIP and
`docs/DISPLAY-STUDIO-BUILD.zh-CN.md`. A modified macOS bundle must be signed again
(for example, with the documented ad-hoc build); changing library files
invalidates the existing signature. The application does not prohibit library
replacement or reverse engineering for debugging such modifications. The
included examples and validation measurements are labelled synthetic; they do
not establish physical camera display calibration.

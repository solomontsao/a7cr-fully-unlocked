# Display Studio source and dependency notices

The local preview, project editor, test charts, measurement reports and their
tests are covered by the [application license](../../display_studio/LICENSE.txt).
The source tree contains no bundled Python interpreter, Qt libraries or
third-party wheels. Each dependency retains its own license.

The [core requirements](../../requirements-display-core.txt) select NumPy and
Pillow. The [desktop requirements](../../requirements-display-studio.txt) add
PySide6-Essentials and shiboken6. The GUI loads the Qt libraries from the
Python environment. The dependency versions and applicable notices may also
be inspected in that environment.

This directory retains the following upstream material for reference.

- `Python-3.12-LICENSE.txt` contains the Python license.
- `Qt6-LICENSES.txt` and `PySide6-LICENSES.txt` contain upstream license texts
  for the corresponding source components.
- The two `*-THIRD-PARTY-ATTRIBUTIONS.json` and two
  `*-THIRD-PARTY-LICENSES.txt` files retain upstream credits, source links and
  additional license texts. They also cover optional components.
- `Qt6-SOURCES.json` records source identities and checksums for Qt and PySide.
  `WHEEL-PROVENANCE.json` distinguishes the inspected macOS dependency wheels
  from Windows package-index records.

See the [local startup instructions](../../docs/DISPLAY-STUDIO.zh-CN.md) for
the Python environment used by the preview.

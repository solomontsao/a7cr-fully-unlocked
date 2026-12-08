# Bundled reference

`default-A7CR6.BIN` is a byte-exact copy of the existing 2.51 research companion,
SHA-256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`.
It contains six editable examples, not new calibration or an assertion of camera color accuracy.
The `Project.new_neutral()` API instead creates six zero-correction tables;
the desktop New Project action loads the bundled examples.

Generated text icons use the deterministic bitmap glyphs in `bin_studio/icons.py`;
they do not depend on installed system fonts or a network service.

# Colour-conversion provenance and limits

Core colour transforms, the bounded native-grid equations and DCP look/tone
rendering are adapted from QAQLeonard/a7c2-tools, commit
`af4228d38fb7aa0577d13b38fd986622dff9f009`, specifically
`src/looks/looktool/{color,lutspaces,native,references}.py` and the shared
`src/looks/assets/rendering-model-v1.json`. The MIT notice is included in
`LICENSE-UPSTREAM.txt`. Only the response matrix of that model is used; its
C2 inverse-ST curve, inverse matrix and exposure offset are not used for DCP.

The existing A7CR research's `05-TOOLS/tools/fit_cube_slots.py` already used
this grid-only proxy. It uses a provisional BT.601 limited-range coordinate
hypothesis and a response estimated from historical A7C II experiments.
Packing 1215 signed bytes is verified separately from this colour hypothesis.
**This is not measured A7CR colour calibration.** The current upstream full
A7Look/2 pipeline also fits native matrices, CC1 and Gamma. Those parameters
are not represented in the legacy v6/v7 BIN and are not silently discarded
from a full A7Look conversion; the existing DCP/CUBE button performs a
separate grid-only fit.

Version 1.1 adds an original portable v8 recipe codec and integer joint-search
kernel. The codec stores Gamma, CC1 and matrices alongside the residual LUT;
it does not supply an A7CR pixel renderer. The joint kernel evaluates encoded
integer candidates with one fixed model and separate holdout samples. Its
mathematical tests use synthetic models, and no approved A7CR production
renderer is registered. Native DCP/CUBE conversion and native pixel preview
therefore remain unavailable. A7C II response data are not relabelled as
A7CR native calibration. Existing A7CR firmware data and historical parameter
snapshots retain their own provenance and are not new MIT rendering models.

CUBE data use red-fastest ordering. Standalone 1D and 3D files are supported;
3D evaluation uses tetrahedral interpolation. Combined Resolve shaper+3D
files are supported with per-stage ranges, but ambiguous DOMAIN combinations
are rejected. The file does not prove its input/output colour spaces; the
user selects them explicitly. 3D edge sizes are bounded to 2..129, 1D to
2..65536, and source files to 64 MiB.

DCP processing extracts ProfileLookTable and ProfileToneCurve only, using
colourimetric sRGB D65 -> linear ProPhoto D50 -> look -> tone -> sRGB.
Camera matrices, HueSat calibration maps, exposure offsets, black rendering,
gain maps, RGBTables and complete Adobe RAW rendering are not transferred.
The report inventories every present, applied, validated, unapplied and unknown
tag ID; the named calibration/processing subsets are not an exhaustive claim
about future DNG tags. Semantic mask metadata is not labelled colour processing.
A matrix-only DCP is rejected because it contains no supported
transferable look. Natural tone splines must remain monotone; 2.5D tables do
not apply value encoding. Tables violating the DNG zero-saturation/value-scale
constraint are rejected rather than silently repaired.

DNG 1.7 ProfileDynamicRange (52551) is checked before extracting either look
or tone data. Only absent (default SDR) or version-1 SDR data are accepted.
HDR, unknown versions/ranges, nonfinite hints, SDR hints above 1, and invalid
type/count are rejected. Its UNDEFINED 8-byte payload uses the explicit
big-endian convention implemented by ExifTool, irrespective of TIFF byte order.
The old Android Adobe SDK `de700ad` reader instead inherits the TIFF stream's
byte order; it is not used as proof of a fixed-endian specification. Reversed
payloads are rejected rather than guessed. The DNG 1.7.1 tag description does
not state an endian override, so this compatibility boundary is deliberate.

References:
- [Pinned upstream native fitter](https://github.com/QAQLeonard/a7c2-tools/blob/af4228d38fb7aa0577d13b38fd986622dff9f009/src/looks/looktool/native.py)
- [Pinned upstream DCP renderer](https://github.com/QAQLeonard/a7c2-tools/blob/af4228d38fb7aa0577d13b38fd986622dff9f009/src/looks/looktool/references.py)
- [Adobe DNG specification and SDK](https://helpx.adobe.com/camera-raw/desktop/dng-and-file-formats/digital-negative.html)
- [Adobe SDK dynamic-range parsing and validity rules](https://android.googlesource.com/platform/external/dng_sdk/+/de700ad461e35af50b28b861943a0b0753b10929/source/dng_shared.cpp)
- [ExifTool ProfileDynamicRange payload byte order](https://github.com/exiftool/exiftool/blob/13.64/lib/Image/ExifTool/Exif.pm)
- [Adobe Cube LUT Specification 1.0, archived PDF](https://kono.phpage.fr/images/a/a1/Adobe-cube-lut-specification-1.0.pdf)

Reports evaluate the quantized table on independent synthetic test samples,
not camera images. Response-model error is excluded. No source profile,
photograph, camera identity or private filesystem path is bundled here.

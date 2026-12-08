# Historical updater test input

`legacy-updater-xor.zlib` is a test fixture for the already reviewed legacy
updater SHA-256 `93ccb9950cffef2da396f0a79802d6f13e702389bacfe97efd91b9db25fa936a`.
It is derived from the user-provided A7CR research workspace's historical
`work/updater/patched/nflasha1.patched.bin`, not from a new camera capture.

The file contains a zlib-compressed, bytewise XOR of that 25,100,288-byte image
with the existing pin asset. It contains no added private key or body-specific
backup. Only tests reconstruct the historical image in memory; neither this
fixture nor the reconstructed image is an application runtime resource or an
installable updater target.

| Input/output | Required value |
|---|---|
| Pin input bytes | 25,100,288 |
| Pin input SHA-256 | `266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3` |
| Compressed delta bytes | 889,610 |
| Compressed delta SHA-256 | `e42407dcc8b88c3faa8b80108c92535fb940ff8314b4950a8318cdabc0be91fd` |
| Uncompressed XOR and output bytes | Exactly 25,100,288 each |
| Reconstructed output SHA-256 | `93ccb9950cffef2da396f0a79802d6f13e702389bacfe97efd91b9db25fa936a` |

`tests/fixture_updater.py` verifies all three hashes and enforces the compressed
input size and decompression output limit. A missing, altered, truncated,
oversized or non-matching fixture fails; there is no hash mock or fallback
image. The fixture makes the existing legacy-source repair/restore policy
testable on both macOS and Windows without adding a 25 MB runtime asset.

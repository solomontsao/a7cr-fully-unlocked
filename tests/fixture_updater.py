"""Reconstruct a known historical image only for offline regression tests."""
from pathlib import Path
import hashlib
import zlib

SIZE = 25_100_288
PIN_SHA = "266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3"
LEGACY_SHA = "93ccb9950cffef2da396f0a79802d6f13e702389bacfe97efd91b9db25fa936a"
DELTA_SIZE = 889_610
DELTA_SHA = "e42407dcc8b88c3faa8b80108c92535fb940ff8314b4950a8318cdabc0be91fd"


def legacy_image(pin: bytes, delta: bytes | None = None) -> bytes:
    if len(pin) != SIZE or hashlib.sha256(pin).hexdigest() != PIN_SHA:
        raise ValueError("Legacy test fixture requires the exact reviewed pin image")
    if delta is None:
        with (Path(__file__).parent / "fixtures/legacy-updater-xor.zlib").open("rb") as stream:
            delta = stream.read(DELTA_SIZE + 1)
    if len(delta) != DELTA_SIZE or hashlib.sha256(delta).hexdigest() != DELTA_SHA:
        raise ValueError("Legacy test delta size or digest differs")
    decoder = zlib.decompressobj()
    xor = decoder.decompress(delta, SIZE + 1)
    if len(xor) != SIZE or not decoder.eof or decoder.unconsumed_tail or decoder.unused_data:
        raise ValueError("Legacy test delta output must be exactly one bounded image")
    result = bytes(a ^ b for a, b in zip(pin, xor))
    if len(result) != SIZE or hashlib.sha256(result).hexdigest() != LEGACY_SHA:
        raise ValueError("Reconstructed legacy image does not match its reviewed digest")
    return result

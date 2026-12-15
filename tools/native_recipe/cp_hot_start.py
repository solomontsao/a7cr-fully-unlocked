"""Protect the one cold colour startup against duplicate task activation.

For offline instruction probes on the pinned image only. Discarding a second
startup does not recover a software session whose external devices were reset.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path

from .cp_lifecycle import CODE_VA as LIFECYCLE_BASE, CODE_BYTES
from .cp_pack import CP_BASE, CP_SHA256


CODE_VA, LIMIT = 0x125F00, 0x126000
STATE_VA = 0x111FF0
STATE_BYTES = 4

# The first four bytes of each entry are exactly one of two standard
# prologues. Gamma's public alias 8C9A62 is an unconditional tail jump.
_LARGE = ('push {r4-r7, lr}', 'add r7, sp, #12')
_SMALL = ('push {r4,r5,r7,lr}', 'add r7, sp, #8')
SITES = {
    0x4B6E10: ('task', _LARGE),
    0xB2DF9E: ('master', _LARGE),
    0x8C6FF6: ('gamma', _SMALL),
    0x74C508: ('colour', _LARGE),
    0xADB132: ('apply', _SMALL),
    0x4B74A2: ('register', ()),
}
REGISTER = 0x7A75D6


@dataclass(frozen=True)
class StartupImage:
    base: int
    code: bytes
    entries: dict[str, int]
    source_sha256: str
    claim: int


def build_hot_start(lifecycle):
    from tools.video_lut.clang_thumb import asm
    claim = lifecycle.entries.get('nl_start_claim', 0)
    if (not lifecycle.source_guard or claim & 1 or
            not LIFECYCLE_BASE == lifecycle.base <= claim <
            lifecycle.base + len(lifecycle.code) <= LIFECYCLE_BASE + CODE_BYTES):
        raise ValueError('Startup needs the linked source lifecycle')
    code, entries = bytearray(), {}
    for step, (site, (name, prologue)) in enumerate(SITES.items(), 1):
        # No native call or event is made with the lifecycle lock held.
        # Denials return zero, never the colour allocator's success flag.
        # The original argument registers and stack are restored before
        # replaying the two original instructions or the register call.
        pc = entries[name] = CODE_VA + len(code)
        dest = site + 4 if prologue else REGISTER
        code.extend(asm('\n'.join((
            'push {r0-r4, lr}', f'movs r0, #{step}', 'mov r1, lr',
            f'bl {claim}', 'cmp r0, #0', 'pop {r0-r4, lr}', 'beq denied',
            *prologue, f'b.w {dest}', 'denied:', 'movs r0, #0', 'bx lr',
        )), pc))
    if CODE_VA + len(code) > LIMIT:
        raise ValueError('Startup adapters exceed their reserved space')
    return StartupImage(CODE_VA, bytes(code), entries,
                        hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), claim)


def startup_patches(cp, image):
    from tools.video_lut.clang_thumb import asm
    from .cp_memory import STATE_VA as start, STATE_BYTES as size
    from .cp_publication_mutex import STATE as mutex, BYTES as mutex_bytes
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Startup requires the pinned CP input')
    if (image.base != CODE_VA or not image.code or image.base + len(image.code) > LIMIT
            or any(cp[CODE_VA-CP_BASE:LIMIT-CP_BASE])):
        raise ValueError('Startup code allocation differs')
    state = STATE_VA - CP_BASE
    if (not start <= mutex + mutex_bytes <= STATE_VA < STATE_VA + STATE_BYTES <= start + size
            or any(cp[state:state+STATE_BYTES])):
        raise ValueError('Startup latch allocation differs')
    fragments = {image.base-CP_BASE: image.code, state: bytes(STATE_BYTES)}
    for site, (name, prologue) in SITES.items():
        entry = image.entries.get(name, 0)
        if entry & 1 or not image.base <= entry < image.base + len(image.code):
            raise ValueError('Startup adapter entry outside the image')
        old = asm('\n'.join(prologue) if prologue else f'bl {REGISTER}', site)
        offset = site - CP_BASE
        if len(old) != 4 or cp[offset:offset+4] != old:
            raise ValueError('Startup entry differs from the pinned cold sequence')
        branch = 'b.w' if prologue else 'bl'
        fragments[offset] = asm(f'{branch} {entry}', site)
    return fragments

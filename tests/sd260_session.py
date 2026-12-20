"""Closed, in-memory colour fixture for the 2.60 R2 worker and CP replay.

The ABI record is a test precondition in the virtual filesystem. It is not an
installation receipt. No firmware file, partition or descriptor is exported.
"""
import hashlib
import struct

from tools.native_recipe import capability, cp_memory, cp_pack
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_frames_probe import JointFrames
from tools.native_recipe.cp_workers_parent_probe import ParentMachine
from tools.sd_lut.a7cr6 import fnv1a32
from tools.sd_lut.native_bin import NativeBIN
from test_sd_native_contract import descriptor

COMPONENTS = frozenset("""runtime policy absolute gamma lifecycle commit residual
    publication workspace ack source timer recovery gamma_dirty frame_pool startup""".split())
START = capability.SNAPSHOT_OFFSET
END = START + capability.SNAPSHOT_BYTES


def sha(data):
    return hashlib.sha256(data).hexdigest()


def window(data):
    return data[START:END]


def cold_state():
    # Initial lifecycle and publication magic and the empty mutex ring only.
    # No active frame, job, claim, validation, transfer or epoch is pre-seeded.
    state = bytearray(cp_memory.STATE_BYTES)
    struct.pack_into('<I', state, 0, 0x314C524E)
    struct.pack_into('<I', state, 0x180, 0x3150554E)
    struct.pack_into('<6I', state, 0x290, 0x111F90, 0x111F90, 0xEB066C, 0, 0, 0x314D584E)
    return bytes(state)


class R2Session:
    """Construct the tested component set once and use exactly the AP result."""
    def __init__(self, cp):
        if not __debug__:
            raise RuntimeError('Instruction replay needs assertions')
        if type(cp) is not bytes or sha(cp) != cp_pack.CP_SHA256:
            raise ValueError('A pinned original CP fixture is required')
        self.cp = cp
        b = self.bundle = build_bundle(cp, frames=True, sd260=True, sd260_profile21=True)
        assert b.report['sd_input'] == dict(target='2.60', format=8, native_contract=2,
                                            accepts_legacy=False, parameter21=False)
        assert b.report['runtime_policy']['eligible_parameters'] == [0, 21]
        assert b.images['lifecycle'].bounded_start and b.images['commit'].sd260_profile21
        assert set(b.images) == COMPONENTS
        assert all(b.fragments[i.base-cp_pack.CP_BASE] == i.code for i in b.images.values())
        assert b.report['installable'] is False and b.report['hardware_latch_confirmed'] is False
        memory = bytearray(cp)
        cursor = 0
        spans = b.report['fragments']
        assert len(spans) == len(b.fragments)
        for item in spans:
            off = int(item['file'], 16)
            part = b.fragments[off]
            end = off + len(part)
            assert cursor <= off < end <= len(cp) and len(part) == item['bytes']
            assert sha(cp[off:end]) == item['before_sha256'] and sha(part) == item['after_sha256']
            memory[off:end] = part
            cursor = end
        state = cp_memory.STATE_FILE
        assert memory[state:state+cp_memory.STATE_BYTES] == cold_state()
        at = capability.FILE_OFFSET
        assert at >= END and not any(memory[at:at+capability.BYTES])
        abi = descriptor(2)
        assert capability.decode_capability(abi).contract == 2
        memory[at:at+capability.BYTES] = abi
        self._cold = bytes(memory)
        self.fixture_sha = sha(self._cold)

    def expected(self, raw):
        doc = NativeBIN.parse(raw)
        if doc.format_version != 8 or doc.native_contract != 2:
            raise ValueError('Only v8 revision 2 is supported')
        if sha(self._cold) != self.fixture_sha:
            raise ValueError('The cold reference changed')
        grids = [row[0] for row in doc.legacy.tables]
        pack, report = cp_pack.compile_pack(self.cp, doc.native_recipes, grids, contract=2)
        assert report['mask'] == doc.active_mask and len(pack) == cp_pack.PACK_BYTES
        out = bytearray(self._cold)
        struct.pack_into('<6I', out, START+8, *(fnv1a32(g) for g in grids))
        out[START+32:START+7322] = b''.join(grids)
        out[cp_pack.PROPOSED_FILE_OFFSET:END] = pack
        return bytes(out)

    def verify(self, actual, raw):
        if type(actual) is not bytes or actual != self.expected(raw):
            raise ValueError('Full AP output differs from independent R2 reconstruction')

    def start(self, actual, raw):
        self.verify(actual, raw)
        class LoadedParent(ParentMachine):
            def _load_initial(inner, cp, image, parent_guard, patches):
                assert cp is self.cp and image is self.bundle.images['lifecycle']
                inner.u.mem_write(cp_pack.CP_BASE, actual)
                assert inner.u.mem_read(cp_pack.CP_BASE, len(actual)) == actual
        return JointFrames(self.cp, self.bundle, sd_bin=raw, ap_window=window(actual),
                           machine_factory=LoadedParent, preloaded=True)

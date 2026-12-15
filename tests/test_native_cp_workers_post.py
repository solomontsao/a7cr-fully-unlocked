"""POST callback transport, by-value lifetime and original event behavior."""
import os
from pathlib import Path
import struct

import pytest

from tools.native_recipe.cp_frame_pool import build_frame_pool
from tools.native_recipe.cp_kernel_probe import NativeKernelFixture
from tools.native_recipe.cp_lifecycle import build_lifecycle
from tools.native_recipe.cp_lifecycle_probe import LifecycleMachine
from tools.native_recipe.cp_pack import PROPOSED_VA
from tools.native_recipe.cp_publication import build_publication, publication_patches, STATE_VA
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler


POST, STATE = 0x1A69498, 0x111F20


@pytest.fixture(scope='module')
def post_images():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to the pinned offline CP')
    cp = Path(path).read_bytes()
    life = build_lifecycle(source_guard=True)
    publication = build_publication(frame_pool=build_frame_pool())
    return cp, life, publication.entries, publication_patches(cp, publication, collector_guard=True)


def setup_post(images, managed):
    cp, life, entries, patches = images
    m = LifecycleMachine(cp, life, patches=patches)
    kernel = NativeKernelFixture(m.u)
    kernel.initialize()
    kernel.enable_task_context()
    kernel.initialize_events()
    if managed:
        # Only select the nonzero window route for this transport test.
        # No recipe is validated or installed in this isolated fixture.
        m.write32(PROPOSED_VA + 0x11280 - 4, 1)
    # Use the original queue constructor slice and its real task IDs.
    a, u = m.a, m.u
    u.reg_write(a.UC_ARM_REG_SP, 0x300FC000)
    u.emu_start(0xB2EE4D, 0xB2EF6C, count=200000)
    assert u.reg_read(a.UC_ARM_REG_PC) == 0xB2EF6C
    assert [m.read32(POST + off) for off in (8, 16, 20, 24)] == [0x510241, POST, 0x9C, 0x41]
    assert m.call(entries['np_collector_enter']) == 1
    return m, kernel


@pytest.mark.parametrize('managed', (False, True))
@pytest.mark.parametrize('reject', (False, True))
def test_original_tail_record_timing_event_mask_and_rejection(post_images, managed, reject):
    m, kernel = setup_post(post_images, managed)
    a, u, pub = m.a, m.u, post_images[2]
    if reject:
        m.reject.add(0x41)
    stack = 0x300FC000
    assert kernel.call(0x5E9A4C, 0x3A, 0x8080, thumb=False) == 0
    # At 4DD482 SP is 64 bytes below the original collector entry.
    # The wrapper's registration word and request are at SP+64 and SP+72.
    m.write32(stack + 64, 1)
    m.write32(stack + 68, 0)
    m.write32(stack + 72, 0x1357)
    u.reg_write(a.UC_ARM_REG_R7, stack + 56)
    u.reg_write(a.UC_ARM_REG_R8, 0x1357)
    u.reg_write(a.UC_ARM_REG_SP, stack)
    u.emu_start(0x4DD483, 0x4DD4BA, count=400000)
    assert u.reg_read(a.UC_ARM_REG_PC) == 0x4DD4BA
    assert m.read32(stack + 68) == int(managed)
    assert m.read32(stack + 72) == 0x1357 and m.read32(stack + 64) == 1
    assert len([e for e in m.events if e['kind'] == 'native_send']) == int(not managed)
    if managed:
        # The original local descriptor no longer lives. Only the captured
        # scalar request may be used to construct the deferred message.
        u.mem_write(stack + 4, bytes([0xCC]) * 20)
        assert m.call(pub['np_post_send'], m.read32(stack + 72),
                      pub['np_post_callback'] | 1) == int(not reject)
    sends = [e for e in m.events if e['kind'] == 'native_send']
    assert len(sends) == 1 and sends[0]['handle'] == 0x41
    words = struct.unpack('<7I', bytes.fromhex(sends[0]['record']))
    assert words == ((pub['np_post_callback'] | 1, 0, 0x4DD5F9, 0, 0x1357, 0x1357, 1)
                     if managed else (0x870A91, 0, 0x4DD5F9, 0, 0, 0x1357, 0))
    assert len(m.records) == int(not reject)
    assert m.call(pub['np_collector_end']) == 1
    held = int(managed and not reject)
    assert m.read32(STATE_VA + 60) == m.read32(STATE + 4) == held
    assert m.call(pub['np_source_try'], 19) == int(not held)
    # Neither the unchanged 1000 setter nor the transport consumes 8080.
    output = 0x30002000
    assert kernel.call(0x5EA744, 0x3A, 0x9080, 2, output, 0, thumb=False) == 0
    assert m.read32(output) & 0x9080 == 0x9080
    if not held:
        return
    assert not m.call(pub['np_write_try'], 2)
    # Wrong ticket, wrong target and mismatched scalar cannot retire a peer.
    handle, raw = m.records[-1]
    for field in (2, 4, 6):
        stale = bytearray(raw)
        stale[field * 4] ^= 8
        receive_scheduler(m, (handle, bytes(stale)), POST)
        assert m.read32(STATE_VA + 60) == m.read32(STATE + 4) == 1
        assert not m.call(pub['np_source_try'], 20)


def test_post_transport_is_bounded_and_rejects_wrong_queue_identity(post_images):
    m, _ = setup_post(post_images, True)
    pub = post_images[2]
    invoke = pub['np_post_callback'] | 1
    m.write32(POST + 24, 0x42)
    assert not m.call(pub['np_post_send'], 0x1357, invoke)
    m.write32(POST + 24, 0x41)
    for i in range(6):
        assert m.call(pub['np_post_send'], 0x1357 + i, invoke)
    assert not m.call(pub['np_post_send'], 0x135D, invoke)
    assert m.read32(STATE + 4) == 6 and m.read32(STATE_VA + 60) == 7
    assert [struct.unpack('<7I', raw)[6] for _, raw in m.records] == list(range(1, 7))
    assert not m.call(pub['np_write_try'], 6)
    assert not m.call(pub['np_source_try'], 77)

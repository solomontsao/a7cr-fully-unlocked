"""One evaluator for the serialized receiver, approval boundary and CP boot.

A reset observer may resume the four ordinary CPU contexts after admit().
The host performs the cold register reset explicitly. This is NOT an AP/CP
platform driver. There is no binding for the hardware ISP or file SDK.
"""
import struct

from unicorn import UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import UC_ARM_REG_PC

import sd260_continuity_ipc as ipc
from sd260_continuity_isp_support import IMAGE, PAGE, PORT, STATE
from sd260_session import sha
from test_sd_native_transaction import CP
from tools.native_recipe.cp_pack import CP_BASE


def admit(u, session, machine, *, final_ack):
    """Use the accepted AP file exactly once, up to the original reset entry."""
    assert __debug__ and not any(u.mem_read(CP_BASE, 64))
    assert machine.guard.returned
    frozen, key = machine.frozen, machine.identity
    assert frozen is not None
    actual = bytes(machine.files[CP].data)
    assert actual == frozen.files[CP]
    session.verify(actual, frozen.raw)
    assert len(session.client) <= 4096 and len(ipc.image().code) <= 4096
    context = u.context_save()
    receiver = ipc.Endpoint(key, u)
    try:
        u.mem_protect(ipc.TEST_BASE, 4096, UC_PROT_READ | UC_PROT_EXEC)
        u.mem_map(IMAGE, 4096)
        u.mem_write(IMAGE, session.client)
        u.mem_protect(IMAGE, 4096, UC_PROT_READ | UC_PROT_EXEC)
        # Missing receiver. Never synthesize callbacks during reset.
        u.mem_map(PAGE, 4096)
        assert not any(u.mem_read(PORT, 32)) and not any(u.mem_read(STATE, 1784))
        wire = ipc.transmit(machine, receiver, final_ack=final_ack)
        expected = frozen.manifest(key)
        assert receiver.claim(expected, 513, task=CP_BASE) == ipc.LOADING
        assert receiver.chosen == expected and not any(u.mem_read(CP_BASE, 64))
        u.mem_write(CP_BASE, actual)
        observed = bytes(u.mem_read(CP_BASE, len(actual)))
        new = ipc.Frozen(frozen.raw, dict(frozen.files) | {CP: observed}, frozen.paths)
        checked = new.manifest(key)
        assert checked == expected and observed == actual
        assert receiver.loaded(checked, 514, stop=CP_BASE) is None
        approved = u.reg_read(UC_ARM_REG_PC)
        assert approved == CP_BASE
        assert receiver.state() == (ipc.ENTERING, ipc.FREE, 0, ipc.PARTS)
        assert all(receiver.calls.count(k) == 1 for k in ('ct_take', 'ho_choose', 'ho_enter'))
        return dict(approved=approved, cp_sha256=sha(observed), raw=sha(frozen.raw),
                    manifest=sha(checked), file_offer=sha(expected), original_file_exact=True,
                    ipccode=sha(ipc.image().code), ispcode=sha(session.client),
                    ack=sha(session.bundle.images['ack'].code), same_evaluator=True,
                    port_missing=True, host_register_reset=True, host_loader=True,
                    transport=wire, calls=list(receiver.calls), camera_io=False,
                    installable=False, platform_ipc=False, physical_acceptance=False)
    finally:
        receiver.close()
        u.context_restore(context)


def inspect_after_reset(u, report):
    """Check that resetting the application has not replaced the decision."""
    assert u.mem_read(ipc.STATE+ipc.STATE_SIZE, 5) == b'guard'
    event = struct.unpack('<4I', u.mem_read(ipc.STATE, 16))
    assert event == (ipc.ENTERING, ipc.FREE, 0, ipc.PARTS)
    assert not any(u.mem_read(PORT, 32))
    assert sha(u.mem_read(ipc.TEST_BASE, len(ipc.image().code))) == report['ipccode']
    assert sha(u.mem_read(IMAGE, 2624)) == report['ispcode']
    return dict(receiver_unchanged=True, independent_provider=False,
                controller_touched=any(u.mem_read(STATE, 1784)))

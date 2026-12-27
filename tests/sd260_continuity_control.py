"""Stricter whole-buffer preflight, in addition to the reset header probe."""
import sd260_continuity_ipc as ipc
from sd260_continuity_reset import admit, inspect_after_reset
from sd260_guard_support import CLAIMED
from sd260_handoff import SUCCESS
from sd260_session import sha


def approved(machine):
    """An internal diagnostic capture can exist after a rejected transaction."""
    guard = machine.guard
    if not guard.returned or guard.status or guard.decision != CLAIMED:
        return None
    status, packet = machine.publish_result()
    if (status != SUCCESS or packet is None or len(packet) != 2688 or not machine.frozen
            or packet[8:-4] != machine.frozen.manifest(machine.identity)):
        return None
    return packet


def before_reset(u, session, machine, *, final_ack):
    if not __debug__:
        raise RuntimeError('Validation requires interpreter assertions')
    packet = approved(machine)
    if packet is None:
        raise ValueError('No accepted AP transfer')
    report = admit(u, session, machine, final_ack=final_ack)
    assert bytes(u.mem_read(ipc.OUT, len(packet))) == packet
    assert bytes(u.mem_read(ipc.CHOSEN, 2676)) == packet[8:-4]
    report.update(packet_sha256=sha(packet), packet_bytes=len(packet), manifest_bytes=2676,
                  state_before=sha(u.mem_read(ipc.STATE, ipc.STATE_SIZE)), state_bytes=ipc.STATE_SIZE)
    return report


def after_reset(u, report):
    # Earlier header-only probe is deliberately still independently exercised.
    first = inspect_after_reset(u, report)
    assert first.pop('receiver_unchanged') is True
    current = sha(u.mem_read(ipc.STATE, ipc.STATE_SIZE))
    assert current == report['state_before'] and ipc.STATE_SIZE == report['state_bytes']
    assert sha(u.mem_read(ipc.OUT, 2688)) == report['packet_sha256']
    assert sha(u.mem_read(ipc.CHOSEN, 2676)) == report['manifest']
    return dict(**first, receiver_header_unchanged=True, state_after=current,
                full_state_unchanged=True, packet_exact=True)

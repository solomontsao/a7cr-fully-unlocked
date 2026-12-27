"""Observe the indirect CAM_AF_DRIVE callback, by-reference payload and return.

The joint test's AP, CP, event schedule and reporting boundaries remain
unchanged. Additional hooks read memory or record transfers only.
"""
import json
import os
import struct
from unittest.mock import patch

import pytest
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE

import sd260_continuity_start as start
import sd260_continuity_joint as joint
from sd260_session import sha
from tools.native_recipe.continuity_video_queue34 import (
    QUEUE, TASK, OBJECT, BODY, DATA, WAIT, SEND, SENT, RECEIVED, CALL, RETURN, FUNCTION, INDIRECT,
)
FLAG = 0x1B14FBA


@pytest.mark.skipif(not all(os.environ.get(k) for k in (
    'A7CR_NATIVE_CP_SOURCE', 'A7CR_NATIVE_N15_SOURCE', 'A7CR_ROUTE1_PARAMETER_ARCHIVE')),
    reason='native CP and ordinary parameter fixtures required')
def test_drive_record_and_parameter_ownership(tmp_path, record_property):
    operands, writes, reads, capture = [], [], [], {}

    class Drive(joint.receivers.Consumers):
        def init_rings(self):
            super().init_rings()

            def observe(u, kind, address, size, value, _):
                pc = u.reg_read(self.a.UC_ARM_REG_PC)
                if kind == UC_MEM_WRITE and address == FLAG:
                    writes.append((pc, self.task, address, size, value))
                if DATA <= address < DATA + 48:
                    if kind == UC_MEM_WRITE:
                        writes.append((pc, self.task, address, size, None))
                    elif pc in (0x3BC66C, 0x3BC678):
                        assert self.task == TASK
                        reads.append((pc, address, size))

            self.u.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, observe,
                            begin=DATA, end=DATA+47)
            self.u.hook_add(UC_HOOK_MEM_WRITE, observe, begin=FLAG, end=FLAG)
            self.u.ctl_flush_tb()

        def _code(self, u, pc, size, unused):
            a = self.a

            def mark(label):
                operands.append((label, u.mem_read(FLAG, 1)[0]))
                capture[label] = bytes(u.mem_read(DATA, 48))

            if pc == SEND and u.reg_read(a.UC_ARM_REG_R0) == QUEUE:
                assert u.reg_read(a.UC_ARM_REG_R9) == OBJECT
                assert struct.unpack('<7I', u.mem_read(u.reg_read(a.UC_ARM_REG_R1), 28)) == tuple(BODY)
                mark('send')
            if pc == SENT and u.reg_read(a.UC_ARM_REG_R9) == OBJECT:
                assert not u.reg_read(a.UC_ARM_REG_R0)
                mark('sent')
            if pc == WAIT and u.reg_read(a.UC_ARM_REG_R0) == QUEUE:
                mark('renew' if 'returned' in capture else 'wait' if 'armed' in capture else 'armed')
            if getattr(self, 'task', None) == TASK:
                if pc == RECEIVED:
                    assert u.reg_read(a.UC_ARM_REG_R0) == 28
                    mark('received')
                elif pc == CALL:
                    assert u.reg_read(a.UC_ARM_REG_R3) == INDIRECT
                    assert u.reg_read(a.UC_ARM_REG_R4) == OBJECT
                    mark('indirect')
                elif pc == FUNCTION & ~1:
                    assert u.reg_read(a.UC_ARM_REG_R0) == DATA
                    mark('entry')
                elif pc == 0x3BC67E:
                    mark('copied')
                    capture['private'] = bytes(u.mem_read(u.reg_read(a.UC_ARM_REG_SP)+24, 48))
                elif pc == 0x3BC6A0:
                    assert u.reg_read(a.UC_ARM_REG_R0) == DATA+48
                    assert u.reg_read(a.UC_ARM_REG_R1) == u.reg_read(a.UC_ARM_REG_SP)+24
                    mark('use')
                elif pc == RETURN:
                    mark('returned')
            return super()._code(u, pc, size, unused)

    session, built = joint.components(tmp_path/'drive')
    pair = start.inputs.__wrapped__()
    fs = start.baseline.__wrapped__(session, pair, lambda *_: None)
    app, header = start.make_case(session, fs, pair, built, 'activate', sdk=True)
    with patch.object(joint.receivers, 'Consumers', Drive):
        j, report = joint.schedule(session, app, route=1, slot=4, parameter=21, final_ack='delivered')
    m = j.machine
    assert m.queue99 == OBJECT and not m.ring(QUEUE)[-1]
    assert m.sent[14] == m.taken[-1] == (QUEUE, struct.pack('<7I', *BODY))
    flag = [r for r in writes if r[2] == FLAG]
    assert [k for k, v in operands] == [
        'send','sent','armed','wait','received','indirect','entry','copied','use','returned','renew']
    assert all(v == int(k not in ('returned','renew')) for k, v in operands)
    assert flag == [(0x3BC506, 147, FLAG, 1, 1), (0x3BC6C6, TASK, FLAG, 1, 0)]
    assert writes[-2:] == flag and len(writes) == 17
    covered = set()
    for pc, tid, address, size, _ in writes[:-2]:
        assert tid == 147 and 0x3BC48C <= pc <= 0x3BC4BE
        covered.update(range(address-DATA, address+size-DATA))
    assert len(covered) == 45 and set(range(48))-covered == {22,23,47}
    assert len(reads) == 12
    assert reads == [(0x3BC66C if i < 6 else 0x3BC678, DATA+4*i, 4) for i in range(12)]
    assert len(set(capture.values())) == 1
    assert m.u.mem_read(FLAG, 1) == b'\0'
    assert m.u.mem_read(DATA, 48) == capture['private']
    lease = m.state()['source_lease']
    assert lease == 1
    result = joint.video_cycle(j, session, report, condition='stable')
    assert not m.state()['source_lease'] and result['post_returned']
    assert not m.ring(QUEUE)[-1] and len(writes) == 17
    record_property('continuity_drive', json.dumps(dict(
        format=8, revision=2, route=1, slot=5, parameter=21,
        source_sha256=header['input_sha256'], ap_sha256=header['ap_sha256'],
        cp_sha256=header['cp_sha256'], task=TASK, queue=QUEUE, record=BODY,
        private_payload_sha256=sha(capture['private']), flags=operands,
        flag_writes=flag, reads=reads, application_record_bytes=28, referenced_bytes=48,
        parameter_writes=[r[:4] for r in writes[:-2]], unwritten_offsets=[22,23,47],
        returned=True, queue_empty=True, lease_before_post=lease,
        lease_after_post=m.state()['source_lease'], post_returned=result['post_returned'],
        host_schedule=True, hardware_latch=False, lens_response=False, camera_io=False,
        installable=False, synthetic_capability=True,
    ), sort_keys=True))

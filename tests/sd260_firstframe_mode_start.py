"""Original A7CR sequence_start_ee, separate from sequence_ee_resume.

A second service blocks the first request. The optional host reply is explicitly
synthetic, limited to the local application receiver, and never credited to CP.
"""
from __future__ import annotations

import os
from pathlib import Path
from struct import pack

from sd260_firstframe_launch import CPP, check
from sd260_firstframe_mode import FIRST_SEQUENCE, SEQUENCE_ALLOC
from sd260_firstframe_mode_controls import Response
from sd260_firstframe_osal import (
    A, APP, APPS, BOX, HALT, LR, MSG, PC, RAM, RECV, SEND, SP, X, inputs, sha,
)

NOTICE = 0x90040193
PREREQUISITE = 0x8102021F
POOL = 0x74000000


class StartEE(Response):
    constructor = 0x3125E98
    typename = b"N5model17sequence_start_eeE"
    run_entry = 0x3476654

    def setup(self, code, cpp):
        super().setup(code, cpp)
        self.outbound = []
        self.pool = POOL
        self.u.mem_map(POOL, 0x30000)
        self.tap(APP + 0x3683590, self.log)
        self.tap(APP + 0x3682AE0, self.log)
        self.tap(APP + 0x3682AF4, self.log)

    def prepare_registry(self):
        # Isolate the original empty model-event deque constructor. Only the
        # application registry initializers required in this test are run.
        self.run(APP + 0x24CD054, APP + 0x7E4E630, 0)
        super().prepare_registry()
        self.run(APP + 0x170D278)
        self.run(APP + 0x170D2E4)

    def boundary(self, u, pc, size, arg):
        if self.operators.get(pc) == "_Znwm":
            amount = u.reg_read(X)
            pointer = self.pool
            self.pool += (amount + 15) & ~15
            check(amount > 0 and self.pool < POOL + 0x30000, "event pool bound")
            self.alloc[pointer] = amount
            self.reply(pointer)
            return
        super().boundary(u, pc, size, arg)

    def submission(self, u, pc, size, arg):
        dest, data, count, key, output, reply = [u.reg_read(X + i) for i in range(6)]
        check(count in (12, 20, 24) and bool(output) == bool(reply), "wrong EE envelope")
        self.submitted.append((dest, key, reply, bytes(u.mem_read(data, count))))

    def simulated_io(self, u, pc, size, arg):
        # The OSAL functions execute unmodified. A host mailbox terminates each call.
        queue, pointer = self.get("I4xQ", u.reg_read(X + 2))
        if queue not in (NOTICE, PREREQUISITE):
            super().simulated_io(u, pc, size, arg)
            return
        service, self.service = self.service, None
        check(u.reg_read(X) == 77, "unexpected provider")
        if service == "valloc_msg_wait":
            out, count, wait = self.get("QII", pointer)
            check(count == (12 if queue == NOTICE else 20) and wait == 1, "auxiliary allocation")
            self.lend(count)
            self.put("Q", out, MSG)
        elif service == "snd_msg":
            check(self.owned and pointer == MSG, "missing auxiliary message")
            source, count = self.get("II", pointer - 12)
            check(source == RECV, "unknown EE source")
            self.outbound.append((queue, bytes(u.mem_read(pointer, count))))
            self.owned = False
        else:
            raise ValueError("unexpected auxiliary call")
        self.reply(0)

    def host_prerequisite(self, status):
        # This is a host trial only. No CP or auxiliary device reply has been observed.
        check(status in (0, 0x30), "unmeasured reply")
        wake = self.u.reg_read(X + 1)
        old, = self.get("I", wake)
        self.inbound.append((PREREQUISITE, pack("<5I", 0x11, 0x21, status, 0, 0)))
        saved = self.u.context_save()
        self.u.reg_write(A.UC_ARM64_REG_TPIDR_EL0, RAM + 0x2300)
        self.u.reg_write(SP, RAM + 0x19000)
        self.u.reg_write(LR, HALT)
        self.u.emu_start(APP + 0x35319E4, APP + 0x3531B44, count=100000)
        check(self.u.reg_read(PC) == APP + 0x3531B44 and self.u.reg_read(X + 20) == 1,
              "prerequisite not delivered")
        check(self.notifications == [(wake, old)] and self.get("I", wake) == (1,),
              "wrong future notification")
        self.u.context_restore(saved)
        self.reply(1)
        self.u.emu_start(self.u.reg_read(PC), self.wait, count=100000)
        check(self.freed == [(RECV, PREREQUISITE, 20)], "prerequisite not released")
        check(self.u.reg_read(PC) == self.wait and self.u.reg_read(X + 1) != wake,
              "no second wait")

    def start(self, seq, branch, host_reply, host_status):
        check(type(branch) is int and branch in (2, 3), "test branch required")
        check(type(seq) is int and FIRST_SEQUENCE <= seq < FIRST_SEQUENCE + 8, "native test sequence")
        check(type(host_reply) is bool, "host control must be explicit")
        for expected in range(FIRST_SEQUENCE, seq):
            check(self.run(APP + SEQUENCE_ALLOC) == expected, "native sequence mismatch")
        issued, entry = self.construct(branch, 0)
        check(issued == seq, "wrong native sequence")
        self.run(entry, BOX, end=self.wait)
        first = pack("<III", 0x406A0005, seq, 0)
        second = pack("<5I", 0x10, 0x21, 0, 0, 0)
        check(self.submitted == [(NOTICE, 0, 0, first), (PREREQUISITE, 0x21, 20, second)],
              "unexpected preconditions")
        check(self.outbound == [(NOTICE, first), (PREREQUISITE, second)] and not self.sent,
              "no initial wait")
        report = {
            "caller": "sequence_start_ee::run", "version": self.version,
            "native_constructor": True, "native_sequence": True, "state_provider": "host",
            "sequence": seq, "branch": branch, "source": RECV, "wait_entered": True,
            "prerequisites": [
                {"destination": NOTICE, "opcode": 0x406A, "bytes": 12, "reply_bytes": 0},
                {"destination": PREREQUISITE, "opcode": 0x21, "bytes": 20, "reply_bytes": 20},
            ],
            "host_prerequisite_reply": host_reply, "reply_received_from_cp": False,
            "original_prerequisite_reply_verified": False, "application_returned": False,
            "platform_ipc": False, "physical": False, "camera_ready": False, "isp_completion": False,
            "destination": None, "opcode": None,
        }
        if not host_reply:
            return None, report
        self.host_prerequisite(host_status)
        opcode, width = (0x3003, 16) if branch == 2 else (0x3000, 12)
        packet = pack("<6I", opcode << 16, seq, 0, 0, 0, 0)
        check(len(self.submitted) == 3 and self.submitted[-1] == (SEND, opcode, width, packet),
              "wrong original start packet")
        check(self.sent == [packet] and not self.owned and not self.ready_event, "invalid pending state")
        report.update(opcode=opcode, destination=SEND, bytes=len(packet), reply_bytes=width,
                      request_sha256=sha(packet), host_status=host_status)
        return self.sent[0], report


def start_packet(seq=FIRST_SEQUENCE, branch=2, version="253", *, host_reply=False, host_status=0x30):
    """Without a host reply return (None, report) at the first wait.

    With host_reply=True return the subsequent original EE message at its own wait.
    """
    check(version in APPS and __debug__, "known application and assertions required")
    lib, paths = inputs()
    app = StartEE(lib)
    try:
        app.setup(paths[version].read_bytes(), (Path(os.environ["A7CR_TEST_PROGRAMS"]) / CPP).read_bytes())
        check(app.version == version, "wrong EE source")
        return app.start(seq, branch, host_reply, host_status)
    finally:
        app.discard()

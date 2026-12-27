"""Original AP EE resume request, isolated at the first unresolved future wait.

Objects, logging and kernel events are supplied by a host fixture. Do not treat an
emitted message as a response or as evidence of camera readiness.
"""
from __future__ import annotations

import os
from pathlib import Path
from struct import pack

from sd260_firstframe_launch import CPP, GCC, NativeModules, check
from sd260_firstframe_osal import (
    APP, APPS, BOX, HALT, MSG, PC, RAM, RECV, SEND, X, ColourApp, inputs, sha,
)

# Pinned application functions. The addresses only exist in the test image.
EE_RUN = 0x30ABEE0
EE_CONSTRUCT = 0x3110C54
REGISTRY_INIT = 0x170D190
EE_READERS = (0x285F404, 0x285F47C, 0x2895004)
SEQUENCE_ALLOC = 0x352DC7C
FIRST_SEQUENCE = 0x80000001
OPCODE = {3: 0x3000, 2: 0x3012}
TREE = "_ZSt29_Rb_tree_insert_and_rebalancebPSt18_Rb_tree_node_baseS0_RS_"
WAIT_PREFIX = "_ZNSt28__atomic_futex_unsigned_base19_M_futex_wait_until"


class Resume(ColourApp, NativeModules):
    """One invocation per new emulator. Never recycle a pending future."""

    constructor = EE_CONSTRUCT
    typename = b"N5model18sequence_ee_resumeE"
    run_entry = EE_RUN

    def setup(self, code, cpp):
        self.load_app(code)
        self.submitted = []
        self.ready_event = False
        self.origin = None
        self.tap(APP + 0x368380C, self.log)
        self.tap(APP + 0x36838CC, self.log)
        self.tap(APP + 0x3680B24, self.ready)
        waits = [address for address, name in self.operators.items() if name.startswith(WAIT_PREFIX)]
        check(len(waits) == 1, "unknown application future")
        self.wait = waits[0]

        # Original C++ tree and model thread-registry dependencies.
        self.starts, self.cxx, self.plt = {}, {}, {}
        self.parts = {CPP: cpp, GCC: (Path(os.environ["A7CR_TEST_PROGRAMS"]) / GCC).read_bytes()}
        self.load(CPP, 0x46000000)
        self.load(GCC, 0x45000000)
        for address, name in self.plt.items():
            self.operators[address] = name
            self.tap(address, self.boundary)
        check(TREE in self.cxx, "missing request registry helper")

    def prepare_registry(self):
        self.run(APP + REGISTRY_INIT)

    def construct(self, branch, state_word):
        # The fixture chooses the scenario. Let original getters read that state,
        # then use the original constructor, sequence allocator, and virtual run.
        self.prepare_registry()
        for getter, word in zip(EE_READERS, (branch, 0, state_word)):
            self.run(APP + getter)
            slot = self.u.reg_read(X)
            check(slot % 4 == 0 and APP < slot < APP + 0xA000000, "invalid state field")
            self.put("I", slot, word)
        self.run(APP + self.constructor, BOX)
        seq, observed, phase, last = self.get("IIII", BOX + 20)
        check((observed, phase, last) == (branch, 0, state_word), "wrong EE state")
        vtable, = self.get("Q", BOX)
        rtti, = self.get("Q", vtable - 8)
        name, = self.get("Q", rtti + 8)
        typename = bytes(self.u.mem_read(name, 32)).split(b"\0")[0]
        check(typename == self.typename, "wrong EE class")
        entry, = self.get("Q", vtable + 16)
        check(entry == APP + self.run_entry, "wrong EE method")
        return seq, entry

    def ready(self, u, pc, size, arg):
        self.ready_event = True
        raise RuntimeError("unexpected event before response")

    def boundary(self, u, pc, size, arg):
        name = self.operators.get(pc)
        if name == TREE or self.runtime_symbol(name):
            u.reg_write(PC, self.cxx[name])
            return
        if name == "pthread_self":
            self.reply(1)
            return
        if name in ("__cxa_atexit", "_ZNSt18condition_variableC1Ev", "pthread_mutex_init",
                    "pthread_mutexattr_init", "pthread_mutexattr_settype", "pthread_mutexattr_destroy"):
            self.reply(0)
            return
        if name == "_Znwm" and u.reg_read(X) >= 256:
            amount = u.reg_read(X)
            start = self.base
            self.base += (amount + 15) & ~15
            check(amount < 1024 and self.base < RAM + 0x10000, "EE allocation bound")
            self.alloc[start] = amount
            u.mem_write(start, bytes(amount))
            self.reply(start)
            return
        super().boundary(u, pc, size, arg)

    def submission(self, u, pc, size, arg):
        dest, data, count, key, output, reply = [u.reg_read(X + i) for i in range(6)]
        check(dest == SEND and count == 24 and output and reply == 12, "wrong request envelope")
        self.submitted.append((key, reply, bytes(u.mem_read(data, count))))

    def simulated_io(self, u, pc, size, arg):
        if self.service == "snd_msg":
            self.origin, count = self.get("II", MSG - 12)
            check(self.origin == RECV and count == 24, "wrong OSAL source or size")
        super().simulated_io(u, pc, size, arg)

    def issue(self, seq, branch, state_word):
        check(seq is None or type(seq) is int and 0 < seq <= 0xFFFFFFFF, "invalid test sequence")
        check(type(branch) is int and branch in (0, 2, 3), "unsupported EE branch")
        check(type(state_word) is int and 0 <= state_word <= 0xFFFFFFFF, "test state required")
        check(not self.sent and not self.events and not self.alloc and not self.locks, "reuse")
        # For the default case, run the original constructor. A bounded number
        # of earlier allocations lets a test compare more than one native sequence.
        native_seq = seq is None or FIRST_SEQUENCE <= seq < FIRST_SEQUENCE + 8
        if native_seq:
            for expected in range(FIRST_SEQUENCE, seq or FIRST_SEQUENCE):
                check(self.run(APP + SEQUENCE_ALLOC) == expected, "sequence mismatch")
            issued, entry = self.construct(branch, state_word)
            check(issued == (seq or FIRST_SEQUENCE), "wrong original sequence")
            seq = issued
        else:
            # A clearly separated input control, never relabel as an allocated ID.
            entry = APP + EE_RUN
            self.put("IIII", BOX + 20, seq, branch, 0, state_word)
        self.before = dict(self.alloc)
        self.run(entry, BOX, end=self.wait if branch else HALT)
        if branch == 0:
            check(not self.sent and not self.events and not self.ready_event, "unexpected emission")
            return None, {"branch": 0, "application_returned": True, "messages": 0,
                          "camera_ready": False, "platform_ipc": False}
        opcode = OPCODE[branch]
        packet = pack("<6I", opcode << 16, seq, 0, 0, 0, 0)
        check(self.submitted == [(opcode, 12, packet)] and self.sent == [packet], "wrong EE packet")
        check(self.events == [("valloc_msg_wait", SEND, 24, 1, 0), ("snd_msg", SEND, 24, 0, 0)],
              "unexpected message sequence")
        check(not self.owned and self.locks and self.alloc, "missing pending state")
        check(self.u.reg_read(PC) == self.wait and not self.ready_event, "unexpected completion")
        return self.sent[0], {
            "version": self.version, "caller": "sequence_ee_resume::run",
            "branch": branch, "source": self.origin, "destination": self.events[-1][1],
            "opcode": self.submitted[0][0], "sequence": seq, "bytes": len(packet),
            "reply_bytes": self.submitted[0][1], "wait_entered": True,
            "application_returned": False, "camera_ready": False, "platform_ipc": False,
            "object_provider": "original-constructor" if native_seq else "host", "state_provider": "host",
            "native_constructor": native_seq, "native_sequence": native_seq,
            "physical": False, "isp_completion": False,
            "request_sha256": sha(packet), "reply_received": False,
        }

    def discard(self):
        # Dispose only the emulator hooks. No pending future is completed here.
        for hook in self.hooks:
            self.u.hook_del(hook)
        self.hooks.clear()


def resume_packet(seq=None, branch=3, version="253", *, state_word=0):
    """Return (original OSAL-emitted bytes, evidence) for the selected host EE invocation."""
    check(version in APPS and __debug__, "known application and assertions required")
    lib, paths = inputs()
    cpp = (Path(os.environ["A7CR_TEST_PROGRAMS"]) / CPP).read_bytes()
    app = Resume(lib)
    try:
        app.setup(paths[version].read_bytes(), cpp)
        check(app.version == version, "wrong EE source")
        return app.issue(seq, branch, state_word)
    finally:
        app.discard()

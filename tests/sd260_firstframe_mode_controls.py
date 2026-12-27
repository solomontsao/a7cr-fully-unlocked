"""Controlled EE resume replies using a desktop mailbox only.

These trials do not establish a CP packet format or a sensor, ISP or frame event.
The unresolved variant in sd260_firstframe_mode.py never receives a test reply.
"""
from __future__ import annotations

import gc
import json
import os
from io import BytesIO
from pathlib import Path
from struct import iter_unpack, pack

from elftools.elf.elffile import ELFFile

from sd260_firstframe_launch import CPP, check
from sd260_firstframe_mode import FIRST_SEQUENCE, OPCODE, Resume
from sd260_firstframe_osal import A, APP, APPS, HALT, LR, PC, RAM, RECV, SEND, SP, X, inputs


class Response(Resume):
    """Emulate task-local state, pthread_once and wait/notify at the libc boundary."""

    def setup(self, code, cpp):
        super().setup(code, cpp)
        self.notifications = []
        self.promise_calls = 0
        self.wrapper_result = None
        self.tls = {}
        self.tap(APP + 0x3682ACC, self.log)
        self.tap(APP + 0x35315AC, self.promise)
        self.tap(APP + 0x34CBE5C, self.wrapper)
        self.tap(APP + 0x34CBE1C, self.wrapper)
        self.tap(RAM + 0x300, self.tls_get)
        self.tap(RAM + 0x320, self.once_done)
        self.u.reg_write(A.UC_ARM64_REG_TPIDR_EL0, RAM + 0x2200)
        cpp_base = 0x46000000
        for base, data in ((APP, code), (cpp_base, cpp)):
            elf = ELFFile(BytesIO(data))
            symbols = elf.get_section_by_name(".dynsym")
            for address, kind, _ in iter_unpack("<QQq", elf.get_section_by_name(".rela.plt").data()):
                if kind & 0xFFFFFFFF != 1031:
                    continue
                sym = symbols.get_symbol(kind >> 32).name
                if sym in ("_ZSt11__once_call", "_ZSt15__once_callable"):
                    self.put("Q", base + address, RAM + 0x300)
                    self.tls[base + address] = self.cxx[sym] - cpp_base
            if base == APP:
                rel = elf.get_section_by_name(".rela.dyn").data()
                proxy = [offset for offset, info, _ in iter_unpack("<QQq", rel)
                         if info & 0xFFFFFFFF == 1025 and
                         symbols.get_symbol(info >> 32).name == "__once_proxy"]
                check(len(proxy) == 1, "unknown C++ proxy")
                self.put("Q", APP + proxy[0], self.cxx["__once_proxy"])
        check(len(self.tls) == 4, "unknown task-local context")

    def tls_get(self, u, pc, size, arg):
        self.reply(self.tls[u.reg_read(X)])

    def once_done(self, u, pc, size, arg):
        self.put("I", self.once_key, 2)
        u.reg_write(LR, self.once_return)
        self.reply(0)

    def promise(self, u, pc, size, arg):
        self.promise_calls += 1

    def wrapper(self, u, pc, size, arg):
        self.wrapper_result, = self.get("I", u.reg_read(X + 20))

    def ready(self, u, pc, size, arg):
        check(bytes(u.mem_read(u.reg_read(X + 2), 12)) == b"EV CamReady\0", "unknown event")
        self.ready_event = True
        self.reply(0)

    def boundary(self, u, pc, size, arg):
        name = self.operators.get(pc)
        if name == "pthread_once":
            key, fn = u.reg_read(X), u.reg_read(X + 1)
            check(fn == self.cxx["__once_proxy"] and not self.get("I", key)[0], "unexpected once")
            self.once_return = u.reg_read(LR)
            self.once_key = key
            u.reg_write(LR, RAM + 0x320)
            u.reg_write(PC, fn)
            return
        if name and name.startswith("_ZNSt28__atomic_futex_unsigned_base") and "notify" in name:
            self.notifications.append((u.reg_read(X), u.reg_read(X + 1)))
            self.reply(0)
            return
        if name in self.cxx and name.startswith((
            "_ZSt28_Rb_tree_rebalance_for_erase", "_ZSt18_Rb_tree_increment",
            "_ZNSt15__exception_ptr", "_ZNSt13__future_base"
        )):
            u.reg_write(PC, self.cxx[name])
            return
        super().boundary(u, pc, size, arg)

    def reply_control(self, report, status):
        check(status in (0xF000, 0), "only the two controlled application cases")
        # Constructed reply for an isolated control. The low byte is a fixture choice.
        opcode, seq = report["opcode"], report["sequence"]
        packet = pack("<III", opcode << 16 | 1, seq, status)
        check(self.u.reg_read(PC) == self.wait and not self.inbound, "no pending request")
        wait_word = self.u.reg_read(X + 1)
        old, = self.get("I", wait_word)
        saved = self.u.context_save()
        self.inbound.append((SEND, packet))
        self.u.reg_write(A.UC_ARM64_REG_TPIDR_EL0, RAM + 0x2300)
        self.u.reg_write(SP, RAM + 0x19000)
        self.u.reg_write(LR, HALT)
        self.u.emu_start(APP + 0x35319E4, APP + 0x3531B44, count=100000)
        check(self.u.reg_read(PC) == APP + 0x3531B44 and self.u.reg_read(X + 20) == 1, "no handoff")
        check(self.owned and not self.inbound and self.promise_calls == 1, "wrong pending request")
        check(self.notifications == [(wait_word, old)] and self.get("I", wait_word) == (1,),
              "no same-word notification")
        # Only the OS wait itself is a host provider. The application sets its own result.
        self.u.context_restore(saved)
        self.reply(1)
        self.u.emu_start(self.u.reg_read(PC), HALT, count=100000)
        check(self.u.reg_read(PC) == HALT and not self.locks and not self.owned, "incomplete resume")
        check(self.alloc == self.before and self.freed == [(RECV, SEND, 12)], "request lifetime")
        check(self.wrapper_result == int(status != 0xF000), "unexpected return")
        check(self.ready_event == (opcode == 0x3000), "changed event behavior")
        return {
            "opcode": opcode, "host_status": status, "wrapper_result": self.wrapper_result,
            "same_wait_word_notified": True, "original_run_returned": True, "reply_frees": 1,
            "camready_marker": self.ready_event, "camera_ready": False,
            "physical": False, "isp_completion": False, "reply_provider": "host",
        }


def compare_modes():
    check(__debug__, "assertions required")
    lib, paths = inputs()
    cpp = (Path(os.environ["A7CR_TEST_PROGRAMS"]) / CPP).read_bytes()
    common = None
    for version in APPS:
        body = paths[version].read_bytes()
        controls = []
        requests = []
        for branch in (0, 2, 3):
            for sequence, word, reply in (
                (FIRST_SEQUENCE, 0, None),
                (FIRST_SEQUENCE + 1, 0, 0xF000), (FIRST_SEQUENCE + 1, 0, 0),
                (FIRST_SEQUENCE + 1, 0x11223344, 0xF000), (FIRST_SEQUENCE + 1, 0x11223344, 0)
            ):
                if branch == 0 and reply is not None:
                    continue
                test = Response(lib)
                try:
                    test.setup(body, cpp)
                    packet, report = test.issue(sequence, branch, word)
                    check(test.version == version, "application mismatch")
                    if not branch:
                        check(packet is None, "unexpected idle request")
                        requests.append(report)
                    elif reply is None:
                        check(packet == pack("<6I", OPCODE[branch] << 16, sequence, 0, 0, 0, 0),
                              "request mismatch")
                        requests.append({k: v for k, v in report.items() if k != "version"})
                    else:
                        outcome = test.reply_control(report, reply)
                        outcome["sequence"] = sequence
                        outcome["state_word"] = word
                        outcome["request_sha256"] = report["request_sha256"]
                        controls.append(outcome)
                finally:
                    test.discard()
                    del test
                    gc.collect()
        observed = {"requests": requests, "host_reply_controls": controls}
        if common is None:
            common = observed
        else:
            check(common == observed, "EE request behavior differed")
    return {"versions": list(APPS), "application_sha256": dict(APPS), **common,
            "state_provider": "host", "host_reply_format_verified_on_cp": False,
            "frame_service_observed": False, "real_camera_io": False}


if __name__ == "__main__":
    print(json.dumps(compare_modes(), ensure_ascii=False, indent=2, sort_keys=True))

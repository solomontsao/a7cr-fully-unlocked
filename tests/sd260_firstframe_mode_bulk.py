"""A7CR AP whole-configuration serializer, isolated from the image processor.

Use a deterministic descriptor only as an input control. No physical route, media or
device-backed state is involved. The returned payload is the user-space send buffer.
"""
from __future__ import annotations

from struct import unpack_from

from sd260_firstframe_launch import check
from sd260_firstframe_osal import (
    APP, APPS, BOX, MSG, RAM, RECV, SELECTION, SEND, X, ColourApp, inputs, sha,
)

BULK = 0x35363CC
AUX = 0x811006E9


class Bulk(ColourApp):
    def simulated_io(self, u, pc, size, arg):
        queue, pointer = self.get("I4xQ", u.reg_read(X + 2))
        if queue != AUX:
            if self.service == "snd_msg" and self.submitted_bulk:
                check(self.side == [(AUX, 20)], "bulk send preceded the auxiliary message")
            super().simulated_io(u, pc, size, arg)
            return
        check(u.reg_read(X) == 77, "unexpected provider")
        service, self.service = self.service, None
        if service == "valloc_msg_wait":
            out, width, wait = self.get("QII", pointer)
            check((width, wait) == (20, 0), "unexpected auxiliary allocation")
            self.lend(width)
            self.put("Q", out, MSG)
        elif service == "snd_msg":
            check(self.owned and pointer == MSG, "unowned auxiliary message")
            check(self.get("II", MSG - 12) == (0, 20), "unexpected auxiliary header")
            check(self.get("I", MSG) == (0x15810088,), "unexpected auxiliary kind")
            self.side.append((queue, 20))
            self.owned = False
        else:
            raise ValueError("unexpected auxiliary service")
        self.reply(0)

    def issue(self, seq, cap, mode, look):
        check(type(seq) is int and 0 < seq <= 0xFFFFFFFF, "sequence")
        check(type(cap) is int and cap in range(4), "unmeasured configuration")
        check(type(mode) is int and mode in range(17), "mode")
        check(type(look) is int and look in range(len(SELECTION)), "look")
        check(not self.alloc and not self.locks and not self.owned, "pending packet")
        self.side = []
        self.submitted_bulk = True
        self.base = RAM + 0xB000
        self.u.mem_write(BOX, bytes(0x2800))
        self.put("II", BOX, seq, cap)
        self.put("I", BOX + 0xBC, 1)  # Valid high-ISO NR option for this controlled descriptor.
        self.put("II", BOX + 0xF0, mode, look)
        self.put("I", BOX + 0x2800, 0xFFFFFFFF)
        before = len(self.sent)
        self.run(APP + BULK, BOX, BOX + 0x2800)
        check(len(self.sent) == before + 1 and self.sent[-1] == self.messages[-1], "missing bulk packet")
        check(self.get("I", BOX + 0x2800) == (0,), "application did not finish")
        check(not self.alloc and not self.locks and not self.owned, "outstanding send")
        check(self.side == [(AUX, 20)], "missing auxiliary send")
        packet = self.sent[-1]
        check(len(packet) == 0xA04 and unpack_from("<II", packet) == (0x40630005, seq),
              "unexpected bulk header")
        tag, child_sequence, selector = unpack_from("<III", packet, 0x1BC)
        check(tag == 0x402F0005 and child_sequence == 0, "unexpected colour submessage")
        self.submitted_bulk = False
        return packet, {
            "version": self.version, "caller": "whole-configuration-serializer",
            "descriptor_provider": "host", "cap": cap, "mode": mode, "look": look,
            "sequence": seq, "opcode": 0x4063, "bytes": len(packet),
            "auxiliary_destination": AUX, "auxiliary_bytes": 20, "source": RECV,
            "destination": SEND, "selector": selector, "child_sequence": child_sequence,
            "request_sha256": sha(packet), "sender_returned": True,
            "physical": False, "platform_ipc": False, "camera_ready": False,
            "isp_completion": False, "cp_mode_mapping_confirmed": False,
        }


def bulk_packet(seq=0x80000001, cap=0, mode=10, look=0, version="253"):
    """Get one packet from the original serializer. Interpret cap as a test input only."""
    check(version in APPS and __debug__, "known application and assertions required")
    lib, paths = inputs()
    app = Bulk(lib)
    app.load_app(paths[version].read_bytes())
    try:
        return app.issue(seq, cap, mode, look)
    finally:
        app.close()

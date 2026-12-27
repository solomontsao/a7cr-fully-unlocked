"""Isolated IM → original MWF / media / UX user functions, with no real OS or media.

The comparison runs serially. Temporary additions to the launch fixture's allow-list
are removed on every exit. No archive or prepared evidence supplies branch decisions.
"""
from __future__ import annotations

import gc
import io
import json
import os
import struct
from collections import Counter
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from elftools.elf.elffile import ELFFile

from sd260_firstframe_launch import (
    APP, APP_PINS, DATA, LDR, LR, NATIVE, PC, PINS, REG, Boot, check, read_sources,
)
from sd260_firstframe_launch_controls import Graphics
from sd260_firstframe_osal import SEND

EXTRA = {
    "libSysDef.so": (0x07000000, "642feddd44dc4b8fc2178d64c448066e5b26ffc23c37e0b5b43708bc95dc03eb"),
    "libMWF.so": (0x08000000, "920ba7be60711b22cc6fe65907b335b7cf9573376d9e70ca53ccdb784d867f47"),
    "libInfraMediaMount.so": (0x09000000, "90571d016f5f80b4c8cb4d9ff80c7600d19e0199a1ab7cfa6e9ee5d79587f612"),
    "libInfraMediaDetect.so": (0x0A000000, "4c1dbb303cf9d2d762723e0eb2266309c83aefe7d50f050fc8baa3964e4ea70d"),
}

LIBS = {"lib/" + key: entry[1] for key, entry in EXTRA.items()}
MEDIA = ("IMD-Default", "IMD-RM")
UX = ("uxengine_res1", "uxengine_res2")
SCHEDULES = {
    "query-held": (),
    "media-first": (*MEDIA, "AppFw", *UX),
    "app-first": ("AppFw", *reversed(UX), *reversed(MEDIA)),
}
LOG = ("_ZN7Monitor4Init", "_ZN6MonLib4Init", "_ZN6MonLib10MsgNewLine",
       "_ZN6MonDrv", "_ZNK7MonCtrl", "_ZN6MonLib9ConPut")
CONFIG = "_ZN24InfraMediaDetectThreadRM15GetRMConfigInfoEP16mcmnd_rmcfg_info"
EVENTS = "_ZN3MWF13EventReceiver11GetEvtCountEv"
RECEIVE = "_ZN3MWF13EventReceiver9RecvEventEPNS_6ObjMsgE"
REGISTER = "_ZN3MWF12EventWrapper16RegisterCallBackEjPFvPviS1_jES1_"
CALLBACK = "_ZN3MWF12EventWrapper13CallBackPointEPvS1_"
MONITORED = (151, 176, 175)


class QueryHeld(Exception):
    """Stop at the first external queue query before supplying any status."""


class Trial(Graphics):
    def __init__(self, parts, case):
        super().__init__(parts, original_graphics=False)
        self.dispatch = {**NATIVE, 151: ("libMWF.so", "MWF_Init")}
        self.case = case
        self.heap = DATA + 0x200000
        self.u.mem_map(self.heap, 8 << 20)
        self.entry = {}
        self.ctors = []
        self.media = False
        self.bound, self.done, self.resource = {}, {}, {}
        self.thread = ""
        self.waits, self.result = {}, {}
        self.wait_pairs, self.conds, self.mutexes = {}, set(), set()
        self.pending = {}
        self.calls = Counter()
        self.queries, self.registrations, self.wrapper_ids = [], [], []
        self.outputs_seen = Counter()
        self.dynamic_ids = set()
        self._load_media()
        self.watch = {self.entry[s]: s for s in (CONFIG, EVENTS, RECEIVE, REGISTER, CALLBACK)}
        app = ELFFile(io.BytesIO(parts[APP]))
        imports = app.get_section_by_name(".dynsym").get_symbol_by_name(RECEIVE)
        check(imports and imports[0]["st_shndx"] == "SHN_UNDEF", "missing application event import")

    def _load_media(self):
        # Same mapping rules as the launch model. Resolve additional inter-library
        # data references in non-executable writable segments, in the guest only.
        for name, (base, _) in EXTRA.items():
            label = "lib/" + name
            self.load(label, base)
            elf = ELFFile(io.BytesIO(self.parts[label]))
            sym = elf.get_section_by_name(".dynsym")
            self.entry.update({s.name: base + s["st_value"] for s in sym.iter_symbols()
                               if s.name and s["st_shndx"] != "SHN_UNDEF"})
            init = elf.get_section_by_name(".init_array")
            check(init["sh_size"] == 8, "unexpected service initializers")
            self.ctors.append(self.g(base + init["sh_addr"]))
        for name, (base, _) in EXTRA.items():
            elf = ELFFile(io.BytesIO(self.parts["lib/" + name]))
            sym = elf.get_section_by_name(".dynsym")
            data = [(s["p_vaddr"], s["p_vaddr"] + s["p_filesz"]) for s in elf.iter_segments()
                    if s["p_type"] == "PT_LOAD" and s["p_flags"] & 3 == 2]
            for dst, info, add in struct.iter_unpack("<QQq", elf.get_section_by_name(".rela.dyn").data()):
                if (info & 0xFFFFFFFF) not in (257, 1025):
                    continue
                symbol = sym.get_symbol(info >> 32).name
                address = self.entry.get(symbol, self.cxx.get(symbol))
                if address is not None:
                    check(any(lo <= dst <= hi - 8 for lo, hi in data), "non-data relocation")
                    self.w(base + dst, address + add)

    def mem(self, size=256):
        address = self.heap
        self.heap += (size + 15) & ~15
        check(0 <= size and self.heap < DATA + 0xA00000, "MWF fixture heap exhausted")
        self.sizes[address] = size
        return address

    def tick(self, u, addr, size, data):
        sym = self.plt.get(addr)
        if sym in ("osal_snd_msg", "osal_snd_sync_msg", "osal_snd_sync_direct"):
            self.outputs_seen[u.reg_read(REG[0]) & 0xFFFFFFFF] += 1
        if addr in self.watch:
            name = self.watch[addr]
            self.calls[name] += 1
            if name == EVENTS:
                check(self.thread == MEDIA[0], "unexpected receiver")
            if name in (CONFIG, EVENTS):
                ret = u.reg_read(LR)
                check(ret not in self.pending and name not in self.result, "unexpected nested result")
                self.pending[ret] = name
            if name == REGISTER:
                self.wrapper_ids.append(u.reg_read(REG[1]) & 0xFFFFFFFF)
        if addr in self.pending:
            self.result[self.pending.pop(addr)] = u.reg_read(REG[0]) & 0xFFFFFFFF
        if self.media and sym in self.entry and not sym.startswith(LOG):
            u.reg_write(PC, self.entry[sym])
            return
        if self.services:
            ident = self.services[-1][1]
            if ident in MONITORED:
                if addr == self.entry[self.dispatch[ident][1]]:
                    check(ident not in self.bound, "duplicate service entry")
                    self.bound[ident] = u.reg_read(LR)
                if self.bound.get(ident) == addr and ident not in self.done:
                    self.done[ident] = u.reg_read(REG[0]) & 0xFFFFFFFF
                    self.media = False
        super().tick(u, addr, size, data)

    def external(self, s, t, v, b, l, *args):
        ident = self.services[-1][1] if self.services else None
        if ident in MONITORED:
            module, method = self.dispatch[ident]
            if s == "dlopen":
                check(self.c(t).decode("ascii") == module, "unexpected service")
                self.handles[ident] = self.mem(64)
                return self.handles[ident]
            if s == "dlsym":
                check(t == self.handles[ident] and self.c(v).decode("ascii") == method, "wrong entry")
                self.media = True
                self.requests[ident] = len(self.services)
                return self.entry[method]
        if self.media or self.ux_entered:
            if s == "osal_create_waitable_thread":
                name = self.c(self.g(t)).decode("ascii")
                check(name in (*MEDIA, *UX, "mwf_monitor_input") and name not in self.resource,
                      "unexpected resource")
                self.resource[name] = self.g(t + 16), self.g(t + 24)
                # Freeze AppFw at its second create request. Only the scheduler
                # observes that request and dispatches the two captured entries.
                if name == UX[1]:
                    return None
                self.w(v, 2000 + len(self.resource))
                return 0
            if s == "pthread_mutex_init":
                self.mutexes.add(t)
            if s == "pthread_cond_init":
                self.conds.add(t)
            if s == "pthread_mutex_destroy":
                self.mutexes.discard(t)
            if s == "pthread_cond_destroy":
                self.conds.discard(t)
            if s in ("pthread_cond_wait", "pthread_cond_timedwait"):
                check(self.thread in MEDIA + UX and self.thread not in self.wait_pairs, "unexpected wait")
                check(t in self.conds and v in self.mutexes and v in self.locks, "unprepared wait")
                self.wait_pairs[self.thread] = (t, v)
                return None
        if self.media:
            if s.startswith(("mcmn_drv_", "mcmn_rmcmnd_", "mmap", "Backup_write")):
                raise ValueError("unexpected device request")
            if s.startswith(LOG) or s in ("mcmn_log_setversion", "mcmn_log_record",
                                          "mcmn_log_getdeviceid", "pthread_cond_broadcast"):
                return 0
            if s in ("Backup_read", "Backup_read_8Byte", "Backup_get_datasize", "open", "open64",
                     "osal_snd_sync_direct", "osal_snd_sync_msg"):
                return -1
            if s == "osal_stat_msgq":
                self.queries.append(t & 0xFFFFFFFF)
                if self.case == "query-held":
                    raise QueryHeld
                return -1
            if s == "osal_dynamic_id":
                check(t in (41, 42), "unexpected dynamic ID kind")
                assigned = 0x60000000 + self.count[s]
                self.dynamic_ids.add(assigned)
                self.w(b, assigned, 4)
                return 0
            if s in ("osal_reg_msg_queue_cb", "osal_reg_sync_msg_queue_cb"):
                if s == "osal_reg_sync_msg_queue_cb":
                    check(b == self.entry[CALLBACK], "unexpected callback")
                    self.registrations.append(t & 0xFFFFFFFF)
                self.w(v, self.mem(8))
                return 0
            if s == "strstr":
                index = self.c(t).find(self.c(v))
                return t + index if index != -1 else 0
            if s == "gettimeofday":
                self.w(t, 1)
                self.w(t + 8, 0)
                return 0
        return super().external(s, t, v, b, l, *args)

    def _initializers(self, pointers):
        for entry in pointers:
            self.start(entry, (), 0x7F000)
            self.run()
            check(self.hit is None, "unresolved initializer")

    def execute(self):
        loader = Boot(self.parts, LDR)
        loader.start(loader.main, loader.argv(["/usr/" + LDR]))
        loader.run()
        check(loader.plt.get(loader.hit) == "execve", "incomplete IM request")
        self.media = True
        self._initializers(self.ctors)
        self.media = False
        self.ux_provider = True
        self._initializers(self.g(ptr) for ptr in self.constructors)
        self.ux_provider = False
        self.fault = "defer-131"  # Dispatch the actual request below, on the requested host schedule.
        try:
            self.launch(loader.generated, (1, 2, 4))
        except QueryHeld:
            check(self.case == "query-held" and tuple(self.done) == (151, 176)
                  and 131 not in self.threads and tuple(self.pending.values()) == (CONFIG,),
                  "incorrect suspended service")
        else:
            check(self.case != "query-held" and len(self.services) == 133 and tuple(self.done) == MONITORED,
                  "incorrect completed services")
            for i, name in enumerate(SCHEDULES[self.case]):
                self.thread = name
                self.media = name in MEDIA
                entry, arg = self.threads[131] if name == "AppFw" else self.resource[name]
                self.start(entry, (arg,), 0xEF000 - i * 0x10000)
                self.run()
                self.waits[name] = self.plt.get(self.hit)
            check(len(self.wait_pairs) == 4 and all(len(set(axis)) == 4
                  for axis in zip(*self.wait_pairs.values())), "overlapping or missing waits")
            check(not self.pending and self.ux_requested and self.ux_entered, "partial UX observation")
        check(tuple(self.bound) == MONITORED and self.wrapper_ids == self.registrations,
              "disagreement between native wrappers and OS calls")
        check(not self.slots and not self.calls[CALLBACK] and not self.calls[RECEIVE]
              and self.outputs_seen[SEND] == 0,
              "unexpected event delivery, placeholder or colour destination")
        return {
            "schedule": self.case,
            "im_requests": len(self.services),
            "initializers_entered": list(self.bound),
            "initializers_returned": list(self.done),
            "mount_u32": self.done[176], "detect_u32": self.done.get(175),
            "query_queues": self.queries, "rm_config_u32": self.result.get(CONFIG),
            "sync_callbacks": len(self.registrations), "callback_invocations": self.calls[CALLBACK],
            "fixed_media_queues": [q for q in self.registrations if q not in self.dynamic_ids],
            "thread_requests": list(self.resource), "waits": self.waits,
            "distinct_wait_pairs": len(self.wait_pairs),
            "event_count": self.result.get(EVENTS), "receive_calls": self.calls[RECEIVE],
            "app_created": 131 in self.threads, "ux_init_entered": self.ux_entered,
            "ux_init_returned": False, "colour_queue_sends": self.outputs_seen[SEND],
        }


def compare():
    sources = {
        "2.11": Path(os.environ["A7CR_TEST_PROGRAMS"]),
        "2.53": Path(os.environ["A7CR_NATIVE_N15_SOURCE"]),
        "2.70": Path(os.environ["A7CR_CONTROL_270_AP"]).with_name("n15.img"),
    }
    results, digests = [], {}
    with patch.dict(PINS, LIBS):
        for version, source in sources.items():
            parts = read_sources(source, version)
            digests[version] = sha256(parts[APP]).hexdigest()
            check(len(parts) == 13 and digests[version] == APP_PINS[version], "wrong application set")
            rows = []
            for case in SCHEDULES:
                rows.append(Trial(parts, case).execute())
                gc.collect()
            results.append(rows)
            del parts
            gc.collect()
        check(results[0] == results[1] == results[2], "application behavior differs, review separately")
        return {
            "applications": digests, "shared_files": dict(sorted(PINS.items())),
            "same_observations": True, "cases": results[0],
            "emulated_os": True, "emulated_graphics_service": True,
            "camera_connected": False, "scan_observed": False, "natural_colour_selected": False,
        }


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))

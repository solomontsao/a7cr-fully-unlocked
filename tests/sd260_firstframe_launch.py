"""Read-only A7CR userspace launch study for pinned local imaging fixtures.

The wrapper runs only selected AArch64 application functions under Unicorn.
It does not invoke the guest loader, kernel, drivers or any host camera service.
Only the original linker/OS API call boundaries listed below are modeled.
"""
from __future__ import annotations

import io
import os
import re
import stat
import struct
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

import unicorn as un
import unicorn.arm64_const as a
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
BIN = "bin/im.elf"
LDR = "bin/bootin.elf"
DB = "lib/libIMDB.so"
APP = "lib/appFw.so"
CPP = "lib/libstdc++.so.6.0.22"
GCC = "lib/libgcc_s.so.1"
IC = "lib/libInfraInterchipDatatrans.so"
GRAPHICS = "lib/libObj.so"
DATAFLOW = "lib/dataflowInfraFramework.so"
APP_INIT = "Application_System_Init"
IC_INIT = "interchip_transfer_user_init"
PINS = {
    GRAPHICS: "c0897d72a40bf0a161fa7f89e9a34eef4d19e0506c7817a5c11a6f53897cdbbc",
    DATAFLOW: "620e04a9cd51e65bd190ed1d5459b7235ff5a4109bc6498df342972621991d47",
    BIN: "5171f576d8b76cfbf15581389183b390c445bd6ff9dd97fd6668c5f64e77dc91",
    LDR: "dab3ce4b6c28a6c9ffd9f0b893dce1d08f3ee7302a09df87e518409e728be2f2",
    DB: "14f3cd439bf27a6878b97d155c3cd97cc534a57395f922aed56e59a5b8b32f31",
    GCC: "9a348469b43aaf815f32104139a62116ef1247662a965b24e38e88e574814805",
    CPP: "28f2d082aea5206c42ba15664f39e2eaf7febed8f6264305e7e16aa44c878389",
    IC: "f110314281585f5be5d6315c0905e7d8adb878652433c84b6ca33bae7dda3367",
}
APP_PINS = {
    "2.11": "10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a",
    "2.53": "d2d721f76d49a7104482ede1b8af6067d95feecc8c77b7433c051a1f2ccff06f",
    "2.70": "005f129913e7aa4aa31bc93faf9ef9c8ad41c1a933fc74b3c2d5f5f5651786a8",
}
N15_PINS = {
    "2.53": "7bcb7c30453496486b220f01178d185bba0da813bab8bb0dbe5663d3e4421210",
    "2.70": "b23dacd2d841348e5dcf24bbf5b7072b97cdb818f2b83ded93b9968ffd65a988",
}
INIT_PIN = "d35dbe2a4221dd4d9801a2e0119b9fc98eed034b401d63651f7db47df05add2d"
REG = [getattr(a, "UC_ARM64_REG_X%d" % i) for i in range(31)]
SP, PC, LR = a.UC_ARM64_REG_SP, a.UC_ARM64_REG_PC, a.UC_ARM64_REG_LR
# These virtual addresses are internal to the model.
DATA = 0x30000000
DONE = DATA + 0xB0000
NATIVE = {
    642: (Path(IC).name, IC_INIT),
    176: ("libInfraMediaMount.so", "InfraMediaMount_Init"),
    175: ("libInfraMediaDetect.so", "InfraMediaDetect_Init"),
    131: (Path(APP).name, APP_INIT),
}
BOUNDARIES = {642: ("icdt_u_rcv", "osal_rcv_msg_tmo"), 131: ("AppFw", "uxengine_init2")}
SITES = {
    642: IC_INIT, 151: "MWF_Init", 207: "InfraMediaConfig_Init",
    213: "mcmn_init", 197: "InfraFsys_Init", 176: "InfraMediaMount_Init",
    175: "InfraMediaDetect_Init", 131: APP_INIT,
}


def check(condition, why):
    if not condition:
        raise ValueError(why)


def read_sources(source, version="2.53"):
    """Read only the fixed subset. No physical drives, extraction, or generic ELF input."""
    path = Path(source)
    pins = {**PINS, APP: APP_PINS[version]}
    if version == "2.11":
        parts = {}
        for relative in pins:
            file = path / relative
            check(file.is_file() and not file.is_symlink(), "normal application file required")
            check(file.stat().st_size <= 100_000_000, "application too large")
            parts[relative] = file.read_bytes()
    else:
        check(path.is_file() and path.stat().st_size == 770073600, "expected offline N15")
        sys.path.insert(0, str(ROOT / "engine/vendor"))
        try:
            from fwtool.archive.ext2 import readExt2
        finally:
            sys.path.pop(0)
        parts = {}
        with path.open("rb") as image:
            digest = sha256()
            for chunk in iter(lambda: image.read(1 << 20), b""):
                digest.update(chunk)
            check(digest.hexdigest() == N15_PINS[version], "wrong N15 source")
            image.seek(0)
            for entry in readExt2(image):
                key = entry.path.strip("/")
                if key not in pins:
                    continue
                check(stat.S_ISREG(entry.mode) and key not in parts, "invalid module")
                parts[key] = b"".join(iter(lambda: entry.contents.read(65536), b""))
                check(len(parts[key]) == entry.size, "module short read")
    check(parts.keys() == pins.keys(), "incomplete launch fixture")
    for key, expected in pins.items():
        check(sha256(parts[key]).hexdigest() == expected, "wrong " + key)
    return parts


class NativeModules:
    """Map a pinned userspace dependency into an isolated application CPU."""

    def runtime_symbol(self, name):
        return name in self.cxx and name.startswith((
            "_ZSt11_Hash", "_ZNKSt8__detail20_Prime_rehash_policy", "__float",
            "__trunc", "__mul", "__div", "__subtf", "__addtf", "__fixtf", "__fixunstf",
            "__extend", "__gttf", "__lttf", "__getf", "__letf", "__eqtf", "__netf", "__unordtf"
        ))

    def load(self, label, offset):
        raw = self.parts[label]
        pin = sha256(raw).hexdigest()
        check(pin in APP_PINS.values() if label == APP else pin == PINS[label], "image changed")
        e = ELFFile(io.BytesIO(raw))
        symbols = e.get_section_by_name(".dynsym")
        check(e.header.e_machine == "EM_AARCH64" and e.little_endian, "unsupported image")
        self.starts[label] = offset + e.get_section_by_name(".text")["sh_addr"]
        if label == DB:
            self.exports = {s.name: s["st_value"] + offset for s in symbols.iter_symbols()
                            if s.name.startswith("IMDB_") or s.name == "imdb_raw"}
        if label in (GCC, CPP):
            self.cxx.update({s.name: offset + s["st_value"] for s in symbols.iter_symbols()
                             if s.name and s["st_shndx"] != "SHN_UNDEF"})
        if label in (APP, IC):
            name = APP_INIT if label == APP else IC_INIT
            sym = symbols.get_symbol_by_name(name)[0]
            self.addr[name] = offset + sym["st_value"]
            if label == IC:
                transfer = symbols.get_symbol_by_name("interchip_transfer_async")[0]
                self.addr["interchip_transfer_async"] = offset + transfer["st_value"]
            if label == APP:
                start = next(e.address_offsets(sym["st_value"]))
                init = raw[start:start + sym["st_size"]]
                check(len(init) == 264 and sha256(init).hexdigest() == INIT_PIN, "init changed")
                # Only the AppFw thread registry constructor, not a process loader.
                self.ctor = offset + e.get_section_by_name(".init_array")["sh_addr"] + 335 * 8
        start = offset + e.get_section_by_name(".plt")["sh_addr"] + 32
        table = e.get_section_by_name(".rela.plt").iter_relocations()
        for i, r in enumerate(table):
            self.plt[start + i * 16] = symbols.get_symbol(r["r_info_sym"]).name
        for segment in e.iter_segments():
            if segment["p_type"] != "PT_LOAD":
                continue
            address = offset + segment["p_vaddr"]
            page = address & ~4095
            size = (address - page + segment["p_memsz"] + 4095) & ~4095
            self.u.mem_map(page, size)
            data = bytearray(segment.data())
            if label not in (BIN, LDR) and segment["p_flags"] & 2:
                # Local relative and defined data relocations. Imports go to named providers.
                reloc = e.get_section_by_name(".rela.dyn").data()
                for dest, info, add in struct.iter_unpack("<QQq", reloc):
                    at = dest - segment["p_vaddr"]
                    if at < 0 or at + 8 > len(data):
                        continue
                    kind = info & 0xFFFFFFFF
                    if kind == 1027:
                        value = offset + add
                    elif kind == 1025 and symbols.get_symbol(info >> 32)["st_shndx"] != "SHN_UNDEF":
                        value = offset + symbols.get_symbol(info >> 32)["st_value"] + add
                    else:
                        continue
                    struct.pack_into("<Q", data, at, value)
            self.u.mem_write(address, bytes(data))


class Window(NativeModules):
    """An isolated AArch64 process with bounded temporary data and named imports."""

    dispatch = NATIVE

    def __init__(self, parts, name):
        self.u = un.Uc(un.UC_ARCH_ARM64, un.UC_MODE_ARM)
        self.u.mem_map(DATA, 0x100000)
        self.parts = parts
        self.plt = {}
        self.starts = {}
        self.count = Counter()
        self.outputs = []
        self.exports = {}
        self.hit = None
        self.context = "main"
        self.alloc = DATA + 0x20000
        self.name = name
        self.services = []
        self.children = {}
        self.actions = []
        self.addr = {}
        self.cxx = {}
        self.load(name, 0)
        if name == BIN:
            self.load(DB, 0xA00000)
        self.main = self.starts[name]
        self.u.hook_add(un.UC_HOOK_CODE, self.tick)
        self.u.hook_add(un.UC_HOOK_INTR, self.stop)

    def stop(self, *args):
        raise RuntimeError("guest interrupt outside application scope")

    def w(self, addr, val, n=8):
        self.u.mem_write(addr, int(val).to_bytes(n, "little"))

    def g(self, addr, n=8):
        return int.from_bytes(self.u.mem_read(addr, n), "little")

    def mem(self, size=256):
        cur = self.alloc
        self.alloc += (size + 15) & ~15
        check(size >= 0 and self.alloc < DATA + 0x70000, "scratch exhausted")
        return cur

    def put(self, data):
        addr = self.mem(len(data) + 1)
        self.u.mem_write(addr, data + b"\0")
        return addr

    def c(self, addr, n=512):
        if not addr:
            return b""
        block = bytes(self.u.mem_read(addr, min(n, 4096 - (addr & 4095))))
        if b"\0" not in block and n > len(block):
            return block + self.c(addr + len(block), n - len(block))
        return block.split(b"\0", 1)[0]

    def answer(self, value):
        self.u.reg_write(REG[0], int(value) & 0xFFFFFFFFFFFFFFFF)
        self.u.reg_write(PC, self.u.reg_read(LR))

    def tick(self, u, addr, size, data):
        if addr in self.plt:
            sym = self.plt[addr]
            self.count[sym] += 1
            if sym.startswith("IMDB_") and sym in self.exports:
                u.reg_write(PC, self.exports[sym])
                return
            value = self.external(sym, *(u.reg_read(k) for k in REG[:8]))
        elif self.name == BIN and addr - self.main == 0x3EE4:
            # IM dispatch. Observe every request. Only four services use original lookup.
            ident = u.reg_read(REG[0])
            self.services.append((self.context, ident))
            if ident in self.dispatch:
                return
            value = 0
        else:
            return
        if value is None:
            self.hit = addr
            u.emu_stop()
        else:
            self.answer(value)

    def external(self, s, t, v, b, l, *others):
        if s in ("strncmp", "strcmp"):
            size = b if s == "strncmp" else 128
            x, y = self.c(t, size), self.c(v, size)
            return (x > y) - (x < y)
        if s in ("strnlen", "strlen"):
            return len(self.c(t, v if s == "strnlen" else 256))
        if s == "strncpy":
            self.u.mem_write(t, self.c(v, b).ljust(b, b"\0"))
            return t
        if s == "strncat":
            self.u.mem_write(t, self.c(t, 1024) + self.c(v, b) + b"\0")
            return t
        if s == "memcpy":
            self.u.mem_write(t, bytes(self.u.mem_read(v, b)))
            return t
        if s == "memset":
            self.u.mem_write(t, bytes([v & 255]) * b)
            return t
        if s in ("malloc", "_Znwm"):
            return self.mem(t)
        if s == "osal_valloc_msg_wait":
            check(0 < b < 4096, "bad message width")
            self.w(v, self.mem(b))
            return 0
        if s == "osal_reg_sync_msg_queue_cb":
            self.w(v, self.mem(8))
            return 0
        if s == "osal_snd_sync_msg":
            self.outputs.append(("sync", t, self.g(v, 4)))
            return 0
        if s == "osal_create_waitable_thread":
            arg = self.g(t + 24)
            self.children[arg] = self.g(t + 16)
            self.actions.append(("create", arg))
            self.w(v, arg)
            return 0
        if s == "osal_wait_thread_exit":
            self.actions.append(("wait", t))
            return None
        if s in ("osal_thread_id", "getpid"):
            return 1
        if s == "osal_dynamic_id":
            if t == 50:
                self.w(b, 0x6000 + self.count[s], 4)
            return 0
        if s in ("osal_free_msg", "osal_snd_msg", "osal_set_msg_src", "osal_set_cpu",
                 "osal_unreg_msg_queue_cb", "osal_sig_sem", "osal_wai_sem_tmo",
                 "free", "printf", "puts", "perror", "putchar", "signal", "__cxa_atexit",
                 "Backup_write", "close", "usleep", "sleep", "dlerror", "dlclose", "_ZdlPv", "_ZdlPvm"):
            return 0
        if s == "snprintf":
            fmt = self.c(b).replace(b"%p", b"0x%x")
            values = iter((l, *others))
            params = []
            for key in re.findall(rb"%[-0-9.]*([sudxXc])", fmt):
                x = next(values)
                params.append(self.c(x) if key == b"s" else x)
            text = fmt % tuple(params)
            if v:
                self.u.mem_write(t, text[:v - 1] + b"\0")
            return len(text)
        raise RuntimeError("unmodeled application call " + s)

    def argv(self, items):
        ptr = self.mem(8 * (len(items) + 2))
        for i, text in enumerate(items):
            self.w(ptr + 8 * i, self.put(text.encode("ascii")))
        return len(items), ptr, ptr + 8 * (len(items) + 1)

    def start(self, addr, args, stack=0x9F000):
        for reg, x in zip(REG, (*args, *([0] * (31 - len(args))))):
            self.u.reg_write(reg, x)
        self.u.reg_write(LR, DONE)
        self.u.reg_write(SP, DATA + stack)
        self.u.reg_write(PC, addr)

    def run(self):
        self.hit = None
        self.u.emu_start(self.u.reg_read(PC), DONE, count=400000)
        check(self.u.reg_read(PC) == DONE or self.hit is not None, "instruction budget")
        return self.u.reg_read(REG[0])


class Boot(Window):
    """Use the child's attempted exec arguments. Never launch a real process."""

    def external(self, s, t, v, b, l, *others):
        if s in ("open", "__xstat", "getrlimit", "gethostname", "Backup_read"):
            return -1
        if s == "__errno_location":
            return DATA + 0x100
        if s in ("pthread_create", "pthread_detach", "fork", "fcntl", "daemon",
                 "setenv", "unsetenv", "putenv", "mkdir", "mount"):
            return 0
        if s == "strtok_r":
            ptr = t or self.g(b)
            delimit = self.c(v)
            token = self.c(ptr)
            start = len(token) - len(token.lstrip(delimit))
            if start == len(token):
                return 0
            stop = next((i for i in range(start, len(token)) if token[i] in delimit), len(token))
            self.w(b, ptr + stop + int(stop < len(token)))
            self.w(ptr + stop, 0, 1)
            return ptr + start
        if s == "execve":
            check(self.c(t) == b"/usr/bin/im.elf", "unexpected application")
            self.generated = []
            for i in range(42):
                p = self.g(v + 8 * i)
                if not p:
                    break
                self.generated.append(self.c(p).decode("ascii"))
            check(len(self.generated) == 10, "unexpected bootin argument count")
            return None
        return super().external(s, t, v, b, l, *others)


class Start(Window):
    def __init__(self, parts, fault):
        super().__init__(parts, BIN)
        self.fault = fault
        self.called = {}
        self.returns = {}
        self.requests = {}
        self.threads = {}
        self.endpoints = {}
        self.icdt_queue = None
        self.slots = {}
        self.handles = {}
        self.loading = False
        self.prepared = False
        self.load(IC, 0x2000000)
        self.load(GCC, 0x6000000)
        self.load(CPP, 0x4000000)
        self.load(APP, 0xC000000)

    def tick(self, u, addr, size, data):
        sym = self.plt.get(addr)
        if self.runtime_symbol(sym):
            u.reg_write(PC, self.cxx[sym])
            return
        if self.services:
            ident = self.services[-1][1]
            if addr in (self.addr[APP_INIT], self.addr[IC_INIT]):
                check(self.addr[NATIVE[ident][1]] == addr and ident not in self.called, "wrong entry")
                self.called[ident] = u.reg_read(LR)
            elif self.called.get(ident) == addr and ident not in self.returns:
                self.returns[ident] = u.reg_read(REG[0]) & 0xFFFFFFFF
        if addr in self.slots:
            # Media calls are reached, never treated as media-ready observations.
            self.answer(0)
            return
        if sym in ("uxengine_init2", "osal_rcv_msg_tmo"):
            self.hit = addr
            u.emu_stop()
            return
        super().tick(u, addr, size, data)

    def external(self, s, t, v, b, l, *others):
        ident = self.services[-1][1] if self.services else None
        if s == "dlopen":
            check(self.c(t).decode("ascii") == NATIVE[ident][0], "wrong IM module")
            self.handles[ident] = self.mem(64)
            if ident == 131:
                self.loading = True
                return None
            return self.handles[ident]
        if s == "dlsym":
            label = self.c(v).decode("ascii")
            check(t == self.handles[ident] and label == NATIVE[ident][1], "wrong IM export")
            self.requests[ident] = len(self.services)
            if self.fault == "missing-" + str(ident):
                return 0
            if label in self.addr:
                return self.addr[label]
            check(ident in (175, 176), "unexpected media export")
            addr = DATA + 0x1000 + len(self.slots) * 16
            self.slots[addr] = label
            return addr
        if s == "osal_create_waitable_thread" and self.u.reg_read(LR) >= 0x2000000:
            check(self.c(self.g(t)).decode("ascii") == BOUNDARIES[ident][0], "wrong thread")
            if self.fault == "refuse-" + str(ident):
                return -1
            self.threads[ident] = self.g(t + 16), self.g(t + 24)
            self.w(v, ident + 1000)
            return 0
        return super().external(s, t, v, b, l, *others)

    def run_group(self, group):
        ctx = self.u.context_save()
        self.context = group
        self.start(self.children[group], (group,), 0x90000 - (1, 2, 4, 15).index(group) * 0x4000)
        self.run()
        if self.loading:
            self.loading = False
            check(group == 15 and not self.prepared, "unexpected app preload")
            saved = self.u.context_save()
            self.start(self.g(self.ctor), (), 0x78000)
            self.run()
            check(self.hit is None, "incomplete constructor")
            self.prepared = True
            self.u.context_restore(saved)
            self.answer(self.handles[131])
            self.run()
        check(self.hit is None, "incomplete IM group")
        self.u.context_restore(ctx)
        self.context = "main"

    def run_endpoint(self, ident):
        if ident not in self.threads or self.fault == "defer-" + str(ident):
            return
        saved = self.u.context_save()
        entry, arg = self.threads[ident]
        self.start(entry, (arg,), 0xCF000 if ident == 642 else 0xEF000)
        self.run()
        check(self.plt.get(self.hit) == BOUNDARIES[ident][1], "unconfirmed thread endpoint")
        self.endpoints[ident] = self.plt[self.hit]
        if ident == 642:
            self.icdt_queue = self.u.reg_read(REG[0]) & 0xFFFFFFFF
        self.u.context_restore(saved)

    def launch(self, argv, order):
        self.start(self.main, self.argv(argv))
        self.run()
        check(tuple(self.children) == (1, 2, 4), "unexpected first groups")
        check(self.actions[-1] == ("wait", 1), "first join")
        self.run_endpoint(642)
        self.joined = []
        for group in order:
            self.run_group(group)
        for group in (1, 2, 4):
            check(self.actions[-1] == ("wait", group), "unexpected join")
            if self.fault == "hold-" + str(group):
                return
            self.joined.append(group)
            self.answer(0)
            self.run()
        check(self.actions[-1] == ("wait", 15), "unexpected application group")
        self.run_group(15)
        self.run_endpoint(131)


def observe(parts, *, order=(1, 2, 4), fault=""):
    """Only raw observations get returned. A stopped import never counts as a reply."""
    check(sorted(order) == [1, 2, 4], "invalid scheduler order")
    faults = {f"{kind}-{ident}" for kind in ("missing", "refuse", "defer") for ident in (642, 131)}
    check(fault in faults | {"", "hold-1", "hold-2", "hold-4"}, "invalid observation control")
    loader = Boot(parts, LDR)
    loader.start(loader.main, loader.argv(["/usr/" + LDR]))
    loader.run()
    check(loader.plt.get(loader.hit) == "execve", "IM request not observed")
    stage = Start(parts, fault)
    stage.launch(loader.generated, order)
    rows = [{"request": i, "group": group, "name": SITES[ident]}
            for i, (group, ident) in enumerate(stage.services, 1) if ident in SITES]
    event = {
        "event": APP_INIT, "request": stage.requests.get(131),
        "app_sha256": sha256(parts[APP]).hexdigest(),
        "provider": "host", "physical": False, "hardware_acceptance": "pending",
        "camera_io": False, "natural_worker": False, "platform_ipc": False, "media_ready": False,
        "application_requested": 131 in stage.requests,
        "application_init_entered": 131 in stage.called,
        "application_init_returned": 131 in stage.returns,
        "application_init_result": stage.returns.get(131),
        "thread_created": 131 in stage.threads,
        "application_thread_entered": 131 in stage.endpoints,
        "application_thread_returned": False, "last_native_call": stage.endpoints.get(131),
        "ux_returned": False,
        "icdt_request": stage.requests.get(642), "icdt_init_entered": 642 in stage.called,
        "icdt_receive_queue": stage.icdt_queue,
        "icdt_init_returned": 642 in stage.returns, "icdt_init_result": stage.returns.get(642),
        "icdt_thread_created": 642 in stage.threads,
        "icdt_receive_called": 642 in stage.endpoints,
        "icdt_last_native_call": stage.endpoints.get(642), "icdt_receive_returned": False,
    }
    return {
        "application": event, "bootin_im_argc": len(loader.generated),
        "requests": len(stage.services), "order": list(order), "joined": stage.joined,
        "observations": rows, "group15_join_returned": False, "fault": fault,
    }


def run_launch(on_application, *, n15=None):
    """Call a host continuation once, with the in-memory event from the 2.53 fixture."""
    from tools.native_recipe.firstframe_launch import verify
    if n15 is None:
        n15 = os.environ["A7CR_NATIVE_N15_SOURCE"]
    report = observe(read_sources(n15))
    verify(report)
    result = on_application(dict(report["application"]))
    return result, report

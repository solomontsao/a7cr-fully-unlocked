"""Independent offline controls for the imaging launch study."""
from __future__ import annotations

import io
import re
import struct

from elftools.elf.elffile import ELFFile

from sd260_firstframe_launch import (
    DATA, DATAFLOW, GRAPHICS, IC, LDR, LR, NATIVE, PC,
    Boot, Start, Window, check, un,
)
from sd260_firstframe_osal import RECV, SEND

ICDT_SEND = 0x02820746
ICDT_RECV = 0x0282078F


class Transfer(Window):
    """Observe the original async API up to the OSAL provider. No IPC is issued."""

    sample = bytes(range(1, 41))
    status = 0x13572468

    def __init__(self, parts, case):
        super().__init__(parts, IC)
        self.case = case
        self.calls = []
        self.message = None
        self.copied = None
        self.alloc_size = None
        self.input = self.put(self.sample)
        self.read = set()
        self.u.hook_add(un.UC_HOOK_MEM_READ, self.observe_read, begin=self.input,
                        end=self.input + len(self.sample) - 1)

    def observe_read(self, u, access, address, size, value, data):
        self.read.update(range(address - self.input, address - self.input + size))

    def external(self, s, queue, arg, size, wait, *others):
        check(queue == ICDT_SEND, "wrong ICDT service")
        self.calls.append(s)
        if s == "osal_valloc_msg_wait":
            check(size == 48 and wait == 1, "unexpected ICDT message")
            self.alloc_size = size
            if self.case == "no-allocation":
                return -1
            self.message = self.mem(size)
            fill = 0 if self.case == "unwritten-zero" else 0xA5
            self.u.mem_write(self.message, bytes([fill]) * size)
            self.w(arg, self.message)
            return 0
        check(arg == self.message, "message ownership")
        if s == "osal_snd_sync_msg":
            self.copied = bytes(self.u.mem_read(arg, 40))
            check(self.copied == self.sample, "request changed")
            tail = self.g(arg + 40, 8)
            check(tail == (0 if self.case == "unwritten-zero" else 0xA5A5A5A5A5A5A5A5),
                  "unexpected status initialization")
            if self.case == "held":
                return None
            if self.case == "send-failed":
                return -1
            if self.case == "replied":
                self.w(arg + 40, self.status, 4)
            return 0
        if s == "osal_free_msg":
            return 0
        raise RuntimeError("unmodeled ICDT call")

    def trace(self):
        self.start(self.addr["interchip_transfer_async"], (self.input,))
        result = self.run()
        held = self.hit is not None
        if held:
            check(self.plt[self.hit] == "osal_snd_sync_msg", "invalid stop")
        if self.case != "no-allocation":
            check(self.read == set(range(40)), "input read mismatch")
        return {
            "case": self.case, "calls": self.calls, "input_bytes_read": len(self.read),
            "allocation_requested": self.alloc_size, "input_copied": self.copied == self.sample,
            "function_returned": not held, "return_u32": None if held else result & 0xFFFFFFFF,
            "free_calls": self.calls.count("osal_free_msg"),
        }


def transport_controls(parts, event):
    queues = {
        "icdt_synchronous_request": ICDT_SEND, "icdt_receive": event["icdt_receive_queue"],
        "colour_send": SEND, "colour_receive": RECV,
    }
    check(queues["icdt_receive"] == ICDT_RECV, "receiver not observed")
    check(len(set(queues.values())) == 4, "queue overlap")
    cases = ("replied", "unwritten-zero", "unwritten-fill", "no-allocation", "send-failed", "held")
    rows = [Transfer(parts, case).trace() for case in cases]
    check([row["return_u32"] for row in rows] == [Transfer.status, 0, 0xA5A5A5A5, 5, 5, None],
          "status or failure semantics changed")
    check([row["free_calls"] for row in rows] == [1, 1, 1, 0, 1, 0], "free pattern changed")
    return {"queues": {key: f"0x{value:08x}" for key, value in queues.items()},
            "cases": rows, "provider": "host", "physical": False, "proves_delivery": False}


class _Boundary(Exception):
    """Marker raised only for a named external call. No other exception is accepted."""


class Graphics(Start):
    """Separate controls for a required service and the application's UX entry.

    Refuse all host device or settings access. Do not continue the first run after the
    original graphics service requests its assertion. The second run explicitly uses the
    same IM service substitute as the launch fixture and stops at resource thread requests.
    """

    obj = 0x5000000
    dataflow = 0x5500000

    def __init__(self, parts, *, original_graphics):
        super().__init__(parts, "")
        self.dispatch = {**NATIVE, 128: ("/usr/lib/libObj.so", "grm_init")} if original_graphics else NATIVE
        self.original = original_graphics
        self.sizes = {}
        self.keys = {}
        self.locks = set()
        self.exports_ux = {}
        self.constructors = []
        self.init_count = 0
        self.grm_entered = False
        self.grm_resource_declined = False
        self.grm_handle = None
        self.ux_requested = False
        self.ux_entered = False
        self.ux_return = None
        self.resource_threads = []
        self.ux_provider = False
        for label, base, count in ((DATAFLOW, self.dataflow, 2), (GRAPHICS, self.obj, 29)):
            self.load(label, base)
            e = ELFFile(io.BytesIO(parts[label]))
            self.exports_ux.update({
                sym.name: base + sym["st_value"]
                for sym in e.get_section_by_name(".dynsym").iter_symbols()
                if sym["st_shndx"] != "SHN_UNDEF" and sym.name
            })
            initializers = e.get_section_by_name(".init_array")
            check(initializers["sh_size"] == count * 8, "unexpected initializer count")
            self.constructors.extend(base + initializers["sh_addr"] + 8 * i for i in range(count))

    def mem(self, size=256):
        address = super().mem(size)
        self.sizes[address] = size
        return address

    def tick(self, u, addr, size, data):
        if addr == self.exports_ux["grm_init"]:
            self.grm_entered = True
        if addr == self.exports_ux["uxengine_init2"]:
            self.ux_entered = True
        if addr == self.ux_return:
            raise ValueError("unexpected return from UX provider")
        sym = self.plt.get(addr)
        if sym == "uxengine_init2":
            self.ux_requested = True
            self.ux_return = u.reg_read(LR)
            self.ux_provider = True
        if sym == "stella_print_log":
            self.answer(0)
            return
        if self.ux_provider and sym in self.exports_ux:
            u.reg_write(PC, self.exports_ux[sym])
            return
        super().tick(u, addr, size, data)

    def _format(self, dest, size, fmt, args):
        # AAPCS64 integer variadic arguments used by the UX logging helper.
        stack, gr, _, offset, _ = struct.unpack("<QQQii", self.u.mem_read(args, 32))
        pattern = self.c(fmt)
        values = []
        for match in re.finditer(rb"%[-0-9.]*([sudxXc])", pattern):
            if offset < 0:
                item = self.g(gr + offset)
                offset += 8
            else:
                item = self.g(stack)
                stack += 8
            values.append(self.c(item) if match[1] == b"s" else item)
        text = pattern % tuple(values)
        if size:
            self.u.mem_write(dest, text[:size - 1] + b"\0")
        return len(text)

    def external(self, s, t, v, b, l, *others):
        if self.original and self.services and self.services[-1][1] == 128:
            module, name = self.dispatch[128]
            if s == "dlopen":
                check(self.c(t).decode("ascii") == module, "graphics module")
                self.grm_handle = self.mem(64)
                return self.grm_handle
            if s == "dlsym":
                check(t == self.grm_handle and self.c(v).decode("ascii") == name, "graphics init")
                self.ux_provider = True
                return self.exports_ux[name]
        if s == "open":
            if self.original and self.grm_entered:
                self.grm_resource_declined = True
            return -1
        if s == "__assert_fail" and self.grm_resource_declined:
            raise _Boundary("graphics-provider-assertion")
        if s == "osal_create_waitable_thread" and self.ux_entered:
            name = self.c(self.g(t)).decode("ascii")
            self.resource_threads.append(name)
            if len(self.resource_threads) == 2:
                raise _Boundary("second-resource-thread-request")
            self.w(v, 2001)
            return 0
        if s == "vsnprintf":
            return self._format(t, v, b, l)
        if s == "clock_gettime":
            ticks = self.count[s]
            self.w(v, 1 + ticks // 1000)
            self.w(v + 8, ticks % 1000 * 1000000)
            return 0
        if s == "sysconf":
            check(t == 30, "unexpected system parameter")
            return 4096
        if s == "realloc":
            dest = self.mem(v)
            if t:
                self.u.mem_write(dest, bytes(self.u.mem_read(t, min(self.sizes[t], v))))
            return dest
        if s == "pthread_key_create":
            number = len(self.keys) + 1
            self.w(t, number, 4)
            self.keys[number] = 0
            return 0
        if s == "pthread_setspecific":
            self.keys[t] = v
            return 0
        if s == "pthread_getspecific":
            return self.keys[t]
        if s in ("calloc", "_Znam", "_ZnwmRKSt9nothrow_t", "_ZnamRKSt9nothrow_t"):
            return self.mem(t * v if s == "calloc" else t)
        if s == "pthread_self":
            return 1
        if s in ("pthread_mutex_init", "pthread_mutexattr_init", "pthread_mutexattr_destroy",
                 "pthread_mutexattr_settype", "pthread_cond_init", "pthread_mutex_destroy",
                 "pthread_cond_destroy", "_ZdaPv"):
            return 0
        if s == "pthread_mutex_lock":
            check(t not in self.locks, "mutex already held")
            self.locks.add(t)
            return 0
        if s == "pthread_mutex_unlock":
            self.locks.remove(t)
            return 0
        if s == "strdup":
            return self.put(self.c(t))
        if s == "__errno_location":
            return DATA + 0x100
        if s in ("__xstat", "access", "Backup_get_datasize", "Backup_read"):
            return -1
        if s in ("fopen", "getenv"):
            return 0
        if s == "memmove":
            return super().external("memcpy", t, v, b, l, *others)
        if s == "strcpy":
            self.u.mem_write(t, self.c(v) + b"\0")
            return t
        if s == "__cxa_guard_acquire":
            return int(not self.g(t, 1))
        if s == "__cxa_guard_release":
            self.w(t, 1, 1)
            return 0
        return super().external(s, t, v, b, l, *others)

    def trace(self):
        loader = Boot(self.parts, LDR)
        loader.start(loader.main, loader.argv(["/usr/" + LDR]))
        loader.run()
        check(loader.plt.get(loader.hit) == "execve", "invalid loader")
        self.ux_provider = True
        for pointer in self.constructors:
            self.start(self.g(pointer), (), 0x7F000)
            self.run()
            check(self.hit is None, "incomplete UI initializer")
            self.init_count += 1
        self.ux_provider = False
        try:
            self.launch(loader.generated, (1, 2, 4))
        except _Boundary as stop:
            boundary = str(stop)
        else:
            raise ValueError("named UI boundary not observed")
        if self.original:
            check(len(self.services) == 31 and self.services[-1] == (1, 128), "graphics order")
            check(self.grm_entered and self.grm_resource_declined, "missing graphics request")
            check(not self.ux_requested and 131 not in self.requests, "unexpected continuation")
            check(boundary == "graphics-provider-assertion", "missing refusal")
        else:
            check(len(self.services) == 133 and not self.grm_entered, "wrong control")
            check(self.ux_requested and self.ux_entered, "missing UX request")
            check(self.resource_threads == ["uxengine_res1", "uxengine_res2"], "resource requests")
            check(boundary == "second-resource-thread-request", "unexpected resource boundary")
        return {
            "provider": "host", "graphics_service": "original" if self.original else "modeled",
            "initializers": self.init_count, "im_requests": len(self.services),
            "grm_init_entered": self.grm_entered, "resource_declined": self.grm_resource_declined,
            "application_requested": 131 in self.requests,
            "uxengine_init2_entered": self.ux_entered, "uxengine_init2_returned": False,
            "thread_requests": self.resource_threads, "boundary": boundary,
            "physical": False, "proves_natural_colour_message": False,
        }

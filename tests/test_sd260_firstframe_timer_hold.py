"""Isolated R2 lifecycle/timer tests. No firmware images, devices or external calls."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SRC = TESTS.parent / "tools/native_recipe"
LIFE = (SRC / "cp_lifecycle.c").read_text(encoding="utf-8")
TIMER = (SRC / "cp_workers_timer.c").read_text(encoding="utf-8")
HELD, CHILD = 1 << 31, 1 << 8
RETURNED, GENERATION, LEASE = 4, 4, 8
TOOLS = ("ziglang", "elftools", "unicorn")


def scalar(pattern, source):
    hits = re.findall(pattern, source)
    if len(hits) != 1:
        raise ValueError("unexpected lifecycle layout")
    return int(hits[0], 16)


def constant(key, source):
    return scalar(r"(?m)^#define " + key + r"[^\n]*?0x([a-fA-F0-9]+)u", source)


LIFE_BASE = constant("NL_STATE", LIFE)
TIMER_BASE = constant("STATE", TIMER)
PUB_BASE = scalar(r"volatile u32 \*pub=\(volatile u32 \*\)0x([a-fA-F0-9]+)u;", LIFE)
OWNER = constant("OWNER", LIFE)
BUSY = constant("BUSY", LIFE)
MAGIC = constant("MAGIC", LIFE)
# Resolve the single observed class from project-owned declarations. The test
# stops on entry to that external target. Its code is never loaded or executed.
TARGET = int(re.search(r"ids\[\]=\{([^}]+)\}", TIMER)[1].split(",")[2].strip().rstrip("u"), 16)


@dataclass(frozen=True)
class Case:
    tick: int
    waiting: int
    denials: int


CASES = tuple(Case(k, int(k > 14), n) for k, n in enumerate((7, 8, 9, 10, 10), 14))


def projection(case):
    # Only allow-listed application counters, flags and IDs. No pointer, live
    # timer value, image bytes or application contents are imported.
    life = {
        0: MAGIC, 1: GENERATION, 2: GENERATION, 4: 78, 5: 0, 6: RETURNED, 7: RETURNED,
        8: 0, 9: 0, 10: 0, 11: 0, 12: 0, 13: 0, 14: 0, 15: 0, 16: 0,
        17: LEASE, 18: LEASE, 21: case.waiting, 22: 4, 23: 78, 24: GENERATION,
        25: 0, 26: case.denials, 27: 2, 28: 0, 29: HELD, 30: 0, 31: 0,
    }
    timer = {0: LEASE, 1: 7, 2: 0, 4: 0, 5: 9, 6: 0, 7: CHILD, 8: 0, 9: 0, 10: 56, 11: 56}
    publication = {3: 0, 13: 3, 14: LEASE, 15: 0, 16: 0}
    return ((LIFE_BASE, life), (TIMER_BASE, timer), (PUB_BASE, publication))


def verify_private(file):
    if not file.is_file() or file.is_symlink() or not file.name.endswith("trace.json"):
        raise ValueError("expected local observation file")
    with file.open(encoding="utf-8") as stream:
        windows = json.load(stream)["lab"]["windows"]
    subset = [w for w in windows if 14 <= w["frame"] <= 18]
    if tuple(w["frame"] for w in subset) != tuple(c.tick for c in CASES):
        raise ValueError("changed window order or membership")
    for case, row in zip(CASES, subset, strict=True):
        state = struct.unpack("<192I", bytes.fromhex(row["state"]))
        for base, expected in projection(case):
            offset = (base - LIFE_BASE) // 4
            if any(state[offset + k] != v for k, v in expected.items()):
                raise ValueError(f"projection changed at tick {case.tick}")
        if state[(TIMER_BASE - LIFE_BASE)//4 + 14] & 255 != 3:
            raise ValueError("different eighth-bit target class")
    return len(subset)


def build():
    from elftools.elf.elffile import ELFFile
    zig = [sys.executable, "-m", "ziglang"]
    if subprocess.check_output(zig + ["version"], text=True).strip() != "0.13.0":
        raise ValueError("this experiment requires ziglang 0.13.0")
    with tempfile.TemporaryDirectory(prefix="timer-trial-") as folder:
        directory = Path(folder)
        out, ld = directory / "probe.elf", directory / "probe.ld"
        # Place the compiled functions in a private test segment. Do not use
        # a firmware layout or build/load any pre-existing application binary.
        ld.write_text("SECTIONS { . = 32M; .code : { *(.text*) *(.rodata*) } "
                      "/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }")
        subprocess.run(zig + [
            "cc", "-target", "thumb-freestanding-eabi", "-mcpu=cortex_a9", "-mthumb",
            "-mfloat-abi=soft", "-mfpu=none", "-Oz", "-g", "-fno-lto", "-fno-pic", "-fno-pie",
            "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-fno-unwind-tables",
            "-fno-asynchronous-unwind-tables", "-fno-vectorize", "-fno-slp-vectorize",
            "-nostdlib", "-Wl,--no-gc-sections", "-Wl,--no-undefined", "-Wl,--build-id=none", "-Wl,--entry=nl_pair_returned",
            "-Wl,--script=" + str(ld), "-DNL_SOURCE_GUARD=1", "-DNL_BOUNDED_START=1",
            str(SRC / "cp_lifecycle.c"), str(TESTS / "sd260_firstframe_timer_hold.c"), "-o", str(out)
        ], check=True, timeout=90, env={**os.environ, "ZIG_GLOBAL_CACHE_DIR": str(directory / "global"),
                                       "ZIG_LOCAL_CACHE_DIR": str(directory / "local")})
        with out.open("rb") as stream:
            elf = ELFFile(stream)
            code = elf.get_section_by_name(".code")
            if elf.header.e_machine != "EM_ARM" or not elf.little_endian or not code["sh_size"]:
                raise ValueError("incorrect test build")
            if any(s["sh_flags"] & 2 and s["sh_size"] and s.name != ".code" for s in elf.iter_sections()):
                raise ValueError("unexpected data segment")
            entries = {s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()
                       if s["st_info"]["type"] == "STT_FUNC"}
            return code["sh_addr"], code.data(), entries


class Cpu:
    """One fresh ARM address space per trial, never shared with another sample."""

    def __init__(self, image, case, *, running=CHILD, pending=0, inside=0, aux=HELD,
                 busy=None, worker=RETURNED, recovery=0):
        import unicorn as uc
        import unicorn.arm_const as arm
        self.arm = arm
        u = self.u = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        base, code, self.entries = image
        self.local = 48 << 20
        self.end = self.local + 4096
        self.paused = False
        for page in {address & ~4095 for address in (OWNER, BUSY, LIFE_BASE, TIMER_BASE, PUB_BASE)}:
            u.mem_map(page, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        u.mem_map(self.local, 16 * 4096)
        u.mem_map(base, (len(code) + 4095) & ~4095)
        u.mem_write(base, code)
        u.mem_protect(base, (len(code) + 4095) & ~4095, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        u.reg_write(arm.UC_ARM_REG_CPSR, 19 | 32)
        initial = dict(projection(case))
        initial[LIFE_BASE].update({6: worker, 28: recovery, 29: aux})
        initial[TIMER_BASE].update({4: inside, 6: pending, 7: running, 14: 3})
        for address, words in initial.items():
            for k, v in words.items():
                self.put(address, k, v)
        # Supply a matching synthetic owner and clear busy words. These are
        # favorable inputs for the two predicates, not facts about the device.
        self.put(OWNER, 1, self.local)
        self.put(self.local, 0, 78)
        if busy is not None:
            self.put(BUSY, busy, 1)
        self.item = self.local + 128
        self.put(self.item, 2, TARGET)
        self.put(self.item, 3, 8)

    def put(self, base, k, value):
        self.u.mem_write(base + 4 * k, struct.pack("<I", value))

    def get(self, base, k):
        return struct.unpack("<I", self.u.mem_read(base + 4 * k, 4))[0]

    def state(self):
        return tuple(bytes(self.u.mem_read(base, n * 4))
                     for base, n in ((LIFE_BASE, 32), (TIMER_BASE, 20), (PUB_BASE, 17)))

    def call(self, name, *args, pause=False):
        a, u = self.arm, self.u
        pc = self.entries[name]
        end = (TARGET & ~1) if pause else self.end
        if pause:
            if self.paused or name != "nt_job":
                raise ValueError("unexpected pause")
            # There is no external implementation. Use a blank stop page
            # before a single external instruction could run.
            u.mem_map(end & ~4095, 4096)
        saved = u.context_save()
        for k, value in enumerate(args):
            u.reg_write(a.UC_ARM_REG_R0 + k, value)
        u.reg_write(a.UC_ARM_REG_SP, self.local + (12 if pause else 15) * 4096)
        u.reg_write(a.UC_ARM_REG_LR, self.end | 1)
        u.emu_start(pc | 1, end, count=10000)
        if u.reg_read(a.UC_ARM_REG_PC) != end or self.get(LIFE_BASE, 16):
            raise ValueError("budget exhausted or lock not released")
        answer = u.reg_read(a.UC_ARM_REG_R0)
        if pause:
            self.paused = True
        else:
            u.context_restore(saved)
        return answer

    def gates(self):
        return tuple(self.call(name, GENERATION) for name in (
            "nl_pair_returned", "nl_source_quiescent", "nl_publication_seal"
        ))

    def counters(self):
        return tuple(self.get(LIFE_BASE, k) for k in (18, 25, 29, 31)) + (
            self.get(TIMER_BASE, 7), self.get(PUB_BASE, 13),
        )


class ProjectionChecks(unittest.TestCase):
    def test_abi_and_selected_fields(self):
        self.assertEqual(LIFE_BASE, constant("LIFE", TIMER))
        self.assertEqual((TIMER_BASE - LIFE_BASE) // 4, 116)
        self.assertEqual((PUB_BASE - LIFE_BASE) // 4, 96)
        enum = re.search(r"enum\s*\{([^}]*RETURNED[^}]*)\}", LIFE)[1]
        self.assertEqual([v.strip() for v in enum.split(",")].index("RETURNED"), RETURNED)
        self.assertEqual(re.sub(r"\s+", "", re.search(
            r"struct timer_state\s*\{([^}]+)\}", TIMER)[1]),
            "u32lease,serial,armed,tick,inside,next,pending,running;"
            "u32rejected,send_rejected,expired,returned;u32targets[8];")
        self.assertEqual([r.waiting for r in CASES], [0, 1, 1, 1, 1])
        self.assertEqual([r.denials for r in CASES], [7, 8, 9, 10, 10])

    def test_expiry_and_job_return_are_separate(self):
        source = re.sub(r"/\*.*?\*/|\s+", "", TIMER, flags=re.S)
        self.assertIn("if(!STATE->inside&&!STATE->pending&&!STATE->running)LIFE[29]&=~HELD;", source)
        self.assertIn("STATE->inside=0;++STATE->returned;release_if_idle();", source)
        self.assertIn("STATE->pending&=~bit;STATE->running|=bit;leave(irq);", source)
        self.assertIn("if(STATE->lease==lease){STATE->running&=~bit;release_if_idle();}", source)
        self.assertEqual(source.count("STATE->running&=~bit;"), 1)

    @unittest.skipUnless(os.environ.get("A7CR_TIMER_HOLD_COMPARE") == "1", "requires private observations")
    def test_two_recordings_match_projection(self):
        for label in ("260", "RESET"):
            with self.subTest(sample=label):
                self.assertEqual(verify_private(Path(os.environ["A7CR_TIMER_HOLD_" + label])), 5)


@unittest.skipUnless(any(os.environ.get("A7CR_TIMER_HOLD_" + k) == "1" for k in ("ARM", "COMPARE")),
                     "set A7CR_TIMER_HOLD_ARM=1 to build and run the ARM tests")
class TimerHold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not all(importlib.util.find_spec(k) for k in TOOLS):
            raise RuntimeError("ARM tests require ziglang, pyelftools and unicorn")
        cls.image = build()

    def test_five_held_windows(self):
        for case in CASES:
            with self.subTest(tick=case.tick):
                cpu = Cpu(self.image, case)
                before = cpu.state()
                self.assertEqual(cpu.gates(), (1, 0, 0))
                self.assertEqual(cpu.counters(), (8, 0, HELD, 0, CHILD, 3))
                self.assertTrue(cpu.state() == before)

    def test_outstanding_work_keeps_the_timer_hold(self):
        for bits in range(1, 8):
            with self.subTest(parts=bits):
                cpu = Cpu(self.image, CASES[0], inside=bits & 1,
                          pending=(1 << 7) if bits & 2 else 0, running=CHILD if bits & 4 else 0)
                before = cpu.state()
                self.assertEqual(cpu.call("check_active_timer"), HELD)
                self.assertEqual(cpu.gates(), (1, 0, 0))
                self.assertTrue(cpu.state() == before)

    def test_submitted_child_without_return_stays_owned(self):
        cpu = Cpu(self.image, CASES[0], running=0, pending=CHILD)
        self.assertEqual(cpu.gates(), (1, 0, 0))
        cpu.call("nt_job", cpu.item, 0, LEASE, pause=True)
        self.assertEqual((cpu.get(TIMER_BASE, 6), cpu.get(TIMER_BASE, 7)), (0, CHILD))
        before = cpu.state()
        for _ in range(64):
            self.assertEqual(cpu.gates(), (1, 0, 0))
        self.assertTrue(cpu.state() == before)
        self.assertEqual(cpu.counters(), (8, 0, HELD, 0, CHILD, 3))

    def test_stale_duplicate_and_elapsed_ticks_are_not_receipts(self):
        for active in (CHILD, 0):
            with self.subTest(running=bool(active)):
                # Independent negative control: even an all-zero timer view
                # cannot clear an outstanding lifecycle claim by elapsed time.
                cpu = Cpu(self.image, CASES[-1], running=active)
                for tick in (19, 20, 1000, (1 << 32) - 1, 0):
                    self.assertEqual(cpu.call("nl_source_try", tick), 0)
                    self.assertEqual(cpu.call("nl_source_drained", 0), 0)
                    self.assertEqual(cpu.gates(), (1, 0, 0))
                cpu.call("nt_expire", cpu.item, 0)   # no live arm
                cpu.call("nt_job", cpu.item, 0, LEASE - 1)
                cpu.call("nt_job", cpu.item, 0, LEASE)  # no matching pending job
                self.assertEqual(cpu.get(TIMER_BASE, 8), 3)
                self.assertEqual(cpu.get(LIFE_BASE, 26), CASES[-1].denials + 5)
                self.assertEqual(cpu.counters(), (8, 0, HELD, 0, active, 3))
                self.assertEqual(cpu.gates(), (1, 0, 0))

    def test_cancel_and_recovery_do_not_release_an_open_child(self):
        cpu = Cpu(self.image, CASES[-1], recovery=GENERATION)
        self.assertEqual(cpu.gates(), (1, 0, 0))
        self.assertEqual(cpu.call("nl_cancel", GENERATION), 1)
        self.assertEqual(cpu.gates(), (0, 0, 0))
        self.assertEqual(cpu.call("nl_source_drained", 0), 0)
        self.assertEqual(cpu.counters(), (8, 0, HELD, 0, CHILD, 3))

    def test_new_idle_control_seals_but_does_not_publish(self):
        cpu = Cpu(self.image, CASES[0], running=0, aux=0)
        self.assertEqual(cpu.call("nl_pair_returned", GENERATION), 1)
        self.assertEqual(cpu.call("nl_source_quiescent", GENERATION), 1)
        self.assertEqual(cpu.counters(), (8, 0, 0, 0, 0, 3))
        self.assertEqual(cpu.call("nl_publication_seal", GENERATION), 1)
        self.assertEqual(cpu.counters(), (8, 0, 0, 4, 0, 3))

    def test_other_independent_blockers(self):
        for index in range(13):
            with self.subTest(busy=index):
                cpu = Cpu(self.image, CASES[0], running=0, aux=0, busy=index)
                self.assertEqual(cpu.gates(), (1, 0, 0))
        with self.subTest(auxiliary="other"):
            cpu = Cpu(self.image, CASES[0], running=0, aux=1)
            self.assertEqual(cpu.gates(), (1, 0, 0))
        with self.subTest(worker="still-running"):
            cpu = Cpu(self.image, CASES[0], running=0, aux=0, worker=3)
            self.assertEqual(cpu.gates(), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()

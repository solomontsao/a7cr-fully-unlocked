"""Replay only the project's public C test code in two isolated CPU interpreters.

Use python -B -m tests.sd260_firstframe_arm from a complete repository.
No firmware, proprietary program, platform adapter, device or SDK is loaded.
"""
from __future__ import annotations

import ctypes
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import struct
import tempfile
from unittest.mock import patch

from elftools.elf.elffile import ELFFile
from unicorn import (Uc, UC_ARCH_ARM64, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_ARM,
                     UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC)
from unicorn import arm_const as ar, arm64_const as aa

from tests import sd260_firstframe_arm_build as compiler
from tests import sd260_firstframe_arm_record as record
from tests import sd260_firstframe_relay as relay

AP, CP = relay._ap, relay._cp
MAX_INPUT = 191452 + 2676 + 24 + 4


def page(length):
    return (length + 4095) & ~4095


class Rejected(Exception):
    """A confirmed -1 from the C harness, distinct from a trap or wrong size."""


class ArmSide:
    def __init__(self, work, tag, *, connected=False):
        self.wide = wide = tag.startswith("ap")
        if wide:
            machine = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            self.regs = (aa.UC_ARM64_REG_X0, aa.UC_ARM64_REG_X1, aa.UC_ARM64_REG_X2,
                         aa.UC_ARM64_REG_X3, aa.UC_ARM64_REG_X4)
            self.pc, self.sp, self.lr = aa.UC_ARM64_REG_PC, aa.UC_ARM64_REG_SP, aa.UC_ARM64_REG_LR
        else:
            machine = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
            self.regs = (ar.UC_ARM_REG_R0, ar.UC_ARM_REG_R1, ar.UC_ARM_REG_R2, ar.UC_ARM_REG_R3)
            self.pc, self.sp, self.lr = ar.UC_ARM_REG_PC, ar.UC_ARM_REG_SP, ar.UC_ARM_REG_LR
        self.machine = machine
        # These are only the test linker layout and synthetic input/output buffers.
        program = "chain" if connected else "harness"
        name = "chain" if connected else "relay"
        with (work / tag / (program + ".elf")).open("rb") as f:
            elf = ELFFile(f)
            assert elf.header.e_machine == ("EM_AARCH64" if wide else "EM_ARM")
            symbols = elf.get_section_by_name(".symtab")
            self.entry = symbols.get_symbol_by_name(name)[0]["st_value"]
            if connected:
                slot = symbols.get_symbol_by_name("test_exchange")[0]
                assert slot["st_size"] == 1672 and not wide
                self.exchange = slot["st_value"]
            assert self.entry == elf.header.e_entry and bool(self.entry & 1) != wide
            for s in elf.iter_sections():
                if s.data_size and s.header.sh_flags & 2:
                    base = s.header.sh_addr
                    assert base % 4096 == 0 and s.name in (".ro", ".zeros", ".rw")
                    perm = UC_PROT_EXEC if s.name == ".ro" else UC_PROT_WRITE
                    machine.mem_map(base, page(s.data_size), UC_PROT_READ | perm)
                    if s.name != ".zeros":
                        machine.mem_write(base, s.data())
        self.exit, self.buf, self.dst = 0x2000000, 0x3000000, 0x4000000
        self.top, self.stack = 0x6000000, 65536
        machine.mem_map(self.exit, 4096, UC_PROT_READ | UC_PROT_EXEC)
        machine.mem_map(self.buf, page(MAX_INPUT), UC_PROT_READ)
        machine.mem_map(self.dst, page(relay.LIMIT), UC_PROT_READ | UC_PROT_WRITE)
        machine.mem_map(self.top - self.stack, self.stack, UC_PROT_READ | UC_PROT_WRITE)

    def __call__(self, op, data=b"", length=0):
        limit = MAX_INPUT if op == 3 else relay.LIMIT
        assert type(data) is bytes and len(data) <= limit and 0 <= length <= relay.LIMIT
        u = self.machine
        sp = self.top - 16
        u.mem_write(self.top - self.stack, b"\x9e" * self.stack)
        source = b"\xd1" * (page(MAX_INPUT) - len(data)) + data
        offset = self.buf + len(source) - len(data) if data else self.buf
        assert offset % 4 == 0
        u.mem_write(self.buf, source)
        pad = page(relay.LIMIT) - relay.LIMIT
        u.mem_write(self.dst, b"\xca" * page(relay.LIMIT))
        for reg, value in zip(self.regs, (op, offset, len(data), self.dst + pad, relay.LIMIT)):
            u.reg_write(reg, value)
        if not self.wide:
            u.mem_write(sp, struct.pack("<I", relay.LIMIT))
        u.reg_write(self.sp, sp)
        u.reg_write(self.lr, self.exit + (not self.wide))
        u.emu_start(self.entry, self.exit, timeout=15_000_000)
        assert u.reg_read(self.pc) == self.exit and u.reg_read(self.sp) == sp
        ret = ctypes.c_int32(u.reg_read(self.regs[0])).value
        output = bytes(u.mem_read(self.dst, page(relay.LIMIT)))
        assert output[:pad] == b"\xca" * pad
        if ret == -1:
            assert output == b"\xca" * len(output)
            raise Rejected(op)
        assert ret == length, (op, ret, length)
        assert output[pad + length:] == b"\xca" * (relay.LIMIT - length)
        return output[pad:pad + length]


class Messages:
    """Collect message lengths on both sides independently of trial's summary."""
    def __init__(self, channel):
        self.channel = channel
        self.lengths = []

    def send_bytes(self, data):
        self.channel.send_bytes(data)
        self.lengths.append(len(data))

    def recv_bytes(self):
        data = self.channel.recv_bytes()
        self.lengths.append(-len(data))
        return data


def actor(role, fn, ch, config, *args):
    work, suffix, directory = config
    record_file = Path(directory) / (role + ".json")
    messages = Messages(ch)
    with patch.object(relay, "Bridge", lambda _: ArmSide(Path(work), role + suffix)):
        try:
            payload = fn(messages, config, *args)
        except (Rejected, ValueError) as err:
            if isinstance(err, Rejected):
                point = "c:" + str(err.args[0])
            elif str(err) in ("BIN binding", "selection"):
                point = "guard:" + str(err)
            else:
                raise
            record_file.write_text(json.dumps({"refused_by": role + ":" + point}), encoding="utf8")
            raise
        # The supervisor separately checks both complete outputs on the normal path.
        row = dict(messages=messages.lengths, traffic=ch.traffic())
        if role == "cp":
            row["both_outputs_sha256"] = sha256(payload[48:]).hexdigest()
        record_file.write_text(json.dumps(row), encoding="utf8")
        return payload


def ap(*args):
    return actor("ap", AP, *args)


def cp(*args):
    return actor("cp", CP, *args)


def exchange(work, style, case, slot, fault=None, previous=None):
    # A fresh directory for every trial. A refused operation needs an exact witness.
    with tempfile.TemporaryDirectory(dir=work) as temp:
        config = (str(work), "-lto" if style == "lto" else "", temp)
        try:
            result = relay.trial(config, case, slot, timeout=45, previous=previous,
                                 fault=None if fault == "replayed" else fault)
        except relay.isolate.IsolationError as exc:
            if not fault:
                raise
            where = record.REFUSALS[fault]
            role = where.split(":")[0]
            assert str(exc) == role.upper() + " callback failed", str(exc)
            evidence = json.loads((Path(temp) / (role + ".json")).read_bytes())
            assert evidence == {"refused_by": where}, (fault, evidence)
            return dict(style=style, case=case, slot=slot, fault=fault, **evidence)
        assert not fault, fault
        a, b = (json.loads((Path(temp) / (s + ".json")).read_bytes()) for s in ("ap", "cp"))
        assert a["messages"] == [-40, 2688, 12, -40]
        assert b["messages"] == [-n for n in a["messages"]]
        assert a["traffic"] == [2700, 80, 2844] and b["traffic"] == [80, 2700, 2844]
        assert not any(result[k] for k in ("hardware_completed", "platform_ipc", "camera_io", "installable"))
        row = dict(style=style, case=case, slot=slot, reads=result["readbacks"],
                   epoch=result["software_epoch"], authored_bytes=result["authored_bytes"],
                   input_sha256=sha256(relay.inputs(case)).hexdigest(),
                   authored_sha256=result["authored_sha256"], both_outputs_sha256=b["both_outputs_sha256"],
                   extra_cpu_table_bytes=result["original_cpu_table_bytes"],
                   messages=list(map(abs, a["messages"])), framed_bytes_per_side=a["traffic"][2])
        assert row == record.expected_ok(style, case, slot)
        return row, bytes.fromhex(result["software_note_hex"])


def run():
    if not __debug__:
        raise RuntimeError("do not disable assertions")
    versions = {name: version(name) for name in record.VERSIONS}
    if versions != record.VERSIONS:
        raise RuntimeError("expected " + str(record.VERSIONS))
    doc = dict(schema=record.SCHEMA, versions=versions, scope=record.FENCES.copy(),
               source_sha256=record.fingerprints(), builds={}, passed=[], refused=[])
    with tempfile.TemporaryDirectory(prefix="r2-cpu-") as temp:
        work = Path(temp)
        compiler.prepare(work)
        for style in record.MODES:
            for side in ("ap", "cp"):
                key = side + ("-lto" if style == "lto" else "")
                doc["builds"][key] = compiler.build(work, side, style == "lto")
            with patch.object(relay, "_ap", ap), patch.object(relay, "_cp", cp):
                for case in relay.TAGS:
                    old = None
                    for slot in range(1, 7):
                        row, note = exchange(work, style, case, slot)
                        doc["passed"].append(row)
                        if slot == 5:
                            old = note
                    assert old and len(old) == 40
                    for fault in record.REFUSALS:
                        if fault == "mismatch" and case == "neutralize":
                            continue
                        row = exchange(work, style, case, 5, fault, old if fault == "replayed" else None)
                        doc["refused"].append(row)
    assert record.verify(doc) == (24, 46)
    return doc


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

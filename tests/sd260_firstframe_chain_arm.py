"""Run the public C queue and output controller on two synthetic test CPUs.

The third peer remains an independent, normally compiled desktop C process.
The only observer below services our own, explicitly compiled test_exchange
buffer. No input executable, camera address space, SDK or external I/O.
"""
from pathlib import Path
import json
import struct
import tempfile
from importlib.metadata import version

from unicorn import UC_HOOK_MEM_WRITE

from tests import sd260_firstframe_arm as arm
from tests import sd260_firstframe_arm_build as compiler
from tests import sd260_firstframe_arm_record as reference
from tests import sd260_firstframe_chain as chain


def cpu(config, link):
    _, folder, suffix = config
    side = arm.ArmSide(Path(folder), ("cp" if link else "ap") + suffix, connected=bool(link))
    if link:
        # Zeroed, process-local C test struct. The last word announces a
        # complete request. Return a fixed-size reply or an explicit refusal.
        def request(u, access, address, size, value, _):
            try:
                base = side.exchange
                assert address == base + 1668 and size == 4 and value == 1
                op, n, cap, state = struct.unpack("<IIIi", u.mem_read(base, 16))
                assert state == -2 and 0 <= n <= 1652 and 0 <= cap <= 1652
                result = link.exchange(op, bytes(u.mem_read(base + 16, n)) if n else b"", cap)
                if result:
                    u.mem_write(base + 16, result)
                u.mem_write(base + 12, struct.pack("<i", -1 if result is None else len(result)))
            except BaseException as exc:
                link.errors.append(exc)
                u.emu_stop()

        trigger = side.exchange + 1668
        side.machine.hook_add(UC_HOOK_MEM_WRITE, request, begin=trigger, end=trigger)

    def execute(*args):
        try:
            return side(*args)
        except arm.Rejected as exc:
            raise chain.Refused(*exc.args) from exc
    return execute


def measure():
    if not __debug__:
        raise RuntimeError("assertions required")
    versions = {k: version(k) for k in reference.VERSIONS}
    if versions != reference.VERSIONS:
        raise RuntimeError("expected " + str(reference.VERSIONS))
    previous = reference.read(reference.DOC.read_bytes())
    assert reference.verify(previous) == (24, 46)
    desktop = reference.read(chain.DOC.read_bytes())
    doc = dict(schema="a7cr-r2-three-process-arm-1", versions=versions, builds={}, rows=[],
               scope=reference.FENCES, receiver="desktop-c")
    with tempfile.TemporaryDirectory(prefix="r2-three-") as temp:
        work = Path(temp)
        peer = chain.bus.build(work)[1]
        compiler.prepare(work)
        for style in reference.MODES:
            suffix = "-lto" if style == "lto" else ""
            for role in ("ap", "cp"):
                result = compiler.build(work, role, bool(suffix), chain=role == "cp")
                tag = role + suffix
                if role == "cp":
                    doc["builds"][tag] = {k: result.pop(k) for k in ("chain", "output")}
                assert previous["builds"][tag] == result
            libs = (("arm", temp, suffix), peer)
            measured = chain.measure(libs)
            assert reference.canonical(measured) == reference.canonical(desktop)
            doc["rows"].extend(dict(style=style, **r) for r in measured["rows"])
    return doc


if __name__ == "__main__":
    print(json.dumps(measure(), sort_keys=True, indent=2))

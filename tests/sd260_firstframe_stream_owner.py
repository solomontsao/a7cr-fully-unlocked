"""Exercise the C11 single-snapshot owner on the host only."""
from contextlib import contextmanager
from ctypes import CDLL, c_void_p, c_uint32, c_uint64, c_int
from pathlib import Path
import shutil
import subprocess
import sys

READ, WRITE = 1, 2


def library(folder):
    tests = Path(__file__).resolve().parent
    source = tests.parent/"tools/native_recipe"
    mac = sys.platform == "darwin"
    output = folder/("owner.dylib" if mac else "owner.so")
    cc = [shutil.which("cc")] if shutil.which("cc") else [sys.executable, "-m", "ziglang", "cc"]
    subprocess.run(cc + ["-std=c11", "-fPIC", "-dynamiclib" if mac else "-shared",
        "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(source),
        str(source/"firstframe_stream_copy.c"), str(tests/"sd260_firstframe_stream_owner.c"),
        "-o", str(output)], check=True)
    obj = CDLL(str(output))
    obj.owner_fixture.argtypes = c_uint32, c_uint32
    obj.owner_fixture.restype = c_void_p
    obj.owner_drop.argtypes = [c_void_p]
    obj.owner_drop.restype = None
    obj.stream_try_copy.argtypes = c_void_p, c_uint32
    obj.stream_try_copy.restype = c_uint64
    obj.stream_end_copy.argtypes = c_void_p, c_uint64, c_uint32
    obj.stream_end_copy.restype = c_int
    return obj


@contextmanager
def owner(lib, epoch, counter=0):
    slot = lib.owner_fixture(epoch, counter)
    if not slot:
        raise MemoryError("No host fixture storage")
    try:
        yield (lambda role: lib.stream_try_copy(slot, role),
               lambda token, clean=1: lib.stream_end_copy(slot, token, clean))
    finally:
        lib.owner_drop(slot)

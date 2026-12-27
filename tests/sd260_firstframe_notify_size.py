"""Measure the C-only host dispatcher plus ff_poll on macOS.

No target images or user files. Prints JSON for the current host compiler.
The numbers cover host code sections and individual static stack frames.
"""
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import subprocess
import tempfile

BASE = Path(__file__).resolve().parents[1]/"tools/native_recipe"
FLAGS = ("-std=c11", "-Os", "-DHANDOFF_AP=1", "-fPIC", "-Wall", "-Wextra",
         "-Werror", "-fstack-usage")


def output(*args):
    return subprocess.check_output(args, text=True)


def collect(root):
    def sections(obj):
        text = output("size", "-m", obj)
        return {k: int(v) for k, v in re.findall(r"Section (__\w+): (\d+)", text)}

    paths = []
    frames = {}
    for module in ("post", "notify"):
        obj = root/(module+".o")
        paths.append(obj)
        subprocess.run(["cc", *FLAGS, "-c", BASE/("firstframe_"+module+".c"),
                        "-o", obj], check=True)
        for row in obj.with_suffix(".su").read_text().splitlines():
            location, size, kind = row.split("\t")
            if kind != "static":
                raise ValueError("Unexpected variable stack estimate")
            frames[location.rsplit(":", 1)[1]] = int(size)
    before, after = root/"before.dylib", root/"after.dylib"
    subprocess.run(["cc", "-dynamiclib", paths[0], "-o", before], check=True)
    subprocess.run(["cc", "-dynamiclib", *paths, "-o", after], check=True)
    standalone, combined = sections(before), sections(after)
    return dict(
        scope="macOS-desktop-cc", compiler=output("cc", "--version").splitlines()[0],
        arch=platform.machine(), flags=list(FLAGS), static_frames=frames,
        poll=standalone, poll_with_scheduler=combined,
        extra_text=combined["__text"]-standalone["__text"],
        source_sha256={name: sha256((BASE/name).read_bytes()).hexdigest()
                       for name in ("firstframe_post.c", "firstframe_post.h",
                                    "firstframe_notify.c", "firstframe_notify.h",
                                    "colour_handoff.h")},
        firmware_size_measured=False, real_sdk_bound=False, camera_io=False)


if __name__ == "__main__":
    if platform.system() != "Darwin":
        raise SystemExit("This measurement uses Mach-O section names from macOS size -m")
    with tempfile.TemporaryDirectory(prefix="notify-size-") as directory:
        print(json.dumps(collect(Path(directory)), indent=2, sort_keys=True))

"""Reproduce sanitized A7CR launch evidence from authorized local, offline fixtures."""
from __future__ import annotations

import gc
import io
import itertools
import json
import os
import struct
import sys
import tarfile
from hashlib import sha256
from pathlib import Path

from elftools.elf.elffile import ELFFile

from sd260_firstframe_launch import (
    APP, APP_PINS, DB, INIT_PIN, PINS, ROOT, SITES, check, observe, read_sources,
)
from sd260_firstframe_launch_controls import Graphics, transport_controls
from tools.native_recipe.firstframe_launch import verify

SCRIPT_PINS = {
    "sbin/init": "c83de1abeeb779f7473181b51face32ecfedfa3bd5c0fc346ae0c628f1b0ac5e",
    "sbin/init2": "45d3b907e6ef96c9a930cd3e6f919db700bffb5f18c386abfdb655f4d9954aeb",
    "sbin/initrc/setup_rootfs": "ee84d317484d8cb4a0f1e39d665f1f04f18bf4d193a36a6e9bf63f8666a6a34d",
    "sbin/initrc/fstab": "3936e6508ba89a025fc998c824434562c2d16234db96e179ec3f3a90a5a1d6f0",
    "sbin/initrc/insmod_drv2": "19757bdd450061f861e2da44a6a93be2525668e3f7edc64e5a99a25bde56564e",
}


def check_scripts(source, version):
    """Check five script digests only. Do not evaluate or execute any shell input."""
    if version == "2.11":
        folder = source.parents[1] / "cnflasha7/root"
        data = {}
        for key in SCRIPT_PINS:
            path = folder / key
            check(path.is_file() and not path.is_symlink() and path.stat().st_size < 65536,
                  "offline startup script required")
            data[key] = path.read_bytes()
    else:
        # The plain local 2.53/2.70 application archives have one known N7 member.
        sys.path.insert(0, str(ROOT / "engine/vendor"))
        try:
            from fwtool.archive.ext2 import readExt2
        finally:
            sys.path.pop(0)
        archive = source.with_name("release.fdat")
        check(archive.is_file() and archive.stat().st_size == 1135797248, "missing local archive")
        with archive.open("rb") as image:
            image.seek(0x132200)
            with tarfile.open(fileobj=image, mode="r:") as tree:
                member = tree.getmember("0700_part_image/dev/nflasha7")
                check(member.isfile() and member.size == 5222400, "wrong startup partition")
                with tree.extractfile(member) as partition:
                    data = {x.path.strip("/"): x.contents.read(x.size) for x in readExt2(partition)
                            if x.path.strip("/") in SCRIPT_PINS and x.size < 65536}
    actual = {key: sha256(value).hexdigest() for key, value in data.items()}
    check(actual == SCRIPT_PINS, "script identity drift")


def declarations(data):
    """Cross-check selected IM request IDs against the named default entries."""
    elf = ELFFile(io.BytesIO(data))
    sym = elf.get_section_by_name(".dynsym").get_symbol_by_name("imdb_raw")[0]
    address = sym["st_value"]
    start = next(elf.address_offsets(address))
    raw = data[start:start + sym["st_size"]]
    check(len(raw) == 17248, "wrong IM table")
    refs = {r["r_offset"] - address: r["r_addend"]
            for r in elf.get_section_by_name(".rela.dyn").iter_relocations()
            if r["r_info_type"] == 1027}

    def label(at):
        pos = next(elf.address_offsets(refs[at]))
        return data[pos:pos + 96].split(b"\0")[0].decode("ascii")

    check(label(8) == "default", "unexpected IM target")
    names = {**SITES, 128: "grm_init"}
    rows = []
    for i, (_, _, active, ident, _) in enumerate(struct.iter_unpack("<IIIHH56x", raw[256:])):
        if active & 1 and ident in names:
            base = 256 + 72 * i
            name = label(base + 24)
            check(name == names[ident], "misidentified IM request")
            rows.append({"id": ident, "declared_service": label(base + 16), "name": name})
    check(len(rows) == len(names) == len({r["id"] for r in rows}), "incomplete IM table")
    return rows


def controls(parts):
    rows = []
    first = None
    for order in itertools.permutations((1, 2, 4)):
        result = observe(parts, order=order)
        if first is None:
            first = result
        check(result["application"] == first["application"], "unstable endpoint")
        check(result["requests"] == 133 and result["joined"] == [1, 2, 4], "join schedule")
        fields = {item["name"]: item["request"] for item in result["observations"]}
        check(fields["InfraMediaMount_Init"] + 1 == fields["InfraMediaDetect_Init"] < 131,
              "unexpected media ordering")
        rows.append({"order": list(order), "mount_request": fields["InfraMediaMount_Init"],
                     "detect_request": fields["InfraMediaDetect_Init"]})
        gc.collect()
    event = first["application"]
    failures = []
    for kind, ids in (("hold", (1, 2, 4)), ("missing", (642, 131)), ("refuse", (642, 131)),
                      ("defer", (642, 131))):
        for ident in ids:
            fault = f"{kind}-{ident}"
            result = observe(parts, fault=fault)
            e = result["application"]
            failures.append({
                "fault": fault, "requests": result["requests"], "joined": result["joined"],
                **{k: e[k] for k in e if e[k] != event[k]},
            })
            if kind == "hold":
                check(result["requests"] == 128 and not e["application_requested"], "premature App")
            else:
                check(result["requests"] == 133 and e["application_requested"], "request lost")
                endpoint = "icdt_receive_called" if ident == 642 else "application_thread_entered"
                check(not e[endpoint], "false positive endpoint")
            gc.collect()
    ui = []
    for original in (True, False):
        ui.append(Graphics(parts, original_graphics=original).trace())
        gc.collect()
    return {
        "declarations": declarations(parts[DB]),
        "canonical": first,
        "schedules": rows,
        "fault_deltas": failures,
        "transport": transport_controls(parts, event),
        "graphics": ui,
    }


def reproduce():
    programs = Path(os.environ["A7CR_TEST_PROGRAMS"])
    n15 = Path(os.environ["A7CR_NATIVE_N15_SOURCE"])
    other = Path(os.environ["A7CR_CONTROL_270_AP"]).with_name("n15.img")
    result = None
    images = {}
    for version, source in (("2.53", n15), ("2.11", programs), ("2.70", other)):
        check_scripts(source, version)
        parts = read_sources(source, version)
        observed = controls(parts)
        check(observed["canonical"]["application"]["app_sha256"] == APP_PINS[version], "wrong app")
        images[version] = sha256(parts[APP]).hexdigest()
        if result is None:
            verify(observed["canonical"])
            result = observed
        else:
            # Compare independently produced traces after excluding only the app identity.
            observed["canonical"]["application"]["app_sha256"] = images["2.53"]
            check(observed == result, "observed launch traces differ")
        del parts
        gc.collect()
    return {
        "scope": "offline-application-only", "camera_io": False, "installable": False,
        "hardware_acceptance": "pending", "native_platform_transport": False,
        "application_sha256": images, "common_init_sha256": INIT_PIN,
        "common_module_sha256": PINS, "common_startup_script_sha256": SCRIPT_PINS,
        "same_results_excluding_app_sha256": True,
        "per_image": {"schedules": 6, "controls": 9, "graphics": 2, "icdt": 6},
        **result,
    }


if __name__ == "__main__":
    print(json.dumps(reproduce(), ensure_ascii=False, indent=2, sort_keys=True))

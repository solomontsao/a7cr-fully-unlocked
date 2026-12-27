"""Repeat start versus resume controls and compare the two colour serializers."""
from __future__ import annotations

import gc
import json
import os
from hashlib import sha256
from itertools import product
from pathlib import Path
from struct import pack, unpack_from

from sd260_firstframe_launch import CPP, check
from sd260_firstframe_mode import FIRST_SEQUENCE
from sd260_firstframe_mode_bulk import Bulk
from sd260_firstframe_mode_start import StartEE
from sd260_firstframe_osal import APPS, inputs

CAP_FIELDS = {0x4016: 0xF8, 0x4017: 0x104, 0x405A: 0x2EC, 0x405B: 0x2F8}
CAP_VALUES = [(5, 1, 0, 0), (0, 0, 0, 0), (1, 0, 1, 0), (2, 0, 0, 1)]


def start_cases(lib, body, cpp, version):
    results = []
    for branch, status in product((2, 3), (None, 0x30, 0)):
        app = StartEE(lib)
        try:
            app.setup(body, cpp)
            check(app.version == version, "wrong startup source")
            packet, report = app.start(FIRST_SEQUENCE, branch, status is not None, status)
            check((packet is None) == (status is None), "wrong start boundary")
            results.append({k: v for k, v in report.items() if k != "version"})
        finally:
            app.discard()
            del app
            gc.collect()
    return results


def colors(lib, body, version):
    app = Bulk(lib)
    app.load_app(body)
    check(app.version == version, "wrong serializer source")
    results = []
    reference = None
    for cap in range(4):
        digest = sha256()
        values = []
        changed = set()
        count = 0
        base, _ = app.issue(FIRST_SEQUENCE, cap, 0, 0)
        if reference is None:
            reference = base
        differences = {i for i, (x, y) in enumerate(zip(base, reference)) if x != y}
        check(differences <= set(CAP_FIELDS.values()), "unexpected independent mode change")
        fields = {}
        for kind, offset in CAP_FIELDS.items():
            tag, _, value = unpack_from("<III", base, offset - 8)
            check(tag == (kind << 16) | 5, "wrong submessage")
            fields[f"0x{kind:04x}"] = value
        check(tuple(fields.values()) == CAP_VALUES[cap], "unexpected capture configuration")
        for mode, look in product(range(17), range(12)):
            packet, event = app.issue(FIRST_SEQUENCE, cap, mode, look)
            direct = app.colour(look, mode, FIRST_SEQUENCE)
            # The nested 402f has no own sequence. Match its tag and value separately.
            check(packet[0x1BC:0x1C0] == direct[:4] and packet[0x1C4:0x1C8] == direct[8:],
                  "different colour selection")
            for token in (0x0320, 0x0302):
                check(pack("<H", token) not in packet, "literal observed in tested output")
            if look == 0 and 10 <= mode < 16:
                values.append(event["selector"])
            changed.update(i for i, (x, y) in enumerate(zip(base, packet)) if x != y)
            digest.update(packet)
            digest.update(direct)
            count += 1
        check(changed == {0x1C4}, "unexpected colour-dependent bytes")
        check(values == ([0] * 6 if version == "211" else list(range(249, 255))), "slot mismatch")
        results.append({
            "cap": cap, "submessage_values": fields, "custom_selectors": values,
            "pairs": count, "pair_stream_sha256": digest.hexdigest(),
            "colour_dependent_bytes": len(changed), "literal_0320_or_0302": False,
        })
    app.close()
    return results


def compare_start_and_bulk():
    check(__debug__, "assertions required")
    lib, paths = inputs()
    cpp = (Path(os.environ["A7CR_TEST_PROGRAMS"]) / CPP).read_bytes()
    common = None
    by_version = {}
    for version in APPS:
        body = paths[version].read_bytes()
        observed = start_cases(lib, body, cpp, version)
        if common is None:
            common = observed
        else:
            check(observed == common, "start conditions changed")
        by_version[version] = colors(lib, body, version)
        del body
        gc.collect()
    check(by_version["253"] == by_version["270"], "compared packet streams differ")
    return {
        "application_sha256": dict(APPS), "real_camera_io": False,
        "physical_acceptance": "pending", "natural_boot_to_ee_confirmed": False,
        "hardware_mode_mapping_confirmed": False, "whole_configuration_provider": "host",
        "start_ee": common, "same_start_across_images": True,
        "configuration": by_version, "bulk_packet_bytes": 2564, "direct_packet_bytes": 12,
        "total_pairs": sum(c["pairs"] for cases in by_version.values() for c in cases),
    }


if __name__ == "__main__":
    print(json.dumps(compare_start_and_bulk(), ensure_ascii=False, indent=2, sort_keys=True))

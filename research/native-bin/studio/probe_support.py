"""Input and output handling for the offline 2.53 instruction probes."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

CP_SHA256 = "1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c"


def read_input(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--cp", type=Path, default=os.environ.get("A7CR_CPAPP_253"),
                        help="Local 2.53 cpapp-b.bin; defaults to A7CR_CPAPP_253")
    parser.add_argument("--output", type=Path,
                        help="New JSON file; omit to print the full report")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O so instruction assertions remain enabled")
    if args.cp is None:
        parser.error("Provide --cp or set A7CR_CPAPP_253")
    try:
        data = args.cp.expanduser().read_bytes()
    except OSError as exc:
        parser.error(f"Cannot read CP input: {exc}")
    actual = hashlib.sha256(data).hexdigest()
    if actual != CP_SHA256:
        parser.error(f"CP SHA-256 mismatch: expected {CP_SHA256}, received {actual}")
    return data, args.output


def write_report(report, output):
    encoded = json.dumps(report, indent=2) + "\n"
    if output is None:
        print(encoded, end="")
        return
    output = output.expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(encoded)
    count = (len(report["cases"]) + len(report.get("relay_cases", [])) if "cases" in report else
             sum(len(report[name]) for name in
                 ("gamma_adapter", "color_adapter", "color_override")))
    print(json.dumps({"output": str(output), "cases": count, "all_passed": True}))

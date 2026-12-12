"""Extract pinned dispatch/queue boundaries for the limited lifetime review.

No execution, patches, device access or reconstructed worker success occurs.
The output is a reproducible disassembly of explicitly selected code slices.
"""
import argparse
import hashlib
import json
from pathlib import Path

SHA = '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c'
RANGES = (
    ('parent_queue_registration', 0x4D71B6, 0x4D71FE),
    ('snapshot_copy_before_guards', 0x4D9B7E, 0x4D9BA0),
    ('gamma_cached_busy_guard', 0x4D9C90, 0x4D9CE4),
    ('colour_cached_busy_guard', 0x4D9D68, 0x4D9DAA),
    ('gamma_enqueue_and_failure', 0x8C6F1A, 0x8C6F9E),
    ('colour_enqueue_and_failure', 0x74C42E, 0x74C4B2),
)


def inspect(raw):
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError('Exact A7CR 2.53 CP SHA-256 is required')
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    ranges = []
    for name, start, end in RANGES:
        code = raw[start-0x108000:end-0x108000]
        decoded = list(md.disasm(code, start))
        if not decoded or decoded[-1].address+decoded[-1].size != end:
            raise ValueError('Selected boundary was not fully decoded')
        ranges.append(dict(name=name, start=hex(start), end_exclusive=hex(end),
            bytes=len(code), sha256=hashlib.sha256(code).hexdigest(),
            instructions=[f'{i.address:08x} {i.mnemonic} {i.op_str}'.rstrip() for i in decoded]))
    return dict(schema='a7cr-source-lifetime-static-slices/1', source_sha256=SHA,
        ranges=ranges, execution_performed=False, source_lifetime_accepted=False,
        camera_io=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    text = json.dumps(inspect(args.cp.read_bytes()), indent=2)+'\n'
    if args.output:
        with args.output.open('x') as handle:
            handle.write(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    main()

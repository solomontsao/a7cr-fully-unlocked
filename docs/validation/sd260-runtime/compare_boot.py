"""Offline byte comparison of selected startup excerpts in three pinned sources.

Inputs are two *source* directories, each containing sync_worker.c and
sync_factory.c from the indicated revisions. No binary inputs or device.
Line numbers are 1-based and inclusive. Matching text does not establish
runtime equivalence, timing, or incident causality.
"""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CURRENT = HERE.parents[2]/'tools/sd_lut/runtime'
FILES = ('sync_worker.c', 'sync_factory.c')
PINS = (
    ('facd448f0d5be6365b49b33d7c1797649f29cd89',
     'ef85494a6dc3d76442ebde1b584f087809ff95034916cf68c74bf3d78ad89797',
     '556c21d58a695eb4667e65da51fd5e9fdbc20a492c0ead8532b75dca4b7e9ecd'),
    ('e37fabc4899ceaa6625327f6314b256b09950587',
     '3f184dd84008800e15abd677208e08949626fe5ed40edded98a16771ee20e73b',
     '50d2a9fb4988296b408da8106f7a41c3999b569f1df6a0fea897aad32874ab5f'),
)
RANGES = {
    'mount_inspect': ((61,88), (63,90), (73,103)),
    'set_and_acquire_mount': ((89,100), (91,102), (104,115)),
    'sequential_io': ((137,137), (139,139), (152,160)),
    'positional_io': ((138,138), (140,140), (161,169)),
    'cleanup': ((237,241), (239,243), (268,272)),
    'uninstalled_prepare': ((246,256), (248,258), (277,287)),
    'journal_recovery': ((257,284), (259,286), (288,315)),
    'open_and_read_header': ((285,291), (287,293), (316,322)),
    'recovery_to_first_card_call': ((301,305), (307,311), (332,347)),
    'diagnostic_export': ((384,405), (393,414), (426,454)),
    'wait_for_sd': ((406,421), (415,430), (455,470)),
    'thread_entry': ((47,69), (49,71), (47,69)),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compare(previous, stopped):
    rows = []
    for index, root in enumerate((previous, stopped, CURRENT)):
        raw = [(root/file).read_bytes() for file in FILES]
        hashes = tuple(map(digest, raw))
        if index < 2 and hashes != PINS[index][1:]:
            raise ValueError('Expected exact source bytes from '+PINS[index][0])
        rows.append(dict(zip(FILES, raw)))
    excerpts = {}
    for name, spans in RANGES.items():
        file = FILES[int(name == 'thread_entry')]
        raw = []
        for (start, end), tree in zip(spans, rows, strict=True):
            lines = tree[file].splitlines(keepends=True)
            if not (1 <= start <= end <= len(lines)):
                raise ValueError('Truncated source at '+name)
            raw.append(b''.join(lines[start-1:end]))
        if raw[0] != raw[1]:
            raise ValueError('No longer identical across baselines at '+name)
        excerpts[name] = dict(file=file, inclusive_lines=spans,
            shared_before=digest(raw[0]), current=digest(raw[2]), changed=raw[2]!=raw[0])
    return dict(scope='selected source bytes only', camera_io=False, causality_established=False,
                order=[PINS[0][0], PINS[1][0], 'working_tree'],
                files=[{f:digest(raw) for f,raw in tree.items()} for tree in rows], excerpts=excerpts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous_260', type=Path)
    parser.add_argument('stopped_270', type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.previous_260, args.stopped_270), indent=2))

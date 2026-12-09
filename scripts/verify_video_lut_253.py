#!/usr/bin/env python3
"""Run all real-CP A7CR 2.53 video code checks, including Clang reassembly."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.video_lut.verify_runtime import verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True, help='Exact default-table 2.52 CP')
    parser.add_argument('--candidate', type=Path, required=True, help='Exact 2.53 CP from the candidate DAT')
    parser.add_argument('--output', type=Path, required=True, help='Directory for cp-video-validation.json')
    args = parser.parse_args()
    destination = args.output / 'cp-video-validation.json'
    if destination.exists():
        parser.error('Validation output already exists; use a new output directory')
    report = verify(args.source.read_bytes(), args.candidate.read_bytes(), assemble=True)
    args.output.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('ok', 'case_count', 'target_cp_sha256', 'camera_io', 'hardware_acceptance')}))


if __name__ == '__main__':
    main()

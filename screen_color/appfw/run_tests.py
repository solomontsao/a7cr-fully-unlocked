#!/usr/bin/env python3
"""One-shot offline test suite for V4 appFw (build + verify + S-A/menu unit tests + SHA)."""
from __future__ import annotations
import hashlib, subprocess, sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
V4=HERE.parent
PY=sys.executable
steps=[
 ('build_v4', [PY, str(HERE/'build_v4.py')]),
 ('verify_v4', [PY, str(HERE/'verify_v4.py')]),
 ('sa_logic', [PY, str(V4/'ap-switch'/'test_ap_switch_logic.py')]),
 ('sa_unicorn', [PY, str(V4/'ap-switch'/'test_ap_switch_unicorn.py')]),
 ('menu_verify', [PY, str(V4/'menu-edits'/'verify_menu_edits.py')]),
]
ok=True
for name,cmd in steps:
    print('==',name,flush=True)
    r=subprocess.run(cmd,capture_output=True,text=True)
    out=(r.stdout+r.stderr).strip().splitlines()
    print('\n'.join(out[-4:]))
    if r.returncode!=0:
        print('STEP FAILED',name,r.returncode); ok=False; break
if ok:
    lines=(HERE/'SHA256SUMS').read_text().splitlines()
    bad=0
    for line in lines:
        h,rel=line.split('  ',1)
        p=HERE/rel
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest()!=h:
            print('SHA FAIL',rel); bad+=1
    print(f'SHA256SUMS: {len(lines)} files, {len(lines)-bad} OK, {bad} failed')
    ok = bad==0
print('run_tests:', 'PASS' if ok else 'FAIL')
sys.exit(0 if ok else 1)

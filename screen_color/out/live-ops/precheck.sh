#!/bin/bash
# V4 live precheck (READ-ONLY). Run: sudo -E /bin/bash "<this file>"
set -uo pipefail
WS="/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"
OUT="$WS/work/screencolor-port/round7/v4/out/live-ops"
LOG="$OUT/precheck.log"
mkdir -p "$OUT"
{
  echo "== V4 precheck $(date '+%Y-%m-%d %H:%M:%S %Z') =="
  echo "user=$(whoami) euid=$(id -u)"
  echo
  echo "-- USB (expect ILCE-7CR / 054c:0e86; 054c:0336 may accompany) --"
  /usr/sbin/system_profiler SPUSBDataType 2>/dev/null | grep -E "ILCE-7CR|Product ID: 0x0e86|Product ID: 0x0336|Serial Number" | head -20
  echo
  echo "-- fresh out dirs (must be absent) --"
  for d in "$WS/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-v4-run1" \
           "$WS/work/screencolor-port/round7/v4/stage2/out/v4-ap-install-1"; do
    if [ -e "$d" ]; then echo "EXISTS(STOP): $d"; else echo "fresh: $d"; fi
  done
  echo
  echo "-- CP rollback-verify (old V3 rollback out; READ-ONLY; expect stock 7ae3e710…) --"
  /usr/local/bin/python3 "$WS/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" rollback-verify \
      --out "$WS/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-run1"
  echo "CP_ROLLBACK_VERIFY_EXIT=$?"
  echo
  echo "-- AP V3 rollback-verify (old V3 rollback out; READ-ONLY; expect stock appFw 10eee311… + func_j 9609ba79…/35f7f7ed…) --"
  /usr/local/bin/python3 "$WS/work/screencolor-port/round7/v3/stage2/stage2_driver.py" rollback-verify \
      --out "$WS/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
  echo "AP_ROLLBACK_VERIFY_EXIT=$?"
} 2>&1 | tee "$LOG"

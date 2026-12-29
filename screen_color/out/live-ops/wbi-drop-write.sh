#!/bin/bash
# V4 live-ops — WBI-drop recovery for the WRITE phase ONLY (a write's --wbi-drop timed out).
# Usage:  sudo -E /bin/bash "<this file>" ap|cp
#   ap -> stage2_driver.py wbi-drop --after-step write --out <AP out>
#   cp -> cp_only_driver.py wbi-drop --out <CP out>   (no --after-rollback)
# Never reruns write/rollback. Fail-fast.
set -uo pipefail

WS="/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"
SCP="$WS/work/screencolor-port/round7"
LIVE="$SCP/v4/out/live-ops"
LOGDIR="$LIVE/logs"
PY=/usr/local/bin/python3

CP_DRV="$SCP/v3/cp-driver/cp_only_driver.py"
CP_OUT="$SCP/v3/cp-driver/out/v3-cponly-v4-run1"
AP_DRV="$SCP/v4/stage2/stage2_driver.py"
AP_OUT="$SCP/v4/stage2/out/v4-ap-install-1"
CP_DRV_SHA="5bcaff101e47c9d85ec24fe6d7135d05520a625ad69cf48bf8ad8d4daa0d7818"
AP_DRV_SHA="15eda93455bfe0a7b30185ef521d4979b83e56ac1e0f4010db86bb6e96704236"

SIDE="${1:-}"
case "$SIDE" in
  ap) : ;;
  cp) : ;;
  *) echo "usage: $0 ap|cp" >&2; exit 2 ;;
esac

mkdir -p "$LOGDIR"
LOG="$LOGDIR/wbi-drop-write-$SIDE.log"

say() { echo "[wbi-drop-write/$SIDE] $*" | tee -a "$LOG"; }
die() { say "STOP (exit $1): $2"; exit "$1"; }

expect_sha() {
  local f="$1" want="$2" label="$3" got
  [ -f "$f" ] || die 3 "$label missing: $f"
  got="$(/usr/bin/shasum -a 256 "$f" | awk '{print $1}')"
  [ "$got" = "$want" ] || die 3 "$label sha mismatch: got=$got want=$want"
  say "sha-ok $label ${got:0:16}…"
}

say "===== start $(date '+%Y-%m-%d %H:%M:%S %Z')  user=$(whoami)  euid=$(id -u)  side=$SIDE ====="

if [ "$SIDE" = "ap" ]; then
  expect_sha "$AP_DRV" "$AP_DRV_SHA" "stage2_driver.py"
  [ -f "$AP_OUT/s2-write.json" ] || die 4 "AP write evidence missing: $AP_OUT/s2-write.json"
  say ">>> run: ap wbi-drop --after-step write --out $AP_OUT"
  "$PY" "$AP_DRV" wbi-drop --after-step write --out "$AP_OUT" 2>&1 | tee -a "$LOG"
  rc=${PIPESTATUS[0]}
  [ "$rc" -eq 0 ] || die "$rc" "AP wbi-drop (write) failed — STOP; do NOT rerun write. See LIVE-OPS.md."
  say ">>> NEXT: cold boot #2, then: sudo -E /bin/bash \"$LIVE/04-ap-verify.sh\""
else
  expect_sha "$CP_DRV" "$CP_DRV_SHA" "cp_only_driver.py"
  [ -f "$CP_OUT/cponly-write.json" ] || die 4 "CP write evidence missing: $CP_OUT/cponly-write.json"
  say ">>> run: cp wbi-drop --out $CP_OUT (write phase; no --after-rollback)"
  "$PY" "$CP_DRV" wbi-drop --out "$CP_OUT" 2>&1 | tee -a "$LOG"
  rc=${PIPESTATUS[0]}
  [ "$rc" -eq 0 ] || die "$rc" "CP wbi-drop (write) failed — STOP; do NOT rerun write. See LIVE-OPS.md."
  say ">>> NEXT: cold boot #1, then: sudo -E /bin/bash \"$LIVE/02-cp-verify.sh\""
fi

say ">>> summary:"
"$PY" "$LIVE/parse-logs.py" 2>&1 | tee -a "$LOG" || true

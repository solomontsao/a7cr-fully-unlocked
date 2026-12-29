#!/bin/bash
# V4 live-ops — WBI-drop recovery for the ROLLBACK phase ONLY (a rollback's --wbi-drop timed out).
# Usage:  sudo -E /bin/bash "<this file>" ap|cp
#   ap -> stage2_driver.py wbi-drop --after-step rollback --out <AP out>
#   cp -> cp_only_driver.py wbi-drop --out <CP out> --after-rollback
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
LOG="$LOGDIR/wbi-drop-rollback-$SIDE.log"

say() { echo "[wbi-drop-rollback/$SIDE] $*" | tee -a "$LOG"; }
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
  [ -f "$AP_OUT/s2-rollback.json" ] || die 4 "AP rollback evidence missing: $AP_OUT/s2-rollback.json"
  say ">>> run: ap wbi-drop --after-step rollback --out $AP_OUT"
  "$PY" "$AP_DRV" wbi-drop --after-step rollback --out "$AP_OUT" 2>&1 | tee -a "$LOG"
  rc=${PIPESTATUS[0]}
  [ "$rc" -eq 0 ] || die "$rc" "AP wbi-drop (rollback) failed — STOP; do NOT rerun rollback. See LIVE-OPS.md."
  say ">>> NEXT: cold boot #3, then: sudo -E /bin/bash \"$LIVE/06-ap-rollback-verify.sh\""
else
  expect_sha "$CP_DRV" "$CP_DRV_SHA" "cp_only_driver.py"
  [ -f "$CP_OUT/cponly-rollback.json" ] || die 4 "CP rollback evidence missing: $CP_OUT/cponly-rollback.json"
  say ">>> run: cp wbi-drop --out $CP_OUT --after-rollback"
  "$PY" "$CP_DRV" wbi-drop --out "$CP_OUT" --after-rollback 2>&1 | tee -a "$LOG"
  rc=${PIPESTATUS[0]}
  [ "$rc" -eq 0 ] || die "$rc" "CP wbi-drop (rollback) failed — STOP; do NOT rerun rollback. See LIVE-OPS.md."
  say ">>> NEXT: cold boot #4, then: sudo -E /bin/bash \"$LIVE/08-cp-rollback-verify.sh\""
fi

say ">>> summary:"
"$PY" "$LIVE/parse-logs.py" 2>&1 | tee -a "$LOG" || true

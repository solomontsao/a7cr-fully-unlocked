#!/bin/bash
# V4 live-ops 02 — CP V3 verify (post cold boot; expect candidate 7e6b3763…).
# Run by owner:  sudo -E /bin/bash "<this file>"   (after cold boot #1)
# No sudo inside. Fail-fast, no retry. Never --force / --no-readback.
set -uo pipefail

WS="/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"
SCP="$WS/work/screencolor-port/round7"
LIVE="$SCP/v4/out/live-ops"
LOGDIR="$LIVE/logs"
PY=/usr/local/bin/python3

CP_DRV="$SCP/v3/cp-driver/cp_only_driver.py"
CP_OUT="$SCP/v3/cp-driver/out/v3-cponly-v4-run1"
CP_DRV_SHA="5bcaff101e47c9d85ec24fe6d7135d05520a625ad69cf48bf8ad8d4daa0d7818"

mkdir -p "$LOGDIR"
LOG="$LOGDIR/02-cp-verify.log"

say() { echo "[02-cp-verify] $*" | tee -a "$LOG"; }
die() { say "STOP (exit $1): $2"; exit "$1"; }

expect_sha() {
  local f="$1" want="$2" label="$3" got
  [ -f "$f" ] || die 3 "$label missing: $f"
  got="$(/usr/bin/shasum -a 256 "$f" | awk '{print $1}')"
  [ "$got" = "$want" ] || die 3 "$label sha mismatch: got=$got want=$want"
  say "sha-ok $label ${got:0:16}…"
}

say "===== start $(date '+%Y-%m-%d %H:%M:%S %Z')  user=$(whoami)  euid=$(id -u) ====="

# --- preflight ---
expect_sha "$CP_DRV" "$CP_DRV_SHA" "cp_only_driver.py"
[ -f "$CP_OUT/cponly-write.json" ] || die 4 "CP write evidence missing: $CP_OUT/cponly-write.json — run 01-cp-write.sh first"
say "CP write evidence present: $CP_OUT"

# --- verify ---
say ">>> run: cp verify (expect candidate) --out $CP_OUT"
"$PY" "$CP_DRV" verify \
    --out "$CP_OUT" 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
if [ "$rc" -ne 0 ]; then
  say ">>> DRIVER EXIT $rc — STOP (verify FAIL). Do NOT enter AP install. See LIVE-OPS.md."
  exit "$rc"
fi
say ">>> cp verify exit 0"

say ">>> summary:"
"$PY" "$LIVE/parse-logs.py" 2>&1 | tee -a "$LOG" || true
say ">>> NEXT (screen must look stock): then run: sudo -E /bin/bash \"$LIVE/03-ap-write.sh\""

#!/bin/bash
# V4 live-ops 06 — AP V4 rollback-verify (post cold boot; expect stock).
# Run by owner:  sudo -E /bin/bash "<this file>"   (after cold boot #3)
# No sudo inside. Fail-fast, no retry. Never --force / --no-readback.
set -uo pipefail

WS="/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"
SCP="$WS/work/screencolor-port/round7"
LIVE="$SCP/v4/out/live-ops"
LOGDIR="$LIVE/logs"
PY=/usr/local/bin/python3

AP_DRV="$SCP/v4/stage2/stage2_driver.py"
AP_OUT="$SCP/v4/stage2/out/v4-ap-install-1"
AP_DRV_SHA="15eda93455bfe0a7b30185ef521d4979b83e56ac1e0f4010db86bb6e96704236"

mkdir -p "$LOGDIR"
LOG="$LOGDIR/06-ap-rollback-verify.log"

say() { echo "[06-ap-rollback-verify] $*" | tee -a "$LOG"; }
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
expect_sha "$AP_DRV" "$AP_DRV_SHA" "stage2_driver.py"
[ -f "$AP_OUT/s2-rollback.json" ] || die 4 "AP rollback evidence missing: $AP_OUT/s2-rollback.json — run 05-ap-rollback.sh first"
say "AP rollback evidence present: $AP_OUT"

# --- rollback-verify ---
say ">>> run: ap rollback-verify --out $AP_OUT"
"$PY" "$AP_DRV" rollback-verify \
    --out "$AP_OUT" 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
if [ "$rc" -ne 0 ]; then
  say ">>> DRIVER EXIT $rc — STOP (AP rollback-verify FAIL). Do NOT write again; read-only evidence; see LIVE-OPS.md."
  exit "$rc"
fi
say ">>> ap rollback-verify exit 0"

say ">>> summary:"
"$PY" "$LIVE/parse-logs.py" 2>&1 | tee -a "$LOG" || true
say ">>> NEXT: CP rollback: sudo -E /bin/bash \"$LIVE/07-cp-rollback.sh\""

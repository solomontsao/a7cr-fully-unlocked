#!/bin/bash
# V4 live-ops 01 — CP V3 write (stock -> candidate 7e6b3763…).
# Run by owner:  sudo -E /bin/bash "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/out/live-ops/01-cp-write.sh"
# No sudo inside. Fail-fast, no retry. Never --force / --no-readback.
set -uo pipefail

WS="/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"
SCP="$WS/work/screencolor-port/round7"
LIVE="$SCP/v4/out/live-ops"
LOGDIR="$LIVE/logs"
PY=/usr/local/bin/python3

CP_DRV="$SCP/v3/cp-driver/cp_only_driver.py"
CP_CAND="$SCP/v3/live/out/studio211/cpapp-menu.bin"
CP_OUT="$SCP/v3/cp-driver/out/v3-cponly-v4-run1"
CP_DRV_SHA="5bcaff101e47c9d85ec24fe6d7135d05520a625ad69cf48bf8ad8d4daa0d7818"
CP_CAND_SHA="7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7"

mkdir -p "$LOGDIR"
LOG="$LOGDIR/01-cp-write.log"

say() { echo "[01-cp-write] $*" | tee -a "$LOG"; }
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
expect_sha "$CP_DRV"  "$CP_DRV_SHA"  "cp_only_driver.py"
expect_sha "$CP_CAND" "$CP_CAND_SHA" "CP candidate cpapp-menu.bin"
[ ! -e "$CP_OUT" ] || die 4 "CP out already exists (refuse reuse): $CP_OUT"
say "fresh out: $CP_OUT"

say "--- offline check (read-only) ---"
"$PY" "$CP_DRV" check --candidate "$CP_CAND" 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
[ "$rc" -eq 0 ] || die "$rc" "CP offline check failed — do not write"

# --- write ---
say ">>> run: cp write (stock -> candidate) --wbi-drop"
"$PY" "$CP_DRV" write \
    --candidate "$CP_CAND" \
    --out "$CP_OUT" \
    --wbi-drop 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
if [ "$rc" -ne 0 ]; then
  say ">>> DRIVER EXIT $rc — STOP. Do NOT rerun write. Inspect $CP_OUT/*.json. WBI-drop timeout -> wbi-drop-write.sh cp. See LIVE-OPS.md."
  exit "$rc"
fi
say ">>> cp write exit 0"

# --- summary ---
say ">>> summary:"
"$PY" "$LIVE/parse-logs.py" 2>&1 | tee -a "$LOG" || true
say ">>> NEXT: cold boot #1 (unplug USB -> power off -> battery out >=60 s -> reinsert -> boot -> USB MSC), then: sudo -E /bin/bash \"$LIVE/02-cp-verify.sh\""

#!/bin/bash
# V4 live-ops 03 — AP V4 install (appFw 26ca5183… + _f EN 81887923… / ZH 37e982c8…).
# Run by owner:  sudo -E /bin/bash "<this file>"   (after 02-cp-verify PASS)
# No sudo inside. Fail-fast, no retry. Never --force / --no-readback.
set -uo pipefail

WS="/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"
SCP="$WS/work/screencolor-port/round7"
LIVE="$SCP/v4/out/live-ops"
LOGDIR="$LIVE/logs"
PY=/usr/local/bin/python3

CP_OUT="$SCP/v3/cp-driver/out/v3-cponly-v4-run1"
AP_DRV="$SCP/v4/stage2/stage2_driver.py"
AP_MAN="$SCP/v4/stage2/stage2_manifest.json"
AP_CAND_DIR="$SCP/v4/stage2/candidates"
AP_OUT="$SCP/v4/stage2/out/v4-ap-install-1"
AP_DRV_SHA="15eda93455bfe0a7b30185ef521d4979b83e56ac1e0f4010db86bb6e96704236"
AP_MAN_SHA="b79b2151ee5ccb926dc8a37ace920c33097a51c70e355f04f730acdce650a7cd"
APFW_SHA="26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2"
UXC_EN_SHA="818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7"
UXC_ZH_SHA="37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4"

mkdir -p "$LOGDIR"
LOG="$LOGDIR/03-ap-write.log"

say() { echo "[03-ap-write] $*" | tee -a "$LOG"; }
die() { say "STOP (exit $1): $2"; exit "$1"; }

expect_sha() {
  local f="$1" want="$2" label="$3" got
  [ -f "$f" ] || die 3 "$label missing: $f"
  got="$(/usr/bin/shasum -a 256 "$f" | awk '{print $1}')"
  [ "$got" = "$want" ] || die 3 "$label sha mismatch: got=$got want=$want"
  say "sha-ok $label ${got:0:16}…"
}

json_status() {
  local f="$1"
  [ -f "$f" ] || { echo "MISSING"; return; }
  "$PY" -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d.get("status","?"))' "$f" 2>/dev/null || echo "ERR"
}

say "===== start $(date '+%Y-%m-%d %H:%M:%S %Z')  user=$(whoami)  euid=$(id -u) ====="

# --- preflight ---
expect_sha "$AP_DRV" "$AP_DRV_SHA" "stage2_driver.py"
expect_sha "$AP_MAN" "$AP_MAN_SHA" "stage2_manifest.json"
expect_sha "$AP_CAND_DIR/appFw-menu.so" "$APFW_SHA"  "AP appFw candidate"
expect_sha "$AP_CAND_DIR/uxc_en.uxc"   "$UXC_EN_SHA" "AP _f EN candidate"
expect_sha "$AP_CAND_DIR/uxc_zh.uxc"   "$UXC_ZH_SHA" "AP _f ZH candidate"

cpv="$(json_status "$CP_OUT/cponly-verify.json")"
[ "$cpv" = "PASS" ] || die 4 "CP verify not PASS yet (got '$cpv') — run 01/02 first"
say "CP verify PASS (precondition met)"

[ ! -e "$AP_OUT" ] || die 4 "AP out already exists (refuse reuse): $AP_OUT"
say "fresh out: $AP_OUT"

say "--- offline check (read-only) ---"
"$PY" "$AP_DRV" check 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
[ "$rc" -eq 0 ] || die "$rc" "AP offline check failed — do not write"

# --- write ---
say ">>> run: ap write --plan install --wbi-drop"
"$PY" "$AP_DRV" write \
    --plan install \
    --wbi-drop \
    --out "$AP_OUT" 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
if [ "$rc" -ne 0 ]; then
  say ">>> DRIVER EXIT $rc — STOP. Do NOT rerun write. Inspect $AP_OUT/*.json. WBI-drop timeout -> wbi-drop-write.sh ap. See LIVE-OPS.md."
  exit "$rc"
fi
say ">>> ap write exit 0"

say ">>> summary:"
"$PY" "$LIVE/parse-logs.py" 2>&1 | tee -a "$LOG" || true
say ">>> NEXT: cold boot #2 (unplug USB -> power off -> battery out >=60 s -> reinsert -> boot -> USB MSC), then: sudo -E /bin/bash \"$LIVE/04-ap-verify.sh\""

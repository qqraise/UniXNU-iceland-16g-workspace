#!/usr/bin/env bash
# Phase M5 source fixes (idempotent).
#   ErhaiStatus telemetry + charge limit + QSH ALS/orientation + debounce + touch rotation.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

ICELAND_DIR="$WS_ROOT/checkouts/UniXNU-iceland"
SHENG_DIR="$WS_ROOT/checkouts/UniXNU-sheng"
SHENG_HID_DIR="$SHENG_DIR/drivers/ShengHidInput"

apply_patch() {
  local patch_file="$1" repo_dir="$2" label="$3"
  if [ ! -f "$patch_file" ]; then
    echo "ERROR: missing patch $patch_file" >&2
    exit 1
  fi
  if git -C "$repo_dir" apply --reverse --check "$patch_file" >/dev/null 2>&1; then
    echo "    $label: already applied"
    return 0
  fi
  if git -C "$repo_dir" apply --check "$patch_file" >/dev/null 2>&1; then
    git -C "$repo_dir" apply "$patch_file"
    echo "    $label: applied"
    return 0
  fi
  echo "ERROR: $label patch does not apply cleanly to $repo_dir" >&2
  echo "       patch: $patch_file" >&2
  git -C "$repo_dir" apply --check "$patch_file" || true
  exit 1
}

echo "==> M5 fix: board M5 boot args + FastRPC low-DMA reservation"
apply_patch "$WS_ROOT/patches/m5/iceland-board-m5.patch" "$ICELAND_DIR" "board-m5"

echo "==> M5 fix: telemetry, charge limit, QSH ALS/orientation, touch rotation"
apply_patch "$WS_ROOT/patches/m5/iceland-m5-kernel.patch" "$ICELAND_DIR" "iceland-m5-kernel"

echo "==> M5 fix: Sheng QSH multi-hook + ALS debounce + FastRPC SMMU header"
apply_patch "$WS_ROOT/patches/m5/iceland-sheng-m5.patch" "$SHENG_DIR" "sheng-m5"
apply_patch "$WS_ROOT/patches/m5/iceland-shenghid-m5.patch" "$SHENG_HID_DIR" "shenghid-m5"

echo "==> M5 fix: IOHIDEventService 26C5035r ABI fixture"
FIXTURE_SRC="$SHENG_DIR/scripts/hid-event-service-26C5035r.json"
FIXTURE_DST="$ICELAND_DIR/package/hid-event-service-26C5035r.json"
if [ ! -f "$FIXTURE_SRC" ]; then
  echo "ERROR: missing pinned fixture $FIXTURE_SRC" >&2
  exit 1
fi
if [ ! -f "$FIXTURE_DST" ] || ! cmp -s "$FIXTURE_SRC" "$FIXTURE_DST"; then
  cp "$FIXTURE_SRC" "$FIXTURE_DST"
  echo "    copied $(basename "$FIXTURE_DST")"
else
  echo "    fixture: already staged"
fi

TREE="$WS_ROOT/checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/iceland_macos/tree"
if [ -d "$TREE" ]; then
  if [ -d "$TREE/patches/xnu-12377" ]; then
    cmp -s "$ICELAND_DIR/patches/xnu-12377/iceland-wifi-dma-normal-nc.patch" \
      "$TREE/patches/xnu-12377/iceland-wifi-dma-normal-nc.patch" || \
      cp "$ICELAND_DIR/patches/xnu-12377/iceland-wifi-dma-normal-nc.patch" \
         "$TREE/patches/xnu-12377/iceland-wifi-dma-normal-nc.patch"
    echo "    assembled tree iceland-wifi-dma-normal-nc.patch refreshed"
  fi
  if [ -d "$TREE/scripts" ]; then
    for s in stage-sensor-registry.py stage-m5-userland.py stage-bluetooth-firmware.py; do
      if [ -f "$ICELAND_DIR/scripts/$s" ]; then
        cmp -s "$ICELAND_DIR/scripts/$s" "$TREE/scripts/$s" || \
          cp "$ICELAND_DIR/scripts/$s" "$TREE/scripts/$s"
      fi
    done
    echo "    assembled tree M5 firmware staging scripts refreshed"
  fi
fi

echo "==> M5 static gate"
M5_PY="/opt/homebrew/bin/python3"
[ -x "$M5_PY" ] || M5_PY=python3
"$M5_PY" "$WS_ROOT/scripts/checks/check-m5-config.py"

echo "==> M5 source fixes active"

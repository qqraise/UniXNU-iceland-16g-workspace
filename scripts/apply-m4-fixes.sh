#!/usr/bin/env bash
# Phase M4 source fixes (idempotent).
#   board.toml, camera userland check, video firmware staging, stylus, UFS.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$WS_ROOT/repos.env"

ICELAND_DIR="$WS_ROOT/checkouts/UniXNU-iceland"
SHENG_HID_DIR="$WS_ROOT/checkouts/UniXNU-sheng/drivers/ShengHidInput"
UNIXNU_DIR="$WS_ROOT/checkouts/UniXNU"
TREE="$UNIXNU_DIR/out/iceland/macos-27.3-26C5035r/iceland_macos/tree"

apply_patch() {
  local patch_file="$1" repo_dir="$2" label="$3"
  local marker_file="${4:-}" marker_text="${5:-}"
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
  # Later phases (M5) may touch the same files; an idempotent M4 marker keeps reruns green.
  if [ -n "$marker_file" ] && [ -n "$marker_text" ] && grep -qF "$marker_text" "$marker_file" 2>/dev/null; then
    echo "    $label: already applied"
    return 0
  fi
  echo "ERROR: $label patch does not apply cleanly to $repo_dir" >&2
  echo "       patch: $patch_file" >&2
  git -C "$repo_dir" apply --check "$patch_file" || true
  exit 1
}

echo "==> M4 fix: board.toml"
apply_patch "$WS_ROOT/patches/m4/iceland-board-m4.patch" "$ICELAND_DIR" "board-m4" \
  "$ICELAND_DIR/board.toml" '"icecam=5"'

echo "==> M4 fix: NT36536 stylus"
if [ ! -f "$SHENG_HID_DIR/NativeHidInput.cpp" ]; then
  echo "ERROR: pinned ShengHidInput missing; run ./scripts/setup-workspace.sh" >&2
  exit 1
fi
apply_patch "$WS_ROOT/patches/m4/iceland-m4-pen.patch" "$ICELAND_DIR" "iceland-m4-pen" \
  "$ICELAND_DIR/package/touch/IcelandNvtProtocol.h" 'NVT_PEN_LEN'
apply_patch "$WS_ROOT/patches/m4/iceland-shenghid-pen.patch" "$SHENG_HID_DIR" "shenghid-pen" \
  "$SHENG_HID_DIR/NativeHidInput.cpp" 'penDescriptor'

echo "==> M4 fix: video firmware staging"
apply_patch "$WS_ROOT/patches/m4/iceland-m4-video-firmware.patch" "$ICELAND_DIR" "iceland-m4-video" \
  "$ICELAND_DIR/package/video/IcelandVideoProbe.cpp" '/private/var/ngpu/firmware/vpu40_2v.mbn'

echo "==> M4 fix: UFS WriteBooster/TRIM/reset/31-tag queue"
apply_patch "$WS_ROOT/patches/m4/iceland-m4-ufs.patch" "$ICELAND_DIR" "iceland-m4-ufs" \
  "$ICELAND_DIR/package/IcelandUfs.cpp" 'opd_ufs_unixnu_trim'
cp "$WS_ROOT/patches/m4/iceland-ufs-advanced.patch" \
   "$ICELAND_DIR/patches/xnu-12377/iceland-ufs-advanced.patch"
echo "    iceland-ufs-advanced.patch synced into device checkout"

if [ -d "$TREE" ]; then
  if [ -d "$TREE/patches/xnu-12377" ]; then
    cmp -s "$ICELAND_DIR/patches/xnu-12377/iceland-ufs-advanced.patch" \
      "$TREE/patches/xnu-12377/iceland-ufs-advanced.patch" || \
      cp "$ICELAND_DIR/patches/xnu-12377/iceland-ufs-advanced.patch" \
         "$TREE/patches/xnu-12377/iceland-ufs-advanced.patch"
    cmp -s "$ICELAND_DIR/patches/xnu-12377/series" \
      "$TREE/patches/xnu-12377/series" || \
      cp "$ICELAND_DIR/patches/xnu-12377/series" "$TREE/patches/xnu-12377/series"
    echo "    assembled tree patches/xnu-12377 refreshed"
  fi
  if [ -d "$TREE/scripts" ]; then
    for s in stage-video-firmware.py stage-camera-userland.py; do
      if [ -f "$ICELAND_DIR/scripts/$s" ]; then
        cmp -s "$ICELAND_DIR/scripts/$s" "$TREE/scripts/$s" || \
          cp "$ICELAND_DIR/scripts/$s" "$TREE/scripts/$s"
      fi
    done
    echo "    assembled tree scripts/stage-*.py refreshed"
  fi
fi

if [ -f "$WS_ROOT/scripts/build-camera-userland.sh" ]; then
  bash "$WS_ROOT/scripts/build-camera-userland.sh" --check
fi

echo "==> M4 static gate"
M4_PY="/opt/homebrew/bin/python3"
[ -x "$M4_PY" ] || M4_PY=python3
"$M4_PY" "$WS_ROOT/scripts/checks/check-m4-config.py"

echo "==> M4 source fixes active"

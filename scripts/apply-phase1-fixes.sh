#!/usr/bin/env bash
# Phase 1 iPadOS 27.0.1 (24A446) source fixes (idempotent).
#   1. XnuPrelink: reference-order closeness for compiler/patch-length differences
#      and reviewed 24A446 symbol identities for the remaining import targets.
#   3. Shared OPD2513 hardware boot fixes (payload mailbox + Gunyah watchdog)
#      applied to checkouts-ipados27/{uefi-iceland,UniXNU}, matching the macOS
#      track via scripts/apply-shared-boot-fixes.sh.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIXNU_DIR="$WS_ROOT/checkouts-ipados27/UniXNU"
PRELINK_DIR="$UNIXNU_DIR/kits/XnuPrelink"
ICELAND_DIR="$WS_ROOT/checkouts-ipados27/UniXNU-iceland"
OVERLAY="$WS_ROOT/device-ipados27"
PATCH="$WS_ROOT/patches/ipados27/xnuprelink-24a446-prelink-mapping.patch"

if [ ! -d "$PRELINK_DIR/.git" ] && [ ! -f "$PRELINK_DIR/.git" ]; then
  echo "ERROR: XnuPrelink checkout missing at $PRELINK_DIR; run scripts/setup-workspace-ipados27.sh first" >&2
  exit 1
fi
if [ ! -d "$ICELAND_DIR" ]; then
  echo "ERROR: device checkout missing at $ICELAND_DIR; run scripts/setup-workspace-ipados27.sh first" >&2
  exit 1
fi

echo "==> Phase 1 fix: XnuPrelink 24A446 mapping"
if git -C "$PRELINK_DIR" apply --reverse --check "$PATCH" >/dev/null 2>&1; then
  echo "    xnuprelink-24a446-prelink-mapping.patch: already applied"
elif git -C "$PRELINK_DIR" apply --check "$PATCH" >/dev/null 2>&1; then
  git -C "$PRELINK_DIR" apply "$PATCH"
  echo "    xnuprelink-24a446-prelink-mapping.patch: applied"
else
  echo "ERROR: XnuPrelink mapping patch does not apply cleanly" >&2
  git -C "$PRELINK_DIR" apply --check "$PATCH" || true
  exit 1
fi

apply_submod_patch() {
  local dir="$1"
  local patch="$2"
  local name
  name="$(basename "$patch")"
  if git -C "$dir" apply --reverse --check "$patch" >/dev/null 2>&1; then
    echo "    $name: already applied"
  elif git -C "$dir" apply --check "$patch" >/dev/null 2>&1; then
    git -C "$dir" apply "$patch"
    echo "    $name: applied"
  else
    echo "ERROR: $name does not apply cleanly to $dir" >&2
    git -C "$dir" apply --check "$patch" || true
    exit 1
  fi
}

echo "==> Phase 3 fix: abandon 0x4148 GPU scanout hand-off on clientClose/free"
apply_submod_patch "$UNIXNU_DIR/drivers/GopFramebuffer" "$WS_ROOT/patches/ipados27/gop-handoff-abandon-on-close.patch"
apply_submod_patch "$UNIXNU_DIR/drivers/Adreno740" "$WS_ROOT/patches/ipados27/adreno740-handoff-abandon-on-close.patch"

echo "==> Phase 3 fix: SM8850P DPU 13.0 linear direct scanout in NativeLegacyDisplay"
apply_submod_patch "$UNIXNU_DIR/drivers/GopFramebuffer" "$WS_ROOT/patches/ipados27/gop-iceland-dpu-direct.patch"

echo "==> Phase 3 fix: Mesa Turnip ir3_spill sparse next-use (avoid OOM NULL write)"
cp "$WS_ROOT/patches/ipados27/mesa-ir3-spill-sparse-next-use.patch" "$UNIXNU_DIR/patches/mesa/ir3-spill-sparse-next-use.patch"
apply_submod_patch "$UNIXNU_DIR" "$WS_ROOT/patches/ipados27/unixnu-register-ir3-spill-patch.patch"
MESA_WORK="$UNIXNU_DIR/out/iceland/ipados-27.0.1-24A446/iceland_ipados27_4k/tree/.cache/mesa-work"
if [ -L "$MESA_WORK" ]; then
  MESA_TARGET="$(readlink "$MESA_WORK")"
  echo "    isolating $MESA_WORK via APFS CoW clone from $MESA_TARGET"
  rm "$MESA_WORK"
  cp -cR "$MESA_TARGET" "$MESA_WORK"
fi
if [ -e "$MESA_WORK/.git" ]; then
  apply_submod_patch "$MESA_WORK" "$WS_ROOT/patches/ipados27/mesa-ir3-spill-sparse-next-use.patch"
fi

echo "==> Phase 1 fix: sync device overlay into UniXNU-iceland"
cp "$OVERLAY/board-ipados27.toml" "$ICELAND_DIR/board.toml"
cp "$OVERLAY/prelink-regression-ipados27.json" "$ICELAND_DIR/prelink-regression-ipados27.json"
cp -R "$OVERLAY/configs/." "$ICELAND_DIR/configs/"
cp -R "$OVERLAY/patches/." "$ICELAND_DIR/patches/"
cp -R "$OVERLAY/package/." "$ICELAND_DIR/package/"
cp -R "$OVERLAY/scripts/." "$ICELAND_DIR/scripts/"

echo "==> Phase 1 fix: shared OPD2513 boot transport + watchdog fixes"
bash "$WS_ROOT/scripts/apply-shared-boot-fixes.sh" "$WS_ROOT/checkouts-ipados27"

echo "==> Phase 1 fixes active"

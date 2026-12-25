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

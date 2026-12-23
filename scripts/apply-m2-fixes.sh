#!/usr/bin/env bash
# Phase M2 source fixes (idempotent).
#
# GPU userspace (Turnip route only; NativeMetal route needs no patches):
#   1. AdrenoMetal: macOS probe daemon / Turnip smoke service use AGXAccelerator
#      (mzakamin-hub/iceland-gpu-userland, MIT).
#   2. AdrenoMetal: agx-mac-profile=1 / agx-mac-fetch=0 Mac GPU profile, rebased
#      onto the Phase M0 AdrenoMetal pin (a28c12ee2ab).
#
# Kernel-side GPU recovery / scheduling:
#   3. UniXNU drivers/Adreno740/NativeAdrenoSubmit.cpp: weak fence-deadline
#      boost hook from wait() (patches/m2/unixnu-gpu-fence-deadline-hook.patch).
#   4. UniXNU-iceland package/adreno840/IcelandGpuPower.cpp: warm GPU restart
#      hook installed into NativeAdrenoPublish hangcheck + DCVS fence-deadline
#      boost (patches/m2/iceland-gpu-hang-recovery-fboost.patch).
#
# Kernel-side DisplayPort / charging ports (added as they are ported below).
#
# Usage: apply-m2-fixes.sh [--userland-only]
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

USERLAND_ONLY=0
if [ "${1:-}" = "--userland-only" ]; then USERLAND_ONLY=1; fi

UNIXNU_DIR="$WS_ROOT/checkouts/UniXNU"
ICELAND_DIR="$WS_ROOT/checkouts/UniXNU-iceland"

apply_patch() {
  local patch_file="$1" repo_dir="$2" label="$3"
  if [ ! -f "$patch_file" ]; then
    echo "ERROR: missing patch $patch_file" >&2; exit 1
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

echo "==> M2 fix: GPU userland patches (AdrenoMetal a28c12e; Turnip route)"
ADRENOMETAL_DIR="$UNIXNU_DIR/drivers/AdrenoMetal"
if [ ! -d "$ADRENOMETAL_DIR/.git" ] && [ ! -f "$ADRENOMETAL_DIR/.git" ]; then
  echo "ERROR: AdrenoMetal submodule missing; run ./scripts/setup-workspace.sh" >&2
  exit 1
fi
# Selected patches only (the rest of iceland-gpu-userland is either already
# upstream in the Dec 2026 UniXNU pin or superseded by NativeMetal).
for p in adrenoprobed-macos-gate.patch adrenometal-turnip-smoke-macos-service.patch adrenometal-mac-gpu-profile.patch; do
  apply_patch "$WS_ROOT/$ICELAND_GPU_USERLAND_PATCHES_DIR/$p" "$ADRENOMETAL_DIR" "AdrenoMetal:$p"
done

if [ "$USERLAND_ONLY" = 1 ]; then
  echo "==> M2 userland fixes active"
  exit 0
fi

echo "==> M2 fix: UniXNU Adreno740 fence-deadline boost hook"
ADRENO_DIR="$UNIXNU_DIR/drivers/Adreno740"
if [ ! -d "$ADRENO_DIR/.git" ] && [ ! -f "$ADRENO_DIR/.git" ]; then
  echo "ERROR: Adreno740 submodule missing; run ./scripts/setup-workspace.sh" >&2
  exit 1
fi
apply_patch "$WS_ROOT/patches/m2/unixnu-gpu-fence-deadline-hook.patch" "$ADRENO_DIR" "Adreno740:fence-deadline-hook"

echo "==> M2 fix: iceland GPU hang restart hook + fence-deadline boost"
apply_patch "$WS_ROOT/patches/m2/iceland-gpu-hang-recovery-fboost.patch" "$ICELAND_DIR" "iceland:gpu-hang-recovery-fboost"

if [ -f "$WS_ROOT/patches/m2/iceland-dp-hbr3-wide.patch" ]; then
  echo "==> M2 fix: DisplayPort HBR3 + wide (>2560) modes"
  apply_patch "$WS_ROOT/patches/m2/iceland-dp-hbr3-wide.patch" "$ICELAND_DIR" "iceland:dp-hbr3-wide"
fi
if [ -f "$WS_ROOT/patches/m2/iceland-vbus-otgfast.patch" ]; then
  echo "==> M2 fix: unpowered-dock USB-C VBUS fast path (DPX item 4)"
  apply_patch "$WS_ROOT/patches/m2/iceland-vbus-otgfast.patch" "$ICELAND_DIR" "iceland:vbus-otgfast"
fi

echo "==> M2 source fixes active"

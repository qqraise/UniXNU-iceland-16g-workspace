#!/usr/bin/env bash
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

export PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH"
# Fix #1: Xcode 26.3 clang compatibility
export CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"
export ICELAND_MACOS_SDK="${ICELAND_MACOS_SDK:-$(xcrun --sdk macosx --show-sdk-path)}"
export ICELAND_ATH12K_OBJS_DIR="$WS_ROOT/checkouts/UniXNU/out/iceland/ath12k-wifi-macos27"
export ICELAND_GPU_FW_DIR="${ICELAND_GPU_FW_DIR:-$WS_ROOT/inputs/gpu-fw}"

JOBS="${JOBS:-8}"
OUT="$WS_ROOT/checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/iceland_macos"
TREE="$OUT/tree"

echo "==> [1/4] Building UEFI package (UniXNU.efi / DarwinBoot.efi)..."
cd "$WS_ROOT/checkouts/UniXNU"
./unixnu build package

echo "==> [2/4] Ensuring Ath12kWifi objects exist..."
if [ ! -d "$ICELAND_ATH12K_OBJS_DIR" ] || [ -z "$(find "$ICELAND_ATH12K_OBJS_DIR" -maxdepth 1 -name '*.o' 2>/dev/null)" ]; then
  "$WS_ROOT/scripts/build-ath12k-tuna.sh"
else
  echo "    Reusing existing Ath12kWifi objects in $ICELAND_ATH12K_OBJS_DIR"
fi

echo "==> [3/4] Running XNU 12377 kernel bootstrap + core open-source archives..."
echo "    (If proprietary touch/GPU firmware blobs are not yet placed in inputs/, this stops at archive-11 or archive-12.)"
set +e
./unixnu build kernel --jobs "$JOBS"
kernel_rc=$?
set -e

if [ "$kernel_rc" -ne 0 ]; then
  echo "==> Re-applying Fix #2 (GopFramebuffer $GOP_FRAMEBUFFER_COMMIT) after unixnu tree sync..."
  git -C "$WS_ROOT/checkouts/UniXNU/drivers/GopFramebuffer" checkout "$GOP_FRAMEBUFFER_COMMIT" >/dev/null 2>&1 || true

  echo "==> [4/4] Testing archive-11 (build-iceland-legacy-display.py) directly..."
  cd "$TREE"
  python3 "$WS_ROOT/checkouts/UniXNU-iceland/scripts/build-iceland-legacy-display.py" || true
fi

echo ""
echo "==> Open-source build summary:"
echo "  EFI outputs     : $OUT/package/Build/Out/AARCH64-DEBUG"
echo "  Kernel archives : $TREE/build/"
echo "  Ath12kWifi objs : $ICELAND_ATH12K_OBJS_DIR"
echo "Run ./scripts/check-inputs.sh to see remaining proprietary firmware requirements."

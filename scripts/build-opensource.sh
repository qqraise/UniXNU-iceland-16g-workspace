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
# Gate 1 is the pure open-source compile: allow the Adreno840 archive builder to
# emit zero-size firmware fallback symbols when the proprietary blobs are not
# present locally (the GPU probe stays inert; check-inputs.sh remains strict).
export ICELAND_GPU_FW_OPTIONAL="${ICELAND_GPU_FW_OPTIONAL:-1}"

JOBS="${JOBS:-8}"
OUT="$WS_ROOT/checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/iceland_macos"
TREE="$OUT/tree"

echo "==> [0/5] Publishable workspace gate..."
"$WS_ROOT/scripts/check-publishable.sh" --all

echo "==> Applying Phase M0-M5 source fixes (GopFramebuffer pin, UEFI 16GB map, patch series, GPU/DP, AWDL/Account, camera/video/stylus/UFS, M5 telemetry/QSH UX)..."
"$WS_ROOT/scripts/apply-m0-fixes.sh"
"$WS_ROOT/scripts/apply-m2-fixes.sh"
"$WS_ROOT/scripts/apply-m3-fixes.sh"
"$WS_ROOT/scripts/apply-m4-fixes.sh"
"$WS_ROOT/scripts/apply-m5-fixes.sh"
python3 "$WS_ROOT/scripts/checks/check-m5-config.py"

# Phase M3: inject per-device random serial/MLB/ROM from local/identity for this build
# (restored to placeholders by the EXIT trap in board-identity.sh).
# shellcheck source=board-identity.sh
source "$WS_ROOT/scripts/board-identity.sh"
iceland_board_identity_begin

echo "==> [1/5] Building UEFI package (UniXNU.efi / DarwinBoot.efi)..."
cd "$WS_ROOT/checkouts/UniXNU"
./unixnu build package

echo "==> [2/5] Ensuring Ath12kWifi objects exist for pinned commit ${ATH12K_COMMIT:0:12}..."
stamp="$ICELAND_ATH12K_OBJS_DIR/.ath12k-commit"
if [ ! -d "$ICELAND_ATH12K_OBJS_DIR" ] || \
   [ -z "$(find "$ICELAND_ATH12K_OBJS_DIR" -maxdepth 1 -name '*.o' 2>/dev/null)" ] || \
   [ ! -f "$stamp" ] || [ "$(cat "$stamp" 2>/dev/null || true)" != "$ATH12K_COMMIT" ]; then
  "$WS_ROOT/scripts/build-ath12k-tuna.sh"
else
  echo "    Reusing existing Ath12kWifi objects in $ICELAND_ATH12K_OBJS_DIR"
fi
echo "==> [2b/5] Post-Ath12kWifi M3 gate (block-ack/TWT/HE/EHT generated sources)..."
python3 "$WS_ROOT/scripts/checks/check-m3-config.py" --require-ath12k-out --allow-injected-identity

echo "==> [3/5] Running XNU 12377 kernel build (4K pmap, patches + open-source archives)..."
set +e
./unixnu build kernel --jobs "$JOBS" --skip-prelink
kernel_rc=$?
set -e

if [ "$kernel_rc" -ne 0 ]; then
  echo "ERROR: XNU kernel build failed (rc=$kernel_rc)." >&2
  echo "       See logs in $OUT/logs (latest: $(ls -t "$OUT/logs" 2>/dev/null | head -1))" >&2
  if [ -f "$TREE/build/native-legacy-display/build-report.json" ]; then
    echo "       Note: native-legacy-display archive was built; check remaining archive failures above." >&2
  fi
  exit "$kernel_rc"
fi

echo "==> [4/5] PAC / Late-bound driver ABI gate..."
python3 "$WS_ROOT/scripts/check-pac.py"

echo "==> [5/5] Prelink unresolved symbol gate..."
python3 "$WS_ROOT/scripts/check-undef.py"

echo ""
echo "==> Open-source build summary:"
echo "  EFI outputs     : $OUT/package/Build/Out/AARCH64-DEBUG"
echo "  Kernel archives : $TREE/build/"
echo "  Native kernel   : $OUT/kernel/kernel.macho (native-only; prelink runs in Phase M1)"
echo "  Ath12kWifi objs : $ICELAND_ATH12K_OBJS_DIR"
if [ "$ICELAND_GPU_FW_OPTIONAL" = "1" ]; then
  echo "  NOTE: pure open-source mode; if inputs/gpu-fw is missing/mismatched, GPU firmware is zero-size stubbed."
fi
echo "Run ./scripts/check-inputs.sh to see remaining proprietary firmware requirements."
